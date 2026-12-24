"""The captain's pre-live read of the 內科 clinic schedule page (#427).

Fixture/mock evidence: the Worker app over a send gate that is not live, a local
D1, a real reader object on a fake clock and a scripted source streaming the
committed #205 內科 capture. The test drives the steps as the page does. No
network.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta

import pytest

from next_is_you.domain import RosterQuery
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.paused_service import PausedService, ReadEntry, ReadSource
from next_is_you.schedule_reader_client import BINDING, ReaderWorkerSchedule
from ntuh_reader_support import FakeSource
from pre_live_read_support import MARKER, ROUTE, Site, hospital
from reader_alarm_support import (
    CAPTURE_NOW,
    FakeClock,
    capture_body,
    capture_match,
    streamed,
)
from stepped_start_support import ReaderNamespace

STEP = "/api/organizer/schedule-read"
FINISH = f"{ROUTE}/finish"
MED = capture_match("med")
FIGURES = {"total_ms": 14200, "steps": 62, "median_ms": 180, "slowest_ms": 900}


class ScheduleSite(Site):
    """A pre-live site whose gate and routes reach one real reader object."""

    def __init__(self, page=None, **options) -> None:
        self.clock = FakeClock(CAPTURE_NOW)
        self.schedule = FakeSource(schedule=page or streamed(capture_body("med")))
        self.namespace = ReaderNamespace(self.schedule, self.clock)
        super().__init__(
            hospital(),
            env={BINDING: self.namespace},
            now=self.clock,
            bindings={BINDING: self.namespace},
            **options,
        )

    async def start(self):
        return await self.client.post(
            ROUTE, headers=self.headers, json={"page": "schedule"}
        )

    async def step(self, since: str, department: str = "MED"):
        return await self.client.post(
            STEP,
            headers=self.headers,
            json={
                "hospital": "ntuh-main",
                "department_code": department,
                "since": since,
                "for": "pre_live",
            },
        )

    async def drive(self, since: str) -> int:
        """Step as the page does; the number of steps to the read's end."""
        for count in range(1, 200):
            if (await self.step(since)).json()["read"] == "done":
                return count
        raise AssertionError("the read does not end")

    async def finish(self, since: str, **figures):
        return await self.client.post(
            FINISH, headers=self.headers, json={"since": since, **FIGURES, **figures}
        )

    async def run(self) -> dict:
        since = (await self.start()).json()["schedule_read"]["since"]
        await self.drive(since)
        return (await self.finish(since)).json()

    async def holds_no_read(self) -> bool:
        """Whether Start, the picker and the daily recheck find no stored read."""
        reader = ReaderWorkerSchedule(self.namespace)
        picker = await reader.picker_read(
            RosterQuery("ntuh-main", "MED", MED.visit_date), self.clock.now, None
        )
        start = await reader.start_clinic(MED, self.clock.now, False)
        recheck = await reader.recheck_clinic(MED, self.clock.now)
        return (
            picker is None
            and start is None
            and getattr(recheck, "reason", "") == "no_observation"
        )

    @property
    def schedule_requests(self) -> int:
        return sum(
            request.url.startswith(SCHEDULE_PATH) for request in self.schedule.requests
        )


def shown(outcome: str, **figures) -> dict:
    return {
        "page": "schedule",
        "outcome": outcome,
        "department_code": "MED",
        "session": None,
        "started_at": "2026-11-25T02:15:00+00:00",
        **figures,
    }


@pytest.mark.asyncio
async def test_the_captain_reads_the_internal_medicine_schedule_in_steps():
    site = ScheduleSite()

    started = (await site.start()).json()

    since = started["schedule_read"]["since"]
    assert started == shown("running") | {
        "schedule_read": {
            "hospital": "ntuh-main",
            "department_code": "MED",
            "since": since,
            "for": "pre_live",
        }
    }
    assert site.schedule_requests == 0
    assert await site.drive(since) > 2
    assert site.schedule_requests == 1

    answer = await site.finish(since)

    assert answer.json() == shown("schedule_read", **FIGURES)
    assert (await site.shown())["last"] == shown("schedule_read", **FIGURES)
    assert await site.holds_no_read()
    assert site.schedule_requests == 1
    assert site.source.requests == []
    events = site.database.connection.execute("SELECT COUNT(*) FROM outbound_events")
    assert events.fetchone()[0] == 0
    # 內科 is still offered to no one, and the environment still reads nothing.
    catalog = (await site.client.get("/api/organizer/hospitals")).json()
    assert [d["code"] for d in catalog["hospitals"][0]["departments"]] == ["OPH"]
    refused = await site.client.post(
        STEP,
        headers=site.headers,
        json={"hospital": "ntuh-main", "department_code": "MED", "since": ""},
    )
    assert refused.status_code == 400
    assert await site.gate.may_read_hospital() is False


