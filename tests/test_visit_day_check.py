"""A running visit's clinic is checked 2 hours before the session starts (#484).

Fixture/mock evidence on a fake clock. The check, the reader object and the NTUH
reader run for real over the committed eye clinic schedule capture of
2026-11-25. A `颱風停診` or substitute row is that capture with one card edited
by hand, and is synthetic: no capture shows either. No request leaves the test
process, and none of it is evidence about the real hospital.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta

import pytest
from local_d1 import LocalD1
from ntuh_reader_support import FakeSource
from reader_alarm_support import CAPTURE_DAY, TAIPEI, capture_body, streamed
from reader_recheck_support import RecheckHarness
from running_visit_support import (
    VISIT_DAY,
    Gate,
    a_running_visit,
    a_send_gate,
    row,
)
from send_gate_support import a_paused_service
from synthetic_hospital import FULL_SCHEDULE_ID

from next_is_you import hospital_registry
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicMatch, ClinicSession, MatchQuery
from next_is_you.ntuh_reader import FetchedPage
from next_is_you.persistence import VisitRepository
from next_is_you.scheduler import OutboxScheduler

CANCELLED = AttentionReason("clinic_cancelled")
# Two clinics the capture lists on its own day: one marked 停診, one that runs.
MARKED_CANCELLED = ("afternoon", "03/王清泓/青光眼")
RUNS = ("morning", "12/朱筱桑/角膜")
_CARD_OF_RUNS = '<div class="doc-name">朱筱桑 | 12 診</div>'


def todays_card_edited(replacement: str) -> bytes:
    """The capture with the first card of `RUNS`, today's, edited (synthetic)."""
    page = capture_body("oph").decode("utf-8")
    assert _CARD_OF_RUNS in page
    return page.replace(_CARD_OF_RUNS, replacement, 1).encode("utf-8")


TYPHOON = todays_card_edited(_CARD_OF_RUNS + '<div class="first-reg">颱風停診</div>')


def on_the_day(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(CAPTURE_DAY, time(hour, minute), tzinfo=TAIPEI)


def session_starts_at_nine(monkeypatch) -> None:
    """Give the synthetic hospital a published start, which arms its check."""
    entry = hospital_registry.HOSPITAL_REGISTRY[FULL_SCHEDULE_ID]
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        FULL_SCHEDULE_ID,
        replace(
            entry,
            published_start=lambda scope: datetime.combine(
                scope.visit_date, time(9), tzinfo=TAIPEI
            ),
        ),
    )


def schedule_page(body: bytes | None = None) -> FakeSource:
    return FakeSource(schedule=streamed(body or capture_body("oph")))


async def a_visit_today(
    database: LocalD1,
    clinic: tuple[str, str],
    *,
    started_at: datetime | None = None,
) -> VisitRepository:
    session, clinic_code = clinic
    return await a_running_visit(
        database,
        hospital="ntuh-main",
        clinic_code=clinic_code,
        visit_day=CAPTURE_DAY,
        session=session,
        now=started_at or on_the_day(5),
    )


async def tick(
    repository: VisitRepository, harness: RecheckHarness, at: datetime
) -> None:
    """One tick at `at`, then the reader object's alarms, if it set any."""
    harness.clock.now = at
    scheduler = OutboxScheduler(
        repository, None, None, lambda: at, a_paused_service(), harness.check
    )
    await scheduler.prepare_tick(at)
    await harness.fire_alarms()


async def ticks_from(
    repository: VisitRepository, harness: RecheckHarness, at: datetime
) -> None:
    """The tick that asks for the read and the one that finds it done."""
    await tick(repository, harness, at)
    await tick(repository, harness, at + timedelta(minutes=2))


@pytest.mark.asyncio
async def test_a_clinic_todays_row_marks_cancelled_returns_the_visit_to_draft() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, MARKED_CANCELLED)

    await ticks_from(repository, RecheckHarness(schedule_page()), on_the_day(11, 30))

    assert row(database)["state"] == "draft"
    assert await repository.attention_reasons() == {"v1": (CANCELLED,)}


