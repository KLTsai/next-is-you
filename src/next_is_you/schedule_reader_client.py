"""The schedule check module's second adapter: the reader Worker over its binding (ADR 0008).

`SCHEDULE_READER` is a Durable Object binding with `script_name`, so the reader
runs in its own Worker. This adapter encodes each `ScheduleReader` call
(`schedule_wire`), calls the reader object named for the call's hospital and
department page and decodes the answer.
A reader that fails or cannot answer (out of memory, a deploy in progress, an
operation it does not know) is an answer of "no observation", never an
exception into the send gate, so a running visit's tick goes on.
"""

from __future__ import annotations

import json
from datetime import datetime
from collections.abc import Awaitable, Callable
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
_NO_OBSERVATION = "no_observation"


def reader_name(hospital: HospitalId, department_code: str) -> str:
    """The reader object for one department page, such as `ntuh-main:MED`.

    One object per page keeps its one alarm, its one read at a time and its
    stored pages to that page (ADR 0008).
    """
    return f"{hospital}:{department_code}"


class ReaderWorkerSchedule:
    """A `ScheduleReader` whose reading happens in the reader Worker."""

    def __init__(self, namespace: Any) -> None:
        self._namespace = namespace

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

    async def recheck_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        """The daily recheck's match, from the reader's read of the same Taipei day.

        The reader answers at once and never awaits the hospital (#369). With no
        read of the day this call is `no_observation`, so the draft stays
        unchecked for a later tick, and the reader starts a read when its retry
        schedule allows one (`schedule_recheck`), stepped by its own alarm.
        """
        no_read = ClinicMatch(MatchKind.UNAVAILABLE, reason=_NO_OBSERVATION)
        try:
            stub = self._namespace.getByName(
                reader_name(query.hospital, query.department_code)
            )
            text = str(
                await stub.recheck_rpc(
                    wire.encode_request(wire.MATCH_CLINIC, query, now)
                )
            )
            if wire.is_unsupported(text):
                return no_read
            if json.loads(text).get("refused"):
                return SourceRefused()
            timed = wire.decode_timed(text)
            return no_read if timed is None else wire.decode_match(timed[1])
        except Exception:
            return no_read

    async def start_clinic(
        self, query: MatchQuery, now: datetime, after_read: bool
    ) -> ClinicMatch | SourceRefused | None:
        """Start's match from a read fetched within 60 s, or `None` without one (#368).

        The schedule page is never fetched in this call. A match that needs no
        schedule is answered at once. A reader that cannot answer is
        `no_observation`, so the page is not sent to step a reader that is down.
        """
        unavailable = ClinicMatch(MatchKind.UNAVAILABLE, reason=_NO_OBSERVATION)
        try:
            stub = self._namespace.getByName(
                reader_name(query.hospital, query.department_code)
            )
            text = str(
                await stub.answer_rpc(
                    wire.encode_request(
                        wire.MATCH_CLINIC,
                        query,
                        now,
                        after_read=after_read,
                        # An older read is dropped before it asks the hospital
                        # for today's light table.
                        fetched_since=now - wire.START_FRESHNESS,
                    )
                )
            )
            if wire.is_unsupported(text):
                return unavailable
            timed = wire.decode_timed(text)
            if timed is None or now - timed[0] > wire.START_FRESHNESS:
                return None
            return wire.decode_match(timed[1])
        except Exception:
            return unavailable

    async def advance(
        self,
        hospital: HospitalId,
        department_code: str,
        may_read_hospital: Callable[[], Awaitable[bool]],
        since: str = "",
    ) -> str:
        """One step of a department page's read: `reading`, `waiting` or `done`.

        `since` is when the page pressed Start: a read that failed after it is
        `done` for this page too. `may_read_hospital` is asked only before the
        step that requests the hospital. A reader that fails is `waiting`: the page asks again until its
        own limit.
        """

        async def ask(may_fetch: bool) -> str:
            stub = self._namespace.getByName(reader_name(hospital, department_code))
            body = {
                "hospital": hospital,
                "department_code": department_code,
                "may_fetch": may_fetch,
                "since": since,
            }
            answer = json.loads(str(await stub.advance_rpc(json.dumps(body))))
            return str(answer["read"])

        try:
            step = await ask(False)
            if step != wire.NEEDS_FETCH:
                return step
            if not await may_read_hospital():
                return wire.DONE
            return await ask(True)
        except Exception:
            return wire.WAITING

    async def answer_with_fetch_time(
        self, operation: str, query: RosterQuery | MatchQuery, now: datetime
    ) -> wire.TimedAnswer | None:
        """The operation answered from the reader's stored complete read (#366).

        `None` when the reader holds no complete read or cannot answer; the
        caller then drives a new read. The answer carries the read's fetch time.
        """
        decode = {
            wire.LIST_CLINICS: wire.decode_roster,
            wire.OFFERED_SESSIONS: wire.decode_sessions,
            wire.MATCH_CLINIC: wire.decode_match,
        }[operation]
        try:
            stub = self._namespace.getByName(
                reader_name(query.hospital, query.department_code)
            )
            text = str(
                await stub.answer_rpc(wire.encode_request(operation, query, now))
            )
            if wire.is_unsupported(text):
                return None
            timed = wire.decode_timed(text)
            if timed is None:
                return None
            fetched_at, answer = timed
            return wire.TimedAnswer(fetched_at, decode(answer))
        except Exception:
            return None

    async def _ask(
        self,
        operation: str,
        query: RosterQuery | MatchQuery,
        now: datetime,
        decode: Callable[[str], Any],
        no_observation: Any,
    ) -> Any:
        """The decoded answer, or `no_observation` when the reader cannot give one.

        The object lookup, the call and the decoding are inside the guard: a
        reader on another version may answer in a shape this one cannot read.
        """
        name = reader_name(query.hospital, query.department_code)
        try:
            stub = self._namespace.getByName(name)
            answer = str(
                await stub.read_rpc(wire.encode_request(operation, query, now))
            )
            return no_observation if wire.is_unsupported(answer) else decode(answer)
        except Exception:
            return no_observation


class ReaderWorkerReaders:
    """The schedule check's `ScheduleReaders`, over one reader Worker binding."""

    def __init__(self, namespace: Any) -> None:
        self._schedule = ReaderWorkerSchedule(namespace)

    def schedule_reader(self, hospital: HospitalId) -> ScheduleReader | None:
        entry = HOSPITAL_REGISTRY.get(hospital)
        if entry is None or entry.schedule_reader_type is None:
            return None
        return self._schedule
