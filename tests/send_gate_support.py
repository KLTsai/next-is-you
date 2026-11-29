"""The local send gate, its storage and the seeded visit, shared by the tests that drive the gate."""

from __future__ import annotations

from typing import Any
from local_d1 import LocalD1
from next_is_you.line_messaging import LinePushResult
from next_is_you.send_gate import SystemSendGate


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


async def tick(gate: SystemSendGate, when: str = "2026-09-27T13:00:00Z"):
    return await gate.scheduled_tick(when)


class RecordingLine:
    def __init__(self, outcome: str) -> None:
        self.outcome = outcome
        self.requests: list[tuple[str, str, str]] = []

    async def push_text(self, recipient_id: str, text: str, *, retry_key: str):
        self.requests.append((recipient_id, text, retry_key))
        return LinePushResult(self.outcome, 500 if self.outcome == "unknown" else 200)
