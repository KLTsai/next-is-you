"""The clinic picker reads its schedule in page-driven steps (#371).

Fixture/mock evidence: the real send gate bound to a real reader object over
in-memory SQLite and a fake clock, with a scripted hospital. No network. The
schedule page is the committed 眼科 capture (ADR 0006).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.schedule_reader_client import ReaderWorkerSchedule
from reader_alarm_support import CAPTURE_DAY, CAPTURE_NOW, TAIPEI
from stepped_start_support import LISTED, SteppedStartHarness, schedule_source

pytestmark = pytest.mark.usefixtures("serve_reader_values")

DAY = LISTED.visit_date


def schedule_requests(harness: SteppedStartHarness) -> int:
    return sum(r.url.startswith(SCHEDULE_PATH) for r in harness.source.requests)


async def load(
    harness: SteppedStartHarness, schedule_read: str = "", day: date = DAY
) -> dict:
    """The picker's clinics request, as the organizer page sends it."""
    return await harness.gate.list_clinics(
        "ntuh-main",
        "OPH",
        day.isoformat(),
        harness.clock.now.isoformat(),
        schedule_read,
    )


async def step(harness: SteppedStartHarness, since: str = "") -> str:
    """One step request for the picker, as the main Worker sends it."""
    return await ReaderWorkerSchedule(harness.namespace).advance(
        "ntuh-main", "OPH", harness.gate.may_read_hospital, since, for_picker=True
    )


async def read_to_the_end(harness: SteppedStartHarness) -> None:
    for _ in range(100):
        if await step(harness) == "done":
            return
    raise AssertionError("the read does not end")


@pytest.mark.asyncio
async def test_the_picker_asks_for_a_read_then_lists_the_clinics_from_it():
    harness = await SteppedStartHarness.with_draft()

    asked = await load(harness)
    assert asked == {
        "schedule_read": {
            "hospital": "ntuh-main",
            "department_code": "OPH",
            "since": "2026-11-25T02:15:00+00:00",
            "for": "picker",
        }
    }
    assert schedule_requests(harness) == 0

    await read_to_the_end(harness)
    roster = await load(harness, "done")

    assert roster["available"] and roster["clinics"]
    assert {c["session"] for c in roster["clinics"]} <= set(roster["offered_sessions"])
    assert roster["schedule_read_at"] == CAPTURE_NOW.isoformat()
    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age, reused",
    [
        (timedelta(hours=3, minutes=59), True),
        (timedelta(hours=4), True),
        (timedelta(hours=4, minutes=1), False),
    ],
)
async def test_the_picker_reuses_a_read_of_the_same_day_at_most_4_hours_old(
    age, reused
):
    harness = await SteppedStartHarness.with_draft()
    harness.clock.now = datetime(2026, 11, 25, 5, 0, tzinfo=TAIPEI)
    await read_to_the_end(harness)
    harness.clock.now += age

    assert ("schedule_read" not in await load(harness)) is reused
    assert schedule_requests(harness) == 1
    assert (await step(harness) == "done") is reused
    # A fresh read is one more request to the hospital; a reused one is none.
    await read_to_the_end(harness)
    assert schedule_requests(harness) == (1 if reused else 2)


@pytest.mark.asyncio
async def test_the_picker_never_reuses_a_read_of_a_previous_taipei_day():
    harness = await SteppedStartHarness.with_draft()
    harness.clock.now = datetime(2026, 11, 25, 23, 30, tzinfo=TAIPEI)
    await read_to_the_end(harness)
    harness.clock.now = datetime(2026, 11, 26, 0, 30, tzinfo=TAIPEI)  # 1 h later

    assert "schedule_read" in await load(harness)
    assert await step(harness) != "done"


@pytest.mark.asyncio
async def test_a_read_that_start_drove_is_the_pickers_read_too():
    harness = await SteppedStartHarness.with_draft()
    await harness.read_to_the_end()
    harness.clock.now += timedelta(hours=2)

    roster = await load(harness)

    assert roster["available"]
    assert roster["schedule_read_at"] == CAPTURE_NOW.isoformat()
    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
async def test_start_keeps_its_own_60_seconds_when_the_picker_reuses_a_read():
    harness = await SteppedStartHarness.with_draft()
    await read_to_the_end(harness)
    harness.clock.now += timedelta(hours=2)
    assert "schedule_read" not in await load(harness)

    assert "schedule_read" in await harness.start()


@pytest.mark.asyncio
async def test_a_page_the_hospital_refused_is_an_unavailable_roster():
    harness = await SteppedStartHarness.with_draft(
        schedule_source(FetchedPage(403, ""))
    )
    assert "schedule_read" in await load(harness)
    await read_to_the_end(harness)

    roster = await load(harness, "done")

    assert roster["available"] is False and roster["reason"] == "access_denied"
    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
async def test_a_read_the_page_gave_up_on_is_an_unavailable_roster():
    harness = await SteppedStartHarness.with_draft()
    assert "schedule_read" in await load(harness)

    assert await load(harness, "unfinished") == {
        "available": False,
        "reason": "no_observation",
        "clinics": [],
    }
    assert schedule_requests(harness) == 0


@pytest.mark.asyncio
async def test_a_day_outside_the_published_window_needs_no_read():
    harness = await SteppedStartHarness.with_draft()

    roster = await load(harness, day=CAPTURE_DAY + timedelta(days=30))

    assert roster["reason"] == "visit_date_out_of_schedule_window"
    assert schedule_requests(harness) == 0


@pytest.mark.asyncio
async def test_the_visit_day_still_needs_the_read_for_the_sessions_it_offers():
    harness = await SteppedStartHarness.with_draft(visit_day=CAPTURE_DAY)

    assert "schedule_read" in await load(harness, day=CAPTURE_DAY)
    assert schedule_requests(harness) == 0


@pytest.mark.asyncio
async def test_a_step_for_the_picker_reads_no_hospital_where_the_environment_may_not():
    harness = await SteppedStartHarness.with_draft()
    harness.gate.env["NTUH_READER_ENABLED"] = ""
    harness.gate.env["NIY_ENVIRONMENT"] = "staging"

    assert await step(harness) == "done"
    assert schedule_requests(harness) == 0
