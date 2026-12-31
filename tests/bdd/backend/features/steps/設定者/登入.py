from typing import Any

from behave import given


@given('"{name}" 是已登入的設定者')
def step_signed_in(context: Any, name: str) -> None:
    world = context.world
    world.script_line("accepted")
    world.sign_in()
    assert world.visits() == {}
