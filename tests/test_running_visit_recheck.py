"""The daily recheck returns a running visit the hospital cannot hold to draft (#483).

Fixture/mock evidence on fixed times. The recheck and the NTUH reader run for
real over the committed clinic schedule captures of 2026-11-25 10:15. The send
gate tests drive a synthetic hospital labelled "僅供測試" with scripted answers
and the local-test fake LINE sender. No request leaves the test process, and
none of it is evidence about a real hospital or LINE.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from local_d1 import LocalD1
from next_is_you import hospital_registry
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import (
    ClinicMatch,
    ClinicScope,
    ClinicSession,
    MatchKind,
    MatchQuery,
    QueueObservation,
)
from next_is_you.local_test_runtime import scripted_progress_fields
from next_is_you.ntuh_reader import FetchedPage
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.reminder_decision import (
    Reminder,
    ReminderDecision,
    ReminderMemory,
)
from next_is_you.scheduler import OutboxScheduler
from next_is_you.send_gate import SystemSendGate
from next_is_you.storage import iso_utc
from next_is_you.visit_lifecycle import draft_expiry, visit_cutoff
from ntuh_reader_support import FakeSource
from reader_alarm_support import (
    CAPTURE_NOW,
    TAIPEI,
    capture_body,
    capture_match,
    streamed,
)
from reader_recheck_support import RecheckHarness
from scripted_reader_support import ScriptedReaderNamespace
from send_gate_support import (
    LocalContext,
    LocalDurableStorage,
    a_paused_service,
    a_schedule_check,
    checked_in,
)
from synthetic_hospital import (
    FULL_SCHEDULE_ID,
    SyntheticScriptedScheduleReader,
    scripted_schedule_entry,
)
from recheck_capture_support import CAPTURED, captured_reader
from visit_states import add_recipient_account

# The capture's "now", and a visit two days ahead of it.
NOW = CAPTURE_NOW
VISIT_DAY = date(2026, 11, 27)
CANCELLED = ClinicMatch(MatchKind.CANCELLED)
MATCHED = ClinicMatch(MatchKind.MATCHED)
CLINIC = "09/合成醫師甲/角膜"


@pytest.fixture(autouse=True)
def synthetic_hospital_listed(monkeypatch) -> None:
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        FULL_SCHEDULE_ID,
        scripted_schedule_entry(MATCHED, lambda scope, now: None),
    )


async def a_running_visit(
    database: LocalD1,
    *,
    hospital: str = FULL_SCHEDULE_ID,
    clinic_code: str = CLINIC,
    visit_day: date = VISIT_DAY,
    session: str = "afternoon",
    patient_number: int = 85,
    visit_id: str = "v1",
    now: datetime = NOW,
) -> VisitRepository:
    store = CloudflareD1Store(database)
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital=hospital,
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=clinic_code,
        clinic_session=session,
        patient_number=patient_number,
        now=now,
    )
    await add_recipient_account(store, "r1")
    # The local-test LINE sender takes only an ID shaped like LINE's.
    database.connection.execute(
        "UPDATE recipients SET line_subject = ? WHERE id = 'r1'", ("U" + "1" * 32,)
    )
    assert await repository.add_recipient(visit_id, "r1", now)
    assert await repository.lifecycle.start(visit_id, now)
    return repository


async def recheck(repository: VisitRepository, schedule_reader: Any, now=NOW):
    paused = a_paused_service()
    scheduler = OutboxScheduler(
        repository,
        None,
        None,
        lambda: now,
        paused,
        a_schedule_check(schedule_reader, paused),
    )
    return await scheduler.prepare_tick(now)


def answering(match: ClinicMatch) -> SyntheticScriptedScheduleReader:
    return SyntheticScriptedScheduleReader(match, read=lambda scope, now: None)


def row(database: LocalD1, visit_id: str = "v1") -> dict[str, Any]:
    found = database.connection.execute(
        "SELECT * FROM visits WHERE id = ?", (visit_id,)
    ).fetchone()
    return {key: found[key] for key in found.keys()}


def events(database: LocalD1) -> dict[tuple[str, str], tuple[str, Any, Any]]:
    return {
        (str(e["recipient_id"]), str(e["event_kind"])): (
            e["outcome"],
            e["cancel_cause"],
            e["cancelled_at"],
        )
        for e in database.connection.execute("SELECT * FROM outbound_events")
    }


def states_passed_through(database: LocalD1) -> list[str]:
    """Record every state written from here on."""
    database.connection.execute("CREATE TABLE state_log (state TEXT)")
    database.connection.execute(
        """CREATE TRIGGER log_state AFTER UPDATE OF state ON visits
        BEGIN INSERT INTO state_log VALUES (NEW.state); END"""
    )
    return []


def logged_states(database: LocalD1) -> list[str]:
    return [r[0] for r in database.connection.execute("SELECT state FROM state_log")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic_code, visit_day, session, expected", CAPTURED.values(), ids=CAPTURED.keys()
)
async def test_a_running_visit_the_schedule_cannot_hold_goes_straight_back_to_draft(
    clinic_code: str, visit_day: date, session: str, expected: AttentionReason
) -> None:
    database = LocalD1()
    repository = await a_running_visit(
        database,
        hospital="ntuh-main",
        clinic_code=clinic_code,
        visit_day=visit_day,
        session=session,
    )
    running = row(database)
    states_passed_through(database)

    plan = await recheck(repository, await captured_reader())

    assert (plan.rechecked, plan.confirmed_mismatches) == (1, 1)
    returned = row(database)
    assert logged_states(database) == ["draft"]
    assert (returned["state"], returned["end_reason"], returned["ended_at"]) == (
        "draft",
        None,
        None,
    )
    assert await repository.attention_reasons() == {"v1": (expected,)}
    assert returned["version"] > running["version"]
    assert returned["roster_frozen"] == 0
    assert returned["draft_expires_at"] == iso_utc(draft_expiry(visit_day))
    assert returned["patient_number"] == 85
    assert await repository.selected_recipient_ids("v1") == {"r1"}


async def with_a_reminder_of_each_outcome(
    database: LocalD1, repository: VisitRepository
) -> None:
    """`r1` holds one pending, one unknown and one accepted reminder."""
    state = await repository.reminder_state("v1")
    assert 3 == await repository.commit_reminders(
        "v1",
        ReminderDecision(
            tuple(
                Reminder("r1", kind, "synthetic")
                for kind in ("check_in_soon", "getting_close", "almost_turn")
            ),
            state.memory,
        ),
        observed_at=NOW,
        now=NOW,
    )
    for kind, outcome in (("getting_close", "unknown"), ("almost_turn", "accepted")):
        database.connection.execute(
            "UPDATE outbound_events SET outcome = ? WHERE event_kind = ?",
            (outcome, kind),
        )


@pytest.mark.asyncio
async def test_the_return_cancels_the_unsent_reminders_with_the_mismatch_code() -> None:
    database = LocalD1()
    repository = await a_running_visit(database)
    await with_a_reminder_of_each_outcome(database, repository)

    await recheck(repository, answering(CANCELLED))

    cancelled = ("cancelled", "clinic_cancelled", iso_utc(NOW))
    assert events(database) == {
        ("r1", "check_in_soon"): cancelled,
        ("r1", "getting_close"): cancelled,
        ("r1", "almost_turn"): ("accepted", None, None),
    }


@pytest.mark.asyncio
async def test_a_failure_while_returning_leaves_the_visit_wholly_running() -> None:
    database = LocalD1()
    repository = await a_running_visit(database)
    await with_a_reminder_of_each_outcome(database, repository)
    before = row(database), events(database)
    database.connection.execute(
        """CREATE TRIGGER refuse BEFORE INSERT ON visit_attention_reasons
        BEGIN SELECT RAISE(ABORT, 'synthetic crash'); END"""
    )

    with pytest.raises(Exception, match="synthetic crash"):
        await recheck(repository, answering(CANCELLED))

    assert (row(database), events(database)) == before


@pytest.mark.asyncio
async def test_a_visit_whose_day_is_over_is_never_returned_to_draft() -> None:
    database = LocalD1()
    repository = await a_running_visit(database)
    reader = answering(CANCELLED)

    # The next day, and the visit day itself (#484's read is not this one).
    for now in (
        datetime(2026, 11, 28, 10, tzinfo=TAIPEI),
        datetime(2026, 11, 27, 10, tzinfo=TAIPEI),
    ):
        plan = await recheck(repository, reader, now)
        assert (plan.rechecked, plan.confirmed_mismatches) == (0, 0)

    # The transition itself refuses it too, for whoever calls it next.
    await repository.return_to_draft(
        "v1",
        MatchQuery(FULL_SCHEDULE_ID, "OPH", VISIT_DAY, ClinicSession.AFTERNOON, CLINIC),
        AttentionReason("clinic_cancelled"),
        visit_cutoff(VISIT_DAY),
    )
    assert row(database)["state"] == "active"
    assert await repository.attention_reasons() == {}
    assert events(database) == {}


# Every column of `visits`, by whether a return to draft forgets it. A column
# added later fails the test below until it is put in one of these.
REMEMBERED_FROM_THE_CLINIC = {
    "consecutive_unusable_reads",
    "previous_own_status",
    "checked_in_shown",
    "number_seen",
    "clinic_called",
    "listed_absent_reads",
    "near_last_current_number",
    "latest_observed_at",
    "latest_source_read_status",
    "latest_source_read_reason",
}
NOT_CLINIC_PROGRESS = {
    "id",
    "hospital",
    "visit_date",
    "department_code",
    "clinic_code",
    "clinic_session",
    "doctor_code",
    "room_code",
    "patient_number",
    "state",
    "roster_frozen",
    "created_at",
    "started_at",
    "end_reason",
    "ended_at",
    "draft_expires_at",
    "delete_after",
    "preflight_last_checked_date",
    "version",
}


@pytest.mark.asyncio
async def test_the_returned_draft_remembers_nothing_of_the_old_clinic() -> None:
    database = LocalD1()
    repository = await a_running_visit(database)
    fresh = row(database)
    assert set(fresh) == REMEMBERED_FROM_THE_CLINIC | NOT_CLINIC_PROGRESS
    await repository.commit_reminders(
        "v1",
        ReminderDecision(
            (),
            ReminderMemory(2, "checked_in", True, True, True, 1),
            highest_called=70,
        ),
        observed_at=NOW,
        now=NOW,
    )
    assert await repository.set_source_read("v1", "usable", "none")
    remembering = row(database)
    for column in REMEMBERED_FROM_THE_CLINIC:
        assert remembering[column] != fresh[column], column

    await recheck(repository, answering(CANCELLED))

    returned = row(database)
    for column in REMEMBERED_FROM_THE_CLINIC:
        assert returned[column] == fresh[column], column


@pytest.mark.asyncio
async def test_the_corrected_visit_runs_again_with_the_cap_still_counting() -> None:
    database = LocalD1()
    repository = await a_running_visit(database)
    await with_a_reminder_of_each_outcome(database, repository)
    await recheck(repository, answering(CANCELLED))
    await add_recipient_account(CloudflareD1Store(database), "r2")

    # Another clinic, day and set of recipients.
    assert await repository.update_draft(
        visit_id="v1",
        hospital=FULL_SCHEDULE_ID,
        visit_day=date(2026, 11, 30),
        department_code="OPH",
        clinic_code="10/合成醫師乙/角膜",
        clinic_session="morning",
        patient_number=85,
        recipient_ids=("r1", "r2"),
        now=NOW,
    )
    assert await repository.attention_reasons() == {}
    assert await repository.lifecycle.start("v1", NOW)

    visit = row(database)
    assert (visit["id"], visit["state"], visit["roster_frozen"]) == ("v1", "active", 1)
    state = await repository.reminder_state("v1")
    assert state.memory == ReminderMemory()
    assert state.stored.counted("r1") == 3


class Gate:
    """The send gate over a synthetic hospital whose schedule the test scripts."""

    def __init__(self, monkeypatch) -> None:
        self.database = LocalD1()
        self.schedule = answering(MATCHED)
        self.progress_reads: list[ClinicScope] = []
        entry = scripted_schedule_entry(MATCHED, self._read)
        monkeypatch.setitem(
            hospital_registry.HOSPITAL_REGISTRY, FULL_SCHEDULE_ID, entry
        )

        # The reader object's side of the binding, the only way to the schedule.
        self.namespace = ScriptedReaderNamespace(self.schedule)
        self.storage = LocalDurableStorage()
        self.gate = SystemSendGate(
            LocalContext(self.storage),
            {
                "DB": self.database,
                "NIY006_LOCAL_TEST_MODE": "1",
                "NIY_ENVIRONMENT": "local-test",
                "NTUH_READER_ENABLED": "1",
                "SCHEDULE_READER": self.namespace,
            },
        )

    def _read(self, scope: ClinicScope, now: datetime) -> QueueObservation:
        self.progress_reads.append(scope)
        return QueueObservation(
            scope,
            now.isoformat(),
            40,
            trustworthy_current=True,
            **scripted_progress_fields(checked_in(12)),
        )

    async def tick(self, when: datetime) -> dict[str, Any]:
        return await self.gate.scheduled_tick(when.isoformat())

    async def line_requests(self) -> list[Any]:
        return json.loads(await self.storage.get("test_line_requests") or "[]")


@pytest.mark.asyncio
async def test_no_line_request_follows_the_cancelled_reminders(monkeypatch) -> None:
    system = Gate(monkeypatch)
    repository = await a_running_visit(system.database)
    await system.gate.set_test_line_mode("unknown")
    await system.tick(NOW - timedelta(days=1))
    assert [outcome for outcome, _, _ in events(system.database).values()] == [
        "unknown"
    ]
    sent = len(await system.line_requests())
    await system.gate.set_test_line_mode("accepted")
    system.schedule.answer = CANCELLED

    # The day's recheck, before the unknown reminder is retried.
    result = await system.tick(NOW)

    assert result["held"] is False
    assert row(system.database)["state"] == "draft"
    ((outcome, cause, _),) = events(system.database).values()
    assert (outcome, cause) == ("cancelled", "clinic_cancelled")
    assert (
        await system.gate.update_draft(
            "v1",
            hospital=FULL_SCHEDULE_ID,
            visit_day=VISIT_DAY,
            department_code="OPH",
            clinic_code="10/合成醫師乙/角膜",
            clinic_session="afternoon",
            patient_number=85,
            recipient_ids=("r1",),
            now=NOW,
            version=row(system.database)["version"],
        )
        == {}
    )
    system.schedule.answer = MATCHED
    assert await repository.lifecycle.start("v1", NOW)
    # A test-only start outside the gate, reconciled as an operator does.
    assert await system.gate.hold_for_reconciliation()
    assert await system.gate.resume_after_reconciliation(True)
    after = await system.tick(NOW + timedelta(minutes=5))
    assert after["held"] is False
    assert len(await system.line_requests()) == sent


@pytest.mark.asyncio
async def test_the_return_to_draft_does_not_trip_the_send_record_check(
    monkeypatch,
) -> None:
    system = Gate(monkeypatch)
    await a_running_visit(system.database)
    await system.tick(NOW - timedelta(days=1))
    system.schedule.answer = CANCELLED

    await system.tick(NOW)
    later = await system.tick(NOW + timedelta(minutes=5))

    assert row(system.database)["state"] == "draft"
    assert later["held"] is False
    assert not await system.gate.sending_interrupted()


@pytest.mark.asyncio
async def test_a_failed_recheck_read_holds_back_neither_the_read_nor_the_send(
    monkeypatch,
) -> None:
    system = Gate(monkeypatch)
    await a_running_visit(system.database)

    async def unreadable(query: MatchQuery, now: datetime) -> ClinicMatch:
        raise OSError("synthetic reader failure")

    system.schedule.match_clinic = unreadable  # type: ignore[method-assign]
    await system.gate.set_test_line_mode("accepted")

    result = await system.tick(NOW)

    assert len(system.progress_reads) == 1
    assert result["accepted"] == 1
    assert len(await system.line_requests()) == 1
    assert row(system.database)["state"] == "active"
    assert row(system.database)["preflight_last_checked_date"] is None


def _eye_capture() -> FakeSource:
    return FakeSource(schedule=streamed(capture_body("oph")))


async def on_the_capture(
    database: LocalD1, *, visit_id: str = "v1", now: datetime = NOW
) -> VisitRepository:
    """A running visit for a clinic the committed eye clinic capture lists."""
    listed = capture_match("oph")
    return await a_running_visit(
        database,
        hospital=listed.hospital,
        clinic_code=listed.clinic_code,
        visit_day=listed.visit_date,
        session=listed.session.value,
        visit_id=visit_id,
        now=now,
    )


async def tick_reader(
    repository: VisitRepository, harness: RecheckHarness, minutes: int
) -> None:
    """Recheck every five minutes, the reader object's alarms fired by hand."""
    end = harness.clock.now + timedelta(minutes=minutes)
    while harness.clock.now <= end:
        scheduler = OutboxScheduler(
            repository,
            None,
            None,
            lambda: harness.clock.now,
            a_paused_service(),
            harness.check,
        )
        now = harness.clock.now
        await scheduler.prepare_tick(now)
        await harness.fire_alarms()
        harness.clock.now = now + timedelta(minutes=5)


