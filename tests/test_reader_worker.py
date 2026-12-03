"""The clinic schedule read in its own reader Worker (#342, ADR 0008).

Fixture/mock evidence. The binding is a fake namespace over a real
`ClinicScheduleReader`, so a call crosses the same JSON string boundary the
Durable Object binding does, and the hospital is a scripted source.
"""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
    RosterQuery,
    SourceRefused,
)
from next_is_you.ntuh_reader import FetchedPage, NtuhProgressReader
from next_is_you.paused_service import ReadEntry, ReadSource
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.schedule_reader_client import (
    READER_NAME,
    ReaderWorkerReaders,
    ReaderWorkerSchedule,
)
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from ntuh_reader_support import (
    SCHEDULE_FIRST_VISIT,
    SCHEDULE_FIXTURE,
    FakeSource,
    taipei,
)
from ntuh_reads import schedule
from send_gate_support import LocalContext, LocalDurableStorage, a_paused_service

pytestmark = pytest.mark.usefixtures("serve_reader_values")

NOW = taipei(14, 0).replace(month=11, day=9)
CLINIC = "03/合成醫師甲/角膜"


class _Namespace:
    """A Durable Object namespace: one named object, shared by every caller."""

    def __init__(self, stub) -> None:
        self.stub = stub
        self.names: list[str] = []

    def getByName(self, name: str):
        self.names.append(name)
        return self.stub


def _reader_worker(source: FakeSource) -> ClinicScheduleReader:
    """The reader Worker's object: no D1, only its own Durable Object storage."""
    worker = ClinicScheduleReader(LocalContext(LocalDurableStorage()), {})
    worker.fetcher = source
    return worker


def _roster(day=SCHEDULE_FIRST_VISIT) -> RosterQuery:
    return RosterQuery("ntuh-main", "OPH", day)


def _match(day=SCHEDULE_FIRST_VISIT) -> MatchQuery:
    return MatchQuery("ntuh-main", "OPH", day, ClinicSession.MORNING, CLINIC)


def _client(source: FakeSource) -> tuple[ReaderWorkerSchedule, _Namespace]:
    namespace = _Namespace(_reader_worker(source))
    readers = ReaderWorkerReaders(namespace)
    reader = readers.schedule_reader("ntuh-main")
    assert isinstance(reader, ReaderWorkerSchedule)
    return reader, namespace


@pytest.mark.asyncio
async def test_each_operation_answers_as_the_in_process_reader_does() -> None:
    client, _ = _client(FakeSource(schedule=SCHEDULE_FIXTURE))
    direct = NtuhProgressReader(
        LocalDurableStorage(), FakeSource(schedule=SCHEDULE_FIXTURE)
    )

    assert await client.match_clinic(_match(), NOW) == await direct.match_clinic(
        _match(), NOW
    )
    assert await client.list_clinics(_roster(), NOW) == await direct.list_clinics(
        _roster(), NOW
    )
    assert await client.offered_sessions(
        _roster(), NOW
    ) == await direct.offered_sessions(_roster(), NOW)


@pytest.mark.asyncio
async def test_the_reader_is_one_named_object_whose_memo_outlives_a_call() -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    client, namespace = _client(source)

    await client.match_clinic(_match(), NOW)
    await client.offered_sessions(_roster(), NOW + timedelta(seconds=30))

    assert namespace.names == [READER_NAME]
    assert len([r for r in source.requests if "Schedule" in r.url]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "page",
    [
        FetchedPage(401, ""),
        FetchedPage(403, ""),
        FetchedPage(451, ""),
        FetchedPage(302, ""),
    ],
    ids=["401", "403", "451", "redirect"],
)
async def test_a_refusal_crosses_the_binding_as_a_refusal(page) -> None:
    client, _ = _client(FakeSource(schedule=page))

    assert isinstance(await client.match_clinic(_match(), NOW), SourceRefused)
    assert isinstance(
        await client.list_clinics(_roster(), NOW + timedelta(minutes=5)), SourceRefused
    )


