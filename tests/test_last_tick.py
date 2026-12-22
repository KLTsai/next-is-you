"""`last_tick_at` is the tick time of the last tick that ran to its end (#455)."""

import sqlite3
from collections import Counter
from datetime import datetime, timezone

import pytest

from local_d1 import LocalD1
from next_is_you.paused_service import PausedService, SendInterruptionReason
from next_is_you.send_gate import SystemSendGate
from send_gate_support import (
    LocalContext,
    LocalDurableStorage,
    make_gate,
    seed,
    set_checked_in,
)


async def last_tick(gate: SystemSendGate) -> str | None:
    return (await gate.scheduler_status())["last_tick_at"]


@pytest.mark.asyncio
async def test_a_tick_that_raises_and_its_retry_leave_the_last_tick_unchanged():
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await gate.alarm_tick("2026-09-27T13:00:00Z")

    # The tick reads this table partway through; the check before it does not.
    database.connection.execute("ALTER TABLE outbound_events RENAME TO away")
    for when in ("2026-09-27T13:01:00Z", "2026-09-27T13:01:02Z"):
        with pytest.raises(sqlite3.OperationalError, match="outbound_events"):
            await gate.alarm_tick(when)
        assert await last_tick(gate) == "2026-09-27T13:00:00+00:00"

    database.connection.execute("ALTER TABLE away RENAME TO outbound_events")
    await gate.alarm_tick("2026-09-27T13:02:00Z")
    assert await last_tick(gate) == "2026-09-27T13:02:00+00:00"


@pytest.mark.asyncio
async def test_a_tick_held_by_a_send_interruption_has_run_to_its_end():
    gate = make_gate(LocalD1())
    await PausedService(gate.ctx.storage, gate.env).interrupt_send(
        SendInterruptionReason.MANUAL_HOLD,
        datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc),
    )
    result = await gate.alarm_tick("2026-09-27T13:00:00Z")
    assert result["held"] is True
    assert await last_tick(gate) == "2026-09-27T13:00:00+00:00"


@pytest.mark.asyncio
async def test_a_tick_in_an_environment_that_is_not_live_has_run_to_its_end():
    gate = SystemSendGate(
        LocalContext(), {"DB": LocalD1(), "NIY_ENVIRONMENT": "staging"}
    )
    result = await gate.alarm_tick("2026-09-27T13:00:00Z")
    assert result["line_unavailable_reason"] == "not_live"
    assert await last_tick(gate) == "2026-09-27T13:00:00+00:00"


class CountingStorage(LocalDurableStorage):
    """Counts the calls that write a Durable Object row, by key."""

    def __init__(self) -> None:
        super().__init__()
        self.written: Counter[str] = Counter()

    async def put(self, key, value) -> None:
        self.written[key] += 1
        await super().put(key, value)

    async def setAlarm(self, scheduled_time: int) -> None:
        self.written["alarm"] += 1
        await super().setAlarm(scheduled_time)


@pytest.mark.asyncio
async def test_an_idle_tick_writes_no_more_rows_than_before():
    storage = CountingStorage()
    gate = make_gate(LocalD1(), storage)
    await gate.alarm_tick("2026-09-27T13:00:00Z")
    storage.written.clear()
    await gate.alarm_tick("2026-09-27T13:05:00Z")
    # The rows origin/main 96c7ddb writes for the same tick.
    assert storage.written <= Counter(alarm=1, last_tick_at=1)


@pytest.mark.asyncio
async def test_a_running_visit_tick_writes_no_more_rows_than_before():
    storage = CountingStorage()
    gate = make_gate(LocalD1(), storage)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.alarm_tick("2026-09-27T13:00:00Z")
    storage.written.clear()
    await gate.alarm_tick("2026-09-27T13:01:00Z")
    # The rows origin/main 96c7ddb writes for the same tick.
    assert storage.written <= Counter(
        alarm=2, last_tick_at=1, scheduler_ledger_digest=1
    )
