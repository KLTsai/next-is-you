"""The schedule check module: the one owner of every clinic schedule read (#339).

Fixture/mock evidence. The check reads through a real `ClinicScheduleReader`
bound as `SCHEDULE_READER`, in the steps a deployed environment takes, over a
scripted source; no test reaches a hospital (#418).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
    RosterQuery,
)
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStopReason,
    ReadSource,
)
from next_is_you.schedule_check import PickerAnswer, ScheduleCheck
from next_is_you.schedule_reader_client import ReaderWorkerReaders, ReaderWorkerSchedule
from ntuh_reader_support import (
    CLINIC,
    DAY,
    SCHEDULE_FIXTURE,
    SCHEDULE_FIRST_VISIT,
    FakeSource,
    taipei,
)
from ntuh_reads import schedule
from reader_alarm_support import CAPTURE_NOW, FakeClock, fire_alarms
from send_gate_support import LocalDurableStorage, a_paused_service
from stepped_start_support import ReaderNamespace

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

FUTURE_CLINIC = "03/合成醫師甲/角膜"


async def _may_read() -> bool:
    return True


class Harness:
    """The schedule check over a real reader object, asked as each caller asks it."""

    def __init__(self, source: FakeSource, paused: PausedService | None = None) -> None:
        self.source = source
        self.namespace = ReaderNamespace(source, FakeClock(CAPTURE_NOW))
        self.clock: FakeClock = self.namespace.worker.clock
        self.paused = paused or a_paused_service()
        self.check = ScheduleCheck(ReaderWorkerReaders(self.namespace), self.paused)
        self._client = ReaderWorkerSchedule(self.namespace)

    async def _step(self, query: RosterQuery | MatchQuery, at: datetime, picker: bool):
        for _ in range(200):
            step = await self._client.advance(
                query.hospital,
                query.department_code,
                _may_read,
                at.isoformat(),
                picker,
            )
            if step == "done":
                return
        raise AssertionError("the read does not end")

    async def start(self, query: MatchQuery, at: datetime) -> ClinicMatch:
        """Start as the organizer's page drives it: ask, step the read, ask again."""
        self.clock.now = at
        match = await self.check.start_clinic(query, at, after_read=False)
        if match is None:
            await self._step(query, at, picker=False)
            match = await self.check.start_clinic(query, at, after_read=True)
        assert match is not None
        return match

    async def pick(self, query: RosterQuery, at: datetime) -> PickerAnswer:
        """The picker as the page drives it."""
        self.clock.now = at
        answer = await self.check.picker(query, at)
        if answer is None:
            await self._step(query, at, picker=True)
            answer = await self.check.picker(query, at, after_read=True)
        assert answer is not None
        return answer

    async def recheck(self, query: MatchQuery, at: datetime) -> ClinicMatch:
        """The daily recheck: a tick starts the read, the object's alarm steps it, a later tick answers."""
        self.clock.now = at
        await self.check.match_clinic(query, at, ReadEntry.DAILY_RECHECK)
        worker = self.namespace.worker
        await fire_alarms(worker, worker.ctx.storage, self.clock)
        return await self.check.match_clinic(
            query, self.clock.now, ReadEntry.DAILY_RECHECK
        )


def _holding(*entries: ReadEntry) -> PausedService:
    """The real paused service, told to hold these entries as #179 will."""
    return PausedService(
        LocalDurableStorage(),
        {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"},
        held=frozenset(entries),
    )


def _schedule_requests(source: FakeSource) -> list:
    return [r for r in source.requests if r.url.startswith(SCHEDULE_PATH)]


def _match(session: ClinicSession, day: date, code: str = FUTURE_CLINIC) -> MatchQuery:
    return MatchQuery("ntuh-main", "OPH", day, session, code)


def _roster(day: date) -> RosterQuery:
    return RosterQuery("ntuh-main", "OPH", day)


# The day before the schedule fixture starts, on the capture's clock.
NOW = CAPTURE_NOW.replace(month=11, day=9)

# A page the source refused, and a page that read as a refusal.
TRANSPORT_REFUSALS = {
    "401": FetchedPage(401, ""),
    "403": FetchedPage(403, ""),
    "451": FetchedPage(451, ""),
    "redirect": FetchedPage(302, ""),
}
REFUSED_PAGES = TRANSPORT_REFUSALS | {
    "challenge": schedule(status="challenge"),
    "denied": schedule(status="denied"),
}


async def _a_reading_stop_is_recorded(paused: PausedService) -> bool:
    source = ReadSource("ntuh-main", "OPH", ClinicSession.MORNING)
    stop = await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, NOW.date())
    return stop is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("page", REFUSED_PAGES.values(), ids=REFUSED_PAGES.keys())
