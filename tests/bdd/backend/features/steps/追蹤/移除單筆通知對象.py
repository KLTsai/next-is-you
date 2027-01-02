from typing import Any

from behave import then, when

REFUSALS = {
    "沒有其他人收得到 LINE 通知": (409, "last_reachable_recipient"),
    "追蹤停止中": (409, "visit_stopping"),
    "目前的狀態不能移除": (409, "visit_action_not_allowed"),
    "找不到這筆追蹤": (404, "visit_not_found"),
    "不是設定者": (403, "not_an_organizer"),
}


@when('"{organizer}" 從看診號碼 {number:d} 的追蹤移除 "{name}"')
def step_remove_from_visit(
    context: Any, organizer: str, number: int, name: str
) -> None:
    context.world.remove_from_visit(organizer, number, name)


@when('"{organizer}" 在這次送出有結果前，從看診號碼 {number:d} 的追蹤移除 "{name}"')
def step_remove_from_visit_during_send(
    context: Any, organizer: str, number: int, name: str
) -> None:
    context.world.remove_from_visit_during_send(organizer, number, name)


@when('"{organizer}" 在這次送出有結果前，先後從同一筆追蹤移除 "{first}" 與 "{second}"')
def step_remove_two_from_visit_during_send(
    context: Any, organizer: str, first: str, second: str
) -> None:
    context.world.remove_two_from_visit_during_send(organizer, first, second)


@then("通知對象的移除被回覆完成")
def step_removed_from_visit(context: Any) -> None:
    world = context.world
    assert world.answer.status_code == 204, world.answer.text
    assert not world.answer.content
    assert sorted(world.roster()) == sorted(world.before["roster"])


def _assert_refused(answer: Any, reason: str) -> None:
    status, code = REFUSALS[reason]
    assert answer.status_code == status, answer.text
    assert answer.json()["error"]["code"] == code, answer.text


@then('"{organizer}" 從追蹤移除通知對象被拒絕，原因是 "{reason}"')
def step_remove_from_visit_refused(context: Any, organizer: str, reason: str) -> None:
    world = context.world
    _assert_refused(world.answer, reason)
    assert sorted(world.roster()) == sorted(world.before["roster"])
    assert world.visit_recipients() == world.before["visits"]


@then('只有 "{name}" 的移除被拒絕，原因是沒有其他人收得到 LINE 通知')
def step_only_second_refused(context: Any, name: str) -> None:
    world = context.world
    assert world.first_answer.status_code == 204, world.first_answer.text
    _assert_refused(world.answer, "沒有其他人收得到 LINE 通知")
    ((state, recipients),) = world.visit_recipients().values()
    assert state == "active"
    assert world.recipient_id(name) in recipients


@then('看診號碼 {number:d} 可以移除的通知對象剛好是 "{names}"')
def step_removable(context: Any, number: int, names: str) -> None:
    world = context.world
    expected = (
        []
        if names == "無"
        else [world.recipient_id(name) for name in names.split("、")]
    )
    assert sorted(world.removable(number)) == sorted(expected)
