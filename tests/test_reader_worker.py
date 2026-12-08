"""The clinic schedule read in its own reader Worker (#342, ADR 0008).

Fixture/mock evidence. The binding is a fake namespace over a real
`ClinicScheduleReader`, so a call crosses the same JSON string boundary the
Durable Object binding does, and the hospital is a scripted source.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    RosterQuery,
    SourceRefused,
)
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage, NtuhProgressReader
from next_is_you.paused_service import ReadEntry, ReadSource
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.schedule_reader_client import (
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
from reader_alarm_support import (
    CAPTURE_NOW,
    FakeClock,
    capture_body,
    capture_match,
    fire_alarms,
    stepped,
    streamed,
)
from send_gate_support import LocalContext, LocalDurableStorage, a_paused_service

pytestmark = pytest.mark.usefixtures("serve_reader_values")

NOW = taipei(14, 0).replace(month=11, day=9)
CLINIC = "03/合成醫師甲/角膜"


class _Namespace:
    """A Durable Object namespace: every name reaches one stub, and the names are recorded."""

    def __init__(self, stub) -> None:
        self.stub = stub
        self.names: list[str] = []

    def getByName(self, name: str):
        self.names.append(name)
        return self.stub


def _reader_worker(source: FakeSource) -> ClinicScheduleReader:
    """The reader Worker's object: no D1, only its own Durable Object storage."""
    worker = stepped(
        ClinicScheduleReader(LocalContext(LocalDurableStorage()), {}),
        FakeClock(CAPTURE_NOW),
    )
    worker.fetcher = source
    return worker


async def _step_the_read(worker: ClinicScheduleReader) -> None:
    """Fire the object's alarms until the read the recheck started has ended."""
    await fire_alarms(worker, worker.ctx.storage, worker.clock)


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
async def test_the_reader_is_one_object_per_department_page_whose_memo_outlives_a_call() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    client, namespace = _client(source)

    await client.match_clinic(_match(), NOW)
    await client.offered_sessions(_roster(), NOW + timedelta(seconds=30))

    assert set(namespace.names) == {"ntuh-main:OPH"}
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
    client, namespace = _client(FakeSource(schedule=FetchedPage(403, "")))

    class Readers:
        def schedule_reader(self, hospital):
            return client

    check = ScheduleCheck(Readers(), paused)
    query = capture_match("oph")

    # The tick that finds no read starts one and leaves the draft unchecked.
    first = await check.match_clinic(query, CAPTURE_NOW, ReadEntry.DAILY_RECHECK)
    assert first == ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
    await _step_the_read(namespace.stub)
    match = await check.match_clinic(query, CAPTURE_NOW, ReadEntry.DAILY_RECHECK)

    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="access_denied")
    source = ReadSource("ntuh-main", "OPH", query.session)
    assert await paused.reading_stop(
        ReadEntry.SCHEDULED_PROGRESS, source, CAPTURE_NOW.date()
    )


@pytest.mark.asyncio
async def test_two_departments_reach_two_objects_and_one_department_reaches_one() -> (
    None
):
    namespace = _Namespace(_reader_worker(FakeSource(schedule=SCHEDULE_FIXTURE)))
    client = ReaderWorkerSchedule(namespace)
    other = RosterQuery("ntuh-main", "MED", SCHEDULE_FIRST_VISIT)

    await client.list_clinics(_roster(), NOW)
    await client.offered_sessions(_roster(), NOW)
    await client.match_clinic(_match(), NOW)
    assert namespace.names == ["ntuh-main:OPH"] * 3

    await client.list_clinics(other, NOW)
    assert namespace.names[-1] == "ntuh-main:MED"