async def test_a_refused_schedule_page_is_reported_to_start_and_records_a_reading_stop(
    page,
) -> None:
    harness = Harness(FakeSource(schedule=page))

    match = await harness.start(
        _match(ClinicSession.MORNING, SCHEDULE_FIRST_VISIT), NOW
    )

    assert match.kind is MatchKind.UNAVAILABLE and match.reason == "access_denied"
    assert await _a_reading_stop_is_recorded(harness.paused)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "page", TRANSPORT_REFUSALS.values(), ids=TRANSPORT_REFUSALS.keys()
)
async def test_a_refused_schedule_page_is_reported_to_the_recheck_and_records_a_reading_stop(
    page,
) -> None:
    harness = Harness(FakeSource(schedule=page))

    match = await harness.recheck(
        _match(ClinicSession.MORNING, SCHEDULE_FIRST_VISIT), NOW
    )

    assert match.kind is MatchKind.UNAVAILABLE and match.reason == "access_denied"
    assert await _a_reading_stop_is_recorded(harness.paused)


@pytest.mark.asyncio
async def test_a_refusal_of_the_picker_read_records_a_stop_and_stops_the_next_read() -> (
    None
):
    source = FakeSource(schedule=FetchedPage(403, ""))
    harness = Harness(source, _holding(ReadEntry.CLINIC_PICKER))

    first = (await harness.pick(_roster(SCHEDULE_FIRST_VISIT), NOW)).roster
    again = (await harness.pick(_roster(SCHEDULE_FIRST_VISIT), NOW)).roster

    assert not first.available and first.reason == "access_denied"
    assert not again.available and again.reason == "access_denied"
    assert len(_schedule_requests(source)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entry",
    [
        ReadEntry.CLINIC_PICKER,
        ReadEntry.START_SCHEDULE,
        ReadEntry.DAILY_RECHECK,
    ],
)
async def test_a_held_entry_gets_no_schedule_request_and_asks_with_its_own_entry(
    entry: ReadEntry,
) -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    paused = _holding(entry)
    # Only this entry is held, so the read is stopped only if the module asks
    # the paused service with this very entry.
    day = SCHEDULE_FIRST_VISIT
    # The module holds only what it is told to hold: record the stop for the
    # source the entry reads, which is how #179 will hold these entries.
    source_of = {
        ReadEntry.CLINIC_PICKER: ReadSource("ntuh-main", "OPH", None),
        ReadEntry.START_SCHEDULE: ReadSource("ntuh-main", "OPH", ClinicSession.MORNING),
        ReadEntry.DAILY_RECHECK: ReadSource("ntuh-main", "OPH", ClinicSession.MORNING),
    }[entry]
    await paused.stop_reading(source_of, NOW.date(), ReadingStopReason.ACCESS_DENIED)
    harness = Harness(source, paused)

    if entry is ReadEntry.CLINIC_PICKER:
        answer = await harness.check.picker(_roster(day), NOW)
        assert answer is not None and answer.roster.reason == "access_denied"
    elif entry is ReadEntry.START_SCHEDULE:
        await harness.check.start_clinic(
            _match(ClinicSession.MORNING, day), NOW, after_read=False
        )
    else:
        await harness.check.match_clinic(_match(ClinicSession.MORNING, day), NOW, entry)

    assert source.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [ClinicSession.MORNING, ClinicSession.AFTERNOON])
async def test_a_visit_day_start_for_a_morning_or_afternoon_session_reads_no_schedule(
    session: ClinicSession,
) -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    harness = Harness(source)

    # Answered at once, with no read for the page to step.
    match = await harness.check.start_clinic(
        _match(session, DAY, CLINIC), taipei(14, 0), after_read=False
    )

    assert match is not None
    assert _schedule_requests(source) == []
    assert source.requests  # the visit day's own cards were still read


@pytest.mark.asyncio
async def test_a_visit_day_start_for_an_evening_session_still_reads_the_schedule() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    harness = Harness(source)

    await harness.start(_match(ClinicSession.EVENING, DAY, CLINIC), taipei(14, 0))

    assert len(_schedule_requests(source)) == 1


@pytest.mark.asyncio
async def test_start_reuses_a_read_completed_within_a_minute_and_reads_again_after() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    harness = Harness(source)
    query = _match(ClinicSession.MORNING, SCHEDULE_FIRST_VISIT)

    await harness.start(query, NOW)
    await harness.start(query, NOW + timedelta(seconds=59))
    assert len(_schedule_requests(source)) == 1

    await harness.start(query, NOW + timedelta(seconds=61))
    assert len(_schedule_requests(source)) == 2