@pytest.mark.asyncio
async def test_a_running_visit_that_still_matches_is_checked_once_and_left_alone() -> (
    None
):
    database = LocalD1()
    repository = await on_the_capture(database)
    started = row(database)
    harness = RecheckHarness(_eye_capture())

    await tick_reader(repository, harness, minutes=30)

    today = harness.clock.now.astimezone(TAIPEI).date().isoformat()
    assert row(database) == started | {"preflight_last_checked_date": today}
    asked = len(harness.namespace.names)
    await tick_reader(repository, harness, minutes=30)
    assert len(harness.namespace.names) == asked


@pytest.mark.asyncio
async def test_a_failed_read_leaves_the_running_visit_and_follows_the_retry_times() -> (
    None
):
    database = LocalD1()
    repository = await on_the_capture(database)
    started = row(database)
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    first = harness.clock.now
    asked: list[int] = []

    while harness.clock.now < first.replace(hour=23):
        at = harness.clock.now
        before = harness.page_requests()
        await tick_reader(repository, harness, minutes=0)
        asked += [round((at - first) / timedelta(minutes=1))] * (
            harness.page_requests() - before
        )

    assert asked == [0, 30, 90, 150, 210, 270]
    assert row(database) == started


@pytest.mark.asyncio
async def test_a_draft_and_a_running_visit_of_a_department_share_one_page_read() -> (
    None
):
    database = LocalD1()
    repository = await on_the_capture(database)
    listed = capture_match("oph")
    await repository.create_draft(
        visit_id="draft",
        hospital=listed.hospital,
        visit_day=listed.visit_date,
        department_code=listed.department_code,
        clinic_code=listed.clinic_code,
        clinic_session=listed.session.value,
        patient_number=86,
        now=NOW,
    )
    harness = RecheckHarness(_eye_capture())

    await tick_reader(repository, harness, minutes=30)

    assert harness.page_requests() == 1
    assert row(database)["preflight_last_checked_date"] is not None
    assert row(database, "draft")["preflight_last_checked_date"] is not None


@pytest.mark.asyncio
async def test_the_send_gate_reads_no_clinic_schedule_for_a_running_visit() -> None:
    database = LocalD1()
    await on_the_capture(database)
    harness = RecheckHarness(_eye_capture())
    in_the_gate = FakeSource()
    gate = SystemSendGate(
        LocalContext(),
        {
            "DB": database,
            "NIY006_LOCAL_TEST_MODE": "1",
            "NIY_ENVIRONMENT": "local-test",
            "NTUH_READER_ENABLED": "1",
            "SCHEDULE_READER": harness.namespace,
        },
    )
    gate.ntuh_fetcher = in_the_gate

    await gate.scheduled_tick(NOW.isoformat())

    assert harness.namespace.names
    assert [r.url for r in in_the_gate.requests if "Schedule" in r.url] == []