@pytest.mark.asyncio
async def test_the_main_worker_records_the_stop_from_the_readers_refusal() -> None:
    paused = a_paused_service()
    client, _ = _client(FakeSource(schedule=FetchedPage(403, "")))

    class Readers:
        def schedule_reader(self, hospital):
            return client

    match = await ScheduleCheck(Readers(), paused).match_clinic(
        _match(), NOW, ReadEntry.DAILY_RECHECK
    )

    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="access_denied")
    source = ReadSource("ntuh-main", "OPH", ClinicSession.MORNING)
    assert await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, NOW.date())


@pytest.mark.asyncio
async def test_a_reader_that_fails_is_no_observation_and_never_raises_into_the_caller() -> (
    None
):
    class Overrun:
        async def read_rpc(self, request_json: str) -> str:
            raise MemoryError("Worker exceeded memory limit")

    client = ReaderWorkerSchedule(Overrun())

    assert await client.match_clinic(_match(), NOW) == ClinicMatch(
        MatchKind.UNAVAILABLE, reason="no_observation"
    )
    roster = await client.list_clinics(_roster(), NOW)
    assert not roster.available and roster.reason == "no_observation"
    assert await client.offered_sessions(_roster(), NOW) is None


@pytest.mark.asyncio
async def test_a_reader_that_does_not_know_the_operation_is_no_observation() -> None:
    class Older:
        async def read_rpc(self, request_json: str) -> str:
            return json.dumps(wire.UNSUPPORTED)

    assert await ReaderWorkerSchedule(Older()).match_clinic(
        _match(), NOW
    ) == ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")


@pytest.mark.asyncio
async def test_a_request_the_reader_cannot_decode_is_unsupported_not_a_crash() -> None:
    worker = _reader_worker(FakeSource())

    for text in ("not json", json.dumps({"operation": "list_doctors"}), "{}"):
        assert json.loads(await worker.read_rpc(text)) == wire.UNSUPPORTED


@pytest.mark.asyncio
async def test_an_unreadable_page_is_a_reason_not_a_refusal() -> None:
    client, _ = _client(FakeSource(schedule=schedule(status="unreadable")))

    match = await client.match_clinic(_match(), NOW)

    assert isinstance(match, ClinicMatch) and match.kind is MatchKind.UNAVAILABLE


def test_the_wire_keeps_every_field_of_a_match_and_a_roster() -> None:
    from datetime import date

    match = ClinicMatch(
        MatchKind.NOT_YET_PUBLISHED,
        clinic_code=CLINIC,
        reason="",
        schedule_end=date(2026, 11, 20),
        release_time=NOW,
        substitute_doctor=True,
    )

    assert wire.decode_match(wire.encode_answer(match)) == match


@pytest.mark.asyncio
async def test_the_gate_reads_the_schedule_through_the_binding_and_never_itself() -> (
    None
):
    from local_d1 import LocalD1
    from next_is_you.send_gate import SystemSendGate

    class NoRead:
        async def __call__(self, request):
            raise AssertionError("the send gate fetched a page itself")

    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    namespace = _Namespace(_reader_worker(source))
    gate = SystemSendGate(
        LocalContext(LocalDurableStorage()),
        {
            "DB": LocalD1(),
            "NIY006_LOCAL_TEST_MODE": "1",
            "NIY_ENVIRONMENT": "local-test",
            "NTUH_READER_ENABLED": "1",
            "SCHEDULE_READER": namespace,
        },
    )
    gate.ntuh_fetcher = NoRead()

    roster = await gate.list_clinics(
        "ntuh-main", "OPH", "2026-11-10", "2026-11-09T06:00:00Z"
    )

    assert roster["available"] and roster["clinics"]
    assert namespace.names == [READER_NAME]
    assert [r for r in source.requests if "Schedule" in r.url]


@pytest.mark.asyncio
async def test_an_answer_this_version_cannot_read_is_no_observation() -> None:
    class Newer:
        async def read_rpc(self, request_json: str) -> str:
            return json.dumps({"kind": "a_kind_from_the_future"})

    assert await ReaderWorkerSchedule(Newer()).match_clinic(
        _match(), NOW
    ) == ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