@pytest.mark.asyncio
async def test_a_clinic_that_runs_stays_running_and_is_not_checked_again() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(schedule_page())

    await ticks_from(repository, harness, on_the_day(7))
    asked = len(harness.namespace.names)
    await ticks_from(repository, harness, on_the_day(8, 30))

    assert row(database)["state"] == "active"
    assert await repository.attention_reasons() == {}
    assert (len(harness.namespace.names), harness.page_requests()) == (asked, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic, body, check_at",
    (
        (RUNS, TYPHOON, on_the_day(7)),
        (MARKED_CANCELLED, None, on_the_day(11, 30)),
    ),
    ids=("morning from 07:00", "afternoon from 11:30"),
)
async def test_the_check_begins_two_hours_before_the_published_start(
    clinic: tuple[str, str], body: bytes | None, check_at: datetime
) -> None:
    database = LocalD1()
    repository = await a_visit_today(database, clinic)
    harness = RecheckHarness(schedule_page(body))

    await ticks_from(repository, harness, check_at - timedelta(minutes=3))

    assert harness.namespace.names == []
    assert row(database)["state"] == "active"

    await ticks_from(repository, harness, check_at)

    assert row(database)["state"] == "draft"
    assert await repository.attention_reasons() == {"v1": (CANCELLED,)}


async def a_draft_of_the_department(repository: VisitRepository) -> None:
    """A later day's draft, whose daily recheck reads the same department page."""
    await repository.create_draft(
        visit_id="draft",
        hospital="ntuh-main",
        visit_day=CAPTURE_DAY + timedelta(days=2),
        department_code="OPH",
        clinic_code=RUNS[1],
        clinic_session=RUNS[0],
        patient_number=86,
        now=on_the_day(5),
    )


@pytest.mark.asyncio
async def test_a_read_made_before_the_check_time_does_not_answer_it() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    await a_draft_of_the_department(repository)
    harness = RecheckHarness(schedule_page())
    await ticks_from(repository, harness, on_the_day(6))
    assert harness.page_requests() == 1
    assert row(database, "draft")["preflight_last_checked_date"] is not None
    harness.use(schedule_page(TYPHOON))

    await ticks_from(repository, harness, on_the_day(7))

    assert harness.page_requests() == 2
    assert row(database)["state"] == "draft"


@pytest.mark.asyncio
async def test_a_visit_already_marked_checked_today_is_still_checked() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    assert await repository.mark_preflight_checked("v1", CAPTURE_DAY)

    await ticks_from(repository, RecheckHarness(schedule_page(TYPHOON)), on_the_day(7))

    assert row(database)["state"] == "draft"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic, body, failing_from, failed_reads, check_at",
    (
        # 06:50 failed, so the daily recheck would not read again before 07:20.
        (RUNS, TYPHOON, on_the_day(6, 50), 1, on_the_day(7)),
        # Six failed reads: the daily recheck reads no more today.
        (MARKED_CANCELLED, None, on_the_day(6), 6, on_the_day(11, 30)),
    ),
    ids=("a retry still waited for", "retries used up"),
)
async def test_the_days_failed_reads_do_not_hold_the_check_back(
    clinic: tuple[str, str],
    body: bytes | None,
    failing_from: datetime,
    failed_reads: int,
    check_at: datetime,
) -> None:
    database = LocalD1()
    repository = await a_visit_today(database, clinic)
    await a_draft_of_the_department(repository)
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    at = failing_from
    while at < check_at:
        await tick(repository, harness, at)
        at += timedelta(minutes=10)
    assert harness.page_requests() == failed_reads
    harness.use(schedule_page(body))

    await ticks_from(repository, harness, check_at)

    assert harness.page_requests() == failed_reads + 1
    assert row(database)["state"] == "draft"


