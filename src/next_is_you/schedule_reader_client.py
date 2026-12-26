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
    HospitalId,
    MatchKind,
    MatchQuery,
    RosterQuery,
    SourceRefused,
)
from next_is_you.hospital_registry import has_schedule_reader
from next_is_you.schedule_check import SteppedReader
from next_is_you.storage import TAIPEI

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

    async def recheck_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        """The daily recheck's match, from the reader's read of the same Taipei day.

        The reader answers at once and never awaits the hospital (#369). With no
        read of the day this call is `no_observation`, so the draft stays
        unchecked for a later tick, and the reader starts a read when its retry
        schedule allows one (`schedule_recheck`), stepped by its own alarm.
        """
        return await self._recheck_match(wire.MATCH_CLINIC, query, now)

    async def recheck_today(
        self,
        query: MatchQuery,
        now: datetime,
        since: datetime,
        started_at: datetime | None,
    ) -> ClinicMatch | SourceRefused:
        """The visit-day check's match, asked as `recheck_clinic` is (#484).

        Unlike that call, the reader awaits the hospital's live list in this one
        when the clinic is not on the clinic schedule (#525). A reader Worker
        that does not know the operation yet is no observation.
        """
        return await self._recheck_match(
            wire.MATCH_TODAY, query, now, since, started_at
        )

    async def _recheck_match(
        self,
        operation: str,
        query: MatchQuery,
        now: datetime,
        since: datetime | None = None,
        started_at: datetime | None = None,
    ) -> ClinicMatch | SourceRefused:
        no_read = ClinicMatch(MatchKind.UNAVAILABLE, reason=_NO_OBSERVATION)
        try:
            stub = self._namespace.getByName(
                reader_name(query.hospital, query.department_code)
            )
            text = str(
                await stub.recheck_rpc(
                    wire.encode_request(
                        operation,
                        query,
                        now,
                        fetched_since=since,
                        started_at=started_at,
                    )
                )
            )
            if wire.is_unsupported(text):
                return no_read
            body = json.loads(text)
            if body.get("refused"):
                return wire.decode_refusal(body)
            timed = wire.decode_timed(text)
            return no_read if timed is None else wire.decode_match(timed[1])
        except Exception:
            return no_read

    async def recheck_roster(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | SourceRefused | None:
        """The daily recheck's clinic list, asked as `recheck_clinic` is (#150).

        `None` when the reader has nothing to answer from yet, or cannot answer.
        """
        try:
            stub = self._namespace.getByName(
                reader_name(query.hospital, query.department_code)
            )
            text = str(
                await stub.recheck_rpc(
                    wire.encode_request(wire.LIST_CLINICS, query, now)
                )
            )
            if wire.is_unsupported(text):
                return None
            body = json.loads(text)
            if body.get("refused"):
                return wire.decode_refusal(body)
            timed = wire.decode_timed(text)
            return None if timed is None else wire.decode_roster(timed[1])
        except Exception:
            return None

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
        for_picker: bool = False,
        pre_live: bool = False,
        on_refused: Callable[[SourceRefused], Awaitable[None]] | None = None,
    ) -> str:
        """One step of a department page's read: `reading`, `waiting` or `done`.

        `for_picker` is the clinic picker's page: its read counts as done
        within the picker's own freshness (#371).

        `since` is when the page pressed Start: a read that failed after it is
        `done` for this page too. `may_read_hospital` is asked only before the
        step that requests the hospital, and `on_refused` is told of a refusal the
        step meets. A reader that fails is `waiting`: the page asks again until
        its own limit.
        """

        async def ask(may_fetch: bool) -> str:
            stub = self._namespace.getByName(reader_name(hospital, department_code))
            body = {
                "hospital": hospital,
                "department_code": department_code,
                "may_fetch": may_fetch,
                "since": since,
                **({"for": wire.FOR_PICKER} if for_picker else {}),
                **({"pre_live": True} if pre_live else {}),
            }
            answer = json.loads(str(await stub.advance_rpc(json.dumps(body))))
            if answer.get("refused") and on_refused is not None:
                await on_refused(wire.decode_refusal(answer))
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

    async def forget(self, hospital: HospitalId, department_code: str) -> bool:
        """Have a department page's reader drop all it read. False where it could not."""
        try:
            stub = self._namespace.getByName(reader_name(hospital, department_code))
            return bool(json.loads(str(await stub.forget_rpc())).get("forgotten"))
        except Exception:
            return False

    async def end_pre_live(
        self, hospital: HospitalId, department_code: str, since: str
    ) -> tuple[str, SourceRefused | None] | None:
        """End the pre-live read begun at `since`; what it came to (#427).

        None where the reader could not do it, one deployed before this call
        among them.
        """
        try:
            stub = self._namespace.getByName(reader_name(hospital, department_code))
            text = str(await stub.end_pre_live_rpc(json.dumps({"since": since})))
            body = json.loads(text)
            refused = wire.decode_refusal(body) if body.get("refused") else None
            return str(body["read"]), refused
        except Exception:
            return None

    async def picker_read(
        self, query: RosterQuery, now: datetime, since: datetime | None
    ) -> wire.PickerRead | None:
        """The picker's roster and offered sessions from a stored read, or `None` (#371).

        The read is a complete one of the same Taipei day at most 4 hours old,
        whatever made it. The schedule page is never fetched in this call;
        `None` means the page has to drive a read first, or the reader cannot
        answer. `since` is when the page asking again after its steps began
        them: a failure counts only from then on, as in `advance`. When the new
        read did not come, the stored read answers however old it is, if it
        lists the day's clinics (#344), and otherwise the failure does.
        """
        visit_day = query.visit_date == now.astimezone(TAIPEI).date()
        answer = None
        try:
            if since is not None:
                answer = await self._picker_answer(query, now, True, since)
            if answer is None:
                # Also a read the page joined, whose page was fetched before `since`.
                answer = await self._picker_answer(
                    query, now, False, wire.picker_oldest(now)
                )
            # The visit day's list is the live light table, which no stored read
            # stands in for, and asking again would ask the hospital again. A
            # refusal is not replaced: the source said no, and reading stops.
            if (
                since is None
                or visit_day
                or (
                    answer is not None
                    and (
                        isinstance(answer.sessions, SourceRefused)
                        or isinstance(answer.roster, SourceRefused)
                        or answer.roster.available
                    )
                )
            ):
                return answer
            stored = await self._picker_answer(query, now, False, None)
        except Exception:
            return answer
        if stored is not None and (
            isinstance(stored.roster, SourceRefused) or stored.roster.available
        ):
            return stored
        return answer

    async def _picker_answer(
        self,
        query: RosterQuery,
        now: datetime,
        after_read: bool,
        oldest: datetime | None,
    ) -> wire.PickerRead | None:
        """One ask of the reader object, from a complete read no older than `oldest`.

        `None` when the reader holds no such read. The sessions are asked first:
        they need the schedule, so a day without a read costs the hospital
        nothing here, and a sessions call that fails raises. A list call that
        fails after them is an unavailable roster beside the sessions on the
        visit day and after a drive, and `None` otherwise, so the page asks again.
        """
        stub = self._namespace.getByName(
            reader_name(query.hospital, query.department_code)
        )

        async def ask(operation: str) -> str:
            return str(
                await stub.answer_rpc(
                    wire.encode_request(
                        operation,
                        query,
                        now,
                        after_read=after_read,
                        fetched_since=oldest,
                    )
                )
            )

        timed_sessions = wire.decode_timed(await ask(wire.OFFERED_SESSIONS))
        if timed_sessions is None:
            return None
        sessions = wire.decode_sessions(timed_sessions[1])
        if isinstance(sessions, SourceRefused):
            return wire.PickerRead(sessions, sessions, None)
        try:
            text = await ask(wire.LIST_CLINICS)
            timed_roster = wire.decode_timed(text)
            if timed_roster is None:
                return None
            # The list's own read: the visit day's list is the live light
            # table, which no stored read is behind.
            return wire.PickerRead(
                wire.decode_roster(timed_roster[1]), sessions, wire.stored_read_at(text)
            )
        except Exception:
            visit_day = query.visit_date == now.astimezone(TAIPEI).date()
            if not after_read and not visit_day:
                return None
            return wire.PickerRead(
                ClinicRoster(False, (), _NO_OBSERVATION), sessions, None
            )


class ReaderWorkerReaders:
    """The schedule check's `ScheduleReaders`, over one reader Worker binding.

    An environment without the binding has no reader for any hospital, so every
    schedule answer is "no observation" and nothing is read (#418).
    """

    def __init__(self, namespace: Any | None) -> None:
        self._schedule = None if namespace is None else ReaderWorkerSchedule(namespace)

    def schedule_reader(self, hospital: HospitalId) -> SteppedReader | None:
        if self._schedule is None or not has_schedule_reader(hospital):
            return None
        return self._schedule