# Captured from the client on main before #364, so a reader on the previous
# version and a main Worker on this one keep reading each other's messages.
_PREVIOUS_REQUESTS = (
    '{"operation":"list_clinics","hospital":"ntuh-main","department_code":"OPH",'
    '"visit_date":"2026-11-10","now":"2026-11-09T14:00:00+08:00"}',
    '{"operation":"offered_sessions","hospital":"ntuh-main","department_code":"OPH",'
    '"visit_date":"2026-11-10","now":"2026-11-09T14:00:00+08:00"}',
    '{"operation":"match_clinic","hospital":"ntuh-main","department_code":"OPH",'
    '"visit_date":"2026-11-10","now":"2026-11-09T14:00:00+08:00",'
    r'"session":"morning","clinic_code":"03/\u5408\u6210\u91ab\u5e2b\u7532/\u89d2\u819c"}',
)


@pytest.mark.asyncio
async def test_the_requests_are_the_ones_the_previous_version_sent() -> None:
    sent: list[str] = []

    class Recording:
        async def read_rpc(self, request_json: str) -> str:
            sent.append(request_json)
            return json.dumps(wire.UNSUPPORTED)

    client = ReaderWorkerSchedule(_Namespace(Recording()))
    day = date(2026, 11, 10)
    await client.list_clinics(RosterQuery("ntuh-main", "OPH", day), NOW)
    await client.offered_sessions(RosterQuery("ntuh-main", "OPH", day), NOW)
    await client.match_clinic(
        MatchQuery("ntuh-main", "OPH", day, ClinicSession.MORNING, CLINIC), NOW
    )

    assert sent == list(_PREVIOUS_REQUESTS)


@pytest.mark.asyncio
async def test_the_reader_answers_the_previous_version_requests() -> None:
    worker = _reader_worker(FakeSource(schedule=SCHEDULE_FIXTURE))

    for request in _PREVIOUS_REQUESTS:
        answer = json.loads(await worker.read_rpc(request))
        assert answer != wire.UNSUPPORTED


@pytest.mark.asyncio
async def test_a_reader_that_fails_is_no_observation_and_never_raises_into_the_caller() -> (
    None
):
    class Overrun:
        async def recheck_rpc(self, request_json: str) -> str:
            raise MemoryError("Worker exceeded memory limit")

    client = ReaderWorkerSchedule(_Namespace(Overrun()))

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

    assert await ReaderWorkerSchedule(_Namespace(Older())).match_clinic(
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


MOVED = ClinicMatch(MatchKind.MOVED, moved_to=MovedTo("03", ClinicSession.AFTERNOON))


def test_a_moved_answer_keeps_its_room_and_session_over_the_wire() -> None:
    assert wire.decode_match(wire.encode_answer(MOVED)) == MOVED


def test_a_main_worker_from_before_moved_still_reads_it_as_not_scheduled() -> None:
    # The reader deploys first. The previous client reads `kind` and ignores
    # fields it does not know, so `kind` must stay one it knows.
    assert json.loads(wire.encode_answer(MOVED))["kind"] == "not_scheduled"


def test_an_answer_from_a_reader_before_moved_is_still_not_scheduled() -> None:
    # A not scheduled answer as the previous version encodes it.
    previous = (
        '{"kind":"not_scheduled","clinic_code":"","reason":"","schedule_end":null,'
        '"release_time":null,"substitute_doctor":false}'
    )
    assert wire.decode_match(previous) == ClinicMatch(MatchKind.NOT_SCHEDULED)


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
    assert set(namespace.names) == {"ntuh-main:OPH"}
    assert [r for r in source.requests if "Schedule" in r.url]


@pytest.mark.asyncio
async def test_an_answer_this_version_cannot_read_is_no_observation() -> None:
    class Newer:
        async def read_rpc(self, request_json: str) -> str:
            return json.dumps({"kind": "a_kind_from_the_future"})

    assert await ReaderWorkerSchedule(_Namespace(Newer())).match_clinic(
        _match(), NOW
    ) == ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")


async def _draft(database, visit_id: str, clinic_code: str, visit_day, now):
    from next_is_you.persistence import CloudflareD1Store, VisitRepository

    repository = VisitRepository(CloudflareD1Store(database))
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=clinic_code,
        clinic_session="morning",
        patient_number=42,
        now=now,
    )
    return repository


