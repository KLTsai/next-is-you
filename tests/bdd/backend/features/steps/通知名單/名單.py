from typing import Any

from behave import given, then


@given("通知名單上有下列家人：")
def step_family_on_list(context: Any) -> None:
    context.world.add_family([row["稱呼"] for row in context.table])


@then("通知名單上剛好有下列通知對象：")
def step_list_is(context: Any) -> None:
    world = context.world
    expected = sorted(world.recipient_id(row["通知對象"]) for row in context.table)
    assert world.roster() == expected, (world.roster(), expected, world.ids)
