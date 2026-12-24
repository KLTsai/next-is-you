"""Start and Stop during a send interruption (#505).

Fixture/mock evidence: the real send gate over the local database, with the local
test LINE transport and a scripted hospital read.
"""

from __future__ import annotations

import asyncio

import pytest

from local_d1 import LocalD1, LocalStore
from next_is_you.persistence import VisitRepository
from next_is_you.send_gate import SystemSendGate
from send_gate_support import (
    accept_database_edits,
    make_gate,
    seed,
    set_checked_in,
    tick,
)

NOW = "2026-09-27T13:00:00Z"
LATER = "2026-09-27T13:01:00Z"


async def interrupt_by_hand(database: LocalD1, gate: SystemSendGate) -> str:
    assert await gate.hold_for_reconciliation()
    return "manual_hold"


async def interrupt_by_an_outside_change(
    database: LocalD1, gate: SystemSendGate
) -> str:
    """Change the send record outside the gate, and let a tick find it."""
    database.connection.execute(
        "UPDATE visits SET near_last_current_number = 70 WHERE state != 'draft'"
    )
    assert (await tick(gate))["reason"] == "d1_ledger_mismatch"
    return "d1_ledger_mismatch"


INTERRUPTIONS = (interrupt_by_hand, interrupt_by_an_outside_change)


async def line_requests(gate: SystemSendGate) -> list:
    return (await gate.test_snapshot())["line_requests"]


async def interruption_reason(gate: SystemSendGate) -> str | None:
    return (await gate.scheduler_status())["interruption_reason"]


async def visit(database: LocalD1) -> tuple[str, str | None]:
    row = await VisitRepository(LocalStore(database)).get_visit("v1")
    assert row is not None
    return row["state"], row["end_reason"]


async def draft() -> tuple[LocalD1, SystemSendGate]:
    database = LocalD1()
    gate = make_gate(database)
    # An ended visit, so the send record holds a row to change outside the gate.
    await seed(gate, visit_id="earlier", patient_number=60)
    assert await gate.stop_visit("earlier", NOW) == "ended"
    await seed(gate)
    database.connection.execute("UPDATE visits SET state = 'draft' WHERE id = 'v1'")
    await accept_database_edits(gate)
    # A first checked-in reminder is due on this page.
    await set_checked_in(gate, 12)
    return database, gate


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
async def test_start_under_an_interruption_runs_the_visit_and_sends_nothing(
    interrupt,
) -> None:
    database, gate = await draft()
    reason = await interrupt(database, gate)

    assert await gate.start_visit("v1", NOW) == {"state": "active"}

    await tick(gate, LATER)
    assert await line_requests(gate) == []
    assert await interruption_reason(gate) == reason


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
async def test_after_resume_a_visit_started_while_interrupted_sends_from_a_fresh_read(
    interrupt,
) -> None:
    database, gate = await draft()
    await interrupt(database, gate)
    assert await gate.start_visit("v1", NOW) == {"state": "active"}
    # The clinic moved on after Start read it with 12 ahead.
    await set_checked_in(gate, 30)
    assert await gate.resume_after_reconciliation(True)
    assert await line_requests(gate) == []

    await tick(gate, LATER)

    (request,) = await line_requests(gate)
    assert "前面約 30 人" in request["body"]


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", INTERRUPTIONS)
async def test_stop_under_an_interruption_ends_the_visit_for_good(interrupt) -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await interrupt(database, gate)

    assert await gate.stop_visit("v1", NOW) == "ended"

    assert await visit(database) == ("ended", "organizer_stopped")
    assert await gate.resume_after_reconciliation(True)
    await tick(gate, LATER)
    assert await line_requests(gate) == []


@pytest.mark.asyncio
async def test_stop_with_a_message_left_in_flight_ends_the_visit_after_resume() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("wait")
    sending = asyncio.create_task(gate.scheduled_tick(NOW))
    await gate.wait_test_request_started()
    # The request's result is lost: the event stays in flight.
    database.connection.execute(
        """CREATE TRIGGER lose_the_result BEFORE UPDATE OF outcome ON outbound_events
        BEGIN SELECT RAISE(IGNORE); END"""
    )
    await gate.release_test_request()
    assert (await sending)["reason"] == "outbox_settlement_missing"
    database.connection.execute("DROP TRIGGER lose_the_result")
    sent = await line_requests(gate)

    assert await gate.stop_visit("v1", NOW) == "stopping"

    assert await visit(database) == ("stopping", None)
    assert await gate.resume_after_reconciliation(True)
    await tick(gate, LATER)
    assert await visit(database) == ("ended", "organizer_stopped")
    assert await line_requests(gate) == sent