def _source_read(database, visit_id: str) -> tuple[str, str]:
    row = database.connection.execute(
        "SELECT latest_source_read_status, latest_source_read_reason"
        " FROM visits WHERE id = ?",
        (visit_id,),
    ).fetchone()
    return str(row[0]), str(row[1])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic_code, expected",
    # 11/26 morning: no card names the first doctor; 張逖文's one card is 03 診.
    [
        ("99/合成醫師Z/角膜", AttentionReason("clinic_not_scheduled")),
        (
            "05/張逖文/網膜",
            AttentionReason("doctor_moved", {"room": "03", "session": "morning"}),
        ),
    ],
    ids=["not_scheduled", "moved"],
)
async def test_the_main_worker_marks_the_draft_from_the_readers_answer(
    clinic_code: str, expected: AttentionReason
) -> None:
    from local_d1 import LocalD1
    from next_is_you.scheduler import OutboxScheduler

    database = LocalD1()
    listed = capture_match("oph")
    repository = await _draft(
        database, "v-gone", clinic_code, listed.visit_date, CAPTURE_NOW
    )
    paused = a_paused_service()
    worker = _reader_worker(FakeSource(schedule=streamed(capture_body("oph"))))
    check = ScheduleCheck(ReaderWorkerReaders(_Namespace(worker)), paused)
    scheduler = OutboxScheduler(
        repository, None, None, lambda: CAPTURE_NOW, paused, check
    )

    first = await scheduler.prepare_tick(CAPTURE_NOW)
    assert first.drafts_confirmed_mismatch == 0
    await _step_the_read(worker)
    plan = await scheduler.prepare_tick(CAPTURE_NOW)

    assert (plan.drafts_rechecked, plan.drafts_confirmed_mismatch) == (1, 1)
    assert await repository.attention_reasons() == {"v-gone": (expected,)}
    # Checked for the day: a later tick does not ask about it again.
    assert (await scheduler.prepare_tick(CAPTURE_NOW)).drafts_rechecked == 0


@pytest.mark.asyncio
async def test_a_refusal_over_the_binding_leaves_the_draft_and_stops_the_reading() -> (
    None
):
    from local_d1 import LocalD1
    from next_is_you.scheduler import OutboxScheduler

    database = LocalD1()
    listed = capture_match("oph")
    repository = await _draft(
        database, "v-held", CLINIC, listed.visit_date, CAPTURE_NOW
    )
    paused = a_paused_service()
    worker = _reader_worker(FakeSource(schedule=FetchedPage(403, "")))
    check = ScheduleCheck(ReaderWorkerReaders(_Namespace(worker)), paused)
    before = _source_read(database, "v-held")
    scheduler = OutboxScheduler(
        repository, None, None, lambda: CAPTURE_NOW, paused, check
    )

    await scheduler.prepare_tick(CAPTURE_NOW)
    await _step_the_read(worker)
    plan = await scheduler.prepare_tick(CAPTURE_NOW)

    assert plan.drafts_confirmed_mismatch == 0
    assert _source_read(database, "v-held") == before
    assert await repository.attention_reasons() == {}
    source = ReadSource("ntuh-main", "OPH", ClinicSession.MORNING)
    assert await paused.reading_stop(
        ReadEntry.SCHEDULED_PROGRESS, source, CAPTURE_NOW.date()
    )


