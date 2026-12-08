"""The scan steps of a stored clinic schedule page (#366, ADR 0008).

Fixture/mock evidence on the committed #205 captures of the hospital's real
pages (ADR 0006). The Durable Object's SQLite is sqlite3 in memory and the
hospital is a scripted source. Steps are driven through `PageScanner`, and the
answers through the reader object's `scan_step_rpc` and `answer_rpc`.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import MatchQuery, RosterQuery
from next_is_you.ntuh_clinic_schedule import SLICE_BYTES, parse_schedule
from next_is_you.ntuh_reader import NtuhProgressReader
from next_is_you.schedule_page_scan import (
    ADVANCED,
    DONE,
    STALE,
    STEP_BYTES,
    UNREADABLE,
    PageScanner,
    step_count,
)
from next_is_you.schedule_page_store import LEASE, PageReader, PageStore, loop_deadline
from next_is_you.schedule_reader_client import ReaderWorkerSchedule
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from local_do_sql import LocalSql
from ntuh_captures_support import CAPTURES
from ntuh_reader_support import FakeSource, StreamedPage
from send_gate_support import LocalContext, LocalDurableStorage

TODAY = date(2026, 11, 25)
NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
DEPARTMENTS = ("med", "oph", "neur", "orth", "surg")


def _capture(department: str) -> bytes:
    return (CAPTURES / f"schedule_{department}_2026-11-25_1015.html").read_bytes()


def _source(body: bytes) -> FakeSource:
    size = 65_536
    return FakeSource(
        schedule=StreamedPage(
            lambda: (body[i : i + size] for i in range(0, len(body), size))
        )
    )


async def _stored(sql: LocalSql, body: bytes, now: datetime = NOW) -> str:
    """Store `body` as a page read at `now`; the read's id."""
    reader = PageReader(PageStore(sql), _source(body), lambda: now)
    reader.deadline = loop_deadline
    result = await reader.read("MED")
    assert result.status == "stored"
    return result.read_id


def _scanner(sql: LocalSql, step_bytes: int = STEP_BYTES) -> PageScanner:
    return PageScanner(PageStore(sql), step_bytes)


def _run(scanner: PageScanner, read_id: str, now: datetime = NOW, first: int = 0):
    """Every step in sequence; each step's result."""
    results, step = [], first
    while True:
        result = scanner.step(read_id, step, TODAY, now)
        results.append(result)
        if result.outcome != ADVANCED:
            return results
        step = result.next_step


def _leftovers(sql: LocalSql) -> tuple[int, int, int]:
    count = lambda table: sql.execute(f"SELECT count(*) FROM {table}")[0][0]  # noqa: E731
    return count("page_rows"), count("page_reads"), count("page_scans")


@pytest.mark.parametrize("department", DEPARTMENTS)
@pytest.mark.asyncio
async def test_stepped_read_finds_what_a_whole_page_read_finds(department) -> None:
    body = _capture(department)
    sql = LocalSql()
    read_id = await _stored(sql, body)
    scanner = _scanner(sql)

    results = _run(scanner, read_id)

    status, whole = parse_schedule(body.decode("utf-8"), TODAY)
    assert status == "ok"
    assert [r.outcome for r in results] == [ADVANCED] * (len(results) - 1) + [DONE]
    read = scanner.complete_read()
    assert read is not None
    assert read.schedule == whole
    assert read.fetched_at == NOW
    # The stored page is deleted after the read.
    assert _leftovers(sql)[:2] == (0, 0)


@pytest.mark.asyncio
async def test_every_step_holds_its_byte_bound_and_the_steps_cover_the_page() -> None:
    body = _capture("med")
    sql = LocalSql()
    read_id = await _stored(sql, body)

    results = _run(_scanner(sql), read_id)

    assert STEP_BYTES % SLICE_BYTES == 0
    assert all(0 <= r.scanned <= STEP_BYTES for r in results)
    assert all(r.scanned == STEP_BYTES for r in results[:-1])
    assert sum(r.scanned for r in results) == len(body)
    assert len(results) == step_count(len(body))
    # One row of cards per step, not one per card.
    cards = sql.execute("SELECT count(*) FROM scan_cards")[0][0]
    assert cards == len(results)


def _anchors(body: bytes) -> dict[str, int]:
    return {
        "multi-byte character": next(i for i, b in enumerate(body) if b >= 0xE0),
        "doctor-tag": body.index(b'<button class="doctor-tag'),
        "card end": body.index(b"</button>", body.index(b'<button class="doctor-tag')),
        "modal delimiter": body.index(b'class="modal'),
        "end of the page": body.rindex(b"</html>"),
    }


