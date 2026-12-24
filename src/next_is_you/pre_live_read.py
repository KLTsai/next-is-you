"""The captain's one read of one real hospital page before going live (#426, #427).

The only exception to "not live reads no hospital" (GLOSSARY.md: Pre-live read).
It belongs to no visit and sends nothing. A refused read records a reading stop,
and nothing else is kept but how it went. The paused service module says whether
it may run here.

A detail page is read within the one request that starts it. The clinic schedule
page is read by the reader object in steps the captain's page drives, so its
run is a stored record: it starts, its steps are allowed while it runs, and it
ends when the page says so, or 60 seconds after it began. Ending it drops what
the reader object read.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from typing import Any

from next_is_you.domain import ClinicSession, SourceRefused
from next_is_you.hospital_registry import (
    ReaderDeps,
    RegistryHospitalReader,
    pre_live_read_target,
    pre_live_schedule_target,
)
from next_is_you.ntuh_reader import Fetcher
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStopReason,
    ReadSource,
    env_field,
)
from next_is_you.refusal_catalog import PreLiveReadOutcome
from next_is_you.request_errors import RequestError
from next_is_you.schedule_reader_client import BINDING, ReaderWorkerSchedule
from next_is_you import schedule_wire as wire
from next_is_you.storage import TAIPEI

# How the captain's last read went, for the status endpoint.
_LAST_KEY = "pre_live_read"
# On every log line of a read, to filter its invocation by.
_LOG_MARKER = "niy_pre_live_read"
_SCHEDULE_PAGE = "schedule"
# The whole time box of a stepped schedule read.
SCHEDULE_SECONDS = 60
# How long past it the captain's page has to bring its timings before a tick or
# a status request ends the run without them.
_FINISH_GRACE_SECONDS = 10
# How long ending a run is tried again while the reader object does not answer.
_END_RETRY_SECONDS = 300
_SCHEDULE_OUTCOMES = {
    wire.PRE_LIVE_COMPLETE: PreLiveReadOutcome.SCHEDULE_READ,
    wire.PRE_LIVE_REFUSED: PreLiveReadOutcome.REFUSED,
    wire.PRE_LIVE_FAILED: PreLiveReadOutcome.FAILED,
    wire.PRE_LIVE_UNFINISHED: PreLiveReadOutcome.TIMED_OUT,
}


class PreLiveRead:
    """One per send gate: it knows whether a read is running in this object."""

    def __init__(self, storage: Any, env: Any) -> None:
        self._storage = storage
        self._env = env
        self._paused = PausedService(storage, env)
        self._reading = False
        # One change of the schedule run at a time: its end awaits the reader.
        self._schedule_lock = asyncio.Lock()

    async def start(
        self,
        department_code: str,
        session: str,
        *,
        now: datetime,
        fetch: Fetcher,
        seconds: float,
    ) -> dict[str, Any]:
        """Read once and answer how it went, or `error` with why it did not start.

        It ends after `seconds`.
        """
        if not self._paused.may_pre_live_read:
            return {"error": RequestError.PRE_LIVE_READ_UNAVAILABLE.value}
        _, departments = pre_live_read_target()
        if department_code not in {d.code for d in departments} or session not in {
            s.value for s in ClinicSession
        }:
            return {"error": RequestError.INVALID_REQUEST.value}
        # So that a schedule run left behind is ended before its record goes.
        await self.expire_schedule(now)
        # Under the lock, so the two starts cannot both pass.
        async with self._schedule_lock:
            if self._reading or _running_schedule(await self._last()):
                return {"error": RequestError.PRE_LIVE_READ_RUNNING.value}
            self._reading = True
        try:
            return await self._read(
                department_code, ClinicSession(session), now, fetch, seconds
            )
        finally:
            self._reading = False

    async def start_schedule(self, *, now: datetime) -> dict[str, Any]:
        """Start the stepped schedule read and answer the page to step.

        `error` says why it did not start. A source that refused earlier today
        is not asked again: the answer is that refusal.
        """
        if not self._paused.may_pre_live_read:
            return {"error": RequestError.PRE_LIVE_READ_UNAVAILABLE.value}
        hospital, department = pre_live_schedule_target()
        reader = self._schedule_reader()
        if reader is None:
            return {"error": RequestError.SERVICE_UNAVAILABLE.value}
        await self.expire_schedule(now)
        async with self._schedule_lock:
            if self._reading or _running_schedule(await self._last()):
                return {"error": RequestError.PRE_LIVE_READ_RUNNING.value}
            since = now.isoformat()
            record = {
                "page": _SCHEDULE_PAGE,
                "outcome": PreLiveReadOutcome.RUNNING.value,
                "department_code": department.code,
                "session": None,
                "started_at": since,
            }
            stopped = await self._paused.reading_stop(
                ReadEntry.PRE_LIVE_SCHEDULE,
                _schedule_source(),
                now.astimezone(TAIPEI).date(),
            )
            if stopped is not None:
                record["outcome"] = PreLiveReadOutcome.REFUSED.value
                await self._storage.put(_LAST_KEY, json.dumps(record))
                return record
            # Nothing an earlier read left may answer for this one. A reader
            # that cannot forget is not asked to read.
            if await reader.end_pre_live(hospital, department.code, "") is None:
                return {"error": RequestError.SERVICE_UNAVAILABLE.value}
            _log(record, "pre_live_read_started")
            await self._storage.put(_LAST_KEY, json.dumps(record))
        return {
            **record,
            "schedule_read": {
                "hospital": hospital,
                "department_code": department.code,
                "since": since,
                "for": wire.FOR_PRE_LIVE,
            },
        }

    async def may_step_schedule(self, since: str, now: datetime) -> bool:
        """Whether a step of the read begun at `since` may ask the hospital now."""
        record = await self._last()
        if (
            record is None
            or not _running_schedule(record)
            or since != record["started_at"]
            or _older_than(record, now, SCHEDULE_SECONDS)
        ):
            return False
        if not self._paused.may_pre_live_read:
            return False
        stopped = await self._paused.reading_stop(
            ReadEntry.PRE_LIVE_SCHEDULE,
            _schedule_source(),
            now.astimezone(TAIPEI).date(),
        )
        return stopped is None

    async def finish_schedule(
        self, since: str, figures: dict[str, int], now: datetime
    ) -> dict[str, Any]:
        """The page's end of the read begun at `since`, with what it timed.

        A read that already ended answers as it ended. `finished_at` stays on
        the record until the reader object has ended the read, so an end that is
        tried again later is still judged by when the page finished.
        """
        async with self._schedule_lock:
            record = await self._last()
            if (
                record is not None
                and _running_schedule(record)
                and since == record["started_at"]
            ):
                finished = {"finished_at": now.isoformat()} | record | figures
                return await self._end_schedule(finished, now)
        return record or {"error": RequestError.INVALID_REQUEST.value}

    async def expire_schedule(self, now: datetime) -> None:
        """End a schedule read no page finished within its time box."""
        async with self._schedule_lock:
            record = await self._last()
            if (
                record is not None
                and _running_schedule(record)
                and _older_than(record, now, SCHEDULE_SECONDS + _FINISH_GRACE_SECONDS)
            ):
                await self._end_schedule(record, now)

    async def status(self, now: datetime) -> dict[str, Any]:
        _, departments = pre_live_read_target()
        _, schedule_department = pre_live_schedule_target()
        await self.expire_schedule(now)
        last = await self._last()
        if (
            last is not None
            and last.get("page") != _SCHEDULE_PAGE
            and last["outcome"] == PreLiveReadOutcome.RUNNING
            and not self._reading
        ):
            # The runtime stopped the object mid-read, for example at its CPU
            # limit, so no end was written.
            last["outcome"] = PreLiveReadOutcome.FAILED.value
        return {
            "available": self._paused.may_pre_live_read,
            "departments": [
                {"code": d.code, "display_name": d.display_name} for d in departments
            ],
            "sessions": [session.value for session in ClinicSession],
            "schedule_department": {
                "code": schedule_department.code,
                "display_name": schedule_department.display_name,
            },
            "last": last,
        }

    async def _end_schedule(
        self, record: dict[str, Any], now: datetime
    ) -> dict[str, Any]:
        hospital, department = pre_live_schedule_target()
        reader = self._schedule_reader()
        read = None
        if reader is not None:
            read = await reader.end_pre_live(
                hospital, department.code, record["started_at"]
            )
        if read is None:
            # Still running: a later tick or status request tries again, so a
            # refusal is not lost and what was read does not stay.
            if not _older_than(record, now, _END_RETRY_SECONDS):
                await self._storage.put(_LAST_KEY, json.dumps(record))
                return record
            read = wire.PRE_LIVE_FAILED
        ended = datetime.fromisoformat(record.pop("finished_at", now.isoformat()))
        outcome = _SCHEDULE_OUTCOMES.get(read, PreLiveReadOutcome.FAILED)
        if outcome is PreLiveReadOutcome.REFUSED:
            await self._paused.stop_reading(
                _schedule_source(),
                now.astimezone(TAIPEI).date(),
                ReadingStopReason.ACCESS_DENIED,
            )
        elif _older_than(record, ended, SCHEDULE_SECONDS):
            outcome = PreLiveReadOutcome.TIMED_OUT
        record["outcome"] = outcome.value
        await self._storage.put(_LAST_KEY, json.dumps(record))
        _log(record, "pre_live_read_ended", outcome=outcome.value)
        return record

    async def _last(self) -> dict[str, Any] | None:
        stored = await self._storage.get(_LAST_KEY)
        return json.loads(stored) if stored else None

    def _schedule_reader(self) -> ReaderWorkerSchedule | None:
        namespace = env_field(self._env, BINDING)
        return None if namespace is None else ReaderWorkerSchedule(namespace)

    async def _read(
        self,
        department_code: str,
        session: ClinicSession,
        now: datetime,
        fetch: Fetcher,
        seconds: float,
    ) -> dict[str, Any]:
        hospital, _ = pre_live_read_target()
        clinic = {"department_code": department_code, "session": session.value}
        record = {
            "outcome": PreLiveReadOutcome.RUNNING.value,
            **clinic,
            "started_at": now.isoformat(),
        }

        def log(event: str, **fields: str) -> None:
            _log(clinic, event, **fields)

        log("pre_live_read_started")
        await self._storage.put(_LAST_KEY, json.dumps(record))
        reader = RegistryHospitalReader(ReaderDeps(self._storage, fetch))
        try:
            answer = await asyncio.wait_for(
                self._paused.read_source(
                    ReadEntry.PRE_LIVE_DETAIL,
                    ReadSource(hospital, department_code, session),
                    now.astimezone(TAIPEI).date(),
                    lambda: reader.read_pre_live_detail(department_code, session),
                ),
                seconds,
            )
            outcome = (
                PreLiveReadOutcome.REFUSED
                if isinstance(answer, SourceRefused)
                else answer
            )
        except TimeoutError:
            outcome = PreLiveReadOutcome.TIMED_OUT
        except Exception as error:
            log("pre_live_read_error", error=type(error).__name__)
            outcome = PreLiveReadOutcome.FAILED
        record["outcome"] = outcome.value
        await self._storage.put(_LAST_KEY, json.dumps(record))
        log("pre_live_read_ended", outcome=outcome.value)
        return record


def _log(record: dict[str, Any], event: str, **fields: str) -> None:
    clinic = {key: record[key] for key in ("department_code", "session")}
    print(json.dumps({"marker": _LOG_MARKER, "event": event, **clinic, **fields}))


def log_step(department_code: str) -> None:
    """Mark a step request of a pre-live read in the Worker log (#427)."""
    _log({"department_code": department_code, "session": None}, "pre_live_read_step")


def _running_schedule(record: dict[str, Any] | None) -> bool:
    return (
        record is not None
        and record.get("page") == _SCHEDULE_PAGE
        and record["outcome"] == PreLiveReadOutcome.RUNNING
    )


def _schedule_source() -> ReadSource:
    hospital, department = pre_live_schedule_target()
    return ReadSource(hospital, department.code, None)


def _older_than(record: dict[str, Any], now: datetime, seconds: int) -> bool:
    started = datetime.fromisoformat(record["started_at"])
    return now - started >= timedelta(seconds=seconds)
