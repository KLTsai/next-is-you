"""A source that switches between schedules and the clock helpers the visit-day tests share."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from ntuh_reads import ListRead
from ntuh_reader_support import (
    FakeSource,
    SCHEDULE_FIRST_VISIT,
    gate_with_visit,
    seed_ntuh_at,
)


TAIPEI = timezone(timedelta(hours=8))


class SwitchableSource(FakeSource):
    """A source whose light table changes between reads, whatever the read count."""

    def __init__(self, page: ListRead, **kwargs) -> None:
        super().__init__(page, **kwargs)
        self._page = page

    @property
    def page(self) -> ListRead:
        return self._page

    @page.setter
    def page(self, page: ListRead) -> None:
        self._page = self.script[0] = page


def at(day, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TAIPEI)


# The day-3 Start and the visit-day tick below use the schedule fixture's first
# clinic: a schedule-picked `03/合成醫師甲/角膜` in the morning. The hospital shows
# that clinic on the visit day as the card `03 診 / 合成醫師甲 / 普通門診`, the shape
# captured on 2026-11-20.
MORNING_CLINIC = "03/合成醫師甲/角膜"


VISIT_DAY = SCHEDULE_FIRST_VISIT


async def started_three_days_ahead(source, *, patient: int = 14):
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(
        database,
        gate,
        "v",
        VISIT_DAY,
        clinic_code=MORNING_CLINIC,
        session="morning",
        patient=patient,
    )
    started = await gate.start_visit(
        "v", at(VISIT_DAY - timedelta(days=3), 14).isoformat()
    )
    assert started == {"state": "active"}
    return database, gate


async def tick_every_minute(gate, start: datetime, end: datetime) -> int:
    """Run the one-minute cron from start to end inclusive; return events made."""
    created = 0
    now = start
    while now <= end:
        created += (await gate.scheduled_tick(now.isoformat()))["events_created"]
        now += timedelta(minutes=1)
    return created