@pytest.mark.parametrize(
    "anchor",
    [
        "multi-byte character",
        "doctor-tag",
        "card end",
        "modal delimiter",
        "end of the page",
    ],
)
@pytest.mark.asyncio
async def test_a_slice_boundary_anywhere_changes_nothing(anchor) -> None:
    body = _capture("neur")
    _, whole = parse_schedule(body.decode("utf-8"), TODAY)
    at = _anchors(body)[anchor]
    # The step boundary lands on every offset around the marker.
    for boundary in range(max(2, at - 8), at + 9):
        sql = LocalSql()
        read_id = await _stored(sql, body)
        scanner = _scanner(sql, step_bytes=boundary)
        _run(scanner, read_id)
        read = scanner.complete_read()
        assert read is not None and read.schedule == whole, (anchor, boundary)


@pytest.mark.asyncio
async def test_a_read_with_no_step_for_30_seconds_is_dropped() -> None:
    sql = LocalSql()
    scanner = _scanner(sql)
    first = await _stored(sql, _capture("oph"))
    _run(scanner, first)
    before = scanner.complete_read()

    second = await _stored(sql, _capture("neur"), NOW + timedelta(minutes=5))
    later = NOW + timedelta(minutes=5)
    assert scanner.step(second, 0, TODAY, later).outcome == ADVANCED
    assert (
        scanner.step(second, 1, TODAY, later + LEASE - timedelta(seconds=1)).outcome
        == ADVANCED
    )
    # No step for the lease: unreadable, changes nothing, everything of it is gone.
    gone = later + 2 * LEASE
    assert scanner.step(second, 2, TODAY, gone).outcome == STALE
    assert _leftovers(sql) == (0, 0, 1)
    assert sql.execute("SELECT count(*) FROM scan_cards WHERE read_id = ?", second) == [
        (0,)
    ]
    assert scanner.complete_read() == before
    # The next caller starts a new read.
    third = await _stored(sql, _capture("neur"), gone)
    _run(scanner, third, gone)
    read = scanner.complete_read()
    assert read is not None and read.fetched_at == gone


@pytest.mark.asyncio
async def test_a_stored_page_nobody_steps_is_dropped_after_the_lease() -> None:
    sql = LocalSql()
    scanner = _scanner(sql)
    read_id = await _stored(sql, _capture("oph"))

    result = scanner.step(read_id, 0, TODAY, NOW + 2 * LEASE)

    assert result.outcome == STALE
    assert _leftovers(sql) == (0, 0, 0)


@pytest.mark.asyncio
async def test_a_new_read_replaces_a_scan_cut_off_between_steps() -> None:
    sql = LocalSql()
    scanner = _scanner(sql)
    first = await _stored(sql, _capture("oph"))
    _run(scanner, first)
    before = scanner.complete_read()
    cut_off = await _stored(sql, _capture("neur"))
    assert scanner.step(cut_off, 0, TODAY, NOW).outcome == ADVANCED

    replacement = await _stored(sql, _capture("neur"))

    assert scanner.step(cut_off, 1, TODAY, NOW).outcome == STALE
    assert sql.execute(
        "SELECT count(*) FROM scan_cards WHERE read_id = ?", cut_off
    ) == [(0,)]
    assert scanner.complete_read() == before
    _run(scanner, replacement)
    read = scanner.complete_read()
    assert read is not None
    assert read.schedule == parse_schedule(_capture("neur").decode(), TODAY)[1]
    # The older complete read is replaced, not kept beside it.
    assert _leftovers(sql) == (0, 0, 1)


@pytest.mark.asyncio
async def test_a_page_that_does_not_read_whole_changes_nothing() -> None:
    sql = LocalSql()
    scanner = _scanner(sql)
    _run(scanner, await _stored(sql, _capture("oph")))
    before = scanner.complete_read()
    # The page cut off before its end marker.
    cut = await _stored(sql, _capture("neur")[:700_000])

    results = _run(scanner, cut)

    assert results[-1].outcome == UNREADABLE
    assert results[-1].status == "schema_drift"
    assert scanner.complete_read() == before
    assert _leftovers(sql) == (0, 0, 1)


@pytest.mark.asyncio
async def test_a_step_out_of_turn_is_stale_and_changes_nothing() -> None:
    sql = LocalSql()
    scanner = _scanner(sql)
    read_id = await _stored(sql, _capture("oph"))

    assert scanner.step(read_id, 3, TODAY, NOW).outcome == STALE
    assert scanner.step("other-read", 0, TODAY, NOW).outcome == STALE
    assert scanner.step(read_id, 0, TODAY, NOW).next_step == 1
    # A repeated step does not advance twice.
    assert scanner.step(read_id, 0, TODAY, NOW).outcome == STALE
    assert scanner.step(read_id, 1, TODAY, NOW).next_step == 2


# --- the three operations, answered from the stored complete read ----------


class _Stub:
    def __init__(self, worker: ClinicScheduleReader) -> None:
        self.worker = worker

    async def answer_rpc(self, request: str) -> str:
        return await self.worker.answer_rpc(request)


class _Namespace:
    def __init__(self, worker: ClinicScheduleReader) -> None:
        self.stub = _Stub(worker)

    def getByName(self, name: str) -> _Stub:
        return self.stub


