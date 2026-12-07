"""A failed daily recheck is retried a bounded number of times a day (#343).

Fixture/mock evidence on a fake clock: a real `ClinicScheduleReader` over
in-memory SQLite, ticked as the scheduler ticks it, its alarms fired by hand.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from next_is_you.domain import MatchKind, MatchQuery
from next_is_you.ntuh_reader import FetchedPage
from reader_alarm_support import (
    CAPTURE_NOW as START,
    TAIPEI,
    capture_body,
    capture_match,
    streamed,
)
from reader_recheck_support import RecheckHarness
from ntuh_reader_support import FakeSource

MINUTE = timedelta(minutes=1)
# After the first try: 30 minutes later, then hourly, five retries in all.
DUE_MINUTES = [0, 30, 90, 150, 210, 270]


def _failing() -> FakeSource:
    return FakeSource(schedule=FetchedPage(500, ""))


def _cut_off() -> FakeSource:
    """A page that streams whole but fails the completeness check at the end."""
    return FakeSource(schedule=streamed(capture_body("oph")[:300_000]))


def _refusing() -> FakeSource:
    return FakeSource(schedule=FetchedPage(403, ""))


async def _tick_until(
    harness: RecheckHarness, end: datetime, queries: list[MatchQuery]
) -> list[datetime]:
    """Tick every draft each minute until `end`; when the hospital was asked."""
    asked: list[datetime] = []
    while harness.clock.now < end:
        at = harness.clock.now
        before = harness.page_requests()
        for query in queries:
            await harness.tick(query)
        await harness.fire_alarms()
        asked += [at] * (harness.page_requests() - before)
        harness.clock.now = at + MINUTE
    return asked


def _drafts() -> list[MatchQuery]:
    one = capture_match("oph")
    other = MatchQuery(
        "ntuh-main", "OPH", one.visit_date, one.session, "no-such/clinic/code"
    )
    return [one, other]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", [_failing, _cut_off, _refusing])
async def test_a_failing_page_is_asked_at_most_six_times_a_day(source) -> None:
    harness = RecheckHarness(source())
    end = START.replace(hour=23, minute=59)

    asked = await _tick_until(harness, end, _drafts())

    assert [round((at - START) / MINUTE) for at in asked] == DUE_MINUTES


@pytest.mark.asyncio
async def test_a_new_taipei_day_starts_with_a_fresh_count() -> None:
    harness = RecheckHarness(_failing())
    midnight = START.replace(hour=0, minute=0) + timedelta(days=1)
    harness.clock.now = midnight - timedelta(hours=6)
    assert len(await _tick_until(harness, midnight, _drafts())) == 6

    asked = await _tick_until(harness, midnight + timedelta(hours=6), _drafts())

    first = midnight.astimezone(TAIPEI)
    assert [round((at - first) / MINUTE) for at in asked] == DUE_MINUTES


@pytest.mark.asyncio
async def test_a_retry_late_in_the_day_does_not_hold_back_the_next_day() -> None:
    harness = RecheckHarness(_failing())
    midnight = START.replace(hour=0, minute=0) + timedelta(days=1)
    harness.clock.now = midnight - 10 * MINUTE

    asked = await _tick_until(harness, midnight + 2 * MINUTE, _drafts())

    assert asked == [midnight - 10 * MINUTE, midnight]


@pytest.mark.asyncio
async def test_a_successful_retry_ends_that_days_retries() -> None:
    harness = RecheckHarness(_failing())
    query = capture_match("oph")
    await _tick_until(harness, START + MINUTE, [query])
    harness.use(FakeSource(schedule=streamed(capture_body("oph"))))

    asked = await _tick_until(harness, START.replace(hour=23), [query])

    assert asked == [START + 30 * MINUTE]
    assert (await harness.tick(query)).kind is MatchKind.MATCHED


@pytest.mark.asyncio
async def test_the_count_outlives_the_object() -> None:
    harness = RecheckHarness(_failing())
    query = capture_match("oph")
    await _tick_until(harness, START + MINUTE, [query])

    # The runtime evicted the object: a new one over the same storage.
    harness.restart()

    assert await _tick_until(harness, START + 29 * MINUTE, [query]) == []


@pytest.mark.asyncio
async def test_a_restart_during_the_fetch_costs_no_second_request() -> None:
    harness = RecheckHarness(_failing())
    query = capture_match("oph")

    class Evicted(BaseException):
        pass

    async def dies(request: object) -> FetchedPage:
        harness.source.requests.append(request)  # the hospital was asked
        raise Evicted

    harness.worker.fetcher = dies
    await harness.tick(query)
    with pytest.raises(Evicted):
        await harness.fire_alarms()
    # The runtime runs the unfinished alarm again, on a new object.
    harness.restart()
    harness.storage.alarm = int(harness.clock.now.timestamp() * 1000)
    harness.clock.now += timedelta(minutes=1)
    await harness.fire_alarms()

    assert harness.page_requests() == 1


@pytest.mark.asyncio
async def test_a_read_that_would_ask_after_midnight_belongs_to_the_new_day() -> None:
    harness = RecheckHarness(_failing())
    midnight = START.replace(hour=0, minute=0) + timedelta(days=1)
    harness.clock.now = midnight - timedelta(milliseconds=500)
    query = capture_match("oph")

    # The tick is before midnight; its store step's alarm is after it.
    await harness.tick(query)
    await harness.fire_alarms()
    assert harness.page_requests() == 0

    harness.clock.now = midnight + MINUTE
    asked = await _tick_until(harness, midnight + timedelta(hours=23), [query])
    assert len(asked) == 6