@pytest.mark.asyncio
async def test_a_step_without_the_captain_or_a_running_read_asks_nothing():
    site = ScheduleSite()
    # No read was started.
    assert (await site.step(CAPTURE_NOW.isoformat())).json() == {"read": "done"}

    since = (await site.start()).json()["schedule_read"]["since"]
    site.sign_in("organizer")
    for answer in (
        await site.start(),
        await site.step(since),
        await site.finish(since),
    ):
        assert answer.status_code == 403
        assert answer.json() == {"error": {"code": "not_captain"}}
    assert site.schedule_requests == 0

    site.sign_in("captain")
    assert (await site.step(since, department="OPH")).status_code == 400
    await site.drive(since)
    await site.finish(since)
    # The run is over.
    assert (await site.step(since)).json() == {"read": "done"}
    assert site.schedule_requests == 1


@pytest.mark.asyncio
async def test_a_live_environment_reads_no_schedule_before_going_live():
    site = ScheduleSite()
    site.gate.env["NIY_LIVE"] = "true"
    answer = await site.start()
    assert answer.json() == {"error": {"code": "pre_live_read_unavailable"}}
    assert site.schedule_requests == 0


@pytest.mark.asyncio
async def test_a_second_start_of_either_page_is_refused_while_one_runs():
    site = ScheduleSite()
    await site.start()
    for second in (await site.start(), await site.read()):
        assert second.status_code == 409
        assert second.json() == {"error": {"code": "pre_live_read_running"}}


@pytest.mark.asyncio
async def test_a_failed_read_is_shown_with_its_figures():
    site = ScheduleSite(page=FetchedPage(500, ""))
    assert await site.run() == shown("failed", **FIGURES)
    assert (await site.shown())["last"] == shown("failed", **FIGURES)
    assert await site.holds_no_read()


@pytest.mark.asyncio
async def test_a_refused_read_stops_the_next_one_for_the_day():
    site = ScheduleSite(page=FetchedPage(403, ""))
    assert await site.run() == shown("refused", **FIGURES)
    requested = site.schedule_requests

    again = (await site.start()).json()

    assert again == shown("refused")
    assert site.schedule_requests == requested
    paused = PausedService(site.storage, site.gate.env)
    source = ReadSource("ntuh-main", "MED", None)
    day = CAPTURE_NOW.date()
    # The picker, Start and the recheck read the schedule as before.
    for entry in (ReadEntry.CLINIC_PICKER, ReadEntry.DAILY_RECHECK):
        assert await paused.reading_stop(entry, source, day) is None


@pytest.mark.asyncio
async def test_a_page_that_gives_up_ends_the_read_as_timed_out():
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.step(since)

    answer = await site.finish(since, steps=1)

    assert answer.json() == shown("timed_out", **FIGURES | {"steps": 1})
    assert await site.holds_no_read()


@pytest.mark.asyncio
@pytest.mark.parametrize("ended_by", ["status", "tick"])
async def test_a_read_nobody_finishes_times_out_after_60_seconds(ended_by):
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.drive(since)
    # The page has a moment past the 60 s to bring its timings.
    site.clock.now += timedelta(seconds=69)
    assert (await site.shown())["last"] == shown("running")

    site.clock.now += timedelta(seconds=1)
    if ended_by == "tick":
        await site.gate.scheduled_tick(site.clock.now.isoformat())
        assert await site.holds_no_read()
    assert (await site.shown())["last"] == shown("timed_out")
    assert await site.holds_no_read()
    # A finish that arrives late changes nothing.
    assert (await site.finish(since)).json() == shown("timed_out")


@pytest.mark.asyncio
async def test_no_step_reads_past_the_60_seconds():
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    site.clock.now += timedelta(seconds=60)

    assert (await site.step(since)).json() == {"read": "done"}
    assert site.schedule_requests == 0


@pytest.mark.asyncio
async def test_the_detail_start_ends_an_abandoned_schedule_read_first():
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.drive(since)
    site.clock.now += timedelta(seconds=80)

    assert (await site.read()).status_code == 200
    assert await site.holds_no_read()


