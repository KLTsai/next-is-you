"""The visit-day check asks the day's live list before it returns a visit (#525).

Fixture/mock on a fake clock. The scheduler, the reader object and the NTUH
reader run for real over the committed schedule and list captures of
2026-11-25. A failing, empty or refusing list is synthetic, and so is the
registry entry that offers the four departments beside 眼科. No request leaves
the test process, and none of it is evidence about the real hospital.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, time, timedelta
from urllib.parse import parse_qsl

import pytest
from local_d1 import LocalD1
from ntuh_captures_support import capture, cards
from ntuh_reader_support import FakeSource
from reader_alarm_support import CAPTURE_DAY, TAIPEI, capture_body, streamed
from reader_recheck_support import RecheckHarness
from running_visit_support import row
from send_gate_support import a_paused_service
from reminder_kinds_support import KINDS, raw_insert
from visit_states import add_recipient_account

from next_is_you import hospital_registry
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import SupportedDepartment
from next_is_you.ntuh_reader import FetchedPage, PageRequest
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.reminder_decision import REMINDER_CAP
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.schedule_reader_client import ReaderWorkerReaders
from next_is_you.scheduler import OutboxScheduler

NOT_SCHEDULED = AttentionReason("clinic_not_scheduled")
CANCELLED = AttentionReason("clinic_cancelled")

# Each session's list: the capture taken before or nearest after its check.
_LISTS = {"1": "am_2026-11-25_1015", "2": "pm_before_open_2026-11-25_1245"}
_AMPM = {"morning": "1", "afternoon": "2"}


def on_the_day(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(CAPTURE_DAY, time(hour, minute), tzinfo=TAIPEI)


class DaysSource(FakeSource):
    """A department's captured schedule, and its captured list of each session.

    `listed`, when set, answers every list request instead.
    """

    def __init__(self, department: str = "oph", listed: FetchedPage | None = None):
        super().__init__(None, schedule=streamed(capture_body(department)))
        self.department, self.listed = department, listed
        self.list_requests = 0
        self.hold: asyncio.Event | None = None

    async def __call__(self, request: PageRequest) -> FetchedPage:
        if request.method != "POST":
            return await super().__call__(request)
        self.requests.append(request)
        self.list_requests += 1
        if self.hold is not None:
            await self.hold.wait()
        if self.listed is not None:
            return self.listed
        session = dict(parse_qsl(request.body or ""))["AmpmCode"]
        return FetchedPage(
            200, capture(f"list_{self.department}_{_LISTS[session]}.html")
        )


async def a_running(
    database: LocalD1,
    visit_id: str,
    session: str,
    clinic_code: str,
    started_at: datetime,
    department: str = "OPH",
) -> VisitRepository:
    store = CloudflareD1Store(database)
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=CAPTURE_DAY,
        department_code=department,
        clinic_code=clinic_code,
        clinic_session=session,
        patient_number=85,
        now=started_at,
    )
    await add_recipient_account(store, "r1")
    assert await repository.add_recipient(visit_id, "r1", started_at)
    assert await repository.lifecycle.start(visit_id, started_at)
    return repository


async def tick(
    repository: VisitRepository, harness: RecheckHarness, at: datetime
) -> None:
    harness.clock.now = at
    scheduler = OutboxScheduler(
        repository, None, None, lambda: at, a_paused_service(), harness.check
    )
    await scheduler.prepare_tick(at)
    await harness.fire_alarms()


async def ticks_from(
    repository: VisitRepository, harness: RecheckHarness, at: datetime
) -> None:
    """The tick that asks for the schedule read and the one that finds it done."""
    await tick(repository, harness, at)
    await tick(repository, harness, at + timedelta(minutes=2))


def offer(monkeypatch, department: str) -> None:
    entry = hospital_registry.HOSPITAL_REGISTRY["ntuh-main"]
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        "ntuh-main",
        replace(entry, departments=(SupportedDepartment(department, "合成"),)),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "start_at",
    ((on_the_day(6), on_the_day(6)), (on_the_day(7, 20), on_the_day(11, 50))),
    ids=("started before the check's time", "started after it"),
)
@pytest.mark.parametrize(
    "department, listed_cards",
    (("oph", 30), ("med", 89), ("orth", 12), ("surg", 38), ("neur", 14)),
)
async def test_a_visit_for_every_card_on_the_days_lists_stays_running(
    monkeypatch, department: str, listed_cards: int, start_at
) -> None:
    offer(monkeypatch, department.upper())
    database = LocalD1()
    harness = RecheckHarness(DaysSource(department))
    checked: list[str] = []
    for session, started_at, check_at in (
        ("morning", start_at[0], max(start_at[0], on_the_day(7))),
        ("afternoon", start_at[1], max(start_at[1], on_the_day(11, 30))),
    ):
        codes = dict.fromkeys(
            f"{c.room}/{c.doctor}/{c.clinic_type}"
            for c in cards(f"list_{department}_{_LISTS[_AMPM[session]]}.html")
        )
        for number, code in enumerate(codes):
            visit_id = f"{session}-{number}"
            repository = await a_running(
                database, visit_id, session, code, started_at, department.upper()
            )
            checked.append(visit_id)
        await ticks_from(repository, harness, check_at + timedelta(minutes=1))

    assert len(checked) == listed_cards
    assert await repository.attention_reasons() == {}
    assert {row(database, v)["state"] for v in checked} == {"active"}
    assert {row(database, v)["visit_day_checked"] for v in checked} == {1}
    asked = len(harness.source.requests)
    await ticks_from(repository, harness, on_the_day(12, 30))
    assert len(harness.source.requests) == asked


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic_code, reason",
    (
        ("99/合成醫師甲/角膜", NOT_SCHEDULED),
        # 朱筱桑 has one running row that day, room 12 in the morning.
        (
            "99/朱筱桑/角膜",
            AttentionReason("doctor_moved", {"room": "12", "session": "morning"}),
        ),
    ),
    ids=("not scheduled", "moved"),
)
async def test_a_clinic_on_neither_returns_the_visit_to_draft(
    clinic_code: str, reason: AttentionReason
) -> None:
    database = LocalD1()
    repository = await a_running(database, "v1", "morning", clinic_code, on_the_day(6))
    source = DaysSource()

    await ticks_from(repository, RecheckHarness(source), on_the_day(7))

    assert source.list_requests == 1
    assert row(database)["state"] == "draft"
    assert await repository.attention_reasons() == {"v1": (reason,)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "counted, created, blocked",
    ((0, 1, ()), (REMINDER_CAP, 0, (("v1", "r1"),))),
    ids=("under the cap", "at the cap"),
)
async def test_the_check_reports_the_moved_message_it_stored(
    counted: int, created: int, blocked: tuple[tuple[str, str], ...]
) -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", "99/朱筱桑/角膜", on_the_day(6)
    )
    for kind in KINDS[:counted]:
        raw_insert(database, kind, "accepted")
    harness = RecheckHarness(DaysSource())
    await tick(repository, harness, on_the_day(7))
    harness.clock.now = at = on_the_day(7, 2)
    scheduler = OutboxScheduler(
        repository, None, None, lambda: at, a_paused_service(), harness.check
    )

    plan = await scheduler.prepare_tick(at)

    assert plan.confirmed_mismatches == 1
    assert (plan.events_created, plan.cap_reached) == (created, blocked)
    assert len(await repository.owed_events()) == created


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "session, clinic_code, check_at, state, reasons",
    (
        ("morning", "12/朱筱桑/角膜", on_the_day(7), "active", {}),
        (
            "afternoon",
            "03/王清泓/青光眼",
            on_the_day(11, 30),
            "draft",
            {"v1": (CANCELLED,)},
        ),
    ),
    ids=("on the schedule", "marked cancelled"),
)
async def test_a_row_of_the_visits_own_needs_no_live_list(
    session: str,
    clinic_code: str,
    check_at: datetime,
    state: str,
    reasons: dict,
) -> None:
    database = LocalD1()
    repository = await a_running(database, "v1", session, clinic_code, on_the_day(6))
    source = DaysSource()

    await ticks_from(repository, RecheckHarness(source), check_at)

    assert source.list_requests == 0
    assert row(database)["state"] == state
    assert await repository.attention_reasons() == reasons


# Not on the schedule, so only the live list can say (the 11/25 眼科 morning).
OFF_THE_SCHEDULE = "99/合成醫師甲/角膜"
FAILED = FetchedPage(500, "")
NO_CARD = FetchedPage(200, "<div></div>")


async def list_asked(
    repository: VisitRepository,
    harness: RecheckHarness,
    source: DaysSource,
    at: datetime,
    until: datetime,
) -> list[str]:
    """Tick every minute, and name the minutes that asked for the list."""
    asked: list[str] = []
    while at <= until:
        before = source.list_requests
        await tick(repository, harness, at)
        asked += [f"{at:%H:%M}"] * (source.list_requests - before)
        at += timedelta(minutes=1)
    return asked


@pytest.mark.asyncio
@pytest.mark.parametrize("listed", (FAILED, NO_CARD), ids=("fails", "no card"))
async def test_a_list_that_cannot_say_is_retried_until_the_published_start(
    listed: FetchedPage,
) -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    started = row(database)
    source = DaysSource(listed=listed)

    asked = await list_asked(
        repository, RecheckHarness(source), source, on_the_day(6, 30), on_the_day(11)
    )

    # 07:00 reads the schedule; the next tick has it and asks for the list.
    assert asked == ["07:01", "07:31", "08:31"]
    assert row(database) == started


@pytest.mark.asyncio
async def test_a_retry_answers_after_a_list_that_could_not() -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    source = DaysSource(listed=FAILED)
    harness = RecheckHarness(source)
    await list_asked(repository, harness, source, on_the_day(7), on_the_day(7, 10))
    source.listed = None

    await tick(repository, harness, on_the_day(7, 31))

    assert row(database)["state"] == "draft"
    assert await repository.attention_reasons() == {"v1": (NOT_SCHEDULED,)}


@pytest.mark.asyncio
async def test_a_visit_started_after_a_failed_list_gets_one_more_read() -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    source = DaysSource(listed=FAILED)
    harness = RecheckHarness(source)
    await list_asked(repository, harness, source, on_the_day(7), on_the_day(7, 10))
    await a_running(database, "v2", "morning", "98/合成醫師乙/角膜", on_the_day(7, 15))

    asked = await list_asked(
        repository, harness, source, on_the_day(7, 15), on_the_day(7, 30)
    )

    assert asked == ["07:15"]


@pytest.mark.asyncio
async def test_a_refused_list_records_a_reading_stop_and_keeps_the_visit() -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    source = DaysSource(listed=FetchedPage(403, ""))
    harness = RecheckHarness(source)
    paused = a_paused_service()
    harness.check = ScheduleCheck(ReaderWorkerReaders(harness.namespace), paused)

    asked = await list_asked(
        repository, harness, source, on_the_day(7), on_the_day(7, 10)
    )

    assert asked == ["07:01"]
    assert row(database)["state"] == "active"
    assert await paused.reading_stop("ntuh-main", on_the_day(8, 0)) is not None


@pytest.mark.asyncio
async def test_a_refused_list_is_not_asked_again_that_day() -> None:
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    source = DaysSource(listed=FetchedPage(403, ""))
    harness = RecheckHarness(source)
    await list_asked(repository, harness, source, on_the_day(7), on_the_day(7, 2))
    await a_running(database, "v2", "morning", "98/合成醫師乙/角膜", on_the_day(7, 5))

    asked = await list_asked(
        repository, harness, source, on_the_day(7, 5), on_the_day(8, 59)
    )

    assert asked == []


@pytest.mark.asyncio
async def test_two_visits_checked_in_one_tick_are_each_answered() -> None:
    database = LocalD1()
    await a_running(database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6))
    repository = await a_running(
        database, "v2", "morning", "98/合成醫師乙/角膜", on_the_day(6)
    )
    source = DaysSource()

    await ticks_from(repository, RecheckHarness(source), on_the_day(7))

    assert source.list_requests == 2
    assert {row(database, v)["state"] for v in ("v1", "v2")} == {"draft"}


@pytest.mark.asyncio
async def test_a_try_is_counted_before_the_list_answers() -> None:
    """A second call while the first still waits asks the hospital nothing."""
    database = LocalD1()
    repository = await a_running(
        database, "v1", "morning", OFF_THE_SCHEDULE, on_the_day(6)
    )
    source = DaysSource()
    harness = RecheckHarness(source)
    await tick(repository, harness, on_the_day(7))
    held = asyncio.Event()
    source.hold = held
    first = asyncio.create_task(tick(repository, harness, on_the_day(7, 1)))
    while source.list_requests == 0:
        await asyncio.sleep(0)

    await tick(repository, harness, on_the_day(7, 2))
    held.set()
    await first

    assert source.list_requests == 1


@pytest.mark.asyncio
async def test_an_evening_the_schedule_does_not_list_is_asked_of_the_live_list() -> (
    None
):
    database = LocalD1()
    card_of_the_day = cards("list_oph_am_2026-11-25_1015.html")[0]
    repository = await a_running(
        database,
        "v1",
        "evening",
        f"{card_of_the_day.room}/{card_of_the_day.doctor}/{card_of_the_day.clinic_type}",
        on_the_day(6),
    )
    # Synthetic: no capture has an evening list, so the morning's stands in.
    source = DaysSource(
        listed=FetchedPage(200, capture("list_oph_am_2026-11-25_1015.html"))
    )

    await ticks_from(repository, RecheckHarness(source), on_the_day(16))

    assert source.list_requests == 1
    assert row(database)["state"] == "active"
    assert row(database)["visit_day_checked"] == 1
