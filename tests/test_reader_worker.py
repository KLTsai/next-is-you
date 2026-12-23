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
    ClinicRoster,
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
from reader_alarm_support import (
    CAPTURE_DAY,
    CAPTURE_NOW,
    FakeClock,
    capture_body,
    capture_match,
    fire_alarms,
    stepped,
    streamed,
)
from send_gate_support import LocalContext, LocalDurableStorage, a_paused_service
from schedule_parse_support import parse_schedule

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


async def _read_to_the_end(
    client: ReaderWorkerSchedule, department: str = "OPH"
) -> None:
    """Step the department page's read as the organizer's page does, for the picker."""

    async def may_read() -> bool:
        return True

    for _ in range(100):
        if await client.advance("ntuh-main", department, may_read, "", True) == "done":
            return
    raise AssertionError("the read does not end")


@pytest.mark.asyncio
async def test_the_picker_answers_as_the_whole_page_parse_does() -> None:
    client, _ = _client(FakeSource(schedule=streamed(capture_body("oph"))))
    _, whole = parse_schedule(capture_body("oph").decode("utf-8"), CAPTURE_DAY)
    # The same operations over the schedule the whole page parses to.
    direct = NtuhProgressReader(
        LocalDurableStorage(),
        FakeSource(schedule=streamed(capture_body("oph"))),
        stored_schedule=lambda: ("ok", whole),
    )
    query = RosterQuery("ntuh-main", "OPH", capture_match("oph").visit_date)
    assert await client.picker_read(query, CAPTURE_NOW, None) is None
    await _read_to_the_end(client)

    picked = await client.picker_read(query, CAPTURE_NOW, None)

    assert picked is not None
    assert picked.roster == await direct.list_clinics(query, CAPTURE_NOW)
    assert picked.sessions == await direct.offered_sessions(query, CAPTURE_NOW)
    assert picked.fetched_at == CAPTURE_NOW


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
    await _read_to_the_end(client)

    picked = await client.picker_read(_roster(), NOW, NOW)

    assert picked is not None and isinstance(picked.roster, SourceRefused)
    assert isinstance(await client.recheck_clinic(_match(), NOW), ClinicMatch)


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

    await client.picker_read(_roster(), NOW, None)
    await client.picker_read(_roster(), NOW, None)
    assert namespace.names == ["ntuh-main:OPH"] * 2

    await client.picker_read(other, NOW, None)
    assert namespace.names[-1] == "ntuh-main:MED"