@pytest.mark.asyncio
async def test_a_read_slower_than_starts_limit_is_still_one_read():
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    # The page is stored, and its scan has begun.
    for _ in range(2):
        assert (await site.step(since)).json() == {"read": "reading"}
    for _ in range(2):
        site.clock.now += timedelta(seconds=20)
        assert (await site.step(since)).json() == {"read": "reading"}

    await site.drive(since)

    assert (await site.finish(since)).json() == shown("schedule_read", **FIGURES)
    assert site.schedule_requests == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page", "outcome"),
    [
        (None, "schedule_read"),
        (FetchedPage(500, ""), "failed"),
        (FetchedPage(403, ""), "refused"),
    ],
)
@pytest.mark.parametrize("answer_lost", [False, True])
async def test_a_reader_that_cannot_end_the_read_is_asked_again(
    page, outcome, answer_lost
):
    site = ScheduleSite(page=page)
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.drive(since)
    working = site.namespace.worker.end_pre_live_rpc

    async def unreachable(request_json):
        if answer_lost:
            await working(request_json)
        raise ConnectionError

    site.namespace.worker.end_pre_live_rpc = unreachable
    site.clock.now += timedelta(seconds=15)
    assert (await site.finish(since)).json() == shown(
        "running", finished_at="2026-11-25T02:15:15+00:00", **FIGURES
    )
    # Nothing starts over a run that has not ended.
    assert (await site.start()).status_code == 409

    site.namespace.worker.end_pre_live_rpc = working
    site.clock.now += timedelta(seconds=55)
    assert (await site.shown())["last"] == shown(outcome, **FIGURES)
    assert await site.holds_no_read()
    # A refusal holds the next start back for the day, and nothing else does.
    again = (await site.start()).json()
    assert again["outcome"] == ("refused" if outcome == "refused" else "running")


@pytest.mark.asyncio
async def test_a_page_that_finished_late_is_timed_out_when_the_reader_is_asked_again():
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.drive(since)
    working = site.namespace.worker.end_pre_live_rpc

    async def unreachable(request_json):
        raise ConnectionError

    site.namespace.worker.end_pre_live_rpc = unreachable
    site.clock.now += timedelta(seconds=61)
    await site.finish(since)

    site.namespace.worker.end_pre_live_rpc = working
    site.clock.now += timedelta(seconds=9)
    assert (await site.shown())["last"] == shown("timed_out", **FIGURES)


@pytest.mark.asyncio
async def test_a_reader_from_before_this_call_is_not_asked_to_read():
    site = ScheduleSite()

    async def missing(request_json):
        raise AttributeError("end_pre_live_rpc")

    site.namespace.worker.end_pre_live_rpc = missing

    assert (await site.start()).status_code == 503
    assert (await site.shown())["last"] is None
    assert site.schedule_requests == 0


@pytest.mark.asyncio
async def test_a_fetch_still_out_when_the_read_ends_stores_nothing():
    release = asyncio.Event()
    site = ScheduleSite()

    async def held(request):
        response = await site.schedule(request)
        await release.wait()
        return response

    site.namespace.worker.fetcher = held
    since = (await site.start()).json()["schedule_read"]["since"]
    stepping = asyncio.create_task(site.step(since))
    while not site.schedule_requests:
        await asyncio.sleep(0.001)

    assert (await site.finish(since)).json()["outcome"] == "timed_out"
    release.set()
    await stepping

    # Nothing was stored to carry on from: a next step would have to ask again.
    asked = []

    async def refuse() -> bool:
        asked.append(True)
        return False

    reader = ReaderWorkerSchedule(site.namespace)
    assert await reader.advance("ntuh-main", "MED", refuse) == "done"
    assert asked == [True]
    assert await site.holds_no_read()


@pytest.mark.asyncio
async def test_a_step_that_starts_after_the_read_ended_does_not_fetch():
    """The page gave up on a step that had passed the check but not yet fetched."""
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    await site.finish(since)
    reader = ReaderWorkerSchedule(site.namespace)

    async def already_checked() -> bool:
        return True

    step = await reader.advance(
        "ntuh-main", "MED", already_checked, since, pre_live=True
    )

    assert step == "done"
    assert site.schedule_requests == 0


@pytest.mark.asyncio
async def test_every_step_of_the_read_logs_the_marker(capsys):
    site = ScheduleSite()
    capsys.readouterr()
    since = (await site.start()).json()["schedule_read"]["since"]
    steps = await site.drive(since)
    await site.finish(since)
    lines = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if MARKER in line
    ]
    events = [line["event"] for line in lines]
    assert events.count("pre_live_read_step") >= steps
    assert events[0] == "pre_live_read_started"
    assert events[-1] == "pre_live_read_ended"


@pytest.mark.parametrize("bad", [-1, "12", None, 10**9, True])
@pytest.mark.asyncio
async def test_figures_that_are_not_counts_are_refused(bad):
    site = ScheduleSite()
    since = (await site.start()).json()["schedule_read"]["since"]
    answer = await site.finish(since, median_ms=bad)
    assert answer.status_code == 400
    assert (await site.shown())["last"] == shown("running")