@pytest.mark.asyncio
async def test_a_reader_that_runs_out_of_memory_does_not_stop_a_running_visits_tick(
    monkeypatch,
) -> None:
    from local_d1 import LocalD1
    from send_gate_support import Clock, make_gate, seed, set_checked_in

    calls: list[str] = []

    class Overrun:
        async def recheck_rpc(self, request_json: str) -> str:
            calls.append(request_json)
            raise MemoryError("Worker exceeded memory limit")

    class Namespace:
        def getByName(self, name):
            return Overrun()

    from datetime import date, datetime, timezone

    from next_is_you.hospital_registry import ReaderDeps, RegistryHospitalReader
    from next_is_you.local_test_runtime import LocalTestHospitalReader

    database = LocalD1()
    gate = make_gate(database)
    gate.env["SCHEDULE_READER"] = Namespace()
    stub = LocalTestHospitalReader(gate.ctx.storage)

    class ScriptedRegistry(RegistryHospitalReader):
        """The registry's schedule side, with the running visit read from the stub."""

        async def observe(self, scope, now):
            return await stub.observe(scope, now)

        async def observe_for_start(self, scope, now):
            return await stub.observe_for_start(scope, now)

    gate.hospital_reader_override = ScriptedRegistry(
        ReaderDeps(storage=gate.ctx.storage, fetch=None)
    )
    Clock("2026-09-27T13:00:00Z").freeze_gate(monkeypatch)
    await seed(gate)
    await set_checked_in(gate, 12)
    # A draft for tomorrow is due for the daily recheck, which runs first in the tick.
    await _draft(
        database,
        "v-draft",
        CLINIC,
        date(2026, 9, 28),
        datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc),
    )

    result = await gate.scheduled_tick("2026-09-27T13:00:00Z")

    assert calls, "the daily recheck never reached the reader"
    assert result["events_created"] == 1
    assert len((await gate.test_snapshot())["line_requests"]) == 1


class _NoSchedulePage:
    """The gate's own transport: any page but the clinic schedule, never the schedule."""

    def __init__(self, source: FakeSource) -> None:
        self._source = source

    async def __call__(self, request):
        assert not request.url.startswith(SCHEDULE_PATH), (
            "the send gate fetched the clinic schedule itself"
        )
        return await self._source(request)


async def _gate_over_the_binding(source: FakeSource):
    """A gate whose only way to the schedule is the binding to the reader Worker."""
    from ntuh_reader_support import gate_with_visit

    database, gate = await gate_with_visit(source)
    gate.ntuh_fetcher = _NoSchedulePage(source)
    namespace = _Namespace(_reader_worker(source))
    gate.env["SCHEDULE_READER"] = namespace
    return database, gate, namespace


@pytest.mark.asyncio
async def test_start_checks_the_schedule_through_the_binding_and_never_itself() -> None:
    from ntuh_reader_support import preflight_now, seed_ntuh_at

    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    database, gate, namespace = await _gate_over_the_binding(source)
    await seed_ntuh_at(
        database, gate, "v", SCHEDULE_FIRST_VISIT, clinic_code=CLINIC, session="morning"
    )

    result = await gate.start_visit("v", preflight_now().isoformat())

    # Neither the gate nor this call reads the page: the organizer's page steps
    # the read (#368).
    assert result == {
        "state": "draft",
        "schedule_read": {
            "hospital": "ntuh-main",
            "department_code": "OPH",
            "since": "2026-11-09T06:00:00+00:00",
        },
    }
    assert set(namespace.names) == {"ntuh-main:OPH"}
    assert not source.requests


@pytest.mark.asyncio
async def test_a_start_refusal_comes_from_the_readers_answer() -> None:
    from dataclasses import replace

    from stepped_start_support import LISTED, SteppedStartHarness

    harness = await SteppedStartHarness.with_draft()
    stranger = replace(LISTED, clinic_code="99/陌生醫師/角膜")
    harness.database.connection.execute(
        "UPDATE visits SET clinic_code = ? WHERE id = 'visit'", (stranger.clinic_code,)
    )
    await harness.read_to_the_end()

    before = (await harness.visit())[1:]

    assert await harness.start("done") == {"error": "doctor_not_scheduled"}
    assert (await harness.visit())[1:] == before
