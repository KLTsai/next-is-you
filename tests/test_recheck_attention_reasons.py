"""The attention reasons the daily recheck raises on a draft (#394).

Fixture/mock evidence: the recheck and the NTUH reader run for real over the
committed clinic schedule captures of 2026-11-25 10:15, against LocalD1.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from local_d1 import LocalD1
from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicMatch, ClinicSession, MatchKind, MatchQuery
from next_is_you.persistence import (
    CloudflareD1Store,
    VisitRepository,
)
from next_is_you.scheduler import OutboxScheduler
from next_is_you.visit_view import organizer_visit_view
from stepped_start_support import completed_read, schedule_source
from send_gate_support import a_paused_service, a_schedule_check
from synthetic_hospital import SyntheticScriptedScheduleReader

TAIPEI = timezone(timedelta(hours=8))
CAPTURE_NOW = datetime(2026, 11, 25, 10, 15, tzinfo=TAIPEI)
NEXT_DAY = CAPTURE_NOW + timedelta(days=1)

NOT_SCHEDULED = AttentionReason("clinic_not_scheduled")
CANCELLED = AttentionReason("clinic_cancelled")


def the_draft(clinic_code: str) -> MatchQuery:
    """The clinic `a_draft` saves by default."""
    return MatchQuery(
        hospital="ntuh-main",
        department_code="OPH",
        visit_date=date(2026, 11, 27),
        session=ClinicSession.MORNING,
        clinic_code=clinic_code,
    )


def answering(answer: ClinicMatch) -> SyntheticScriptedScheduleReader:
    """A schedule reader that gives one answer; the recheck reads no progress."""
    return SyntheticScriptedScheduleReader(answer, read=lambda scope, now: None)


async def captured_reader():
    """A reader object that has read the committed capture of the clinic schedule."""
    return await completed_read(schedule_source())


async def a_draft(
    clinic_code: str,
    *,
    visit_day: date = date(2026, 11, 27),
    session: str = "morning",
) -> tuple[LocalD1, VisitRepository]:
    database = LocalD1()
    repository = VisitRepository(CloudflareD1Store(database))
    await repository.create_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=clinic_code,
        clinic_session=session,
        patient_number=42,
        now=CAPTURE_NOW,
    )
    return database, repository


async def recheck(repository: VisitRepository, schedule_reader, now=CAPTURE_NOW):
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


async def source_read(repository: VisitRepository) -> tuple[str, str]:
    visit = await repository.get_visit("v1")
    assert visit is not None
    return visit["latest_source_read_status"], visit["latest_source_read_reason"]


async def shown_on_the_page(repository: VisitRepository) -> list[str]:
    (visit,) = organizer_visit_view(
        await repository.organizer_visits(), await repository.attention_reasons()
    )
    return [reason["code"] for reason in visit["attention_reasons"]]


CAPTURED = {
    # 王清泓 is nowhere on the clinic schedule of 11/27.
    "not scheduled": (
        "02/王清泓/青光眼",
        date(2026, 11, 27),
        "morning",
        NOT_SCHEDULED,
    ),
    "cancelled": ("03/王清泓/青光眼", date(2026, 11, 26), "afternoon", CANCELLED),
    # 賴佐庭 consults only in the afternoon on 11/27.
    "moved": (
        "02/賴佐庭/網膜",
        date(2026, 11, 27),
        "morning",
        AttentionReason("doctor_moved", {"room": "02", "session": "afternoon"}),
    ),
    "role title listed elsewhere": (
        "11/總醫師/普通門診",
        date(2026, 11, 27),
        "morning",
        NOT_SCHEDULED,
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic_code, visit_day, session, expected", CAPTURED.values(), ids=CAPTURED.keys()
)
async def test_the_recheck_raises_the_reason_the_clinic_schedule_gives(
    clinic_code: str, visit_day: date, session: str, expected: AttentionReason
) -> None:
    _, repository = await a_draft(clinic_code, visit_day=visit_day, session=session)
    before = await source_read(repository)

    plan = await recheck(repository, await captured_reader())

    assert (plan.drafts_rechecked, plan.drafts_confirmed_mismatch) == (1, 1)
    assert await repository.attention_reasons() == {"v1": (expected,)}
    assert await source_read(repository) == before


@pytest.mark.asyncio
async def test_a_session_the_day_does_not_offer_is_not_scheduled() -> None:
    _, repository = await a_draft("02/薛琴/普通門診", session="evening")

    plan = await recheck(repository, await captured_reader())

    assert plan.drafts_confirmed_mismatch == 1
    assert await repository.attention_reasons() == {"v1": (NOT_SCHEDULED,)}


@pytest.mark.asyncio
@pytest.mark.parametrize("why", ["scope_mismatch", "visit_date_past"])
async def test_an_answer_that_cannot_be_had_raises_no_reason(why: str) -> None:
    database, repository = await a_draft("02/薛琴/普通門診")
    before = await source_read(repository)

    plan = await recheck(
        repository,
        answering(ClinicMatch(MatchKind.UNAVAILABLE, reason=why)),
    )

    assert (plan.drafts_rechecked, plan.drafts_confirmed_mismatch) == (1, 0)
    assert await repository.attention_reasons() == {}
    assert await source_read(repository) == before
    # Checked for the day: a later tick does not ask about it again.
    assert (await recheck(repository, await captured_reader())).drafts_rechecked == 0


def a_reason_of_another_class(database: LocalD1) -> None:
    """Reason 14 (#137), which no code raises yet."""
    database.connection.execute(
        """INSERT INTO visit_attention_reasons (visit_id, reason, detail, found_at)
        VALUES ('v1', 'line_monthly_limit', NULL, '2026-11-24T00:00:00Z')"""
    )


@pytest.mark.asyncio
async def test_a_newer_answer_replaces_the_earlier_one_and_a_match_clears_it() -> None:
    database, repository = await a_draft(
        "02/薛琴/普通門診", visit_day=date(2026, 11, 30)
    )
    a_reason_of_another_class(database)

    await recheck(repository, answering(ClinicMatch(MatchKind.NOT_SCHEDULED)))
    await recheck(repository, answering(ClinicMatch(MatchKind.CANCELLED)), NEXT_DAY)
    assert await shown_on_the_page(repository) == [
        "clinic_cancelled",
        "line_monthly_limit",
    ]

    matched = ClinicMatch(MatchKind.MATCHED, "02/薛琴/普通門診")
    await recheck(repository, answering(matched), CAPTURE_NOW + timedelta(days=2))
    assert await shown_on_the_page(repository) == ["line_monthly_limit"]


@pytest.mark.asyncio
async def test_the_captured_clinic_still_listed_clears_a_cancelled_reason() -> None:
    database, repository = await a_draft("02/薛琴/普通門診")
    a_reason_of_another_class(database)
    await repository.raise_attention_reason(
        "v1",
        CANCELLED,
        guard=still_the_draft_of("v1", the_draft("02/薛琴/普通門診")),
        now=CAPTURE_NOW,
    )
    before = await source_read(repository)

    plan = await recheck(repository, await captured_reader())

    assert (plan.drafts_rechecked, plan.drafts_confirmed_mismatch) == (1, 0)
    assert await shown_on_the_page(repository) == ["line_monthly_limit"]
    assert await source_read(repository) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [
        ClinicMatch(MatchKind.NOT_YET_PUBLISHED),
        ClinicMatch(MatchKind.NOT_APPLICABLE),
        ClinicMatch(MatchKind.UNAVAILABLE, reason="timeout"),
    ],
    ids=["not yet published", "no clinic schedule", "unreadable"],
)
async def test_an_answer_that_says_nothing_of_the_clinic_keeps_the_reason(
    answer: ClinicMatch,
) -> None:
    _, repository = await a_draft("02/薛琴/普通門診")
    await repository.raise_attention_reason(
        "v1",
        CANCELLED,
        guard=still_the_draft_of("v1", the_draft("02/薛琴/普通門診")),
        now=CAPTURE_NOW,
    )

    await recheck(repository, answering(answer))

    assert await repository.attention_reasons() == {"v1": (CANCELLED,)}
