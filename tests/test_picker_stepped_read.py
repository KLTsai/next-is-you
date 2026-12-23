"""The clinic picker reads its schedule in page-driven steps (#371).

Fixture/mock evidence: the real send gate bound to a real reader object over
in-memory SQLite and a fake clock, with a scripted hospital. No network. The
schedule page is the committed 眼科 capture (ADR 0006).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import RosterQuery
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.paused_service import PausedService, ReadEntry, ReadSource
from next_is_you.schedule_reader_client import ReaderWorkerSchedule
from reader_alarm_support import streamed
from reader_alarm_support import capture_body
from reader_alarm_support import CAPTURE_DAY, CAPTURE_NOW, TAIPEI, fire_one_alarm
from stepped_start_support import LISTED, SteppedStartHarness, schedule_source

pytestmark = pytest.mark.usefixtures("serve_reader_values")

DAY = LISTED.visit_date


def schedule_requests(harness: SteppedStartHarness) -> int:
    return sum(r.url.startswith(SCHEDULE_PATH) for r in harness.source.requests)


async def load(
    harness: SteppedStartHarness, schedule_read: str = "", day: date = DAY
) -> dict:
    """The picker's clinics request, as the organizer page sends it.

    Asking again, the page sends back the `since` of the read it was told to step.
    """
    answer = await harness.gate.list_clinics(
        "ntuh-main",
        "OPH",
        day.isoformat(),
        harness.clock.now.isoformat(),
        schedule_read,
        harness.picker_since if schedule_read else "",
    )
    if "schedule_read" in answer:
        harness.picker_since = answer["schedule_read"]["since"]
    return answer


async def step(harness: SteppedStartHarness, since: str = "") -> str:
    """One step request for the picker, as the main Worker sends it."""
    return await ReaderWorkerSchedule(harness.namespace).advance(
        "ntuh-main", "OPH", harness.gate.may_read_hospital, since, for_picker=True
    )


async def picker_stop(harness: SteppedStartHarness) -> str | None:
    """The reason of the reading stop recorded for the picker today, if any."""
    paused = PausedService(
        harness.gate.ctx.storage,
        harness.gate.env,
        held=frozenset((ReadEntry.CLINIC_PICKER,)),
    )
    stop = await paused.reading_stop(
        ReadEntry.CLINIC_PICKER,
        ReadSource("ntuh-main", "OPH", None),
        harness.clock.now.date(),
    )
    return None if stop is None else stop.reason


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


@pytest.mark.asyncio
async def test_a_refused_sessions_read_on_the_visit_day_records_a_reading_stop():
    """The visit day's roster is the live light table, so only the sessions are
    refused by the schedule page: that refusal stops reading too (#435)."""
    harness = await SteppedStartHarness.with_draft(
        schedule_source(FetchedPage(403, "")), visit_day=CAPTURE_DAY
    )
    assert "schedule_read" in await load(harness, day=CAPTURE_DAY)
    await read_to_the_end(harness)

    roster = await load(harness, "done", day=CAPTURE_DAY)

    # The picker's answer is as before: the live roster, with no offered sessions.
    assert roster["reason"] != "access_denied"
    assert "offered_sessions" not in roster
    assert await picker_stop(harness) == "access_denied"


@pytest.mark.asyncio
async def test_the_picker_joins_an_alarm_driven_read_older_than_starts_30_seconds():
    harness = await SteppedStartHarness.with_draft()
    worker = harness.namespace.worker
    storage = worker.ctx.storage
    await worker.recheck_rpc(
        wire.encode_request(
            wire.LIST_CLINICS,
            RosterQuery("ntuh-main", "OPH", DAY),
            harness.clock.now,
        )
    )
    await fire_one_alarm(worker, storage, harness.clock)  # stores the page
    fetched_at = harness.clock.now
    # One scan step 20 s on keeps the read alive; the picker arrives 40 s on.
    await fire_one_alarm(worker, storage, harness.clock, timedelta(seconds=19))
    harness.clock.now = fetched_at + timedelta(seconds=40)
    assert "schedule_read" in await load(harness)

    await read_to_the_end(harness)
    roster = await load(harness, "done")

    assert schedule_requests(harness) == 1
    assert roster["available"] and roster["clinics"]
    assert roster["schedule_read_at"] == fetched_at.isoformat()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age, requests", [(timedelta(seconds=30), 1), (timedelta(seconds=31), 2)]
)
async def test_start_takes_over_a_stored_page_only_within_30_seconds_of_its_fetch(
    age, requests
):
    harness = await SteppedStartHarness.with_draft()
    await step(harness)  # the picker's store step
    harness.clock.now += timedelta(seconds=20)
    await step(harness)  # one scan step keeps the read alive
    harness.clock.now += age - timedelta(seconds=20)

    await harness.step()  # Start's step

    assert schedule_requests(harness) == requests


