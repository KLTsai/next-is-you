"""The daily recheck's stepped read of a department page (#369, #346, ADR 0008).

The recheck tick never awaits a whole-page read. It asks the department page's
reader object for a complete read of the same Taipei day; with none, the object
records one job here and steps the read by its own alarm: one store step, then
one scan step per alarm (`schedule_page_store`, `schedule_page_scan`). The job is
the object's one place that says when its next alarm is due, so a retry time
(#343) joins the same list.

Each alarm is set a short `ALARM_GAP` in the future. A read with no step for
`LEASE` (30 s) is dropped, and an alarm set for the current time stalled the
chain in #170, so the gap is fixed at about 1 s, far under the lease. A 內科 read
is 1 store step and 61 scan steps, about 70 s per read.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from next_is_you.schedule_page_store import LEASE, Sql

ALARM_GAP = timedelta(seconds=1)
# A job whose alarm chain broke (no step for twice the lease) is started again.
STUCK_AFTER = LEASE * 2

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
    """The one job row of the reader object, in its SQLite storage."""

    def __init__(self, sql: Sql) -> None:
        self._sql = sql
        sql.execute(_SCHEMA)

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

    def start(self, hospital: str, department: str, today: date, now: datetime) -> None:
        self._put(
            RecheckJob(hospital, department, today, STORE, "", 0, now + ALARM_GAP, now)
        )

    def stored(self, job: RecheckJob, read_id: str, now: datetime) -> None:
        self._put(_moved(job, SCAN, read_id, 0, now))

    def retry_store(self, job: RecheckJob, now: datetime) -> None:
        self._put(_moved(job, STORE, "", 0, now))

    def next_step(self, job: RecheckJob, step: int, now: datetime) -> None:
        self._put(_moved(job, SCAN, job.read_id, step, now))

    def refused(self, job: RecheckJob, now: datetime) -> None:
        self._put(_moved(job, REFUSED, "", 0, now))

    def clear(self) -> None:
        self._sql.execute("DELETE FROM recheck_job WHERE id = 1")

    def pending_times(self) -> list[datetime]:
        """When the reader object next has something to do, for its one alarm.

        #343 adds its retry time to this list.
        """
        job = self.get()
        return [] if job is None or job.phase == REFUSED else [job.due_at]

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
