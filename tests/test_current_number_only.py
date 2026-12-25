"""A hospital that publishes only the current number, end to end (#104).

Fixture/mock evidence: the send gate and scheduler tick run with the real
registry dispatch, a synthetic current-number-only hospital substituted into the
registry, and a scripted fake hospital transport. Each test asserts what the
organizer observes (the Start result), the stored draft, whether an outbound
event exists, and whether a request reached the fake hospital.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from local_d1 import LocalD1
from next_is_you import hospital_registry
from next_is_you.domain import ReadFailed, ReadSkipped
from next_is_you.persistence import CloudflareD1Store, Statement, VisitRepository
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.schedule_reader_client import ReaderWorkerReaders
from next_is_you.scheduler import OutboxScheduler
from synthetic_hospital import (
    SYNTHETIC_ID,
    SyntheticSource,
    synthetic_entry,
)
from send_gate_support import LocalDurableStorage, a_paused_service
from ntuh_reader_support import gate_with_visit

TAIPEI = timezone(timedelta(hours=8))
TODAY = date(2026, 11, 17)
NOW = datetime(2026, 11, 17, 14, 0, tzinfo=TAIPEI)
CLINIC = "A-12"


@pytest.fixture(autouse=True)
def synthetic_hospital(monkeypatch):
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY, SYNTHETIC_ID, synthetic_entry()
    )


async def seed(database, visit_day: date, visit_id: str = "v") -> VisitRepository:
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT OR IGNORE INTO recipients (id, line_subject, display_name,
            consented_at, friendship_checked_at, active, created_at) VALUES
            ('r1', 'U' || lower(hex(zeroblob(16))), 'Synthetic one', ?, ?, 1, ?)""",
            (NOW.isoformat(),) * 3,
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital=SYNTHETIC_ID,
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=CLINIC,
        clinic_session="morning",
        patient_number=28,
        now=NOW,
    )
    assert await repository.add_recipient(visit_id, "r1", NOW)
    return repository


def row(database, visit_id: str = "v"):
    return tuple(
        database.connection.execute(
            "SELECT state, clinic_code, clinic_session, patient_number, visit_date,"
            " latest_source_read_status, latest_source_read_reason,"
            " preflight_last_checked_date"
            " FROM visits WHERE id = ?",
            (visit_id,),
        ).fetchone()
    )


def draft_contents(database):
    return row(database)[:5]


def event_count(database) -> int:
    return database.connection.execute(
        "SELECT COUNT(*) FROM outbound_events"
    ).fetchone()[0]


@pytest.mark.asyncio
async def test_start_before_the_visit_day_is_refused_with_the_visit_date() -> None:
    source = SyntheticSource()
    database, gate = await gate_with_visit(source)
    await seed(database, TODAY + timedelta(days=3))
    before = row(database)

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"error": "start_on_visit_day_only", "visit_date": "2026-11-20"}
    assert row(database) == before
    assert event_count(database) == 0
    assert source.requests == []


@pytest.mark.asyncio
async def test_start_on_the_visit_day_is_admitted_when_the_hospital_confirms() -> None:
    source = SyntheticSource(7)
    database, gate = await gate_with_visit(source)
    await seed(database, TODAY)

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"state": "active"}
    assert row(database)[0] == "active"
    assert source.requests == [CLINIC]


@pytest.mark.asyncio
async def test_start_on_the_visit_day_says_the_hospital_cannot_find_the_clinic() -> (
    None
):
    source = SyntheticSource(None)
    database, gate = await gate_with_visit(source)
    await seed(database, TODAY)
    before = draft_contents(database)

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"error": "hospital_cannot_find_clinic"}
    assert draft_contents(database) == before
    assert event_count(database) == 0


@pytest.mark.asyncio
async def test_start_on_the_visit_day_says_the_hospital_page_is_unreachable() -> None:
    source = SyntheticSource(TimeoutError())
    database, gate = await gate_with_visit(source)
    await seed(database, TODAY)
    before = draft_contents(database)

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"error": "hospital_page_unreachable"}
    assert draft_contents(database) == before
    assert event_count(database) == 0


