"""The Durable Object the reader Worker runs: the clinic schedule read (ADR 0008).

It lives in its own Worker, apart from `SystemSendGate`, so a CPU or memory
overrun here, or a deploy of this Worker, cannot reach a running visit's read or
its LINE sends. It has no D1 binding and writes nothing to D1. It answers with
the match result and with a refusal as a refusal; the main Worker records the
draft's source status and the reading stop. It does not ask the paused service
module either: the main Worker did, before it called.

One object serves each department page. It reads the schedule page only in
steps (the main Worker's `advance_rpc`, or its own alarm) and answers the
clinic picker, Start and the daily recheck from the complete read it stores;
no call reads a whole page (#371).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from next_is_you import schedule_wire as wire
from next_is_you.domain import ClinicMatch, MatchKind, RefusedRead, SourceRefused
from next_is_you.hospital_registry import HOSPITAL_REGISTRY, require_registered
from next_is_you.ntuh_reader import Fetcher, WorkersFetcher
from next_is_you.ntuh_clinic_schedule import ClinicSchedule
from next_is_you.page_markers import REFUSING_STATUSES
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
    TOO_LARGE,
    Deadline,
    PageRead,
    PageReader,
    PageStore,
    ReadFailure,
    Sql,
    WorkersSql,
    js_deadline,
    log_line,
)

from next_is_you.schedule_recheck import (
    FIRST_RETRY_AFTER,
    REFUSED,
    SCAN,
    STORE,
    RecheckJobs,
    is_stuck,
)
from next_is_you.storage import TAIPEI

try:
    # The local stand-in below is not the Workers class's subtype.
    from workers import DurableObject as _DurableObjectBase  # pyright: ignore[reportAssignmentType]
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
        self._pages: PageReader | None = None
        self._store: PageStore | None = None
        self._scan: PageScanner | None = None
        self._jobs: RecheckJobs | None = None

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
        `answer_rpc` which). A complete read counts as done within Start's 60 s,
        or for the clinic picker (`for` "picker", #371) within 4 hours of the
        same Taipei day. A `pre_live` read is stepped on for its whole 60 s, so
        one slower than Start's own limit is still one read of the page (#427).
        The store step asks the hospital, so it runs only with `may_fetch`;
        without it the answer is `needs_fetch`, and the main Worker checks that
        this environment may read before it asks again.
        """
        try:
            body = json.loads(request_json)
            require_registered(str(body["hospital"]))
            department_code = str(body["department_code"])
            may_fetch = body.get("may_fetch") is True
            since = body.get("since")
            pressed = datetime.fromisoformat(since) if since else None
            picker = body.get("for") == wire.FOR_PICKER
            pre_live = body.get("pre_live") is True
        except Exception:
            return _dump(wire.UNSUPPORTED)
        if not pre_live and (untold := self._untold_refusal()):
            return _dump({"read": wire.DONE} | wire.encode_refusal(untold))
        if pre_live and since and self._page_store().pre_live_ended(since):
            # A step still on its way when the read ended asks nothing more.
            return _dump({"read": wire.DONE})
        began = self.clock()
        step = await self._advance(
            department_code, may_fetch, pressed, picker, pre_live
        )
        # A refusal is told at the step that meets it, so the main Worker records
        # the stop even when the page never asks again.
        failure = self._page_store().failure()
        refused = (
            SourceRefused.from_code(failure.status)
            if failure is not None and failure.at >= (pressed or began)
            else None
        )
        answer = {"read": step}
        if refused is not None:
            answer |= wire.encode_refusal(refused)
        return _dump(answer)

    async def _advance(
        self,
        department_code: str,
        may_fetch: bool,
        pressed: datetime | None,
        picker: bool,
        pre_live: bool,
    ) -> str:
        at = self.clock()
        scanner = self._scanner()
        scanner.expire(at)
        fetched_at = scanner.complete_fetched_at()
        # The picker has one window, for a finished read and for one still being
        # scanned. Start has two bounds of its own.
        if picker:
            oldest_done = oldest_joined = wire.picker_oldest(at)
        else:
            oldest_done = at - wire.START_FRESHNESS
            oldest_joined = (
                oldest_done if pre_live else at - wire.START_TAKES_OVER_WITHIN
            )
        if fetched_at is not None and fetched_at >= oldest_done:
            return wire.DONE
        page = self._page_store().stored()
        if (
            page is not None
            and page.fetched_at is not None
            and page.fetched_at >= oldest_joined
        ):
            step = scanner.step(
                page.read_id,
                scanner.next_step(page.read_id),
                # The page's `MM/DD` columns are read against the day the page
                # was fetched, not the day of this step: a step after midnight
                # would put a page fetched on 12/31 into the wrong year.
                page.fetched_at.astimezone(TAIPEI).date(),
                at,
            )
            _log_step(department_code, step)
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
        self._note_store_failure(result)
        return wire.DONE

    async def forget_rpc(self) -> str:
        """Drop everything read of this page, so the next read is a fresh one.

        The captain cleared the hospital's reading stop: no stored page, failure,
        refused job or retry time may answer or hold back what comes next.
        """
        self._page_store().forget()
        self._job_table().forget()
        return _dump({"forgotten": True})

    async def end_pre_live_rpc(self, request_json: str) -> str:
        """End the captain's pre-live read and keep nothing of it (#427).

        Answers what the read came to, then drops every stored page, so no
        Start, picker or daily recheck answers from it. Its start also calls
        this, with an empty `since`, to drop what was there before, so what the
        object holds at the end is this read's. Asked again for the same `since`,
        because its answer was lost, it answers the same.
        """
        try:
            since = str(json.loads(request_json)["since"])
        except Exception:
            return _dump(wire.UNSUPPORTED)
        store = self._page_store()
        failure = store.failure()
        refused = None if failure is None else SourceRefused.from_code(failure.status)
        if self._scanner().complete_fetched_at() is not None:
            read = wire.PRE_LIVE_COMPLETE
        elif failure is None:
            read = wire.PRE_LIVE_UNFINISHED
        elif refused is not None:
            read = wire.PRE_LIVE_REFUSED
        else:
            read = wire.PRE_LIVE_FAILED
        if read == wire.PRE_LIVE_UNFINISHED:
            read = store.pre_live_result(since) or read
        # Kept, and read back, with what a redirect recorded.
        if kept := SourceRefused.from_code(read):
            read, refused = wire.PRE_LIVE_REFUSED, kept
        if read != wire.PRE_LIVE_REFUSED:
            refused = None
        store.forget()
        if since:
            store.end_pre_live(since, read if refused is None else refused.code())
        answer: dict[str, Any] = {"read": read}
        if refused is not None:
            answer |= wire.encode_refusal(refused)
        return _dump(answer)

    def _note_store_failure(self, result: PageRead) -> None:
        if result.status == PAGE_REFUSED:
            self._note_failure(SourceRefused(result.redirect).code())
        else:
            reasons = {TOO_LARGE: "schema_drift"}
            self._note_failure(reasons.get(result.status, "no_observation"))

    def _note_scan_failure(self, step: StepResult, at: datetime) -> None:
        if step.outcome == UNREADABLE:
            refused = step.status in REFUSING_STATUSES
            self._note_failure(
                SourceRefused().code() if refused else str(step.status), at
            )

    def _note_failure(self, status: str, at: datetime | None = None) -> None:
        """Keep why the read failed, for the pages that were waiting for it."""
        self._page_store().record_failure(status, at or self.clock())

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
        if refused := self._untold_refusal():
            answer = wire.encode_answer(refused)
            return wire.encode_timed(now, answer, None)
        read = self._complete_read()
        failure = self._page_store().failure() if after_read else None
        if oldest is not None:
            read = None if read is None or read.fetched_at < oldest else read
            failure = None if failure is None or failure.at < oldest else failure
        return await self._answer_from(read, hospital, operation, query, now, failure)

    async def recheck_rpc(self, request_json: str) -> str:
        """The daily recheck's call: answer from today's read, or start one and return.

        Two calls ask the hospital at once, neither for the clinic schedule
        page: a visit-day clinic list (`_visit_day_roster`), and the live list
        behind a visit-day check (`_ask_live_list`).

        With a complete read of the same Taipei day, fetched since the time the
        request names if it names one (#484), answers as `answer_rpc`.
        Without, starts a read job if none is running and the day's retry
        schedule allows one (`schedule_recheck`), and answers `no_read` at once:
        this call never awaits the schedule page. The alarm steps the read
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
        if refused := self._untold_refusal():
            return _dump(wire.encode_refusal(refused))
        jobs = self._job_table()
        if operation == wire.LIST_CLINICS and query.visit_date == today:
            return await self._visit_day_roster(hospital, query, now, at)
        since = wire.fetched_since(request_json)
        read = self._complete_read()
        answer = None
        if (
            read is not None
            and read.fetched_at.astimezone(TAIPEI).date() == today
            and (since is None or read.fetched_at >= since)
        ):
            answer = await self._answer_from(read, hospital, operation, query, now)
            if (
                since is not None
                and operation == wire.MATCH_TODAY
                and _not_on_clinic_schedule(answer)
            ):
                return await self._ask_live_list(
                    hospital,
                    query,
                    answer,
                    since,
                    wire.started_at(request_json),
                    at,
                )
            if since is None or not _cannot_say(answer):
                return answer
        # The visit-day check asks again when the read could not say, on a
        # failed read's times. A read someone else made has none yet: it waits
        # as long as a first retry.
        if (
            answer is not None
            and read is not None
            and since is not None
            and not jobs.has_check_read(since)
            and at < read.fetched_at + FIRST_RETRY_AFTER
        ):
            return answer
        job = jobs.get()
        if job is None or is_stuck(job, at):
            if jobs.start(
                hospital,
                query.department_code,
                today,
                at,
                since,
                wire.started_at(request_json),
            ):
                await self._arm()
        return answer or _dump(wire.NO_READ)

    def _untold_refusal(self) -> SourceRefused | None:
        """A refusal the alarm met that the main Worker has not been told of.

        It is told once, to whichever call comes first, and recorded there.
        """
        jobs = self._job_table()
        job = jobs.get()
        if job is None or job.phase != REFUSED:
            return None
        jobs.clear()
        refused = SourceRefused.from_code(job.read_id) or SourceRefused()
        # A redirect is over with its day, told or not.
        today = self.clock().astimezone(TAIPEI).date()
        if refused.redirect is not None and job.today != today:
            return None
        return refused

    async def _visit_day_roster(
        self, hospital: str, query: Any, now: datetime, at: datetime
    ) -> str:
        """The visit day's live cards, which need no schedule read (#150).

        A try that lists no clinic is retried on the schedule read's times, so a
        tick every minute never asks the hospital every minute.
        """
        today = at.astimezone(TAIPEI).date()
        jobs = self._job_table()
        if not jobs.roster_due(today, at):
            return _dump(wire.NO_READ)
        answer = await self._answer_from(None, hospital, wire.LIST_CLINICS, query, now)
        timed = None if wire.is_unsupported(answer) else wire.decode_timed(answer)
        roster = None if timed is None else wire.decode_roster(timed[1])
        if (
            roster is None
            or isinstance(roster, SourceRefused)
            or not roster.available
            or not roster.clinics
        ):
            jobs.roster_failed(today, at)
        return answer

    async def _ask_live_list(
        self,
        hospital: str,
        query: Any,
        answer: str,
        since: datetime,
        started_at: datetime | None,
        at: datetime,
    ) -> str:
        """The clinic schedule's `answer`, unless the live list shows the card (#525).

        A list that cannot say answers `no_read`, so the visit stays unchecked,
        and it is asked again on the check's retry times.
        """
        jobs = self._job_table()
        if not jobs.live_list_due(since, at, started_at):
            return _dump(wire.NO_READ)
        entry = HOSPITAL_REGISTRY[hospital]
        assert entry.schedule_reader_type is not None  # `answer` came from one
        reader = entry.schedule_reader_type(self.ctx.storage, self.fetcher)
        jobs.live_list_asking(since, at)
        match = await reader.match_live_list(query)
        if isinstance(match, SourceRefused):
            jobs.live_list_refused(since)
            return _dump(wire.encode_refusal(match))
        if match.kind is MatchKind.UNAVAILABLE:
            return _dump(wire.NO_READ)
        jobs.live_list_answered()
        if match.kind is MatchKind.MATCHED:
            return wire.encode_timed(at, wire.encode_answer(match), None)
        return answer

    async def alarm(self, alarm_info: Any = None) -> None:
        """One step of the running read job: the store step, then one scan step."""
        jobs = self._job_table()
        job = jobs.get()
        if job is None:
            return
        at = self.clock()
        since = jobs.check_since(job)
        try:
            if job.phase == STORE and jobs.asked():
                # The object restarted during the request: that read failed.
                jobs.clear()
            elif job.phase == STORE and self._read_on(
                job.today, None if since is None else job.touched_at
            ):
                # A page-driven Start finished a read since the job began (#368).
                jobs.clear()
            elif job.phase == STORE and (page := self._pending_page(since)):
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
                    self._note_store_failure(result)
                    jobs.refused(job, SourceRefused(result.redirect).code(), at)
                else:
                    self._note_store_failure(result)
                    jobs.clear()
            elif job.phase == SCAN:
                step = self._scanner().step(job.read_id, job.step, job.today, at)
                _log_step(job.department_code, step)
                self._note_scan_failure(step, at)
                # `STALE` with a next step: a page-driven Start took this one.
                if step.outcome in (ADVANCED, STALE) and step.next_step is not None:
                    jobs.next_step(job, step.next_step, at)
                elif step.outcome == UNREADABLE and step.status in REFUSING_STATUSES:
                    jobs.refused(job, SourceRefused().code(), at)
                else:
                    jobs.clear()
        except Exception as error:
            # A later tick retries on schedule; the runtime does not retry the alarm.
            print(
                json.dumps({"event": "schedule_recheck_failed", "error": repr(error)})
            )
            jobs.clear()
        await self._arm()

    def _read_on(self, day: date, since: datetime | None) -> bool:
        """Whether the object holds a complete read of this Taipei day, since `since`.

        The visit-day check's job passes when it began: an older read is the one
        that could not answer.
        """
        fetched_at = self._scanner().complete_fetched_at()
        return (
            fetched_at is not None
            and fetched_at.astimezone(TAIPEI).date() == day
            and (since is None or fetched_at >= since)
        )

    def _pending_page(self, since: datetime | None) -> str | None:
        """The read id of a page stored since `since` that still waits for its scan."""
        self._scanner().expire(self.clock())
        page = self._page_store().stored()
        if page is None or page.fetched_at is None:
            return None
        return page.read_id if since is None or page.fetched_at >= since else None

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
        # The time the schedule was read or failed, and whether it came from a
        # complete read, once the operation asks for the schedule.
        used: list[tuple[datetime, bool]] = []

        def stored_schedule() -> tuple[str, ClinicSchedule]:
            if failure is not None and (read is None or failure.at > read.fetched_at):
                used.append((failure.at, False))
                if refused := SourceRefused.from_code(failure.status):
                    raise RefusedRead(refused)
                return failure.status, ClinicSchedule()
            if read is None:
                raise _NoStoredRead
            used.append((read.fetched_at, True))
            return "ok", read.schedule

        reader = entry.schedule_reader_type(
            self.ctx.storage, self.fetcher, stored_schedule=stored_schedule
        )
        try:
            result = await wire.run_operation(reader, operation, query, now)
        except _NoStoredRead:
            return _dump(wire.NO_READ)
        at, from_read = used[0] if used else (now, False)
        return wire.encode_timed(
            at, wire.encode_answer(result), at if from_read else None
        )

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


def _log_step(department_code: str, step: StepResult) -> None:
    print(json.dumps({"event": "schedule_page_scan_step"} | step.figures()))
    if step.doubt is not None:
        # Evidence of a page that read whole yet not as expected.
        print(
            json.dumps(
                {
                    "event": "ntuh_schedule_read_with_doubt",
                    "department": department_code,
                }
                | step.doubt
            )
        )


class _NoStoredRead(Exception):
    """The operation needs the schedule and the object holds no read to answer from."""


def _decoded_match(answer: str) -> ClinicMatch | None:
    """The match in an answer, or `None` when it holds none or a refusal."""
    timed = None if wire.is_unsupported(answer) else wire.decode_timed(answer)
    if timed is None:
        return None
    match = wire.decode_match(timed[1])
    return None if isinstance(match, SourceRefused) else match


def _cannot_say(answer: str) -> bool:
    """Whether a complete read's answer to a match is that it cannot tell."""
    match = _decoded_match(answer)
    return (
        match is not None
        and match.kind is MatchKind.UNAVAILABLE
        and match.reason in ("schema_drift", "no_observation")
    )


def _not_on_clinic_schedule(answer: str) -> bool:
    """Whether a match's answer is that the clinic schedule has no such clinic."""
    match = _decoded_match(answer)
    return match is not None and match.kind in (
        MatchKind.NOT_SCHEDULED,
        MatchKind.MOVED,
        MatchKind.SESSION_NOT_OFFERED,
    )


def _dump(body: dict[str, Any]) -> str:
    return json.dumps(body)
