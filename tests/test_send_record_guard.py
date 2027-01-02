"""Every send-record write in the send gate goes through one guard (#446).

The guard shows in the statements the database receives: the send record is read
to be checked before the first write, sends left in flight are recovered, and the
record is read again after the last write to be saved. Each guarded action is held
to that order, and every public method of the gate has to be listed here, so a new
one cannot skip the guard unnoticed. The last test pins what each action does when
the send record no longer matches.
"""

from __future__ import annotations

import asyncio
import json
import inspect
import re
from contextvars import ContextVar
from datetime import date, datetime

import pytest

from local_d1 import LocalD1
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from send_gate_support import accept_database_edits, make_gate, seed, set_checked_in

NOW = "2026-09-27T13:00:00Z"
SEND_RECORD_WRITE = re.compile(
    r"\s*(INSERT( OR \w+)? INTO|UPDATE|DELETE FROM)\s+"
    r"(visits|visit_recipients|recipients|outbound_events)\b"
)
# The recipients part of the send record's digest; nothing else selects these.
CHECK = "r.line_subject, r.consented_at"
RECOVERY = "invocation_restarted"
# Set for the task running the action under test, not for a tick beside it.
_log: ContextVar[list[str] | None] = ContextVar("log", default=None)


class WatchedD1(LocalD1):
    def prepare(self, sql: str):
        log = _log.get()
        if log is not None:
            if CHECK in sql:
                log.append("check")
            elif SEND_RECORD_WRITE.match(sql):
                log.append("recovery" if RECOVERY in sql else "write")
        return super().prepare(sql)


ACTIONS = {
    "stop_visit": lambda gate: gate.stop_visit("v1", NOW),
    "remove_visit_recipient": lambda gate: gate.remove_visit_recipient("v1", "r2", NOW),
    "withdraw_recipient": lambda gate: gate.withdraw_recipient("r2", NOW),
    "withdraw_recipient_rpc": lambda gate: gate.withdraw_recipient_rpc(
        json.dumps({"recipient_id": "r2", "confirmed_visit_ids": [], "now": NOW})
    ),
    "organizer_signed_in": lambda gate: gate.organizer_signed_in("organizer", NOW),
    "hold_for_reconciliation": lambda gate: gate.hold_for_reconciliation(),
}
# What each action answers and leaves behind on a running visit with r1 and r2:
# the answer, the visit's state, who is on it, who may receive messages, and
# whether the organizer has a recipient record.
OUTCOMES = {
    "stop_visit": ("ended", "ended", {"r1", "r2"}, {"r1", "r2"}, False),
    "remove_visit_recipient": ("done", "active", {"r1"}, {"r1", "r2"}, False),
    "withdraw_recipient": (True, "active", {"r1"}, {"r1"}, False),
    "withdraw_recipient_rpc": (
        '{"ended_visit_ids": []}',
        "active",
        {"r1"},
        {"r1"},
        False,
    ),
    "organizer_signed_in": (None, "active", {"r1", "r2"}, {"r1", "r2"}, True),
    "hold_for_reconciliation": (True, "active", {"r1", "r2"}, {"r1", "r2"}, False),
}
# The gate's other public methods: each reads only, keeps its own steps (the tick
# and Start, #446 non-goals), writes outside the send record or is a test control.
NOT_GUARDED = {
    "alarm",
    "alarm_tick",
    "ensure_alarm",
    "scheduled_tick",
    "start_visit",
    "update_draft",
    "update_draft_rpc",
    "may_read_hospital",
    "record_reading_refusal",
    "clear_reading_stop",
    "resume_after_reconciliation",
    "recovery_held",
    "send_interruption_rpc",
    "pre_live_read",
    "pre_live_schedule_start",
    "may_step_pre_live_schedule",
    "pre_live_schedule_finish",
    "scheduler_status",
    "hospital_reader",
    "list_clinics",
    "restore_test_state",
    "set_test_observation",
    "set_test_line_mode",
    "set_test_line_quota",
    "wait_test_request_started",
    "release_test_request",
    "seed_pending_test_recipient",
    "seed_test_visit",
    "test_snapshot",
}


