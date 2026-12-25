"""The one place the clinic schedule is read from (the schedule check module).

Every caller of a hospital's clinic schedule goes through here: Start (the
pre-flight check and the visit-day session check), the daily recheck and the
clinic picker. The module owns what a clinic match means, in
`SourceReadReason`'s vocabulary and with no reason of its own, so no caller
branches on a hospital or probes a reader for what it can do.

Before each read it asks the paused service module with the read's `ReadEntry`,
so a reading stop is one rule in one place and a held hospital gets no request.
A schedule page the source refused or redirected comes back from the reader as a
`SourceRefused`; the module records the reading stop from it, as it does for a
progress read, and answers the caller as an unavailable read (`access_denied`).

The reader behind it is the reader Worker client (ADR 0008), over a
`SCHEDULE_READER` binding. A deployed environment binds the reader Worker; a
local run and a test bind an in-process `ClinicScheduleReader`. No caller
reads a whole schedule page in one call (#418), so a green test never rests on
a path that production does not run. The reader keeps its complete read, which
Start reuses for 60 s, the picker for 4 hours of the same Taipei day (#371) and
the daily recheck for the day. When the read the picker drove fails or does not
finish, the picker answers from the stored read however old it is (#344), except
after a refusal and on the visit day.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from next_is_you.domain import (
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    HospitalId,
    MatchKind,
    MatchQuery,
    RosterQuery,
    SourceCapability,
    SourceRefused,
)
from next_is_you.hospital_registry import capability_of, offers_department
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStopReason,
    ReadSource,
)
from next_is_you.schedule_wire import PickerRead
from next_is_you.storage import TAIPEI

_REFUSED = "access_denied"


@runtime_checkable
class SteppedRecheck(Protocol):
    """A reader whose daily recheck never awaits a whole-page read (#369).

    It answers from a read of the same Taipei day, or answers `no_observation`
    and starts one when its retry schedule allows (`schedule_recheck`). The
    reader object's client is asked this way and no other.
    """

    async def recheck_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused: ...

    async def recheck_today(
        self,
        query: MatchQuery,
        now: datetime,
        since: datetime,
        started_at: datetime | None,
    ) -> ClinicMatch | SourceRefused:
        """The answer for today, from a schedule read fetched since `since`.

        A clinic not on the clinic schedule is asked of the live list too (#525).
        """
        ...

    async def recheck_roster(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | SourceRefused | None:
        """The day's clinics for a draft that names none (#150), or `None` for later."""
        ...


@runtime_checkable
class SteppedStart(Protocol):
    """A reader whose Start reads no schedule page: the organizer's page drives it (#368).

    It answers from a read fetched within 60 s, or `None` when it has none.
    """

    async def start_clinic(
        self, query: MatchQuery, now: datetime, after_read: bool
    ) -> ClinicMatch | SourceRefused | None: ...


@runtime_checkable
class SteppedPicker(Protocol):
    """A reader whose clinic picker reads no schedule page: the organizer's page drives it (#371).

    It answers from a complete read of the same Taipei day at most 4 hours
    old, or `None` when it has none. With `since`, when the read the page drove
    from then on did not come, a complete read of any age that lists the day's
    clinics answers (#344). A refusal is never replaced, and the visit day never
    falls back.
    """

    async def picker_read(
        self, query: RosterQuery, now: datetime, since: datetime | None
    ) -> PickerRead | None: ...


class SteppedReader(SteppedRecheck, SteppedStart, SteppedPicker, Protocol):
    """A reader that is asked only through page-driven steps, such as the reader object's client."""


class ScheduleReaders(Protocol):
    """Where the schedule check finds the adapter that reads a hospital's schedule."""

    def schedule_reader(self, hospital: HospitalId) -> SteppedReader | None: ...


@dataclass(frozen=True, slots=True)
class PickerAnswer:
    """What the picker shows, and when the read behind it was made, if it was stored."""

    roster: ClinicRoster
    sessions: frozenset[ClinicSession] | None
    fetched_at: datetime | None = None


class ScheduleCheck:
    def __init__(self, readers: ScheduleReaders, paused: PausedService) -> None:
        self._readers = readers
        self._paused = paused

    async def picker(
        self, query: RosterQuery, now: datetime, since: datetime | None = None
    ) -> PickerAnswer | None:
        """The picker's roster and sessions, or `None` when a page has to read first (#371).

        `since` is when a page that asks again began the read it drove.
        """
        reader = self._reader(query)
        if reader is None:
            return PickerAnswer(self._no_reader_roster(query), None)
        source = ReadSource(query.hospital, query.department_code, None)

        result = await self._paused.read_source(
            ReadEntry.CLINIC_PICKER,
            source,
            _day(now),
            lambda: reader.picker_read(query, now, since),
        )
        if isinstance(result, SourceRefused):
            return PickerAnswer(ClinicRoster(False, (), _REFUSED), None)
        if result is None:
            return None
        roster, sessions = result.roster, result.sessions
        if isinstance(roster, SourceRefused) or isinstance(sessions, SourceRefused):
            # The reading stop is recorded as for any refused read. On the visit
            # day the roster is the live light table, so the schedule page can
            # refuse the sessions alone.
            await self._paused.stop_reading(
                source, _day(now), ReadingStopReason.ACCESS_DENIED
            )
        if isinstance(roster, SourceRefused):
            return PickerAnswer(ClinicRoster(False, (), _REFUSED), None)
        if isinstance(sessions, SourceRefused):
            sessions = None
        return PickerAnswer(roster, sessions, result.fetched_at)

    async def match_clinic(
        self, query: MatchQuery, now: datetime, entry: ReadEntry
    ) -> ClinicMatch:
        """Whether a stored draft is on the clinic schedule, for the daily recheck.

        Start asks `start_clinic`: its read is driven by the organizer's page.
        """
        assert entry is ReadEntry.DAILY_RECHECK

        def read(reader: SteppedReader) -> Awaitable[ClinicMatch | SourceRefused]:
            return reader.recheck_clinic(query, now)

        result = await self._match(query, now, entry, read)
        assert result is not None  # only a Start can be told to wait for a read
        return result

    async def match_today(
        self,
        query: MatchQuery,
        now: datetime,
        since: datetime,
        started_at: datetime | None,
    ) -> ClinicMatch:
        """Whether a running visit's clinic still runs today (#484).

        Answered by the schedule rows of a read fetched since `since`, and by
        the live list for a clinic not on them (#525); until they can say, it is
        `no_observation`. `started_at` is when the visit was last started.
        """

        def read(reader: SteppedReader) -> Awaitable[ClinicMatch | SourceRefused]:
            return reader.recheck_today(query, now, since, started_at)

        result = await self._match(query, now, ReadEntry.DAILY_RECHECK, read)
        assert result is not None
        return result

    async def recheck_roster(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | None:
        """The clinics the daily recheck can offer a draft that names none (#150).

        `None` when there is nothing to answer from yet.
        """
        reader = self._reader(query)
        if reader is None:
            return self._no_reader_roster(query)
        source = ReadSource(query.hospital, query.department_code, None)
        result = await self._paused.read_source(
            ReadEntry.DAILY_RECHECK,
            source,
            _day(now),
            lambda: reader.recheck_roster(query, now),
        )
        if isinstance(result, SourceRefused):
            return ClinicRoster(False, (), _REFUSED)
        return result

    async def start_clinic(
        self, query: MatchQuery, now: datetime, after_read: bool
    ) -> ClinicMatch | None:
        """Start's match, or `None` when the schedule page has to be read first."""

        def read(
            reader: SteppedReader,
        ) -> Awaitable[ClinicMatch | SourceRefused | None]:
            return reader.start_clinic(query, now, after_read)

        return await self._match(query, now, ReadEntry.START_SCHEDULE, read)

    async def _match(
        self,
        query: MatchQuery,
        now: datetime,
        entry: ReadEntry,
        read: Callable[
            [SteppedReader],
            Awaitable[ClinicMatch | SourceRefused | None],
        ],
    ) -> ClinicMatch | None:
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return ClinicMatch(MatchKind.NOT_APPLICABLE)
        if not offers_department(query.hospital, query.department_code):
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="scope_mismatch")
        reader = self._readers.schedule_reader(query.hospital)
        if reader is None:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
        source = ReadSource(query.hospital, query.department_code, query.session)
        result = await self._paused.read_source(
            entry, source, _day(now), lambda: read(reader)
        )
        if isinstance(result, SourceRefused):
            return ClinicMatch(MatchKind.UNAVAILABLE, reason=_REFUSED)
        return result

    def _reader(self, query: RosterQuery) -> SteppedReader | None:
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return None
        if not offers_department(query.hospital, query.department_code):
            return None
        return self._readers.schedule_reader(query.hospital)

    def _no_reader_roster(self, query: RosterQuery) -> ClinicRoster:
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return ClinicRoster(False, (), "unsupported")
        if not offers_department(query.hospital, query.department_code):
            return ClinicRoster(False, (), "scope_mismatch")
        return ClinicRoster(False, (), "no_observation")


def _day(now: datetime) -> date:
    return now.astimezone(TAIPEI).date()
