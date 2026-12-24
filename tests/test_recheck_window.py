"""The daily recheck runs only from 06:00 to 22:00 Taipei time (#343).

Fixture/mock evidence at the scheduler seam: the tick is called with a fixed
time, over a repository that counts its draft queries and the schedule check
over a real reader object.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from next_is_you.scheduler import OutboxScheduler
from next_is_you.storage import TAIPEI
from ntuh_reader_support import FakeSource
from reader_alarm_support import capture_match
from reader_recheck_support import RecheckHarness
from send_gate_support import a_paused_service


class _Drafts:
    """One draft, still unchecked, and a count of the times it was looked for."""

    def __init__(self) -> None:
        self.queries = 0

    async def visits_due_for_recheck(self, today: date) -> list[dict[str, Any]]:
        self.queries += 1
        query = capture_match("oph")
        return [
            {
                "id": "draft-1",
                "state": "draft",
                "hospital": query.hospital,
                "department_code": query.department_code,
                "visit_date": query.visit_date.isoformat(),
                "clinic_session": query.session.value,
                "clinic_code": query.clinic_code,
            }
        ]

    async def set_source_read(self, *args: object) -> None:
        pass

    async def mark_preflight_checked(self, *args: object) -> None:
        pass


async def _tick(now: datetime) -> tuple[int, int]:
    """Draft queries and reader calls made by one tick."""
    drafts, harness = _Drafts(), RecheckHarness(FakeSource())
    harness.clock.now = now
    scheduler = OutboxScheduler(
        drafts,  # type: ignore[arg-type]
        None,
        None,
        lambda: now,
        a_paused_service(),
        harness.check,
    )
    await scheduler.prepare_tick(now)
    return drafts.queries, len(harness.namespace.names)


def _taipei(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 25, hour, minute, tzinfo=TAIPEI)


@pytest.mark.asyncio
@pytest.mark.parametrize("now", [_taipei(6), _taipei(13), _taipei(21, 59)])
async def test_the_recheck_runs_from_six_until_ten_at_night(now: datetime) -> None:
    assert await _tick(now) == (1, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("now", [_taipei(0), _taipei(5, 59), _taipei(22)])
async def test_outside_those_hours_the_tick_asks_for_nothing(now: datetime) -> None:
    assert await _tick(now) == (0, 0)


@pytest.mark.asyncio
async def test_the_hours_are_taipei_time_whatever_zone_the_tick_carries() -> None:
    # 22:00 UTC is 06:00 the next morning in Taipei.
    assert await _tick(datetime(2026, 11, 24, 22, 0, tzinfo=UTC)) == (1, 1)
    assert await _tick(datetime(2026, 11, 25, 14, 0, tzinfo=UTC)) == (0, 0)
