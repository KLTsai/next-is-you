from typing import Any

from behave import given, then

from support.world import STATES


def _people(cell: str) -> list[str]:
    return [] if cell == "無" else cell.split("、")


@given("有下列追蹤：")
def step_visits(context: Any) -> None:
    context.world.add_visits(
        [
            (int(row["看診號碼"]), row["狀態"], _people(row["通知對象"]))
            for row in context.table
        ]
    )


@then("追蹤的狀態與通知對象是：")
def step_visits_are(context: Any) -> None:
    world = context.world
    stored = world.visit_recipients()
    for row in context.table:
        expected = (
            STATES[row["狀態"]],
            sorted(world.recipient_id(name) for name in _people(row["通知對象"])),
        )
        actual = stored.get(world.visit_ids[int(row["看診號碼"])])
        assert actual == expected, (row["看診號碼"], actual, expected)
