"""The schedule check module: the one owner of every clinic schedule read (#339).

Fixture/mock evidence. Tests reach the NTUH parser through the in-process
adapter and a scripted source, never through a hospital.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from next_is_you.domain import (
    ClinicSession,
    MatchKind,
    MatchQuery,
    RosterQuery,
)
from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage, NtuhProgressReader
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStopReason,
    ReadSource,
)
from next_is_you.schedule_check import ScheduleCheck
from ntuh_reader_support import (
    CLINIC,
    DAY,
    SCHEDULE_FIXTURE,
    SCHEDULE_FIRST_VISIT,
    FakeSource,
    taipei,
)
from ntuh_reads import schedule
from send_gate_support import LocalDurableStorage, a_paused_service

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

FUTURE_CLINIC = "03/合成醫師甲/角膜"


class _Readers:
    def __init__(self, reader: NtuhProgressReader) -> None:
        self._reader = reader

    def schedule_reader(self, hospital: str) -> NtuhProgressReader:
        return self._reader


class _HoldingPausedService(PausedService):
    """A paused service that records each question and holds the entries it is given."""

    def __init__(self, held: frozenset[ReadEntry] = frozenset()) -> None:
        super().__init__(
            LocalDurableStorage(),
            {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"},
        )
        self.held = held
        self.asked: list[ReadEntry] = []

    async def reading_stop(self, entry, source, day):
        self.asked.append(entry)
        if entry in self.held:
            return await super().reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, day)
        return None


def _check(source: FakeSource, paused: PausedService | None = None) -> ScheduleCheck:
    reader = NtuhProgressReader(LocalDurableStorage(), source)
    return ScheduleCheck(_Readers(reader), paused or a_paused_service())


def _schedule_requests(source: FakeSource) -> list:
    return [r for r in source.requests if r.url.startswith(SCHEDULE_PATH)]


def _match(session: ClinicSession, day: date, code: str = FUTURE_CLINIC) -> MatchQuery:
    return MatchQuery("ntuh-main", "OPH", day, session, code)


def _roster(day: date) -> RosterQuery:
    return RosterQuery("ntuh-main", "OPH", day)


# The day before the schedule fixture starts.
NOW = taipei(14, 0).replace(month=11, day=9)

REFUSED_PAGES = {
    "401": FetchedPage(401, ""),
    "403": FetchedPage(403, ""),
    "451": FetchedPage(451, ""),
    "redirect": FetchedPage(302, ""),
    "challenge": schedule(status="challenge"),
    "denied": schedule(status="denied"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("page", REFUSED_PAGES.values(), ids=REFUSED_PAGES.keys())
async def test_a_refused_schedule_page_is_reported_and_records_a_reading_stop(
    page,
) -> None:
    paused = a_paused_service()
    check = _check(FakeSource(schedule=page), paused)

    match = await check.match_clinic(
        _match(ClinicSession.MORNING, SCHEDULE_FIRST_VISIT),
        NOW,
        ReadEntry.DAILY_RECHECK,
    )

    assert match.kind is MatchKind.UNAVAILABLE and match.reason == "access_denied"
    source = ReadSource("ntuh-main", "OPH", ClinicSession.MORNING)
    stop = await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, NOW.date())
    assert stop is not None


@pytest.mark.asyncio
async def test_a_refusal_of_the_picker_read_records_a_stop_and_stops_the_next_read() -> (
    None
):
    source = FakeSource(schedule=FetchedPage(403, ""))
    paused = _HoldingPausedService(held=frozenset({ReadEntry.CLINIC_PICKER}))
    check = _check(source, paused)

    first = await check.list_clinics(_roster(SCHEDULE_FIRST_VISIT), NOW)
    again = await check.list_clinics(_roster(SCHEDULE_FIRST_VISIT), NOW)

    assert not first.available and first.reason == "access_denied"
    assert not again.available and again.reason == "access_denied"
    assert len(_schedule_requests(source)) == 1


@pytest.mark.asyncio
async def test_a_refused_session_check_says_nothing_and_records_a_stop() -> None:
    paused = a_paused_service()
    check = _check(FakeSource(schedule=FetchedPage(403, "")), paused)

    offered = await check.session_offered(
        _roster(SCHEDULE_FIRST_VISIT), ClinicSession.EVENING, NOW
    )

    assert offered is None
    source = ReadSource("ntuh-main", "OPH", ClinicSession.EVENING)
    assert await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, NOW.date())


@pytest.mark.asyncio
async def test_each_schedule_read_asks_the_paused_service_with_its_own_entry() -> None:
    paused = _HoldingPausedService()
    check = _check(FakeSource(schedule=SCHEDULE_FIXTURE), paused)
    day = SCHEDULE_FIRST_VISIT

    await check.list_clinics(_roster(day), NOW)
    await check.session_offered(_roster(day), ClinicSession.EVENING, NOW)
    await check.match_clinic(
        _match(ClinicSession.MORNING, day), NOW, ReadEntry.START_SCHEDULE
    )
    await check.match_clinic(
        _match(ClinicSession.MORNING, day), NOW, ReadEntry.DAILY_RECHECK
    )

    assert paused.asked == [
        ReadEntry.CLINIC_PICKER,
        ReadEntry.SESSION_CHECK,
        ReadEntry.START_SCHEDULE,
        ReadEntry.DAILY_RECHECK,
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entry",
    [
        ReadEntry.CLINIC_PICKER,
        ReadEntry.SESSION_CHECK,
        ReadEntry.START_SCHEDULE,
        ReadEntry.DAILY_RECHECK,
    ],
)
async def test_a_paused_hospital_gets_no_schedule_request(entry: ReadEntry) -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    paused = _HoldingPausedService(held=frozenset({entry}))
    day = SCHEDULE_FIRST_VISIT
    # The module holds only what it is told to hold: record the stop for the
    # source the entry reads, which is how #179 will hold these entries.
    source_of = {
        ReadEntry.CLINIC_PICKER: ReadSource("ntuh-main", "OPH", None),
        ReadEntry.SESSION_CHECK: ReadSource("ntuh-main", "OPH", ClinicSession.EVENING),
        ReadEntry.START_SCHEDULE: ReadSource("ntuh-main", "OPH", ClinicSession.MORNING),
        ReadEntry.DAILY_RECHECK: ReadSource("ntuh-main", "OPH", ClinicSession.MORNING),
    }[entry]
    await paused.stop_reading(source_of, NOW.date(), ReadingStopReason.ACCESS_DENIED)
    check = _check(source, paused)

    if entry is ReadEntry.CLINIC_PICKER:
        await check.list_clinics(_roster(day), NOW)
    elif entry is ReadEntry.SESSION_CHECK:
        await check.session_offered(_roster(day), ClinicSession.EVENING, NOW)
    else:
        await check.match_clinic(_match(ClinicSession.MORNING, day), NOW, entry)

    assert source.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [ClinicSession.MORNING, ClinicSession.AFTERNOON])
async def test_a_visit_day_start_for_a_morning_or_afternoon_session_reads_no_schedule(
    session: ClinicSession,
) -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    check = _check(source)

    await check.match_clinic(
        _match(session, DAY, CLINIC), taipei(14, 0), ReadEntry.START_SCHEDULE
    )

    assert _schedule_requests(source) == []
    assert source.requests  # the visit day's own cards were still read


@pytest.mark.asyncio
async def test_a_visit_day_start_for_an_evening_session_still_reads_the_schedule() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    check = _check(source)

    await check.match_clinic(
        _match(ClinicSession.EVENING, DAY, CLINIC),
        taipei(14, 0),
        ReadEntry.START_SCHEDULE,
    )

    assert len(_schedule_requests(source)) == 1


@pytest.mark.asyncio
async def test_start_reuses_a_read_completed_within_a_minute_and_reads_again_after() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    check = _check(source)
    day = SCHEDULE_FIRST_VISIT
    query = _match(ClinicSession.MORNING, day)

    await check.match_clinic(query, NOW, ReadEntry.DAILY_RECHECK)
    await check.match_clinic(
        query, NOW + timedelta(seconds=59), ReadEntry.START_SCHEDULE
    )
    assert len(_schedule_requests(source)) == 1

    await check.match_clinic(
        query, NOW + timedelta(seconds=61), ReadEntry.START_SCHEDULE
    )
    assert len(_schedule_requests(source)) == 2