@pytest.mark.asyncio
async def test_a_visit_started_after_the_check_time_is_checked_once() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS, started_at=on_the_day(7, 20))
    harness = RecheckHarness(schedule_page())

    await ticks_from(repository, harness, on_the_day(7, 21))
    asked = len(harness.namespace.names)
    await ticks_from(repository, harness, on_the_day(8))

    assert (len(harness.namespace.names), harness.page_requests()) == (asked, 1)
    assert row(database)["visit_day_checked"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("minute", (0, 1))
async def test_a_visit_started_from_the_published_start_on_is_not_checked(
    minute: int,
) -> None:
    database = LocalD1()
    started_at = on_the_day(9, minute)
    repository = await a_visit_today(database, RUNS, started_at=started_at)
    harness = RecheckHarness(schedule_page(TYPHOON))

    await ticks_from(repository, harness, started_at)

    assert harness.namespace.names == []
    assert row(database)["state"] == "active"


@pytest.mark.asyncio
async def test_a_visit_corrected_and_started_again_that_morning_is_checked_again() -> (
    None
):
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(schedule_page(TYPHOON))
    await ticks_from(repository, harness, on_the_day(7))
    assert await repository.update_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=CAPTURE_DAY,
        department_code="OPH",
        clinic_code="11/劉耀臨/成人斜視與屈調",
        clinic_session="morning",
        patient_number=85,
        recipient_ids=("r1",),
        now=on_the_day(7, 10),
    )
    assert await repository.lifecycle.start("v1", on_the_day(7, 20))
    assert row(database)["visit_day_checked"] == 0

    await ticks_from(repository, harness, on_the_day(7, 21))

    assert row(database)["state"] == "active"
    assert row(database)["visit_day_checked"] == 1
    # The 07:00 read was made after the check's time, so it answers again.
    assert harness.page_requests() == 1


@pytest.mark.asyncio
async def test_a_failed_check_read_is_retried_until_the_published_start() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    started = row(database)
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    asked: list[str] = []
    at = on_the_day(6, 30)

    while at <= on_the_day(11):
        before = harness.page_requests()
        await tick(repository, harness, at)
        asked += [f"{at:%H:%M}"] * (harness.page_requests() - before)
        at += timedelta(minutes=1)

    assert asked == ["07:00", "07:30", "08:30"]
    assert row(database) == started


@pytest.mark.asyncio
async def test_a_substitute_in_the_visits_room_is_no_mismatch_today() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    substitute = todays_card_edited('<div class="doc-name">住院醫師(代) | 12 診</div>')

    await ticks_from(
        repository, RecheckHarness(schedule_page(substitute)), on_the_day(7)
    )

    assert row(database)["state"] == "active"
    assert row(database)["visit_day_checked"] == 1


@pytest.mark.asyncio
async def test_a_failed_check_read_holds_back_neither_the_read_nor_the_send(
    monkeypatch,
) -> None:
    system = Gate(monkeypatch)
    session_starts_at_nine(monkeypatch)
    morning = datetime.combine(VISIT_DAY, time(8), tzinfo=TAIPEI)
    await a_running_visit(system.database, now=morning - timedelta(hours=3))
    asked: list[datetime] = []

    async def unreadable(query: MatchQuery, now: datetime) -> ClinicMatch:
        asked.append(now)
        raise OSError("synthetic reader failure")

    system.schedule.match_today = unreadable  # type: ignore[method-assign]
    await system.gate.set_test_line_mode("accepted")

    result = await system.tick(morning)

    assert len(asked) == 1
    assert len(system.progress_reads) == 1
    assert result["accepted"] == 1
    assert len(await system.line_requests()) == 1
    assert row(system.database)["state"] == "active"
    assert row(system.database)["visit_day_checked"] == 0


@pytest.mark.asyncio
async def test_the_send_gate_reads_no_clinic_schedule_for_the_visit_day_check() -> None:
    database = LocalD1()
    await a_visit_today(database, RUNS)
    harness = RecheckHarness(schedule_page())
    harness.clock.now = on_the_day(7)
    in_the_gate = FakeSource()
    gate = a_send_gate(database, harness.namespace)
    gate.ntuh_fetcher = in_the_gate

    await gate.scheduled_tick(on_the_day(7).isoformat())

    assert harness.namespace.names
    assert [r.url for r in in_the_gate.requests if "Schedule" in r.url] == []


# The clinic as the visit day's live cards name it when a substitute holds it
# (synthetic), for the rooms of `RUNS` and `MARKED_CANCELLED`.
RUNS_AS_SUBSTITUTE = ("morning", "12/總醫師(代)/角膜")
CANCELLED_AS_SUBSTITUTE = ("afternoon", "03/總醫師(代)/青光眼")


