"""The Durable Object the reader Worker runs: the clinic schedule read (ADR 0008).

It lives in its own Worker, apart from `SystemSendGate`, so a CPU or memory
overrun here, or a deploy of this Worker, cannot reach a running visit's read or
its LINE sends. It has no D1 binding and writes nothing to D1. It answers with
the match result and with a refusal as a refusal; the main Worker records the
draft's source status and the reading stop. It does not ask the paused service
module either: the main Worker did, before it called.

One object serves every call, so the reader and its 60 s memo outlive a call.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from next_is_you import schedule_wire as wire
from next_is_you.hospital_registry import (
    HOSPITAL_REGISTRY,
    ReaderDeps,
    RegistryHospitalReader,
    require_registered,
)
from next_is_you.ntuh_reader import Fetcher, WorkersFetcher
from next_is_you.schedule_copy_source import (
    BINDING as COPY_SOURCE_BINDING,
    CopySourceFetcher,
    binding_of,
)
from next_is_you.schedule_page_scan import PageScanner
from next_is_you.schedule_page_store import (
    Deadline,
    PageReader,
    PageStore,
    Sql,
    WorkersSql,
    js_deadline,
    log_line,
)

try:
    from workers import DurableObject as _DurableObjectBase
except ModuleNotFoundError as error:
    if error.name != "js":
        raise

    class _DurableObjectBase:
        def __init__(self, ctx: Any, env: Any) -> None:
            self.ctx = ctx
            self.env = env


class ClinicScheduleReader(_DurableObjectBase):
    """Reads a hospital's clinic schedule for the main Worker, one call at a time."""

    # The transport to the hospital; a test replaces it with a scripted source.
    fetcher: Fetcher = WorkersFetcher()
    # How the object's SQLite storage is reached; a test replaces it with sqlite3.
    open_sql: Callable[[Any], Sql] = WorkersSql
    deadline: Deadline = staticmethod(js_deadline)

    def __init__(self, ctx: Any, env: Any) -> None:
        super().__init__(ctx, env)
        self._registry: RegistryHospitalReader | None = None
        self._pages: PageReader | None = None
        self._store: PageStore | None = None
        self._scan: PageScanner | None = None
        copy_source = binding_of(env, COPY_SOURCE_BINDING)
        if copy_source is not None:
            # Staging only: the schedule GET reads the copy, not the hospital.
            self.fetcher = CopySourceFetcher(copy_source, self.fetcher)

    async def store_page_rpc(self, hospital: str, department_code: str) -> str:
        """Fetch a department's whole schedule page and store it: one bounded step.

        Concurrent calls join one read. The answer is the read's figures as JSON.
        """
        try:
            require_registered(hospital)
        except Exception:
            return _dump(wire.UNSUPPORTED)
        result = await self._page_reader().read(department_code)
        print(log_line(department_code, result))
        return _dump(result.figures())

    def _page_reader(self) -> PageReader:
        if self._pages is None:
            self._pages = PageReader(
                self._page_store(),
                self.fetcher,
                lambda: datetime.now(UTC),
                deadline=self.deadline,
            )
        return self._pages

    async def read_rpc(self, request_json: str) -> str:
        """Answer one `ScheduleReader` operation, as a JSON string (`schedule_wire`)."""
        try:
            operation, query, now = wire.decode_request(request_json)
        except (KeyError, ValueError, TypeError):
            return _dump(wire.UNSUPPORTED)
        try:
            hospital = require_registered(query.hospital)
        except Exception:  # an id this version does not know
            return _dump(wire.UNSUPPORTED)
        reader = self._reader().schedule_reader(hospital)
        if reader is None:
            return _dump(wire.UNSUPPORTED)
        return wire.encode_answer(
            await wire.run_operation(reader, operation, query, now)
        )

    async def scan_step_rpc(self, request_json: str) -> str:
        """Scan one step of the stored page: compare-and-advance on (read id, step).

        The request names the read, the step and the Taipei date that resolves
        the page's `MM/DD`. The answer is the step's outcome as JSON.
        """
        try:
            body = json.loads(request_json)
            require_registered(str(body["hospital"]))
            read_id, step_no = str(body["read_id"]), int(body["step"])
            today = date.fromisoformat(str(body["today"]))
        except Exception:  # a request or hospital id this version does not know
            return _dump(wire.UNSUPPORTED)
        result = self._scanner().step(read_id, step_no, today, _now())
        print(json.dumps({"event": "schedule_page_scan_step"} | result.figures()))
        return _dump(result.figures())

    async def answer_rpc(self, request_json: str) -> str:
        """Answer one `ScheduleReader` operation from the stored complete read.

        The answer carries the read's fetch time, so Start (60 s) and the daily
        recheck (the same Taipei day) can each apply their own rule. `no_read`
        when the object holds no complete read; nothing is fetched here.
        """
        try:
            operation, query, now = wire.decode_request(request_json)
            hospital = require_registered(query.hospital)
        except Exception:
            return _dump(wire.UNSUPPORTED)
        scanner = self._scanner()
        # A page nobody stepped for the lease is dropped by whoever calls next.
        scanner.expire(_now())
        read = scanner.complete_read()
        if read is None:
            return _dump(wire.NO_READ)
        # The stored read answers; a same-day roster is still read from the
        # hospital's live light table, as before.
        entry = HOSPITAL_REGISTRY.get(hospital)
        if entry is None or entry.schedule_reader_type is None:
            return _dump(wire.UNSUPPORTED)
        reader = entry.schedule_reader_type(
            self.ctx.storage, self.fetcher, stored_schedule=lambda: read.schedule
        )
        result = await wire.run_operation(reader, operation, query, now)
        return wire.encode_timed(read.fetched_at, wire.encode_answer(result))

    def _scanner(self) -> PageScanner:
        if self._scan is None:
            self._scan = PageScanner(self._page_store())
        return self._scan

    def _page_store(self) -> PageStore:
        if self._store is None:
            self._store = PageStore(self.open_sql(self.ctx.storage.sql))
        return self._store

    def _reader(self) -> RegistryHospitalReader:
        if self._registry is None:
            self._registry = RegistryHospitalReader(
                ReaderDeps(storage=self.ctx.storage, fetch=self.fetcher)
            )
        return self._registry


def _now() -> datetime:
    return datetime.now(UTC)


def _dump(body: dict[str, Any]) -> str:
    return json.dumps(body)
