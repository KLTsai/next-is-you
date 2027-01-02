from typing import Any

from behave import then, when

REFUSALS = {"通知對象不能收 LINE 通知": (409, "ineligible_recipients")}


@when('"{organizer}" 開始看診號碼 {number:d} 的追蹤')
def step_start(context: Any, organizer: str, number: int) -> None:
    context.world.start(organizer, number)


@then('"{organizer}" 的開始被拒絕，原因是 "{reason}"')
def step_start_refused(context: Any, organizer: str, reason: str) -> None:
    world = context.world
    status, code = REFUSALS[reason]
    assert world.answer.status_code == status, world.answer.text
    assert world.answer.json()["error"]["code"] == code, world.answer.text
    now = world.visit_recipients()
    assert now == world.visits_before_start, (now, world.visits_before_start)
