"""The store step of a clinic schedule page read (#365, ADR 0008).

Fixture/mock evidence. The hospital is a scripted source and the Durable
Object's SQLite storage is sqlite3 in memory. The reader object is driven
through its public `store_page_rpc`, the call the Staging cron makes.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.schedule_page_store import PageReader, PageStore, loop_deadline
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from local_do_sql import LocalSql
from ntuh_captures_support import CAPTURES
from ntuh_reader_support import FakeSource, StreamedPage
from send_gate_support import LocalContext, LocalDurableStorage

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
MED_CAPTURE = CAPTURES / "schedule_med_2026-11-25_1015.html"


def _object(source, sql: LocalSql | None = None) -> ClinicScheduleReader:
    worker = ClinicScheduleReader(LocalContext(LocalDurableStorage()), {})
    worker.fetcher = source
    worker.open_sql = lambda _: sql or LocalSql()
    worker.deadline = loop_deadline
    return worker


def _body(size: int) -> bytes:
    return bytes(index % 251 for index in range(size))


def _in_chunks(body: bytes, size: int) -> StreamedPage:
    return StreamedPage(
        lambda: (body[start : start + size] for start in range(0, len(body), size))
    )


async def _store(worker: ClinicScheduleReader) -> dict:
    return json.loads(await worker.store_page_rpc("ntuh-main", "MED"))


@pytest.mark.asyncio
async def test_two_callers_of_the_same_page_make_one_hospital_request() -> None:
    body = _body(300_000)
    page = StreamedPage(lambda: [body[:100_000], body[100_000:]], delay=0.01)
    source = FakeSource(schedule=page)
    worker = _object(source)

    first, second = await asyncio.gather(_store(worker), _store(worker))

    assert len([r for r in source.requests if r.url.startswith(SCHEDULE_PATH)]) == 1
    assert first == second
    assert first["status"] == "stored" and first["bytes"] == 300_000


@pytest.mark.asyncio
async def test_a_page_is_stored_byte_for_byte_in_rows_of_at_most_one_mebibyte() -> None:
    body = _body(2_500_000)
    sql = LocalSql()
    worker = _object(FakeSource(schedule=_in_chunks(body, 4_096)), sql)

    figures = await _store(worker)

    assert figures["rows"] == 3
    assert sql.row_sizes() == [1_048_576, 1_048_576, 402_848]
    assert figures["bytes"] == 2_500_000
    assert figures["chunks"] == 611
    assert (figures["chunk_min"], figures["chunk_max"]) == (1_440, 4_096)


@pytest.mark.asyncio
async def test_the_stored_rows_are_the_fetched_body_of_the_committed_capture() -> None:
    body = MED_CAPTURE.read_bytes()
    sql = LocalSql()
    worker = _object(FakeSource(schedule=_in_chunks(body, 4_096)), sql)
    store = PageStore(sql)

    figures = await _store(worker)

    assert figures["rows"] == 8
    assert b"".join(store.stored_rows()) == body
    assert max(sql.row_sizes()) <= 1_048_576


@pytest.mark.asyncio
async def test_a_second_read_replaces_the_stored_page() -> None:
    sql = LocalSql()
    first = _object(FakeSource(schedule=_in_chunks(_body(1_500_000), 8_192)), sql)
    await _store(first)
    second = _object(FakeSource(schedule=_in_chunks(b"x" * 100, 64)), sql)

    await _store(second)

    store = PageStore(sql)
    assert b"".join(store.stored_rows()) == b"x" * 100
    assert sql.row_sizes() == [100]


@pytest.mark.asyncio
async def test_a_read_that_breaks_midway_leaves_the_stored_page_and_no_partial_rows() -> (
    None
):
    sql = LocalSql()
    await _store(_object(FakeSource(schedule=_in_chunks(b"old page", 4)), sql))

    def broken():
        yield b"a" * 1_200_000
        raise ConnectionError("reset")

    worker = _object(FakeSource(schedule=StreamedPage(broken)), sql)
    with pytest.raises(ConnectionError):
        await _store(worker)

    assert b"".join(PageStore(sql).stored_rows()) == b"old page"
    assert sql.row_sizes() == [8]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page", "status"),
    [(FetchedPage(403, ""), "refused"), (FetchedPage(503, ""), "failed")],
)
async def test_a_page_the_hospital_does_not_give_is_not_stored(page, status) -> None:
    sql = LocalSql()
    worker = _object(FakeSource(schedule=page), sql)

    assert (await _store(worker))["status"] == status
    assert PageStore(sql).stored() is None


@pytest.mark.asyncio
async def test_a_read_in_flight_is_recorded_before_the_fetch_and_a_new_object_joins_it() -> (
    None
):
    sql = LocalSql()
    seen: list[str | None] = []

    async def slow_source(request):
        seen.append(PageStore(sql).reading(NOW))
        return FetchedPage(200, "", stream=_stream(b"abc"))

    first = PageReader(PageStore(sql), slow_source, lambda: NOW)
    await first.read("MED")
    assert seen and seen[0] is not None

    # An object that restarted mid-read finds the record and makes no request.
    store = PageStore(sql)
    store.begin("r-running", NOW)
    requests: list[object] = []

    async def never(request):
        requests.append(request)
        raise AssertionError("a second request")

    restarted = PageReader(store, never, lambda: NOW + timedelta(seconds=29))
    joined = await restarted.read("MED")

    assert (joined.status, joined.read_id) == ("fetching", "r-running")
    assert requests == []

    # Past its 30 s lease the unfinished read is dropped and a new one begins.
    expired = PageReader(
        store, slow_source, lambda: NOW + timedelta(seconds=31), lambda: "r-new"
    )
    assert (await expired.read("MED")).read_id == "r-new"


class _Deadlines:
    """The lease timer the reader starts, scripted: nothing runs until `fire()`."""

    def __init__(self) -> None:
        self.started: list[float] = []
        self.pending: list[object] = []

    def __call__(self, seconds, on_expire):
        self.started.append(seconds)
        entry = on_expire
        self.pending.append(entry)

        def cancel() -> None:
            if entry in self.pending:
                self.pending.remove(entry)

        return cancel

    def fire(self) -> None:
        for on_expire in list(self.pending):
            on_expire()


def _reader(source, deadlines: _Deadlines, sql: LocalSql) -> PageReader:
    return PageReader(PageStore(sql), source, lambda: NOW, deadline=deadlines)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 404, 403])
async def test_the_lease_timer_is_cancelled_once_a_read_has_finished(
    status: int,
) -> None:
    # #378: a timer left pending keeps the reader object invoked after the page
    # is stored (Staging: 30 s of wall time for a read that took about 1 s).
    deadlines = _Deadlines()

    async def source(request):
        if status == 200:
            return FetchedPage(200, "", stream=_stream(b"abc"))
        return FetchedPage(status, "")

    await _reader(source, deadlines, LocalSql()).read("MED")

    assert deadlines.started == [30.0]
    assert deadlines.pending == []


@pytest.mark.asyncio
async def test_a_read_that_outlasts_its_lease_is_abandoned_and_raises_timeout() -> None:
    deadlines = _Deadlines()
    sql = LocalSql()

    async def stalled(request):
        deadlines.fire()
        await asyncio.sleep(10)
        raise AssertionError("the lease should have stopped this read")

    with pytest.raises(TimeoutError):
        await _reader(stalled, deadlines, sql).read("MED")

    assert deadlines.pending == []
    assert PageStore(sql).reading(NOW) is None
    assert sql.row_count() == 0


async def _stream(body: bytes):
    yield body
