"""The daily recheck's stepped read of a department page (#369, #346, ADR 0008).

The recheck tick never awaits a whole-page read. It asks the department page's
reader object for a complete read of the same Taipei day; with none, the object
records one job here and steps the read by its own alarm: one store step, then
one scan step per alarm (`schedule_page_store`, `schedule_page_scan`). The job is
the object's one place that says when its next alarm is due.

A read that fails is retried 30 minutes after it started, then hourly, at most 5
times in a Taipei day, then not until the next day (#343). So a page that keeps
failing costs the hospital at most 6 requests a day, however many drafts and
ticks ask. The count and the retry time are kept here, per department page, and
are taken when a read starts, so a read that ends in any way, or never ends, is
counted. A retry is started by the next recheck call at or after its time, never
by an alarm: only the main Worker knows whether the page may still be read (the
environment is live, a draft still needs it, the paused service module). A hospital's
reading stop holds those calls, so nothing here is retried while it is in force.

The visit-day check (#484) asks for a read fetched since its own time. Its reads
are counted apart, per that time: neither the day's reads above nor their retry
time hold it back. A failed one is retried 30 minutes after it started, then
hourly, for as long as the main Worker still asks, which is until the session's
published start. A read that completes but cannot answer for the visit is retried
on the same times. One exception to the wait: a visit started after the last of
these reads began gets one more, so each Start adds at most one read.

When the clinic schedule alone says a visit's clinic is not on it, the check
asks the day's live list (#525). A list that cannot say is retried on the same
times, with the same exception. A refused list is not asked again for that
check's time.

No read starts from 21:50 Taipei time on, and a start held back this way is not
counted. The main Worker stops calling at 22:00 and learns of a refusal only by
calling, so these last minutes let it record the stop on the day of the read.

Each alarm is set a short `ALARM_GAP` in the future. A read with no step for
`LEASE` (30 s) is dropped, and an alarm set for the current time stalled the
chain in #170, so the gap is fixed at about 1 s, far under the lease. A 內科 read
is 1 store step and 61 scan steps, about 70 s per read.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from next_is_you.schedule_page_store import LEASE, Sql
from next_is_you.storage import TAIPEI

ALARM_GAP = timedelta(seconds=1)
# A job whose alarm chain broke (no step for twice the lease) gives way to a new
# one, at the next time the retry schedule allows.
STUCK_AFTER = LEASE * 2

# Reads a day for one page: the first try and 5 retries.
READS_A_DAY = 6
FIRST_RETRY_AFTER = timedelta(minutes=30)
LATER_RETRY_AFTER = timedelta(hours=1)
# The Taipei time from which no new read starts.
NO_START_FROM = time(21, 50)

STORE = "store"
SCAN = "scan"
REFUSED = "refused"

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS recheck_job ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), hospital TEXT NOT NULL,"
    " department_code TEXT NOT NULL, today TEXT NOT NULL, phase TEXT NOT NULL,"
    " read_id TEXT NOT NULL, step INTEGER NOT NULL, due_at TEXT NOT NULL,"
    " touched_at TEXT NOT NULL)"
)
_ATTEMPTS_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS recheck_attempts ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), today TEXT NOT NULL,"
    " reads INTEGER NOT NULL, retry_at TEXT NOT NULL, asked INTEGER NOT NULL)"
)

# The visit-day check's reads of the day (#484), for the check's time `since`.
_CHECK_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS recheck_visit_day ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), since TEXT NOT NULL,"
    " reads INTEGER NOT NULL, retry_at TEXT NOT NULL, read_at TEXT NOT NULL)"
)

# The visit-day check's unanswered tries at the live list (#525), for the
# check's time `since`.
_LIVE_LIST_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS live_list_tries ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), since TEXT NOT NULL,"
    " tries INTEGER NOT NULL, retry_at TEXT NOT NULL, tried_at TEXT NOT NULL)"
)

# The visit day's live cards, asked for drafts that name no clinic (#150). Only
# a try that found no clinic is counted, on the schedule read's retry times.
_ROSTER_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS roster_failures ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), today TEXT NOT NULL,"
    " tries INTEGER NOT NULL, retry_at TEXT NOT NULL)"
)


@dataclass(frozen=True, slots=True)
class RecheckJob:
    hospital: str
    department_code: str
    today: date
    phase: str
    read_id: str
    step: int
    due_at: datetime
    touched_at: datetime


class RecheckJobs:
    """The reader object's one job and its reads of the day, in its SQLite storage."""

    def __init__(self, sql: Sql) -> None:
        self._sql = sql
        sql.execute(_SCHEMA)
        sql.execute(_ATTEMPTS_SCHEMA)
        sql.execute(_ROSTER_SCHEMA)
        sql.execute(_CHECK_SCHEMA)
        sql.execute(_LIVE_LIST_SCHEMA)

    def get(self) -> RecheckJob | None:
        rows = self._sql.execute(
            "SELECT hospital, department_code, today, phase, read_id, step,"
            " due_at, touched_at FROM recheck_job WHERE id = 1"
        )
        if not rows:
            return None
        hospital, department, today, phase, read_id, step, due, touched = rows[0]
        return RecheckJob(
            str(hospital),
            str(department),
            date.fromisoformat(today),
            str(phase),
            str(read_id),
            int(step),
            datetime.fromisoformat(due),
            datetime.fromisoformat(touched),
        )

    def start(
        self,
        hospital: str,
        department: str,
        today: date,
        now: datetime,
        since: datetime | None = None,
        started_at: datetime | None = None,
    ) -> bool:
        """Start a read of the page, if the time and the retry schedule allow one.

        With `since`, the read is the visit-day check's (#484), asked for a visit
        last started at `started_at`.
        """
        if now.astimezone(TAIPEI).time() >= NO_START_FROM:
            return False
        if since is None:
            if not self._take_read(today, now):
                return False
        elif not self._take_check_read(since, now, started_at):
            return False
        self._put(
            RecheckJob(hospital, department, today, STORE, "", 0, now + ALARM_GAP, now)
        )
        return True

    def storing(self, job: RecheckJob, now: datetime) -> None:
        """Record that the store step's request to the hospital is out.

        The job keeps its phase: a reader rolled back to an earlier version must
        find only phases it knows.
        """
        self._sql.execute("UPDATE recheck_attempts SET asked = 1 WHERE id = 1")
        self._put(_moved(job, STORE, "", 0, now))

    def asked(self) -> bool:
        """Whether the started read has already sent its request."""
        rows = self._sql.execute("SELECT asked FROM recheck_attempts WHERE id = 1")
        return bool(rows) and bool(rows[0][0])

    def stored(self, job: RecheckJob, read_id: str, now: datetime) -> None:
        self._put(_moved(job, SCAN, read_id, 0, now))

    def next_step(self, job: RecheckJob, step: int, now: datetime) -> None:
        self._put(_moved(job, SCAN, job.read_id, step, now))

    def refused(self, job: RecheckJob, code: str, now: datetime) -> None:
        """`code` says what the source answered; it is kept where a read id is."""
        self._put(_moved(job, REFUSED, code, 0, now))

    def forget(self) -> None:
        """Drop the job and every count and retry time."""
        for table in (
            "recheck_job",
            "recheck_attempts",
            "recheck_visit_day",
            "live_list_tries",
            "roster_failures",
        ):
            self._sql.execute(f"DELETE FROM {table}")

    def clear(self) -> None:
        self._sql.execute("DELETE FROM recheck_job WHERE id = 1")

    def check_since(self, job: RecheckJob) -> datetime | None:
        """The check time `job` reads for, if it is the visit-day check's read.

        Asked before the job's first step, while it still says when it began.
        """
        rows = self._sql.execute(
            "SELECT since, read_at FROM recheck_visit_day WHERE id = 1"
        )
        if not rows or datetime.fromisoformat(rows[0][1]) != job.touched_at:
            return None
        return datetime.fromisoformat(rows[0][0])

    def has_check_read(self, since: datetime) -> bool:
        """Whether the visit-day check of `since` has taken a read."""
        rows = self._sql.execute("SELECT since FROM recheck_visit_day WHERE id = 1")
        return bool(rows) and datetime.fromisoformat(rows[0][0]) == since

    def next_due(self) -> datetime | None:
        """When the reader object next has something to do, for its one alarm."""
        job = self.get()
        return None if job is None or job.phase == REFUSED else job.due_at

    def roster_due(self, today: date, now: datetime) -> bool:
        """Whether the visit day's cards may be asked for now."""
        tries, retry_at = self._roster_failures(today)
        return tries < READS_A_DAY and (retry_at is None or now >= retry_at)

    def roster_failed(self, today: date, now: datetime) -> None:
        """Record that asking for the visit day's cards gave no clinic."""
        tries, _ = self._roster_failures(today)
        wait = FIRST_RETRY_AFTER if tries == 0 else LATER_RETRY_AFTER
        self._sql.execute(
            "INSERT OR REPLACE INTO roster_failures (id, today, tries, retry_at)"
            " VALUES (1, ?, ?, ?)",
            today.isoformat(),
            tries + 1,
            (now + wait).isoformat(),
        )

    def live_list_due(
        self, since: datetime, now: datetime, started_at: datetime | None
    ) -> bool:
        """Whether the visit-day check of `since` may ask for the live list now."""
        rows = self._sql.execute(
            "SELECT since, retry_at, tried_at FROM live_list_tries WHERE id = 1"
        )
        if not rows or datetime.fromisoformat(rows[0][0]) != since:
            return True
        return now >= datetime.fromisoformat(rows[0][1]) or (
            started_at is not None and started_at > datetime.fromisoformat(rows[0][2])
        )

    def live_list_asking(self, since: datetime, now: datetime) -> None:
        """Count a try before its request is out, so no other call repeats it."""
        rows = self._sql.execute(
            "SELECT since, tries FROM live_list_tries WHERE id = 1"
        )
        tries = 0
        if rows and datetime.fromisoformat(rows[0][0]) == since:
            tries = int(rows[0][1])
        wait = FIRST_RETRY_AFTER if tries == 0 else LATER_RETRY_AFTER
        self._put_live_list(since, tries + 1, now + wait, now)

    def live_list_answered(self) -> None:
        """The list answered, so the next visit to ask is not held back."""
        self._sql.execute("DELETE FROM live_list_tries WHERE id = 1")

    def live_list_refused(self, since: datetime) -> None:
        """The source refused the list: the check of `since` asks no more."""
        never = datetime.max.replace(tzinfo=TAIPEI)
        self._put_live_list(since, 1, never, never)

    def _put_live_list(
        self, since: datetime, tries: int, retry_at: datetime, tried_at: datetime
    ) -> None:
        self._sql.execute(
            "INSERT OR REPLACE INTO live_list_tries"
            " (id, since, tries, retry_at, tried_at) VALUES (1, ?, ?, ?, ?)",
            since.isoformat(),
            tries,
            retry_at.isoformat(),
            tried_at.isoformat(),
        )

    def _roster_failures(self, today: date) -> tuple[int, datetime | None]:
        rows = self._sql.execute(
            "SELECT today, tries, retry_at FROM roster_failures WHERE id = 1"
        )
        if not rows or rows[0][0] != today.isoformat():
            return 0, None
        return int(rows[0][1]), datetime.fromisoformat(rows[0][2])

    def _take_read(self, today: date, now: datetime) -> bool:
        rows = self._sql.execute(
            "SELECT today, reads, retry_at FROM recheck_attempts WHERE id = 1"
        )
        reads = 0
        if rows and rows[0][0] == today.isoformat():
            reads = int(rows[0][1])
            if reads >= READS_A_DAY or now < datetime.fromisoformat(rows[0][2]):
                return False
        wait = FIRST_RETRY_AFTER if reads == 0 else LATER_RETRY_AFTER
        self._sql.execute(
            "INSERT OR REPLACE INTO recheck_attempts"
            " (id, today, reads, retry_at, asked) VALUES (1, ?, ?, ?, 0)",
            today.isoformat(),
            reads + 1,
            (now + wait).isoformat(),
        )
        return True

    def _take_check_read(
        self, since: datetime, now: datetime, started_at: datetime | None
    ) -> bool:
        rows = self._sql.execute(
            "SELECT since, reads, retry_at, read_at FROM recheck_visit_day WHERE id = 1"
        )
        reads = 0
        if rows and datetime.fromisoformat(rows[0][0]) == since:
            started_since = (
                started_at is not None
                and started_at > datetime.fromisoformat(rows[0][3])
            )
            if now < datetime.fromisoformat(rows[0][2]) and not started_since:
                return False
            reads = int(rows[0][1])
        wait = FIRST_RETRY_AFTER if reads == 0 else LATER_RETRY_AFTER
        self._sql.execute(
            "INSERT OR REPLACE INTO recheck_visit_day"
            " (id, since, reads, retry_at, read_at) VALUES (1, ?, ?, ?, ?)",
            since.isoformat(),
            reads + 1,
            (now + wait).isoformat(),
            now.isoformat(),
        )
        # `asked` is kept in the day's row, made here if there is none yet: this
        # read's request is not out.
        self._sql.execute(
            "INSERT INTO recheck_attempts (id, today, reads, retry_at, asked)"
            " VALUES (1, '', 0, ?, 0) ON CONFLICT (id) DO UPDATE SET asked = 0",
            now.isoformat(),
        )
        return True

    def _put(self, job: RecheckJob) -> None:
        self._sql.execute(
            "INSERT OR REPLACE INTO recheck_job (id, hospital, department_code,"
            " today, phase, read_id, step, due_at, touched_at)"
            " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)",
            job.hospital,
            job.department_code,
            job.today.isoformat(),
            job.phase,
            job.read_id,
            job.step,
            job.due_at.isoformat(),
            job.touched_at.isoformat(),
        )


def is_stuck(job: RecheckJob, now: datetime) -> bool:
    return job.phase != REFUSED and now - job.touched_at > STUCK_AFTER


def _moved(
    job: RecheckJob, phase: str, read_id: str, step: int, now: datetime
) -> RecheckJob:
    return RecheckJob(
        job.hospital,
        job.department_code,
        job.today,
        phase,
        read_id,
        step,
        now + ALARM_GAP,
        now,
    )
