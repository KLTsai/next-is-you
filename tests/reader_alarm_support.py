"""A reader object whose alarm a test fires by hand, on a fake clock (#369)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from next_is_you.domain import MatchQuery
from next_is_you.ntuh_clinic_schedule import parse_schedule
from next_is_you.schedule_page_store import loop_deadline
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from local_do_sql import LocalSql
from ntuh_captures_support import CAPTURES
from ntuh_reader_support import StreamedPage
from send_gate_support import LocalDurableStorage

TAIPEI = timezone(timedelta(hours=8))
# The moment the committed #205 captures were taken (ADR 0006).
CAPTURE_NOW = datetime(2026, 11, 25, 10, 15, tzinfo=TAIPEI)
CAPTURE_DAY = date(2026, 11, 25)


def capture_body(department: str) -> bytes:
    return (CAPTURES / f"schedule_{department}_2026-11-25_1015.html").read_bytes()


def capture_match(department: str) -> MatchQuery:
    """A clinic the capture lists on a later day, as a draft's match query."""
    body = capture_body(department)
    _, whole = parse_schedule(body.decode("utf-8"), CAPTURE_DAY)
    row = next(r for r in whole.rows if r.visit_date > CAPTURE_DAY and r.status == "")
    return MatchQuery(
        "ntuh-main",
        department.upper(),
        row.visit_date,
        row.session,
        f"{row.room}/{row.doctor}/{row.clinic_type}",
    )


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def stepped(worker: ClinicScheduleReader, clock: FakeClock) -> ClinicScheduleReader:
    """The object on in-memory SQLite and a fake clock, as its steps need."""
    worker.open_sql = lambda _, sql=LocalSql(): sql
    worker.deadline = loop_deadline
    worker.clock = clock
    return worker


def streamed(body: bytes) -> StreamedPage:
    """A page served as the Workers fetch API streams it."""
    size = 65_536
    return StreamedPage(lambda: (body[i : i + size] for i in range(0, len(body), size)))


async def fire_one_alarm(
    worker: ClinicScheduleReader,
    storage: LocalDurableStorage,
    clock: FakeClock,
    late: timedelta = timedelta(0),
) -> datetime:
    """Fire the alarm at the time it was set for; the time it was set for."""
    assert storage.alarm is not None
    due = datetime.fromtimestamp(storage.alarm / 1000, tz=TAIPEI)
    clock.now = max(clock.now, due) + late
    storage.alarm = None
    await worker.alarm()
    return due


async def fire_alarms(
    worker: ClinicScheduleReader,
    storage: LocalDurableStorage,
    clock: FakeClock,
    late: timedelta = timedelta(0),
    on_fire: Callable[[datetime], None] | None = None,
) -> int:
    """Fire each alarm at the time it was set for, until none is left."""
    fired = 0
    while storage.alarm is not None:
        due = await fire_one_alarm(worker, storage, clock, late)
        if on_fire is not None:
            on_fire(due)
        fired += 1
        assert fired < 500, "the alarm chain does not end"
    return fired