def _unreadable_page() -> FetchedPage:
    """The schedule page cut off before its end marker: it does not read whole."""
    body = capture_body("oph")
    return streamed(body[: len(body) // 2])


async def _a_stored_read_then_a_failing_page(
    page: FetchedPage, later: timedelta = timedelta(hours=5)
) -> tuple[SteppedStartHarness, dict]:
    """A complete read, then `later` a picker load whose new read gets `page`."""
    source = schedule_source()
    harness = await SteppedStartHarness.with_draft(source)
    await read_to_the_end(harness)
    stored = await load(harness)
    source.schedule = page
    harness.clock.now += later
    tomorrow = harness.clock.now.date() + timedelta(days=1)
    assert "schedule_read" in await load(harness, day=tomorrow)
    await read_to_the_end(harness)
    return harness, stored


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "page",
    [_unreadable_page(), FetchedPage(500, "")],
    ids=["unreadable", "server_error"],
)
@pytest.mark.parametrize("ending", ["done", "unfinished"])
async def test_a_failed_new_read_keeps_the_stored_read_and_its_time(page, ending):
    harness, stored = await _a_stored_read_then_a_failing_page(page)

    roster = await load(harness, ending)

    assert stored["available"] and stored["schedule_read_at"] == CAPTURE_NOW.isoformat()
    assert roster == stored


@pytest.mark.asyncio
async def test_a_stored_read_that_does_not_list_the_day_leaves_the_failure():
    # Ten days on, the visit day has passed out of what the stored read lists.
    harness, _ = await _a_stored_read_then_a_failing_page(
        FetchedPage(500, ""), timedelta(days=10)
    )
    later = harness.clock.now.date() + timedelta(days=13)

    roster = await load(harness, "done", later)

    assert not roster["available"] and roster["reason"] == "no_observation"
    assert "schedule_read_at" not in roster


@pytest.mark.asyncio
async def test_a_failed_read_with_none_stored_carries_no_read_time():
    harness = await SteppedStartHarness.with_draft(
        schedule_source(FetchedPage(500, ""))
    )
    assert "schedule_read" in await load(harness)
    await read_to_the_end(harness)

    roster = await load(harness, "done")

    assert not roster["available"]
    assert "schedule_read_at" not in roster


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "day",
    [CAPTURE_DAY - timedelta(days=1), CAPTURE_DAY + timedelta(days=30)],
    ids=["past", "outside_the_window"],
)
async def test_an_answer_from_no_stored_read_carries_no_read_time(day):
    harness = await SteppedStartHarness.with_draft()

    roster = await load(harness, day=day)

    assert not roster["available"]
    assert "schedule_read_at" not in roster


@pytest.mark.asyncio
async def test_a_refusal_of_an_earlier_read_does_not_answer_a_page_that_gave_up():
    harness, stored = await _a_stored_read_then_a_failing_page(FetchedPage(403, ""))
    harness.clock.now += timedelta(hours=2)
    assert "schedule_read" in await load(harness)

    roster = await load(harness, "unfinished")

    assert roster == stored
    assert await picker_stop(harness) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["done", "unfinished"])
async def test_a_refusal_is_heard_by_a_page_that_slept_before_asking_again(ending):
    """A locked phone stops the page's timers, so its last ask can come minutes late."""
    harness, _ = await _a_stored_read_then_a_failing_page(FetchedPage(403, ""))
    harness.clock.now += timedelta(minutes=5)

    roster = await load(harness, ending)

    assert roster["available"] is False and roster["reason"] == "access_denied"
    assert await picker_stop(harness) == "access_denied"


@pytest.mark.asyncio
async def test_a_visit_day_page_that_slept_after_a_failed_read_still_gets_the_list():
    harness = await SteppedStartHarness.with_draft(
        schedule_source(FetchedPage(500, "")), visit_day=CAPTURE_DAY
    )
    assert "schedule_read" in await load(harness, day=CAPTURE_DAY)
    await read_to_the_end(harness)
    prompt = await load(harness, "done", CAPTURE_DAY)
    asked = len(harness.source.requests)
    harness.clock.now += timedelta(minutes=5)

    assert await load(harness, "done", CAPTURE_DAY) == prompt
    assert len(harness.source.requests) > asked  # the live light table


@pytest.mark.asyncio
async def test_a_refusal_just_before_midnight_is_not_replaced_after_it():
    before_midnight = datetime(2026, 11, 25, 23, 59, 55, tzinfo=TAIPEI)
    harness, _ = await _a_stored_read_then_a_failing_page(
        FetchedPage(403, ""), before_midnight - CAPTURE_NOW
    )
    harness.clock.now += timedelta(seconds=6)

    roster = await load(harness, "done", CAPTURE_DAY + timedelta(days=2))

    assert roster["available"] is False and roster["reason"] == "access_denied"
    assert await picker_stop(harness) == "access_denied"


@pytest.mark.asyncio
async def test_a_joined_read_fetched_before_the_drive_offers_the_visit_days_sessions():
    harness = await SteppedStartHarness.with_draft(visit_day=CAPTURE_DAY)
    await read_to_the_end(harness)
    harness.clock.now += timedelta(minutes=2)
    harness.picker_since = harness.clock.now.isoformat()

    roster = await load(harness, "done", CAPTURE_DAY)

    assert roster["offered_sessions"]
    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failed",
    [None, FetchedPage(500, ""), FetchedPage(403, "")],
    ids=["still_reading", "server_error", "refused"],
)
async def test_a_visit_day_read_the_page_gave_up_on_asks_the_hospital_nothing(failed):
    """The visit day's list is the live light table: an older schedule read must
    not bring a light table request into the gate's answer (#344)."""
    harness = await SteppedStartHarness.with_draft()
    await read_to_the_end(harness)
    harness.clock.now = datetime(2026, 11, 26, 9, 0, tzinfo=TAIPEI)
    assert "schedule_read" in await load(harness, day=CAPTURE_DAY + timedelta(days=1))
    if failed is not None:
        harness.source.schedule = failed
        await read_to_the_end(harness)
    requests = len(harness.source.requests)

    roster = await load(harness, "unfinished", CAPTURE_DAY + timedelta(days=1))

    assert roster == {"available": False, "reason": "no_observation", "clinics": []}
    assert len(harness.source.requests) == requests
