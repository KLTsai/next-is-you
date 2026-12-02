"""The one place that knows which hospitals exist and how to read each.

Adding a hospital is a module plus one entry here; no other part of the system
names a concrete hospital. `RegistryHospitalReader` is the single
`HospitalReader` the scheduler and Start are given: it looks up `scope.hospital`
and delegates to that hospital's reader. A hospital with no reader (none built
yet, or `UNSUPPORTED`) fails closed to an unavailable read, which the existing
Start and scheduler paths already handle.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Awaitable, Callable, Mapping

from next_is_you.domain import (
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    ClinicScope,
    HospitalId,
    SESSIONS_REFUSED_WHEN_UNLISTED,
    HospitalReader,
    MatchKind,
    MatchQuery,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
    RosterQuery,
    SourceCapability,
    SupportedDepartment,
)
from next_is_you.ntuh_reader import (
    HOSPITAL_ID as NTUH_MAIN_ID,
    Fetcher,
    NtuhProgressReader,
    clinic_room_label,
    forget_other_days as ntuh_forget_other_days,
)


# What a reader must offer to be FULL_SCHEDULE: the picker's roster and the
# draft check Start and the sweep use. Deriving from both means a reader that
# implements only one is never offered as full schedule.
_SCHEDULE_METHODS = ("list_clinics", "match_clinic")


@dataclass(frozen=True, slots=True)
class ReaderDeps:
    """Runtime dependencies a hospital reader is built from.

    `storage` is the Durable Object storage the reader keeps its transient
    per-clinic state in; `fetch` is the transport it reads its source through.
    The caller owns both, so transport and test doubles stay out of the registry.
    """

    storage: Any
    fetch: Fetcher


@dataclass(frozen=True, slots=True)
class HospitalEntry:
    """What the system knows about one hospital, independent of transport.

    `capability` is derived, never declared: no `reader_type` means
    unsupported; a reader type that can both list a clinic schedule and check
    a draft against it (`list_clinics` and `match_clinic`) means full schedule;
    otherwise current number only. It reads the type, so no reader is built and
    no transport is touched. Retiring a hospital keeps the entry and
    sets `reader_type` to `None`; reads then fail closed and the catalog shows
    it as unsupported.

    `official_link` is the fixed, server-owned, HTTPS-only progress page link
    (NIY-016); it is never taken from a caller. `build_reader` overrides how a
    reader is constructed; by default it is `reader_type(storage, fetch)`.
    """

    display_name: str
    reader_type: type | None
    official_link: str
    build_reader: Callable[[ReaderDeps], HospitalReader] | None = None
    # Departments the setup picker may offer; empty when none are supported yet.
    departments: tuple[SupportedDepartment, ...] = ()
    # Labels for the manual clinic-code parts, so the setup form can show a parse
    # preview without hard-coding any hospital's format. Empty = freeform.
    clinic_code_labels: tuple[str, ...] = ()
    # Drops the transient state the reader keeps for days other than the given
    # Taipei day. Called with the storage alone, so it runs while reading is off
    # or held and after the reader is retired. `None` when a reader keeps nothing.
    forget_other_days: Callable[[Any, date], Awaitable[None]] | None = None
    # How families call the hospital in a reminder (`台大`), and how its clinic code
    # reads as a room (`07診`). Both fall back to the full name and the raw code.
    short_name: str = ""
    room_label: Callable[[str], str | None] | None = None

    @property
    def capability(self) -> SourceCapability:
        if self.reader_type is None:
            return SourceCapability.UNSUPPORTED
        if all(
            callable(getattr(self.reader_type, name, None))
            for name in _SCHEDULE_METHODS
        ):
            return SourceCapability.FULL_SCHEDULE
        return SourceCapability.CURRENT_NUMBER_ONLY

    def make_reader(self, deps: ReaderDeps) -> HospitalReader | None:
        """Build this hospital's reader, or `None` when it has none."""
        if self.reader_type is None:
            return None
        if self.build_reader is not None:
            return self.build_reader(deps)
        return self.reader_type(deps.storage, deps.fetch)


HOSPITAL_REGISTRY: Mapping[HospitalId, HospitalEntry] = {
    NTUH_MAIN_ID: HospitalEntry(
        display_name="臺大醫院總院",
        reader_type=NtuhProgressReader,
        official_link=(
            "https://registration.ntuh.gov.tw/WebReg/WebReg/"
            "ClinicCurrentLightNo?vHospCode=T0"
        ),
        # Only ophthalmology is evidenced today (#180 adds more).
        departments=(SupportedDepartment("OPH", "眼科"),),
        clinic_code_labels=("診間", "醫師", "門診別"),
        forget_other_days=ntuh_forget_other_days,
        short_name="台大",
        room_label=clinic_room_label,
    ),
    # No reader until Issue #44 evidences a usable Shin Kong source; until then
    # it is offered to no one and reads fail closed.
    "shin-kong-taipei": HospitalEntry(
        display_name="新光醫院（台北）",
        reader_type=None,
        official_link="https://reg.skh.org.tw/",
    ),
}


