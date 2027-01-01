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
from typing import Any, Awaitable, Callable, Mapping, Protocol, runtime_checkable

from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
    HospitalId,
    HospitalReader,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
    SourceCapability,
    SupportedDepartment,
)
from next_is_you.ntuh_reader import (
    HOSPITAL_ID as NTUH_MAIN_ID,
    Fetcher,
    NtuhProgressReader,
    clinic_doctor,
    clinic_picker_name,
    clinic_room_label,
    forget_other_days as ntuh_forget_other_days,
    forget_reads as ntuh_forget_reads,
    published_start as ntuh_published_start,
)
from next_is_you.refusal_catalog import PreLiveReadOutcome
from next_is_you.storage import TAIPEI


@runtime_checkable
class PreLiveDetailReader(Protocol):
    """A hospital reader that can also run the pre-live detail page read (#426)."""

    async def read_first_linked_detail(
        self, department_code: str, session: ClinicSession
    ) -> PreLiveReadOutcome | SourceRefused: ...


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

    `capability` follows what the entry names, so no reader is built and no
    transport is touched: no `reader_type` means unsupported; a
    `schedule_reader_type` (a `ScheduleReader`, ADR 0002 and 0008) means full
    schedule; otherwise current number only. Retiring a hospital keeps the entry
    and sets `reader_type` to `None`; reads then fail closed and the catalog
    shows it as unsupported.

    `official_link` is the fixed, server-owned, HTTPS-only progress page link
    (NIY-016); it is never taken from a caller. `build_reader` overrides how a
    reader is constructed; by default it is `reader_type(storage, fetch)`.
    """

    display_name: str
    reader_type: type | None
    official_link: str
    # The type that reads this hospital's clinic schedule. When the progress
    # reader is that type, one instance serves both.
    schedule_reader_type: type | None = None
    build_reader: Callable[[ReaderDeps], HospitalReader] | None = None
    # Departments the setup picker may offer; empty when none are supported yet.
    departments: tuple[SupportedDepartment, ...] = ()
    # Departments only the pre-live read may also read, to measure a page before
    # it is offered (#426).
    pre_live_departments: tuple[SupportedDepartment, ...] = ()
    # Labels for the manual clinic-code parts, so the setup form can show a parse
    # preview without hard-coding any hospital's format. Empty = freeform.
    clinic_code_labels: tuple[str, ...] = ()
    # Drops the transient state the reader keeps for days other than the given
    # Taipei day. Called with the storage alone, so it runs while reading is off
    # or held and after the reader is retired. `None` when a reader keeps nothing.
    forget_other_days: Callable[[Any, date], Awaitable[None]] | None = None
    # Drops what the reader's last reads said, so the read after a cleared
    # reading stop asks the hospital. `None` when a reader keeps nothing.
    forget_reads: Callable[[Any], Awaitable[None]] | None = None
    # How families call the hospital in a reminder (`台大`), and how its clinic code
    # reads as a room (`07診`). Both fall back to the full name and the raw code.
    short_name: str = ""
    room_label: Callable[[str], str | None] | None = None
    # How the organizer's page names a clinic code, as the clinic picker did; a
    # code it cannot split is shown as stored.
    picker_name: Callable[[str], str | None] | None = None
    # The reader's parse of a clinic code, without any request: the doctor the
    # code names, or `None` when it cannot be read. `None` here means freeform
    # codes, which are never refused.
    clinic_doctor: Callable[[str], str | None] | None = None
    # When a session is published to start, which gates the unavailable message.
    published_start: Callable[[ClinicScope], datetime] | None = None

    @property
    def capability(self) -> SourceCapability:
        if self.reader_type is None:
            return SourceCapability.UNSUPPORTED
        if self.schedule_reader_type is not None:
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
        schedule_reader_type=NtuhProgressReader,
        official_link=(
            "https://registration.ntuh.gov.tw/WebReg/WebReg/"
            "ClinicCurrentLightNo?vHospCode=T0"
        ),
        # Only ophthalmology is evidenced today (#180 adds more).
        departments=(SupportedDepartment("OPH", "眼科"),),
        # The heaviest list, measured before #180 can offer it.
        pre_live_departments=(SupportedDepartment("MED", "內科"),),
        clinic_code_labels=("診間", "醫師", "門診別"),
        forget_other_days=ntuh_forget_other_days,
        forget_reads=ntuh_forget_reads,
        short_name="台大",
        room_label=clinic_room_label,
        picker_name=clinic_picker_name,
        clinic_doctor=clinic_doctor,
        published_start=ntuh_published_start,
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


def has_schedule_reader(hospital: HospitalId) -> bool:
    """Whether the registry gives `hospital` a clinic schedule reader (ADR 0008)."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    return entry is not None and entry.schedule_reader_type is not None