@pytest.mark.asyncio
async def test_a_visit_naming_a_substitute_card_stays_running_while_the_room_runs() -> (
    None
):
    database = LocalD1()
    repository = await a_visit_today(database, RUNS_AS_SUBSTITUTE)

    await ticks_from(repository, RecheckHarness(schedule_page()), on_the_day(7))

    assert row(database)["state"] == "active"
    assert row(database)["visit_day_checked"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic, body, check_at",
    (
        (RUNS_AS_SUBSTITUTE, TYPHOON, on_the_day(7)),
        (CANCELLED_AS_SUBSTITUTE, None, on_the_day(11, 30)),
    ),
    ids=("typhoon", "marked cancelled"),
)
async def test_a_cancelled_room_returns_a_visit_naming_a_substitute_card(
    clinic: tuple[str, str], body: bytes | None, check_at: datetime
) -> None:
    database = LocalD1()
    repository = await a_visit_today(database, clinic)

    await ticks_from(repository, RecheckHarness(schedule_page(body)), check_at)

    assert row(database)["state"] == "draft"
    assert await repository.attention_reasons() == {"v1": (CANCELLED,)}


async def a_second_visit_started(
    database: LocalD1, repository: VisitRepository, at: datetime
) -> None:
    await repository.create_draft(
        visit_id="v2",
        hospital="ntuh-main",
        visit_day=CAPTURE_DAY,
        department_code="OPH",
        clinic_code=RUNS[1],
        clinic_session=RUNS[0],
        patient_number=86,
        now=at,
    )
    assert await repository.add_recipient("v2", "r1", at)
    assert await repository.lifecycle.start("v2", at)


async def reads_asked(
    repository: VisitRepository,
    harness: RecheckHarness,
    at: datetime,
    until: datetime,
) -> list[str]:
    """Tick every minute, and name the minutes that asked for the page."""
    asked: list[str] = []
    while at <= until:
        before = harness.page_requests()
        await tick(repository, harness, at)
        asked += [f"{at:%H:%M}"] * (harness.page_requests() - before)
        at += timedelta(minutes=1)
    return asked


@pytest.mark.asyncio
async def test_a_visit_started_after_failed_reads_is_checked_once() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    await reads_asked(repository, harness, on_the_day(7), on_the_day(8, 44))
    await a_second_visit_started(database, repository, on_the_day(8, 45))

    asked = await reads_asked(repository, harness, on_the_day(8, 45), on_the_day(10))

    assert asked == ["08:45"]


@pytest.mark.asyncio
async def test_a_visit_started_after_failed_reads_is_answered_by_its_read() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    await reads_asked(repository, harness, on_the_day(7), on_the_day(8, 44))
    await a_second_visit_started(database, repository, on_the_day(8, 45))
    harness.use(schedule_page(TYPHOON))

    await ticks_from(repository, harness, on_the_day(8, 45))

    assert row(database, "v2")["state"] == "draft"


# The visit's own card does not read, so a complete read cannot say (synthetic).
UNREADABLE = todays_card_edited('<div class="doc-name">朱筱桑</div>')


@pytest.mark.asyncio
async def test_a_read_that_cannot_answer_is_retried_until_the_published_start() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    started = row(database)
    harness = RecheckHarness(schedule_page(UNREADABLE))

    asked = await reads_asked(repository, harness, on_the_day(6, 30), on_the_day(11))

    assert asked == ["07:00", "07:30", "08:30"]
    assert row(database) == started


@pytest.mark.asyncio
async def test_a_retry_answers_after_a_read_that_could_not() -> None:
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(schedule_page(UNREADABLE))
    await reads_asked(repository, harness, on_the_day(7), on_the_day(7, 10))
    harness.use(schedule_page(TYPHOON))

    await ticks_from(repository, harness, on_the_day(7, 30))

    assert row(database)["state"] == "draft"


@pytest.mark.asyncio
async def test_another_callers_read_that_cannot_answer_is_not_repeated_at_once() -> (
    None
):
    database = LocalD1()
    repository = await a_visit_today(database, RUNS)
    harness = RecheckHarness(schedule_page(UNREADABLE))
    # A later day's daily recheck reads the page at 07:00.
    harness.clock.now = on_the_day(7)
    await harness.tick(
        MatchQuery(
            hospital="ntuh-main",
            department_code="OPH",
            visit_date=CAPTURE_DAY + timedelta(days=2),
            session=ClinicSession.MORNING,
            clinic_code=RUNS[1],
        )
    )
    await harness.fire_alarms()

    asked = await reads_asked(repository, harness, on_the_day(7, 2), on_the_day(11))

    assert asked == ["07:31", "08:01"]
