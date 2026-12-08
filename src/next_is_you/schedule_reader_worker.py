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
from next_is_you.ntuh_clinic_schedule import ClinicSchedule
from next_is_you.schedule_page_scan import (
    ADVANCED,
    DONE,
    STALE,
    UNREADABLE,
    CompleteRead,
    PageScanner,
    StepResult,
)
from next_is_you.schedule_page_store import (
    FETCHING,
    REFUSED as PAGE_REFUSED,
    STORED,
    Deadline,
    PageReader,
    PageStore,
    ReadFailure,
    Sql,
    WorkersSql,
    js_deadline,
    log_line,
)

from next_is_you.schedule_recheck import (
    REFUSED,
    SCAN,
    STORE,
    RecheckJobs,
    is_stuck,
)
from next_is_you.storage import TAIPEI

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
    # The time; a test replaces it with a fake clock.
    clock: Callable[[], datetime] = staticmethod(lambda: datetime.now(UTC))

    def __init__(self, ctx: Any, env: Any) -> None:
        super().__init__(ctx, env)
        self._registry: RegistryHospitalReader | None = None
        self._pages: PageReader | None = None
        self._store: PageStore | None = None
        self._scan: PageScanner | None = None
        self._jobs: RecheckJobs | None = None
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
                self.clock,
                deadline=self.deadline,
            )
        return self._pages

    async def advance_rpc(self, request_json: str) -> str:
        """The next step of the department page's read, for a page that waits (#368).

        The object picks the step, so a page keeps no read id: `reading` after a
        step with more to do, `waiting` when another invocation's fetch is out,
        `done` once the read is complete or has failed (Start then asks
        `answer_rpc` which). The store step asks the hospital, so it runs only
        with `may_fetch`; without it the answer is `needs_fetch`, and the main
        Worker checks that this environment may read before it asks again.
        """
        try:
            body = json.loads(request_json)
            require_registered(str(body["hospital"]))
            department_code = str(body["department_code"])
            may_fetch = body.get("may_fetch") is True
            since = body.get("since")
            pressed = datetime.fromisoformat(since) if since else None
        except Exception:
            return _dump(wire.UNSUPPORTED)
        step = await self._advance(department_code, may_fetch, pressed)
        return _dump({"read": step})

    async def _advance(
        self, department_code: str, may_fetch: bool, pressed: datetime | None
    ) -> str:
        at = self.clock()
        scanner = self._scanner()
        scanner.expire(at)
        fetched_at = scanner.complete_fetched_at()
        if fetched_at is not None and at - fetched_at <= wire.START_FRESHNESS:
            return wire.DONE
        page = self._page_store().stored()
        if (
            page is not None
            and page.fetched_at is not None
            and at - page.fetched_at <= wire.START_TAKES_OVER_WITHIN
        ):
            step = scanner.step(
                page.read_id,
                scanner.next_step(page.read_id),
                at.astimezone(TAIPEI).date(),
                at,
            )
            print(json.dumps({"event": "schedule_page_scan_step"} | step.figures()))
            self._note_scan_failure(step, at)
            return wire.DONE if step.outcome in (DONE, UNREADABLE) else wire.READING
        failure = self._page_store().failure()
        if pressed is not None and failure is not None and failure.at >= pressed:
            # The read this page was waiting for failed: not asked a second time.
            return wire.DONE
        if not may_fetch:
            return wire.NEEDS_FETCH
        try:
            result = await self._page_reader().read(department_code)
        except Exception as error:
            print(json.dumps({"event": "schedule_read_failed", "error": repr(error)}))
            self._note_failure(
                "timeout" if isinstance(error, TimeoutError) else "no_observation"
            )
            return wire.DONE
        print(log_line(department_code, result))
        if result.status == STORED:
            return wire.READING
        if result.status == FETCHING:
            return wire.WAITING
        self._note_store_failure(result.status)
        return wire.DONE

    def _note_store_failure(self, status: str) -> None:
        self._note_failure(
            "access_denied" if status == PAGE_REFUSED else "no_observation"
        )

    def _note_scan_failure(self, step: StepResult, at: datetime) -> None:
        if step.outcome == UNREADABLE:
            refused = step.status in {"challenge", "denied"}
            self._note_failure("access_denied" if refused else str(step.status), at)

    def _note_failure(self, status: str, at: datetime | None = None) -> None:
        """Keep why the read failed, for the pages that were waiting for it."""
        self._page_store().record_failure(status, at or self.clock())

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
        result = self._scanner().step(read_id, step_no, today, self.clock())
        print(json.dumps({"event": "schedule_page_scan_step"} | result.figures()))
        return _dump(result.figures())

    async def answer_rpc(self, request_json: str) -> str:
        """Answer one `ScheduleReader` operation from the stored complete read.

        The answer carries the read's fetch time, so Start (60 s) and the daily
        recheck (the same Taipei day) can each apply their own rule. `no_read`
        when the operation needs the schedule and the object holds no complete
        read; the schedule page is never fetched here. An operation that needs no
        schedule (a visit-day morning or afternoon match) is answered with the
        request's own time. With `after_read`, a failed read newer than the
        complete one answers as that failure does.
        """
        try:
            operation, query, now = wire.decode_request(request_json)
            hospital = require_registered(query.hospital)
            after_read = wire.is_after_read(request_json)
            oldest = wire.fetched_since(request_json)
        except Exception:
            return _dump(wire.UNSUPPORTED)
        read = self._complete_read()
        failure = self._page_store().failure() if after_read else None
        if oldest is not None:
            read = None if read is None or read.fetched_at < oldest else read
            failure = None if failure is None or failure.at < oldest else failure
        return await self._answer_from(read, hospital, operation, query, now, failure)

    async def recheck_rpc(self, request_json: str) -> str:
        """The daily recheck's call: answer from today's read, or start one and return.

        With a complete read of the same Taipei day, answers as `answer_rpc`.
        Without, starts a read job if none is running and the day's retry
        schedule allows one (`schedule_recheck`), and answers `no_read` at once:
        this call never awaits the hospital. The alarm steps the read
        (`alarm`), and a later call answers from it. A read the source refused
        answers as a refusal once, so the main Worker records the stop.
        """
        try:
            operation, query, now = wire.decode_request(request_json)
            hospital = require_registered(query.hospital)
        except Exception:
            return _dump(wire.UNSUPPORTED)
        at = self.clock()
        today = at.astimezone(TAIPEI).date()
        read = self._complete_read()
        if read is not None and read.fetched_at.astimezone(TAIPEI).date() == today:
            return await self._answer_from(read, hospital, operation, query, now)
        jobs = self._job_table()
        job = jobs.get()
        if job is not None and job.phase == REFUSED:
            jobs.clear()
            return _dump(wire.REFUSED)
        if job is None or is_stuck(job, at):
            if jobs.start(hospital, query.department_code, today, at):
                await self._arm()
        return _dump(wire.NO_READ)

    async def alarm(self, alarm_info: Any = None) -> None:
        """One step of the running read job: the store step, then one scan step."""
        jobs = self._job_table()
        job = jobs.get()
        if job is None:
            return
        at = self.clock()
        try:
            if job.phase == STORE and jobs.asked():
                # The object restarted during the request: that read failed.
                jobs.clear()
            elif job.phase == STORE and self._read_on(job.today):
                # A page-driven Start finished a read since the job began (#368).
                jobs.clear()
            elif job.phase == STORE and (page := self._pending_page()) is not None:
                # A page-driven Start already stored it: step that one (#368).
                jobs.stored(job, page, at)
            elif job.phase == STORE:
                # Marked before the request, so an alarm the runtime runs again
                # after a restart does not ask the hospital a second time.
                jobs.storing(job, at)
                result = await self._page_reader().read(job.department_code)
                print(log_line(job.department_code, result))
                if result.status == STORED:
                    jobs.stored(job, result.read_id, at)
                elif result.status == PAGE_REFUSED:
                    self._note_store_failure(result.status)
                    jobs.refused(job, at)
                else:
                    self._note_store_failure(result.status)
                    jobs.clear()
            elif job.phase == SCAN:
                step = self._scanner().step(job.read_id, job.step, job.today, at)
                print(json.dumps({"event": "schedule_page_scan_step"} | step.figures()))
                self._note_scan_failure(step, at)
                # `STALE` with a next step: a page-driven Start took this one.
                if step.outcome in (ADVANCED, STALE) and step.next_step is not None:
                    jobs.next_step(job, step.next_step, at)
                else:
                    jobs.clear()
        except Exception as error:
            # A later tick retries on schedule; the runtime does not retry the alarm.
            print(
                json.dumps({"event": "schedule_recheck_failed", "error": repr(error)})
            )
            jobs.clear()
        await self._arm()

    def _read_on(self, day: date) -> bool:
        """Whether the object holds a complete read fetched on this Taipei day."""
        fetched_at = self._scanner().complete_fetched_at()
        return fetched_at is not None and fetched_at.astimezone(TAIPEI).date() == day

    def _pending_page(self) -> str | None:
        """The read id of a stored page that still waits for its scan."""
        self._scanner().expire(self.clock())
        page = self._page_store().stored()
        return None if page is None else page.read_id

    async def _arm(self) -> None:
        """The one place the object's alarm is set: the job's next step."""
        due = self._job_table().next_due()
        if due is not None:
            await self.ctx.storage.setAlarm(int(due.timestamp() * 1000))

    def _complete_read(self) -> CompleteRead | None:
        scanner = self._scanner()
        # A page nobody stepped for the lease is dropped by whoever calls next.
        scanner.expire(self.clock())
        return scanner.complete_read()

    async def _answer_from(
        self,
        read: CompleteRead | None,
        hospital: str,
        operation: str,
        query: Any,
        now: datetime,
        failure: ReadFailure | None = None,
    ) -> str:
        # The stored read answers; a same-day roster is still read from the
        # hospital's live light table, as before.
        entry = HOSPITAL_REGISTRY.get(hospital)
        if entry is None or entry.schedule_reader_type is None:
            return _dump(wire.UNSUPPORTED)
        used: list[datetime] = []

        def stored_schedule() -> tuple[str, ClinicSchedule]:
            if failure is not None and (read is None or failure.at > read.fetched_at):
                used.append(failure.at)
                return failure.status, ClinicSchedule()
            if read is None:
                raise _NoStoredRead
            used.append(read.fetched_at)
            return "ok", read.schedule

        reader = entry.schedule_reader_type(
            self.ctx.storage, self.fetcher, stored_schedule=stored_schedule
        )
        try:
            result = await wire.run_operation(reader, operation, query, now)
        except _NoStoredRead:
            return _dump(wire.NO_READ)
        return wire.encode_timed(used[0] if used else now, wire.encode_answer(result))

    def _job_table(self) -> RecheckJobs:
        if self._jobs is None:
            self._jobs = RecheckJobs(self._page_store().sql)
        return self._jobs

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


class _NoStoredRead(Exception):
    """The operation needs the schedule and the object holds no read to answer from."""


def _dump(body: dict[str, Any]) -> str:
    return json.dumps(body)