@pytest.mark.asyncio
async def test_the_daily_sweep_leaves_current_number_only_drafts_unflagged() -> None:
    database = LocalD1()
    repository = await seed(database, TODAY + timedelta(days=3))
    before = row(database)
    source = SyntheticSource()
    reader = hospital_registry.RegistryHospitalReader(
        hospital_registry.ReaderDeps(storage=LocalDurableStorage(), fetch=source)
    )
    paused = a_paused_service()
    scheduler = OutboxScheduler(
        repository,
        reader,
        None,
        lambda: NOW,
        paused,
        ScheduleCheck(reader, paused),
    )

    await scheduler.prepare_tick(NOW)

    # Not flagged and nothing read; only the sweep's own bookkeeping date moves,
    # so these drafts are not re-fetched on every later tick of the same day.
    after = row(database)
    assert after[:-1] == before[:-1]
    assert after[-1] == TODAY.isoformat()
    assert source.requests == []
    assert await repository.visits_due_for_recheck(TODAY) == []


class _RefusedStartRead(hospital_registry.RegistryHospitalReader):
    """The registry reader, with its Start read refused for a given reason."""

    def __init__(self, refusal: ReadSkipped | ReadFailed) -> None:
        super().__init__(
            hospital_registry.ReaderDeps(
                storage=LocalDurableStorage(), fetch=SyntheticSource()
            )
        )
        self.refusal = refusal

    async def observe_for_start(self, scope, now):
        return self.refusal


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("refusal", "error"),
    [
        (ReadSkipped("clinic_not_started"), "hospital_cannot_find_clinic"),
        (ReadSkipped("clinic_ended"), "clinic_looks_ended"),
        (ReadSkipped("clinic_quiet"), "clinic_looks_ended"),
        # A skip that says nothing about the clinic is not "cannot find the clinic".
        (ReadSkipped("not_due"), "hospital_page_unreachable"),
        (ReadFailed("unavailable", "empty_result"), "hospital_cannot_find_clinic"),
        (ReadFailed("unavailable", "timeout"), "hospital_page_unreachable"),
    ],
)
async def test_start_names_a_refused_read_by_whether_the_clinic_is_open(
    refusal: ReadSkipped | ReadFailed, error: str
) -> None:
    database, gate = await gate_with_visit(SyntheticSource())
    gate.hospital_reader_override = _RefusedStartRead(refusal)
    await seed(database, TODAY)

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"error": error}


@pytest.mark.asyncio
async def test_the_schedule_check_answers_not_applicable_for_a_hospital_without_a_schedule():
    from next_is_you.domain import ClinicSession, MatchKind, MatchQuery

    # No reader object is bound: a hospital without a schedule needs none.
    reader = ReaderWorkerReaders(None)
    query = MatchQuery(
        SYNTHETIC_ID, "OPH", TODAY + timedelta(days=3), ClinicSession.MORNING, CLINIC
    )
    match = await ScheduleCheck(reader, a_paused_service()).start_clinic(
        query, NOW, after_read=False
    )
    assert match is not None
    assert match.kind is MatchKind.NOT_APPLICABLE
    assert match.kind is not MatchKind.UNAVAILABLE


@pytest.mark.asyncio
async def test_the_sweep_needs_no_registry_entry_to_skip_a_not_applicable_draft():
    database = LocalD1()
    repository = await seed(database, TODAY + timedelta(days=3))
    # An unregistered hospital id: the schedule check answers without a reader.
    database.connection.execute("PRAGMA foreign_keys = OFF")
    database.connection.execute("UPDATE visits SET hospital = 'unregistered-x'")
    paused = a_paused_service()

    class NoReaders:
        def schedule_reader(self, hospital):
            raise AssertionError("no reader is asked for an unregistered hospital")

    scheduler = OutboxScheduler(
        repository, None, None, lambda: NOW, paused, ScheduleCheck(NoReaders(), paused)
    )

    await scheduler.prepare_tick(NOW)

    status = row(database)[5:7]
    assert status[0] != "scope_mismatch"
    assert await repository.visits_due_for_recheck(TODAY) == []


@pytest.mark.asyncio
async def test_stop_after_start_behaves_as_it_does_for_any_hospital() -> None:
    """Outcome-table row "Stop after Start: unchanged" (#45, #104)."""
    source = SyntheticSource(7)
    database, gate = await gate_with_visit(source)
    await seed(database, TODAY)
    assert await gate.start_visit("v", NOW.isoformat()) == {"state": "active"}
    requests_after_start = list(source.requests)

    stopped = await gate.stop_visit("v", NOW.isoformat())

    assert stopped == "ended"
    assert row(database)[0] == "ended"
    # Stopping reads nothing from the hospital and messages nobody.
    assert source.requests == requests_after_start
    assert event_count(database) == 0
    # Stop is idempotent, as for every hospital.
    assert await gate.stop_visit("v", NOW.isoformat()) == "ended"
