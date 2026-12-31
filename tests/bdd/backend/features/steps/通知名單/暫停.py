from typing import Any

from behave import given


@given("LINE 通知已暫停發送")
def step_sending_paused(context: Any) -> None:
    world = context.world
    assert world.run(world.gate.hold_for_reconciliation())
    assert world.run(world.gate.send_interruption_rpc())