class _ScriptedAnswers:
    """A reader object that answers each `answer_rpc` call in turn, or raises it."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers)
        self.sent: list[dict] = []

    async def answer_rpc(self, request_json: str) -> str:
        self.sent.append(json.loads(request_json))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


NO_READ = json.dumps(wire.NO_READ)


@pytest.mark.asyncio
async def test_the_pickers_request_asks_for_a_read_of_its_own_freshness() -> None:
    reader = _ScriptedAnswers(NO_READ, NO_READ, NO_READ)
    since = NOW - timedelta(minutes=5)

    client = ReaderWorkerSchedule(_Namespace(reader))
    assert await client.picker_read(_roster(), NOW, since) is None

    sent = reader.sent
    assert [request["operation"] for request in sent] == ["offered_sessions"] * 3
    # A failure counts only from when the page began its read.
    assert sent[0]["fetched_since"] == since.isoformat()
    assert sent[0]["after_read"] is True
    assert sent[1]["fetched_since"] == wire.picker_oldest(NOW).isoformat()
    assert not sent[1].get("after_read")
    # Nothing came of that: the stored read is asked for, however old (#344).
    assert "fetched_since" not in sent[2] and not sent[2].get("after_read")


@pytest.mark.asyncio
async def test_a_visit_day_list_that_fails_is_not_asked_for_again() -> None:
    sessions = wire.encode_timed(
        NOW, wire.encode_answer(frozenset((ClinicSession.MORNING,))), NOW
    )
    reader = _ScriptedAnswers(sessions, RuntimeError("a deploy in progress"))
    today = RosterQuery("ntuh-main", "OPH", NOW.date())

    picked = await ReaderWorkerSchedule(_Namespace(reader)).picker_read(today, NOW, NOW)

    assert picked is not None and not isinstance(picked.roster, SourceRefused)
    assert picked.roster.reason == "no_observation"
    assert [request["operation"] for request in reader.sent] == [
        "offered_sessions",
        "list_clinics",
    ]


@pytest.mark.asyncio
async def test_a_refusal_is_kept_when_the_list_call_after_it_fails() -> None:
    refused = wire.encode_timed(NOW, wire.encode_answer(SourceRefused()), None)
    reader = _ScriptedAnswers(refused, RuntimeError("a deploy in progress"))

    picked = await ReaderWorkerSchedule(_Namespace(reader)).picker_read(
        _roster(), NOW, NOW
    )

    assert picked is not None and isinstance(picked.sessions, SourceRefused)
    assert len(reader.sent) == 2


@pytest.mark.asyncio
async def test_a_first_ask_whose_list_fails_has_the_page_ask_again() -> None:
    sessions = wire.encode_timed(
        NOW, wire.encode_answer(frozenset((ClinicSession.MORNING,))), NOW
    )
    reader = _ScriptedAnswers(sessions, RuntimeError("a deploy in progress"))
    client = ReaderWorkerSchedule(_Namespace(reader))

    assert await client.picker_read(_roster(), NOW, None) is None
    assert len(reader.sent) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("answered_first", [0, 1], ids=["sessions", "list"])
async def test_a_failed_ask_for_the_stored_read_keeps_the_reads_own_failure(
    answered_first,
) -> None:
    sessions = wire.encode_timed(NOW, wire.encode_answer(None), None)
    timed_out = wire.encode_timed(
        NOW, wire.encode_answer(ClinicRoster(False, (), "timeout")), None
    )
    reader = _ScriptedAnswers(
        sessions,
        timed_out,
        *[sessions] * answered_first,
        RuntimeError("a deploy in progress"),
    )

    picked = await ReaderWorkerSchedule(_Namespace(reader)).picker_read(
        _roster(), NOW, NOW
    )

    assert picked is not None and not isinstance(picked.roster, SourceRefused)
    assert picked.roster.reason == "timeout"
    assert reader.answers == []


@pytest.mark.asyncio
async def test_a_failed_call_is_not_taken_for_a_reader_without_a_read() -> None:
    reader = _ScriptedAnswers(RuntimeError("a deploy in progress"))
    client = ReaderWorkerSchedule(_Namespace(reader))

    assert await client.picker_read(_roster(), NOW, NOW) is None
    assert len(reader.sent) == 1


@pytest.mark.asyncio
async def test_a_reader_that_fails_is_no_observation_and_never_raises_into_the_caller() -> (
    None
):
    class Overrun:
        async def recheck_rpc(self, request_json: str) -> str:
            raise MemoryError("Worker exceeded memory limit")

        async def answer_rpc(self, request_json: str) -> str:
            raise MemoryError("Worker exceeded memory limit")

    client = ReaderWorkerSchedule(_Namespace(Overrun()))

    assert await client.recheck_clinic(_match(), NOW) == ClinicMatch(
        MatchKind.UNAVAILABLE, reason="no_observation"
    )
    assert await client.picker_read(_roster(), NOW, None) is None


@pytest.mark.asyncio
async def test_a_reader_that_does_not_know_the_operation_is_no_observation() -> None:
    class Older:
        async def recheck_rpc(self, request_json: str) -> str:
            return json.dumps(wire.UNSUPPORTED)

        async def answer_rpc(self, request_json: str) -> str:
            return json.dumps(wire.UNSUPPORTED)

    client = ReaderWorkerSchedule(_Namespace(Older()))

    assert await client.recheck_clinic(_match(), NOW) == ClinicMatch(
        MatchKind.UNAVAILABLE, reason="no_observation"
    )
    assert await client.picker_read(_roster(), NOW, None) is None


@pytest.mark.asyncio
async def test_a_request_the_reader_cannot_decode_is_unsupported_not_a_crash() -> None:
    worker = _reader_worker(FakeSource())

    for text in ("not json", json.dumps({"operation": "list_doctors"}), "{}"):
        assert json.loads(await worker.answer_rpc(text)) == wire.UNSUPPORTED


def test_the_wire_keeps_every_field_of_a_match_and_a_roster() -> None:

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

    source = FakeSource(schedule=streamed(capture_body("oph")))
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
    day = capture_match("oph").visit_date.isoformat()
    now = CAPTURE_NOW.isoformat()

    # The picker's first request reads no page; the page's steps do.
    asked = await gate.list_clinics("ntuh-main", "OPH", day, now)
    assert "schedule_read" in asked and not source.requests
    await _read_to_the_end(ReaderWorkerSchedule(namespace))
    roster = await gate.list_clinics(
        "ntuh-main", "OPH", day, now, "done", asked["schedule_read"]["since"]
    )

    assert roster["available"] and roster["clinics"]
    assert set(namespace.names) == {"ntuh-main:OPH"}
    assert [r for r in source.requests if "Schedule" in r.url]


@pytest.mark.asyncio
async def test_an_answer_this_version_cannot_read_is_no_observation() -> None:
    class Newer:
        async def recheck_rpc(self, request_json: str) -> str:
            return wire.encode_timed(
                NOW, json.dumps({"kind": "a_kind_from_the_future"}), NOW
            )

    assert await ReaderWorkerSchedule(_Namespace(Newer())).recheck_clinic(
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

    from datetime import datetime, timezone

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

    # Undriven: the test steps the read itself, as the organizer's page does.
    database, gate = await gate_with_visit(source, driven=False)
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