def test_every_public_gate_method_is_listed_as_guarded_or_not() -> None:
    public = {
        name
        for name, _ in inspect.getmembers(SystemSendGate, inspect.isfunction)
        if not name.startswith("_")
    }

    assert public == set(ACTIONS) | NOT_GUARDED


async def seed_two_recipients(database: LocalD1, gate: SystemSendGate) -> None:
    await seed(gate)
    database.connection.execute(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
        friendship_checked_at, active, created_at) VALUES
        ('r2', 'synthetic-r2', 'Synthetic two', ?, ?, 1, ?)""",
        (NOW, NOW, NOW),
    )
    database.connection.execute(
        "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)"
        " VALUES ('v1', 'r2', ?)",
        (NOW,),
    )
    await accept_database_edits(gate)


async def statements_of(gate: SystemSendGate, action: str) -> list[str]:
    log: list[str] = []
    token = _log.set(log)
    try:
        await ACTIONS[action](gate)
    finally:
        _log.reset(token)
    return log


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ACTIONS)
async def test_an_action_writes_the_send_record_inside_the_guard(action: str) -> None:
    database = WatchedD1()
    gate = make_gate(database)
    await seed_two_recipients(database, gate)

    log = await statements_of(gate, action)

    assert log[:2] == ["check", "recovery"], log
    assert log[-1] == "check", log


@pytest.mark.asyncio
async def test_a_stop_during_a_send_checks_and_saves_around_its_write() -> None:
    database = WatchedD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("wait")
    tick = asyncio.create_task(gate.scheduled_tick(NOW))
    await gate.wait_test_request_started()

    log = await statements_of(gate, "stop_visit")

    await gate.release_test_request()
    await tick
    # The send in flight is left alone.
    assert log == ["check", "write", "check"]


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ACTIONS)
async def test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches(
    action: str,
) -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed_two_recipients(database, gate)
    # Changed outside the gate.
    database.connection.execute(
        "UPDATE visits SET near_last_current_number = 70 WHERE id = 'v1'"
    )

    answer = await ACTIONS[action](gate)

    store = CloudflareD1Store(database)
    visits = VisitRepository(store)
    visit = await visits.get_visit("v1")
    assert visit is not None
    organizer = await IdentityRepository(store).recipient_id("organizer", active=True)
    assert (
        answer,
        visit["state"],
        await visits.selected_recipient_ids("v1"),
        {row["id"] for row in await visits.eligible_recipients()},
        organizer is not None,
    ) == OUTCOMES[action]
    assert await gate.send_interruption_rpc() != ""
    status = await gate.scheduler_status()
    assert status["interruption_reason"] == "d1_ledger_mismatch"


@pytest.mark.asyncio
async def test_a_refused_stop_still_interrupts_on_a_send_record_changed_outside() -> (
    None
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    assert await gate.stop_visit("v1", NOW) == "ended"
    await VisitRepository(CloudflareD1Store(database)).create_draft(
        visit_id="v2",
        hospital="ntuh-main",
        visit_day=date(2026, 9, 27),
        department_code="SYN",
        clinic_code="SYN-1",
        clinic_session="afternoon",
        patient_number=99,
        now=datetime.fromisoformat(NOW),
    )
    # Changed outside the gate.
    database.connection.execute(
        "UPDATE visits SET near_last_current_number = 70 WHERE id = 'v1'"
    )

    assert await gate.stop_visit("unknown", NOW) is None
    assert await gate.stop_visit("v2", NOW) == "visit_action_not_allowed"

    status = await gate.scheduler_status()
    assert status["interruption_reason"] == "d1_ledger_mismatch"
