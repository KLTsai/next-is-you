"""Start waits on the page-driven clinic schedule read steps (#368).

Fixture/mock evidence: the real send gate bound to a real reader object over
in-memory SQLite and a fake clock, with a scripted hospital. No network.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import ClinicSession
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from reader_alarm_support import CAPTURE_DAY, fire_alarms
from stepped_start_support import LISTED, SteppedStart, schedule_source

pytestmark = pytest.mark.usefixtures("serve_reader_values")

READ_NEEDED = {
    "state": "draft",
    "schedule_read": {"hospital": "ntuh-main", "department_code": "OPH"},
}
UNFINISHED = {"error": "schedule_read_unfinished"}


def schedule_requests(harness: SteppedStart) -> int:
    return sum(r.url.startswith(SCHEDULE_PATH) for r in harness.source.requests)


@pytest.mark.asyncio
async def test_start_asks_for_a_read_then_starts_from_it():
    harness = await SteppedStart.with_draft()
    before = harness.visit()

    assert await harness.start() == READ_NEEDED
    assert harness.visit() == before
    assert schedule_requests(harness) == 0

    await harness.read_to_the_end()
    assert await harness.start("done") == {"state": "active"}
    assert harness.visit()[0] == "active"
    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age, expected",
    [(timedelta(seconds=60), {"state": "active"}), (timedelta(seconds=61), UNFINISHED)],
)
async def test_start_accepts_only_a_read_fetched_within_60_seconds(age, expected):
    harness = await SteppedStart.with_draft()
    await harness.read_to_the_end()
    harness.clock.now += age

    assert await harness.start("done") == expected


@pytest.mark.asyncio
async def test_a_first_press_uses_a_fresh_read_without_steps():
    harness = await SteppedStart.with_draft()
    await harness.read_to_the_end()

    assert await harness.start() == {"state": "active"}


@pytest.mark.asyncio
async def test_a_first_press_does_not_use_an_old_read():
    harness = await SteppedStart.with_draft()
    await harness.read_to_the_end()
    harness.clock.now += timedelta(seconds=61)

    assert await harness.start() == READ_NEEDED
    await harness.read_to_the_end()
    assert schedule_requests(harness) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("reported", ["done", "unfinished"])
async def test_a_read_that_did_not_finish_refuses_with_its_own_code(reported):
    harness = await SteppedStart.with_draft()
    assert await harness.start() == READ_NEEDED
    assert await harness.step() == "reading"  # the page is stored, not yet scanned

    assert await harness.start(reported) == UNFINISHED
    assert harness.visit() == ("draft", "unavailable", "no_observation")


@pytest.mark.asyncio
async def test_a_page_the_hospital_refused_is_schedule_unavailable_and_a_new_press_reads_again():
    harness = await SteppedStart.with_draft(schedule_source(FetchedPage(403, "")))

    await harness.read_to_the_end()
    assert await harness.start("done") == {"error": "schedule_unavailable"}
    assert harness.visit() == ("draft", "unavailable", "access_denied")

    # A failed read is not reused: the next press asks for a new one.
    assert await harness.start() == READ_NEEDED


@pytest.mark.asyncio
async def test_an_error_page_is_schedule_unavailable():
    harness = await SteppedStart.with_draft(schedule_source(FetchedPage(500, "")))

    await harness.read_to_the_end()

    assert await harness.start("done") == {"error": "schedule_unavailable"}
    assert harness.visit() == ("draft", "unavailable", "no_observation")


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [ClinicSession.MORNING, ClinicSession.AFTERNOON])
async def test_a_visit_day_morning_or_afternoon_start_reads_no_schedule(session):
    harness = await SteppedStart.with_draft(visit_day=CAPTURE_DAY, session=session)

    result = await harness.start()

    assert "schedule_read" not in result
    assert schedule_requests(harness) == 0


@pytest.mark.asyncio
async def test_a_visit_day_evening_start_reads_the_schedule():
    harness = await SteppedStart.with_draft(
        visit_day=CAPTURE_DAY, session=ClinicSession.EVENING
    )

    assert await harness.start() == READ_NEEDED


@pytest.mark.asyncio
async def test_a_step_does_not_wait_for_a_tick_and_a_tick_runs_between_steps():
    harness = await SteppedStart.with_draft()
    assert await harness.start() == READ_NEEDED
    storage = harness.gate.ctx.storage
    inside, release = asyncio.Event(), asyncio.Event()
    get = storage.get

    async def held_at_the_send_record(key):
        # The tick reads the send record while it holds the gate lock.
        if key == "scheduler_ledger_digest":
            inside.set()
            await release.wait()
        return await get(key)

    storage.get = held_at_the_send_record
    tick = asyncio.create_task(harness.gate.alarm_tick(harness.clock.now.isoformat()))
    await asyncio.wait_for(inside.wait(), 5)

    await asyncio.wait_for(harness.read_to_the_end(), 5)

    assert not tick.done()
    release.set()
    storage.get = get
    await tick
    harness.clock.now += timedelta(seconds=61)
    assert await harness.step() == "reading"
    result = await asyncio.wait_for(
        harness.gate.alarm_tick(harness.clock.now.isoformat()), 5
    )
    assert result["held"] is False


@pytest.mark.asyncio
async def test_two_pages_stepping_one_department_make_one_hospital_request():
    harness = await SteppedStart.with_draft()

    await asyncio.gather(harness.step(), harness.step())
    await harness.read_to_the_end()

    assert schedule_requests(harness) == 1


@pytest.mark.asyncio
async def test_a_step_reads_no_hospital_where_the_environment_may_not():
    harness = await SteppedStart.with_draft()
    harness.gate.env["NTUH_READER_ENABLED"] = ""
    harness.gate.env["NIY_ENVIRONMENT"] = "staging"

    assert await harness.step() == "done"
    assert schedule_requests(harness) == 0


@pytest.mark.asyncio
async def test_the_daily_recheck_adopts_the_page_the_start_steps_stored():
    harness = await SteppedStart.with_draft()
    worker = harness.namespace.worker
    await worker.recheck_rpc(
        wire.encode_request(wire.MATCH_CLINIC, LISTED, harness.clock.now)
    )
    assert await harness.step() == "reading"

    await fire_alarms(worker, worker.ctx.storage, harness.clock)

    assert schedule_requests(harness) == 1
    assert await harness.start() == {"state": "active"}