async def forget_other_days(storage: Any, today: date) -> None:
    """Drop every hospital's transient reader state of any day but `today`."""
    for entry in HOSPITAL_REGISTRY.values():
        if entry.forget_other_days is not None:
            await entry.forget_other_days(storage, today)


class UnknownHospitalError(ValueError):
    """A hospital id that is not a key of the registry."""


def require_registered(hospital: str) -> HospitalId:
    """Return `hospital` when the registry knows it, else raise.

    Every path that accepts a hospital id from outside validates it here, so the
    registry stays the only authority on which ids exist.
    """
    if not isinstance(hospital, str) or hospital not in HOSPITAL_REGISTRY:
        raise UnknownHospitalError(hospital)
    return hospital


def capability_of(hospital: HospitalId) -> SourceCapability:
    """What a hospital's source exposes, defaulting to unsupported if unknown."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    return entry.capability if entry is not None else SourceCapability.UNSUPPORTED


def clinic_name(scope: ClinicScope) -> str:
    """The clinic as a reminder names it, for example `台大內科 07診`."""
    entry = HOSPITAL_REGISTRY.get(scope.hospital)
    if entry is None:
        return f"{scope.department_code} {scope.clinic_code}"
    department = next(
        (d.display_name for d in entry.departments if d.code == scope.department_code),
        scope.department_code,
    )
    room = entry.room_label(scope.clinic_code) if entry.room_label else None
    return f"{entry.short_name or entry.display_name}{department} {room or scope.clinic_code}"


def offers_department(hospital: HospitalId, department_code: str) -> bool:
    """Whether the registry declares `department_code` for `hospital`."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    return entry is not None and any(
        dept.code == department_code for dept in entry.departments
    )


class RegistryHospitalReader:
    """Dispatch each read to the reader registered for `scope.hospital`."""

    def __init__(self, deps: ReaderDeps) -> None:
        self._deps = deps
        self._readers: dict[HospitalId, HospitalReader] = {}

    async def observe(
        self, scope: ClinicScope, now: datetime
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused | None:
        reader = self._reader_for(scope.hospital)
        if reader is None:
            return ReadFailed("unavailable", "no_observation")
        if not offers_department(scope.hospital, scope.department_code):
            return ReadFailed("scope_mismatch", "scope_mismatch")
        return await reader.observe(scope, now)

    async def observe_for_start(
        self, scope: ClinicScope, now: datetime
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused | None:
        reader = self._reader_for(scope.hospital)
        if reader is None:
            return ReadFailed("unavailable", "no_observation")
        if not offers_department(scope.hospital, scope.department_code):
            return ReadFailed("scope_mismatch", "scope_mismatch")
        return await reader.observe_for_start(scope, now)

    async def list_clinics(self, query: RosterQuery, now: datetime) -> ClinicRoster:
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return ClinicRoster(False, (), "unsupported")
        if not offers_department(query.hospital, query.department_code):
            return ClinicRoster(False, (), "scope_mismatch")
        reader = self._reader_for(query.hospital)
        lister = getattr(reader, "list_clinics", None)
        if lister is None:
            return ClinicRoster(False, (), "no_observation")
        return await lister(query, now)

    async def match_clinic(self, query: MatchQuery, now: datetime) -> ClinicMatch:
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return ClinicMatch(MatchKind.NOT_APPLICABLE)
        if not offers_department(query.hospital, query.department_code):
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="scope_mismatch")
        reader = self._reader_for(query.hospital)
        matcher = getattr(reader, "match_clinic", None)
        if matcher is None:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
        return await matcher(query, now)

    async def offered_sessions(
        self, query: RosterQuery, now: datetime
    ) -> frozenset[ClinicSession] | None:
        """The sessions the hospital's published schedule lists, or `None`."""
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return None
        if not offers_department(query.hospital, query.department_code):
            return None
        lister = getattr(self._reader_for(query.hospital), "offered_sessions", None)
        return None if lister is None else await lister(query, now)

    async def session_offered(
        self, query: RosterQuery, session: ClinicSession, now: datetime
    ) -> bool | None:
        """Whether the hospital's published schedule lists `session` that day.

        Save, edit and Start ask this one question (#183); the picker lists the same schedule.
        `None` when the schedule cannot say, so nothing is refused on a guess.
        """
        if capability_of(query.hospital) is not SourceCapability.FULL_SCHEDULE:
            return None
        if session not in SESSIONS_REFUSED_WHEN_UNLISTED:
            return None
        sessions = await self.offered_sessions(query, now)
        return None if sessions is None else session in sessions

    def _reader_for(self, hospital: HospitalId) -> HospitalReader | None:
        cached = self._readers.get(hospital)
        if cached is not None:
            return cached
        entry = HOSPITAL_REGISTRY.get(hospital)
        if entry is None:
            return None
        reader = entry.make_reader(self._deps)
        if reader is None:
            return None
        self._readers[hospital] = reader
        return reader
