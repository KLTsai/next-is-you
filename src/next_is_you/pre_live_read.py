"""The captain's one read of one real detail page before going live (#426).

The only exception to "not live reads no hospital" (GLOSSARY.md: Pre-live read).
It belongs to no visit and sends nothing. A refused read is recorded as any
refused progress read is, and nothing else is kept but how it went. The paused
service module says whether it may run here.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

from next_is_you.domain import ClinicSession, SourceRefused
from next_is_you.hospital_registry import (
    ReaderDeps,
    RegistryHospitalReader,
    pre_live_read_target,
)
from next_is_you.ntuh_reader import Fetcher
from next_is_you.paused_service import PausedService, ReadEntry, ReadSource
from next_is_you.refusal_catalog import PreLiveReadOutcome
from next_is_you.request_errors import RequestError
from next_is_you.storage import TAIPEI

# How the captain's last read went, for the status endpoint.
_LAST_KEY = "pre_live_read"
# On every log line of a read, to filter its invocation by.
_LOG_MARKER = "niy_pre_live_read"


class PreLiveRead:
    """One per send gate: it knows whether a read is running in this object."""

    def __init__(self, storage: Any, env: Any) -> None:
        self._storage = storage
        self._paused = PausedService(storage, env)
        self._reading = False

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
        if self._reading:
            return {"error": RequestError.PRE_LIVE_READ_RUNNING.value}
        # Before the first await, so a second start cannot pass the check above.
        self._reading = True
        try:
            return await self._read(
                department_code, ClinicSession(session), now, fetch, seconds
            )
        finally:
            self._reading = False

    async def status(self) -> dict[str, Any]:
        _, departments = pre_live_read_target()
        stored = await self._storage.get(_LAST_KEY)
        last = json.loads(stored) if stored else None
        if (
            last is not None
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
            "last": last,
        }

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
            line = {"marker": _LOG_MARKER, "event": event, **clinic, **fields}
            print(json.dumps(line))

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
