from typing import Any

from behave import given


@given("LINE 通知已暫停發送")
def step_sending_paused(context: Any) -> None:
    world = context.world
    assert world.run(world.gate.hold_for_reconciliation())
    assert world.run(world.gate.send_interruption_rpc())


@given("LINE 通知已恢復發送")
def step_sending_resumed(context: Any) -> None:
    world = context.world
    assert world.run(world.gate.send_interruption_rpc())
    assert world.run(world.gate.resume_after_reconciliation(True))
    assert not world.run(world.gate.send_interruption_rpc())
