"""The one place the clinic schedule is read from (the schedule check module).

Every caller of a hospital's clinic schedule goes through here: Start (the
pre-flight check and the visit-day session check), the daily recheck, the
clinic picker, and the session check of save and edit. The module owns what a
clinic match means, in `SourceReadReason`'s vocabulary and with no reason of its
own, so no caller branches on a hospital or probes a reader for what it can do.

Before each read it asks the paused service module with the read's `ReadEntry`,
so a reading stop is one rule in one place and a held hospital gets no request.
A schedule page the source refused or redirected comes back from the reader as a
`SourceRefused`; the module records the reading stop from it, as it does for a
progress read, and answers the caller as an unavailable read (`access_denied`).

The reader behind it is an adapter (ADR 0008): today the in-process one, the
parser itself, and later the reader Worker client. The adapter keeps the last
complete read of a day's schedule for 60 s, which is what lets Start reuse a
read the sweep or the picker just made and nothing older.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol, runtime_checkable

from next_is_you.domain import (
    SESSIONS_REFUSED_WHEN_UNLISTED,
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    HospitalId,
    MatchKind,
    MatchQuery,
    RosterQuery,
    ScheduleReader,
    SourceCapability,
    SourceRefused,
)
from next_is_you.hospital_registry import capability_of, offers_department
from next_is_you.paused_service import PausedService, ReadEntry, ReadSource
from next_is_you.storage import TAIPEI

_REFUSED = "access_denied"
_MATCH_ENTRIES = frozenset((ReadEntry.START_SCHEDULE, ReadEntry.DAILY_RECHECK))


class ScheduleReaders(Protocol):
    """Where the schedule check finds the adapter that reads a hospital's schedule."""

    def schedule_reader(self, hospital: HospitalId) -> ScheduleReader | None: ...


@runtime_checkable
class SteppedRecheck(Protocol):
    """A reader whose daily recheck never awaits a whole-page read (#369).

    It answers from a read of the same Taipei day, or answers `no_observation`
    and starts one when its retry schedule allows (`schedule_recheck`). The
    in-process reader has no steps and is asked through `match_clinic` as before.
    """

    async def recheck_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused: ...


class ScheduleCheck:
    def __init__(self, readers: ScheduleReaders, paused: PausedService) -> None:
        self._readers = readers
        self._paused = paused

    async def list_clinics(self, query: RosterQuery, now: datetime) -> ClinicRoster:
        """The department's clinics for the picker, or why there are none."""
        reader = self._reader(query)
        if reader is None:
            return self._no_reader_roster(query)
        source = ReadSource(query.hospital, query.department_code, None)
        result = await self._paused.read_schedule(
            ReadEntry.CLINIC_PICKER,
            source,
            _day(now),
            lambda: reader.list_clinics(query, now),
        )
        if isinstance(result, SourceRefused):
            return ClinicRoster(False, (), _REFUSED)
        return result

    async def offered_sessions(
        self, query: RosterQuery, now: datetime
    ) -> frozenset[ClinicSession] | None:
        """The sessions the published schedule lists for the picker, or `None`."""
        return await self._offered(query, None, ReadEntry.CLINIC_PICKER, now)

    async def session_offered(
        self, query: RosterQuery, session: ClinicSession, now: datetime
    ) -> bool | None:
        """Whether the published schedule lists `session` that day.

        Save and edit ask this (#183); Start asks the same schedule through
        `match_clinic`. `None` when the schedule cannot say, so nothing is
        refused on a guess.
        """
        if session not in SESSIONS_REFUSED_WHEN_UNLISTED:
            return None
        sessions = await self._offered(query, session, ReadEntry.SESSION_CHECK, now)
        return None if sessions is None else session in sessions

    async def match_clinic(
        self, query: MatchQuery, now: datetime, entry: ReadEntry
    ) -> ClinicMatch:
        """Whether a stored draft is on the clinic schedule, for Start or the recheck."""
        assert entry in _MATCH_ENTRIES
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return ClinicMatch(MatchKind.NOT_APPLICABLE)
        if not offers_department(query.hospital, query.department_code):
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="scope_mismatch")
        reader = self._readers.schedule_reader(query.hospital)
        if reader is None:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
        source = ReadSource(query.hospital, query.department_code, query.session)
        if entry is ReadEntry.DAILY_RECHECK and isinstance(reader, SteppedRecheck):
            stepped: SteppedRecheck = reader
            read = lambda: stepped.recheck_clinic(query, now)  # noqa: E731
        else:
            read = lambda: reader.match_clinic(query, now)  # noqa: E731
        result = await self._paused.read_schedule(entry, source, _day(now), read)
        if isinstance(result, SourceRefused):
            return ClinicMatch(MatchKind.UNAVAILABLE, reason=_REFUSED)
        return result

    async def _offered(
        self,
        query: RosterQuery,
        session: ClinicSession | None,
        entry: ReadEntry,
        now: datetime,
    ) -> frozenset[ClinicSession] | None:
        reader = self._reader(query)
        if reader is None:
            return None
        source = ReadSource(query.hospital, query.department_code, session)
        result = await self._paused.read_schedule(
            entry, source, _day(now), lambda: reader.offered_sessions(query, now)
        )
        return None if isinstance(result, SourceRefused) else result

    def _reader(self, query: RosterQuery) -> ScheduleReader | None:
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
