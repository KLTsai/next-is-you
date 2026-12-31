from typing import Any

from behave import given


@given('看診號碼 {number:d} 正在追蹤中，通知對象是 "{recipient}"')
def step_running_visit(context: Any, number: int, recipient: str) -> None:
    world = context.world
    recipient_id = world.seed_running_visit(number)
    visit = world.visits()[world.visit_ids[number]]
    assert visit["state"] == "active"
    assert [item["id"] for item in visit["recipients"]] == [recipient_id]
