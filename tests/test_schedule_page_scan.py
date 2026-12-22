"""The scan steps of a stored clinic schedule page (#366, ADR 0008).

Fixture/mock evidence on the committed #205 captures of the hospital's real
pages (ADR 0006). The Durable Object's SQLite is sqlite3 in memory and the
hospital is a scripted source. Steps are driven through `PageScanner`, and the
answers through the reader object's `advance_rpc` and `answer_rpc`.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import MatchQuery, RosterQuery
from next_is_you.ntuh_clinic_schedule import (
    SLICE_BYTES,
)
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
from schedule_parse_support import parse_schedule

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


async def _read_through_the_object(worker: ClinicScheduleReader) -> None:
    """Step the page's read as a waiting page does, until it is done."""
    request = json.dumps(
        {"hospital": "ntuh-main", "department_code": "MED", "may_fetch": True}
    )
    step = wire.READING
    while step == wire.READING:
        step = json.loads(await worker.advance_rpc(request))["read"]
    assert step == wire.DONE


@pytest.mark.parametrize("department", ["med", "oph"])
@pytest.mark.asyncio
async def test_the_three_operations_match_the_whole_page_parse(department) -> None:
    body = _capture(department)
    code = department.upper()
    worker = _worker(body)
    now = datetime(2026, 11, 25, 10, 15, tzinfo=timezone(timedelta(hours=8)))
    worker.clock = lambda: now
    await _read_through_the_object(worker)
    client = ReaderWorkerSchedule(_Namespace(worker))
    _, whole = parse_schedule(body.decode("utf-8"), TODAY)
    # The same operations over the schedule the whole page parses to.
    direct = NtuhProgressReader(
        LocalDurableStorage(), _source(body), stored_schedule=lambda: ("ok", whole)
    )
    row = next(r for r in whole.rows if r.visit_date > TODAY and r.status == "")
    roster = RosterQuery("ntuh-main", code, row.visit_date)
    match = MatchQuery(
        "ntuh-main",
        code,
        row.visit_date,
        row.session,
        f"{row.room}/{row.doctor}/{row.clinic_type}",
    )

    picked = await client.picker_read(roster, now, False)
    assert picked is not None
    assert picked.roster == await direct.list_clinics(roster, now)
    assert picked.sessions == await direct.offered_sessions(roster, now)
    assert picked.fetched_at == now
    assert await client.start_clinic(match, now, False) == await direct.match_clinic(
        match, now
    )


@pytest.mark.asyncio
async def test_no_complete_read_is_no_answer() -> None:
    client = ReaderWorkerSchedule(_Namespace(_worker(_capture("oph"))))
    # A day after `NOW`, so the answer needs the schedule.
    query = RosterQuery("ntuh-main", "OPH", NOW.date() + timedelta(days=1))

    assert await client.picker_read(query, NOW, False) is None


# --- a read that is fetched on one Taipei day and scanned on the next --------

_YEAR_END_HEADERS = {
    "11/25": "12/31",
    "11/26": "1/1",
    "11/27": "1/2",
    "11/30": "1/5",
    "12/1": "1/6",
    "12/2": "1/7",
    "12/3": "1/8",
    "12/4": "1/9",
    "12/7": "1/12",
    "12/8": "1/13",
    "12/9": "1/14",
}


def _year_end_page() -> bytes:
    """The 眼科 capture with its day headers moved to a page fetched on 12/31."""
    body = _capture("oph")
    for old, new in _YEAR_END_HEADERS.items():
        header = f">{old}<div class='dot'>".encode()
        assert body.count(header) == 1, old
        body = body.replace(header, f">{new}<div class='dot'>".encode())
    return body


@pytest.mark.asyncio
async def test_a_page_fetched_on_the_last_evening_of_the_year_keeps_its_year_when_scanned_after_midnight() -> (
    None
):
    sql = LocalSql()
    worker = ClinicScheduleReader(LocalContext(LocalDurableStorage()), {})
    worker.fetcher = _source(_year_end_page())
    worker.open_sql = lambda _: sql
    worker.deadline = loop_deadline
    taipei = timezone(timedelta(hours=8))
    request = json.dumps(
        {"hospital": "ntuh-main", "department_code": "OPH", "may_fetch": True}
    )

    # Fetched at 23:59:50 on 2026-12-31 in Taipei: stored, not yet scanned.
    worker.clock = lambda: datetime(2026, 12, 31, 23, 59, 50, tzinfo=taipei)
    assert json.loads(await worker.advance_rpc(request))["read"] == wire.READING
    # Scanned from 00:00:10 on 2027-01-01, still inside the 30 s the page waits.
    worker.clock = lambda: datetime(2027, 1, 1, 0, 0, 10, tzinfo=taipei)
    step = wire.READING
    while step == wire.READING:
        step = json.loads(await worker.advance_rpc(request))["read"]

    read = _scanner(sql).complete_read()
    assert read is not None
    days = sorted({row.visit_date for row in read.schedule.rows})
    assert [day.isoformat() for day in days] == [
        "2026-12-31",
        "2027-01-01",
        "2027-01-02",
        "2027-01-05",
        "2027-01-06",
        "2027-01-07",
        "2027-01-08",
        "2027-01-09",
        "2027-01-12",
        "2027-01-13",
        "2027-01-14",
    ]