def _worker(body: bytes) -> ClinicScheduleReader:
    worker = ClinicScheduleReader(LocalContext(LocalDurableStorage()), {})
    worker.fetcher = _source(body)
    worker.open_sql = lambda _, sql=LocalSql(): sql
    worker.deadline = loop_deadline
    return worker


async def _read_through_the_object(worker: ClinicScheduleReader) -> str:
    stored = json.loads(await worker.store_page_rpc("ntuh-main", "MED"))
    step: int | None = 0
    while step is not None:
        answer = json.loads(
            await worker.scan_step_rpc(
                json.dumps(
                    {
                        "hospital": "ntuh-main",
                        "read_id": stored["read_id"],
                        "step": step,
                        "today": TODAY.isoformat(),
                    }
                )
            )
        )
        step = answer["next_step"] if answer["outcome"] == ADVANCED else None
    assert answer["outcome"] == DONE
    return stored["read_id"]


@pytest.mark.parametrize("department", ["med", "oph"])
@pytest.mark.asyncio
async def test_the_three_operations_match_a_whole_page_read(department) -> None:
    body = _capture(department)
    code = department.upper()
    worker = _worker(body)
    await _read_through_the_object(worker)
    client = ReaderWorkerSchedule(_Namespace(worker))
    now = datetime(2026, 11, 25, 10, 15, tzinfo=timezone(timedelta(hours=8)))
    direct = NtuhProgressReader(LocalDurableStorage(), _source(body))
    _, whole = parse_schedule(body.decode("utf-8"), TODAY)
    row = next(r for r in whole.rows if r.visit_date > TODAY and r.status == "")
    roster = RosterQuery("ntuh-main", code, row.visit_date)
    match = MatchQuery(
        "ntuh-main",
        code,
        row.visit_date,
        row.session,
        f"{row.room}/{row.doctor}/{row.clinic_type}",
    )

    for operation, query in (
        (wire.LIST_CLINICS, roster),
        (wire.OFFERED_SESSIONS, roster),
        (wire.MATCH_CLINIC, match),
    ):
        stored = await client.answer_with_fetch_time(operation, query, now)
        expected = await wire.run_operation(direct, operation, query, now)
        assert stored is not None
        assert stored.result == expected, operation
        assert NOW - timedelta(days=1) < stored.fetched_at


@pytest.mark.asyncio
async def test_no_complete_read_is_no_answer() -> None:
    client = ReaderWorkerSchedule(_Namespace(_worker(_capture("oph"))))
    # A day after `NOW`, so the answer needs the schedule.
    query = RosterQuery("ntuh-main", "OPH", NOW.date() + timedelta(days=1))

    assert await client.answer_with_fetch_time(wire.LIST_CLINICS, query, NOW) is None


@pytest.mark.asyncio
async def test_the_in_process_reader_answers_in_the_same_shape() -> None:
    body = _capture("oph")
    reader = NtuhProgressReader(LocalDurableStorage(), _source(body))
    now = datetime(2026, 11, 25, 10, 15, tzinfo=timezone(timedelta(hours=8)))
    _, whole = parse_schedule(body.decode("utf-8"), TODAY)
    query = RosterQuery(
        "ntuh-main",
        "OPH",
        next(r.visit_date for r in whole.rows if r.visit_date > TODAY),
    )

    timed = await reader.answer_with_fetch_time(wire.OFFERED_SESSIONS, query, now)

    assert timed.fetched_at == now
    assert timed.result == await reader.offered_sessions(query, now)
    assert isinstance(timed.result, frozenset)


class _CronStub:
    def __init__(self, worker: ClinicScheduleReader) -> None:
        self.worker = worker
        self.calls: list[str] = []

    async def store_page_rpc(self, hospital: str, department: str) -> str:
        self.calls.append("store")
        return await self.worker.store_page_rpc(hospital, department)

    async def scan_step_rpc(self, request: str) -> str:
        self.calls.append("step")
        return await self.worker.scan_step_rpc(request)


@pytest.mark.asyncio
async def test_the_staging_cron_drives_the_store_and_every_scan_step() -> None:
    from next_is_you.schedule_copy_source import read_copy_once

    body = _capture("med")
    worker = _worker(body)
    stub = _CronStub(worker)

    class Namespace:
        def getByName(self, name: str) -> _CronStub:
            return stub

    last = await read_copy_once(
        {"CLINIC_SCHEDULE_READER": Namespace(), "SCHEDULE_COPY_SOURCE": object()}
    )

    assert json.loads(str(last))["outcome"] == DONE
    assert stub.calls == ["store"] + ["step"] * step_count(len(body))
    answered = json.loads(
        await worker.answer_rpc(
            wire.encode_request(
                wire.OFFERED_SESSIONS,
                RosterQuery("ntuh-main", "MED", TODAY + timedelta(days=1)),
                NOW,
            )
        )
    )
    assert "no_read" not in answered
