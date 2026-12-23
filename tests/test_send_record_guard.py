"""Every send-record write in the send gate goes through one guard (#446).

The first test reads `send_gate.py`: a method that calls anything but a known read
on a repository must do so inside `_send_record_write`, unless it is listed below
with its reason. A new method or a new repository call counts as a write, so it
cannot skip the guard unnoticed. The others pin what each guarded action does when
the send record no longer matches.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from local_d1 import LocalD1
from next_is_you import send_gate
from send_gate_support import make_gate, seed

NOW = "2026-09-27T13:00:00Z"
GUARD = "_send_record_write"
REPOSITORY_SOURCES = {
    "_repository",
    "_step_repository",
    "VisitRepository",
    "CloudflareD1Store",
}
READS = {
    "event_is_in_flight_for_visit",
    "fetch_all",
    "get_visit",
    "has_other_running_visit",
    "has_running_visit",
    "reminder_state",
    "scheduler_ledger_digest",
}
# Methods that write outside the guard, and why.
OWN_STEPS = {
    "_scheduled_tick": "the tick's own steps: no recovery first, saved per write",
    "_start_visit": "Start keeps its own steps (#446 non-goal)",
    "_preflight_validate": "part of Start",
    "_schedule_read_unfinished": "part of Start",
    "update_draft": "a draft is outside the send record",
    "_delete_expired_drafts": "drafts are outside the send record",
    "restore_test_state": "local-test control",
    "seed_pending_test_recipient": "local-test control",
    "seed_test_visit": "local-test control",
}


def _called_name(node: ast.expr) -> str:
    if not isinstance(node, ast.Call):
        return ""
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _root(node: ast.expr, repositories: set[str]) -> bool:
    """Whether an attribute chain starts at a repository."""
    while True:
        if _called_name(node) in REPOSITORY_SOURCES:
            return True
        if isinstance(node, ast.Name):
            return node.id in repositories
        if not isinstance(node, ast.Attribute):
            return False
        node = node.value


def _unguarded_writes(method: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    repositories = {
        argument.arg
        for argument in method.args.args + method.args.kwonlyargs
        if argument.annotation is not None
        and "VisitRepository" in ast.unparse(argument.annotation)
    }
    guarded: set[ast.AST] = set()
    for node in ast.walk(method):
        if isinstance(node, ast.Assign) and _root(node.value, repositories):
            repositories |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        if isinstance(node, ast.AsyncWith):
            for item in node.items:
                if _called_name(item.context_expr) != GUARD:
                    continue
                if isinstance(item.optional_vars, ast.Name):
                    repositories.add(item.optional_vars.id)
                guarded |= {inner for body in node.body for inner in ast.walk(body)}
    return [
        f"{method.name}:{node.lineno} {ast.unparse(node.func)}"
        for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr not in READS
        and _root(node.func.value, repositories)
        and node not in guarded
    ]


def test_every_send_record_write_in_the_gate_goes_through_the_guard() -> None:
    gate = ast.parse(inspect.getsource(send_gate.SystemSendGate)).body[0]
    assert isinstance(gate, ast.ClassDef)
    found = {
        method.name: writes
        for method in gate.body
        if isinstance(method, ast.FunctionDef | ast.AsyncFunctionDef)
        if method.name != GUARD and (writes := _unguarded_writes(method))
    }

    assert {k: v for k, v in found.items() if k not in OWN_STEPS} == {}
    assert set(OWN_STEPS) - set(found) == set(), "an exemption is no longer needed"


ACTIONS = {
    "stop": lambda gate: gate.stop_visit("v1", NOW),
    "removal": lambda gate: gate.remove_visit_recipient("v1", "r2", NOW),
    "withdrawal": lambda gate: gate.withdraw_recipient("r2", NOW),
    "sign-in": lambda gate: gate.organizer_signed_in("line-organizer", NOW),
    "manual hold": lambda gate: gate.hold_for_reconciliation(),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ACTIONS)
async def test_an_action_goes_ahead_on_a_send_record_that_no_longer_matches(
    action: str,
) -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    stored = await gate.ctx.storage.get("scheduler_ledger_digest")
    # Changed outside the gate.
    database.connection.execute(
        "UPDATE visits SET near_last_current_number = 70 WHERE id = 'v1'"
    )

    await ACTIONS[action](gate)

    assert await gate.sending_interrupted() is True
    assert (await gate.scheduler_status())[
        "interruption_reason"
    ] == "d1_ledger_mismatch"
    assert await gate.ctx.storage.get("scheduler_ledger_digest") != stored
