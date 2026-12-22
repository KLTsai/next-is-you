"""A draft whose clinic is still to be chosen (#150).

Fixture/mock evidence: the real send gate, daily recheck and NTUH reader over
synthetic schedule pages, against LocalD1. Nothing is read from a real hospital.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from local_d1 import LocalD1
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import (
    ClinicOption,
    ClinicRoster,
    ClinicSession,
    RosterQuery,
    SourceRefused,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.ntuh_reader import FetchedPage
from next_is_you.scheduler import OutboxScheduler
from ntuh_reader_support import FakeSource
from ntuh_reads import card, listing
from reader_alarm_support import (
    CAPTURE_DAY,
    CAPTURE_NOW,
    capture_body,
    capture_match,
    streamed,
)
from reader_recheck_support import RecheckHarness
from send_gate_support import a_paused_service, a_schedule_check
from synthetic_hospital import SyntheticScriptedScheduleReader

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("serve_reader_values")]

TAIPEI = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 25, 10, 15, tzinfo=TAIPEI)
VISIT_DAY = NOW.date() + timedelta(days=2)
TO_BE_CHOSEN = AttentionReason("clinic_to_be_chosen")

LISTED = ClinicRoster(
    True,
    (
        ClinicOption(
            session=ClinicSession.MORNING,
            room="03",
            doctor="合成醫師甲",
            clinic_type="角膜",
            clinic_code="03/合成醫師甲/角膜",
        ),
    ),
    "ok",
)
UNREADABLE = (
    ClinicRoster(False, (), "timeout"),
    ClinicRoster(False, (), "no_observation"),
    ClinicRoster(False, (), "no_clinic_listed"),
    ClinicRoster(True, (), "ok"),
)


class Listing(SyntheticScriptedScheduleReader):
    """Answers the roster; matching a draft that names no clinic is a bug."""

    def __init__(self, roster: ClinicRoster | SourceRefused) -> None:
        super().__init__(None, read=lambda scope, now: None)  # type: ignore[arg-type]
        self.listed = roster
        self.asked: list[RosterQuery] = []

    async def list_clinics(self, query, now):
        self.asked.append(query)
        return self.listed

    async def match_clinic(self, query, now):
        raise AssertionError(f"a clinic still to be chosen was matched: {query}")


async def a_draft(visit_day=VISIT_DAY) -> tuple[LocalD1, VisitRepository]:
    database = LocalD1()
    repository = VisitRepository(CloudflareD1Store(database))
    await repository.create_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=None,
        clinic_session="morning",
        patient_number=42,
        now=NOW,
    )
    return database, repository


async def recheck(repository, reader, now=NOW):
    scheduler = OutboxScheduler(
        repository,
        None,
        None,
        lambda: now,
        a_paused_service(),
        schedule=a_schedule_check(reader),
    )
    return await scheduler.prepare_tick(now)


async def reasons(repository) -> tuple[AttentionReason, ...]:
    return (await repository.attention_reasons()).get("v1", ())


@pytest.mark.parametrize("visit_day", [VISIT_DAY, NOW.date()], ids=["ahead", "today"])
async def test_a_readable_list_marks_the_draft_ready_to_pick(visit_day) -> None:
    _, repository = await a_draft(visit_day)
    reader = Listing(LISTED)

    await recheck(repository, reader)

    assert await reasons(repository) == (TO_BE_CHOSEN,)
    assert reader.asked == [RosterQuery("ntuh-main", "OPH", visit_day)]


@pytest.mark.parametrize(
    "roster", UNREADABLE, ids=lambda r: f"{r.available}-{r.reason}"
)
async def test_no_clinic_to_pick_raises_nothing(roster) -> None:
    _, repository = await a_draft()

    await recheck(repository, Listing(roster))

    assert await reasons(repository) == ()


async def test_picking_the_clinic_clears_the_reason() -> None:
    _, repository = await a_draft()
    await recheck(repository, Listing(LISTED))

    assert await repository.correct_clinic(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=VISIT_DAY,
        department_code="OPH",
        clinic_code="03/合成醫師甲/角膜",
        clinic_session="morning",
        patient_number=42,
        doctor_code=None,
        room_code=None,
    )

    assert await reasons(repository) == ()


async def test_a_past_draft_is_not_asked_about() -> None:
    _, repository = await a_draft(NOW.date() - timedelta(days=1))
    reader = Listing(LISTED)

    await recheck(repository, reader)

    assert reader.asked == []


# The visit day is read from the hospital's live cards, which only the reader
# object asks, so it bounds how often a failing list is asked again.

TODAY_QUERY = RosterQuery("ntuh-main", "OPH", CAPTURE_DAY)
CARDS = listing(card("03", "合成醫師甲", "角膜"))
NO_CARDS = FetchedPage(503, "")


async def asks(harness, minutes: int):
    harness.clock.now = CAPTURE_NOW + timedelta(minutes=minutes)
    return await harness.check.recheck_roster(TODAY_QUERY, harness.clock.now)


async def test_the_visit_day_list_is_read_at_once_and_not_the_schedule_page() -> None:
    harness = RecheckHarness(FakeSource(CARDS))

    roster = await asks(harness, 0)

    assert roster.available and roster.clinics
    assert harness.page_requests() == 0
    assert harness.storage.alarm is None


async def test_a_visit_day_list_that_fails_is_not_asked_again_for_30_minutes() -> None:
    source = FakeSource(NO_CARDS)
    harness = RecheckHarness(source)

    first = await asks(harness, 0)
    requests = len(source.requests)
    soon = await asks(harness, 29)

    assert first is not None and not first.available
    assert soon is None
    assert len(source.requests) == requests
    later = await asks(harness, 30)
    assert later is not None
    assert len(source.requests) > requests


async def test_a_visit_day_list_is_tried_at_most_six_times_a_day() -> None:
    harness = RecheckHarness(FakeSource(NO_CARDS))

    answers = [await asks(harness, minutes) for minutes in range(0, 12 * 60, 60)]

    assert [a is not None for a in answers] == [True] * 6 + [False] * 6


async def test_a_later_days_list_comes_from_the_stepped_read_of_the_day() -> None:
    """No tick awaits the schedule page: the first asks, the alarm reads (#369)."""
    harness = RecheckHarness(FakeSource(schedule=streamed(capture_body("oph"))))
    listed = capture_match("oph")
    query = RosterQuery("ntuh-main", "OPH", listed.visit_date)

    first = await harness.check.recheck_roster(query, harness.clock.now)
    asked_at_once = harness.page_requests()
    await harness.fire_alarms()
    second = await harness.check.recheck_roster(query, harness.clock.now)

    assert first is None and asked_at_once == 0
    assert second.available
    assert listed.clinic_code in [clinic.clinic_code for clinic in second.clinics]


@pytest.mark.parametrize("reason", ["schema", "challenge", "denied"])
async def test_a_visit_day_list_that_cannot_be_read_is_asked_again(reason) -> None:
    database, repository = await a_draft(visit_day=NOW.date())
    await recheck(repository, Listing(ClinicRoster(False, (), reason)))

    assert (await repository.drafts_due_for_preflight_sweep(NOW.date())) != []
