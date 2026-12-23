"""The local send gate, its storage and the seeded visit, shared by the tests that drive the gate."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

import next_is_you.send_gate as send_gate_module
from local_d1 import LocalD1
from next_is_you.line_messaging import LinePushResult
from next_is_you.paused_service import PausedService
from next_is_you.send_gate import SystemSendGate


class Clock:
    """The time a test says it is, for the gate and for code that takes a clock.

    Call it for epoch seconds, move it by assigning `now` or calling `set`, and
    call `freeze_gate` to make the gate's own `datetime.now()` read it too.
    """

    def __init__(self, start: datetime | str) -> None:
        self.set(start)

    def __call__(self) -> float:
        return self.now.timestamp()

    def set(self, when: datetime | str) -> None:
        if isinstance(when, str):
            when = datetime.fromisoformat(when.replace("Z", "+00:00"))
        self.now = when.astimezone(timezone.utc)

    def freeze_gate(self, monkeypatch) -> None:
        clock = self

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now

        monkeypatch.setattr(send_gate_module, "datetime", FakeDatetime)


def epoch_ms(when: str) -> int:
    """An alarm's time as the Durable Object storage holds it."""
    return int(datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp() * 1000)


class LocalDurableStorage:
    def __init__(self, state: dict[str, Any] | None = None) -> None:
        self.values = state if state is not None else {}

    async def get(self, key: str) -> Any:
        return self.values.get(key)

    async def put(self, key: str, value: Any) -> None:
        self.values[key] = value

    async def getAlarm(self) -> int | None:
        return self.alarm

    async def setAlarm(self, scheduled_time: int) -> None:
        self.alarm = scheduled_time

    alarm: int | None = None
    # The Durable Object's SQL; a reader test replaces the adapter that opens it.
    sql: Any = None


class CountingStorage(LocalDurableStorage):
    """Counts the calls that write a Durable Object row, by key."""

    def __init__(self) -> None:
        super().__init__()
        self.written: Counter[str] = Counter()

    async def put(self, key: str, value: Any) -> None:
        self.written[key] += 1
        await super().put(key, value)

    async def setAlarm(self, scheduled_time: int) -> None:
        self.written["alarm"] += 1
        await super().setAlarm(scheduled_time)


class LocalContext:
    def __init__(self, storage: LocalDurableStorage | None = None) -> None:
        self.storage = storage or LocalDurableStorage()


def make_gate(
    database: LocalD1,
    storage: LocalDurableStorage | None = None,
) -> SystemSendGate:
    ctx = LocalContext(storage or LocalDurableStorage())
    env = {
        "DB": database,
        "NIY006_LOCAL_TEST_MODE": "1",
        "NIY_ENVIRONMENT": "local-test",
    }
    return SystemSendGate(ctx, env)


async def accept_database_edits(gate: SystemSendGate) -> None:
    """Reconcile the gate with rows a test wrote straight into D1, as an operator does."""
    assert await gate.hold_for_reconciliation()
    assert await gate.resume_after_reconciliation(True)


async def seed(
    gate: SystemSendGate,
    *,
    visit_id: str = "v1",
    recipient_id: str = "r1",
    visit_day: str = "2026-09-27",
    patient_number: int = 85,
    now: str = "2026-09-27T13:00:00Z",
) -> None:
    assert await gate.seed_test_visit(
        visit_id, recipient_id, visit_day, patient_number, now
    )


def checked_in(ahead: int, *, patient: int = 85, highest: int | None = None) -> dict:
    """A page where `patient` is checked in with `ahead` checked-in numbers below it.

    With 12 ahead, only the first checked-in reminder is due.
    """
    progress: dict = {
        "called_in_session": True,
        "numbers": [[patient - 1 - index, "checked_in", None] for index in range(ahead)]
        + [[patient, "checked_in", None]],
    }
    if highest is not None:
        progress["highest_called_number"] = highest
    return progress


async def set_checked_in(
    gate: SystemSendGate, ahead: int, *, patient: int = 85, current: int = 40
) -> None:
    """Script a usable read of a clinic where `patient` is checked in."""
    assert await gate.set_test_observation(
        current, progress=checked_in(ahead, patient=patient)
    )


async def tick(gate: SystemSendGate, when: str = "2026-09-27T13:00:00Z"):
    return await gate.scheduled_tick(when)


class RecordingLine:
    def __init__(self, outcome: str) -> None:
        self.outcome = outcome
        self.requests: list[tuple[str, str, str]] = []

    async def push_text(self, recipient_id: str, text: str, *, retry_key: str):
        self.requests.append((recipient_id, text, retry_key))
        return LinePushResult(self.outcome, 500 if self.outcome == "unknown" else 200)


def a_paused_service() -> PausedService:
    """A paused service module on its own empty storage, for a scheduler under test."""
    return PausedService(
        LocalDurableStorage(),
        {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"},
    )


def a_schedule_check(reader: Any, paused: PausedService | None = None):
    """The schedule check module over a reader object binding, or one scripted double.

    The double answers at the reader object's boundary, so the check reads it as
    it reads the reader Worker (#418).
    """
    from next_is_you.schedule_check import ScheduleCheck
    from next_is_you.schedule_reader_client import ReaderWorkerReaders
    from scripted_reader_support import ScriptedReaderNamespace

    # A reader object's binding is used as it is; a double is scripted behind one.
    namespace = (
        reader if hasattr(reader, "getByName") else ScriptedReaderNamespace(reader)
    )
    return ScheduleCheck(
        ReaderWorkerReaders(namespace),
        paused or a_paused_service(),
    )