def clinic_name(scope: ClinicScope) -> str:
    """The clinic as a reminder names it, for example `台大內科 07診`."""
    place, room = clinic_name_parts(
        scope.hospital, scope.department_code, scope.clinic_code
    )
    return f"{place} {room}"


def department_name(hospital: HospitalId, department_code: str) -> str:
    """The department as the organizer reads it, `眼科`."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    departments = (
        () if entry is None else entry.departments + entry.pre_live_departments
    )
    return next(
        (d.display_name for d in departments if d.code == department_code),
        department_code,
    )


def clinic_name_parts(
    hospital: HospitalId, department_code: str, clinic_code: str | None
) -> tuple[str, str | None]:
    """The hospital and department, `台大內科`, and the room, `07診`.

    The room is None while the clinic is still to be chosen.
    """
    entry = HOSPITAL_REGISTRY.get(hospital)
    if entry is None:
        return department_code, clinic_code
    department = next(
        (d.display_name for d in entry.departments if d.code == department_code),
        department_code,
    )
    room = clinic_code
    if clinic_code is not None and entry.room_label:
        room = entry.room_label(clinic_code) or clinic_code
    return f"{entry.short_name or entry.display_name}{department}", room


def picker_clinic_name(hospital: HospitalId, clinic_code: str) -> str:
    """The clinic as the organizer's page names it, the session aside."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    name = entry.picker_name(clinic_code) if entry and entry.picker_name else None
    return name or clinic_code


def published_start_of(scope: ClinicScope) -> datetime | None:
    """When the session is published to start, or `None` for a hospital that names none."""
    entry = HOSPITAL_REGISTRY.get(scope.hospital)
    if entry is None or entry.published_start is None:
        return None
    return entry.published_start(scope)


def is_after_published_start(scope: ClinicScope, now: datetime) -> bool:
    """Whether the session's published start has passed at `now`.

    A hospital that names no start is past it from the visit day on.
    """
    entry = HOSPITAL_REGISTRY.get(scope.hospital)
    if entry is None or entry.published_start is None:
        return now.astimezone(TAIPEI).date() >= scope.visit_date
    return now >= entry.published_start(scope)


def is_readable_clinic_code(hospital: HospitalId, clinic_code: str) -> bool:
    """Whether the hospital's reader can parse `clinic_code` (#149)."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    freeform = entry is None or entry.clinic_doctor is None
    return freeform or doctor_of(hospital, clinic_code) is not None


def doctor_of(hospital: HospitalId, clinic_code: str) -> str | None:
    """The doctor the clinic code names, when the hospital's reader can tell."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    if entry is None or entry.clinic_doctor is None:
        return None
    return entry.clinic_doctor(clinic_code)


def offers_department(hospital: HospitalId, department_code: str) -> bool:
    """Whether the registry declares `department_code` for `hospital`."""
    entry = HOSPITAL_REGISTRY.get(hospital)
    return entry is not None and any(
        dept.code == department_code for dept in entry.departments
    )


def pre_live_schedule_target() -> tuple[HospitalId, SupportedDepartment]:
    """The clinic schedule page the pre-live read measures: the heaviest (#427)."""
    hospital, departments = pre_live_read_target()
    return hospital, next(d for d in departments if d.code == "MED")


def pre_live_read_target() -> tuple[HospitalId, tuple[SupportedDepartment, ...]]:
    """The hospital the pre-live read measures, and the departments it may read."""
    hospital, entry = next(
        (hospital, entry)
        for hospital, entry in HOSPITAL_REGISTRY.items()
        if entry.pre_live_departments
    )
    return hospital, (*entry.departments, *entry.pre_live_departments)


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

    async def read_pre_live_detail(
        self, department_code: str, session: ClinicSession
    ) -> PreLiveReadOutcome | SourceRefused:
        """The captain's one detail page read (#426), offered departments or not."""
        hospital, _ = pre_live_read_target()
        reader = self._reader_for(hospital)
        assert isinstance(reader, PreLiveDetailReader)
        return await reader.read_first_linked_detail(department_code, session)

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
