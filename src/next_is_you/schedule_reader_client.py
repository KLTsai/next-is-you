"""The schedule check module's second adapter: the reader Worker over its binding (ADR 0008).

`SCHEDULE_READER` is a Durable Object binding with `script_name`, so the reader
runs in its own Worker. This adapter encodes each `ScheduleReader` call
(`schedule_wire`), calls the one reader object by name and decodes the answer.
A reader that fails or cannot answer (out of memory, a deploy in progress, an
operation it does not know) is an answer of "no observation", never an
exception into the send gate, so a running visit's tick goes on.
"""

from __future__ import annotations

from datetime import datetime
from collections.abc import Callable
from typing import Any

from next_is_you import schedule_wire as wire
from next_is_you.domain import (
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    HospitalId,
    MatchKind,
    MatchQuery,
    RosterQuery,
    ScheduleReader,
    SourceRefused,
)
from next_is_you.hospital_registry import HOSPITAL_REGISTRY

BINDING = "SCHEDULE_READER"
READER_NAME = "clinic-schedule-reader"
_NO_OBSERVATION = "no_observation"


class ReaderWorkerSchedule:
    """A `ScheduleReader` whose reading happens in the reader Worker."""

    def __init__(self, stub: Any) -> None:
        self._stub = stub

    async def list_clinics(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | SourceRefused:
        return await self._ask(
            wire.LIST_CLINICS,
            query,
            now,
            wire.decode_roster,
            ClinicRoster(False, (), _NO_OBSERVATION),
        )

    async def offered_sessions(
        self, query: RosterQuery, now: datetime
    ) -> frozenset[ClinicSession] | SourceRefused | None:
        return await self._ask(
            wire.OFFERED_SESSIONS, query, now, wire.decode_sessions, None
        )

    async def match_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        return await self._ask(
            wire.MATCH_CLINIC,
            query,
            now,
            wire.decode_match,
            ClinicMatch(MatchKind.UNAVAILABLE, reason=_NO_OBSERVATION),
        )

    async def _ask(
        self,
        operation: str,
        query: RosterQuery | MatchQuery,
        now: datetime,
        decode: Callable[[str], Any],
        no_observation: Any,
    ) -> Any:
        """The decoded answer, or `no_observation` when the reader cannot give one.

        The call and the decoding are both inside the guard: a reader on another
        version may answer in a shape this one cannot read.
        """
        try:
            answer = str(
                await self._stub.read_rpc(wire.encode_request(operation, query, now))
            )
            return no_observation if wire.is_unsupported(answer) else decode(answer)
        except Exception:
            return no_observation


class ReaderWorkerReaders:
    """The schedule check's `ScheduleReaders`, over one reader Worker binding."""

    def __init__(self, namespace: Any) -> None:
        self._schedule = ReaderWorkerSchedule(namespace.getByName(READER_NAME))

    def schedule_reader(self, hospital: HospitalId) -> ScheduleReader | None:
        entry = HOSPITAL_REGISTRY.get(hospital)
        if entry is None or entry.schedule_reader_type is None:
            return None
        return self._schedule
