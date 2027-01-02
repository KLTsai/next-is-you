from typing import Any

from behave import given, then, when

REASONS = {
    "唯一的通知對象": "only_recipient",
    "其他通知對象都收不到": "others_cannot_receive",
}


def _confirming(world: Any, number: int) -> dict[str, list[str]]:
    return {"confirmed_visit_ids": [world.visit_ids[number]]}


@given('"{organizer}" 確認結束看診號碼 {number:d} 後，已把 "{name}" 移出通知名單')
def step_removed_confirming(
    context: Any, organizer: str, number: int, name: str
) -> None:
    world = context.world
    world.remove(organizer, world.recipient_id(name), _confirming(world, number))
    assert world.answer.status_code == 200, world.answer.text
    assert world.recipient_id(name) not in world.roster()
    assert world.visit(number)["state"] == "ended"


@when('"{organizer}" 確認結束看診號碼 {number:d} 後，把 "{name}" 移出通知名單')
def step_remove_confirming(
    context: Any, organizer: str, number: int, name: str
) -> None:
    world = context.world
    world.remove(organizer, world.recipient_id(name), _confirming(world, number))


@when(
    '"{organizer}" 在這次送出有結果前，確認結束看診號碼 {number:d} 並把 "{name}" 移出通知名單'
)
def step_remove_confirming_during_send(
    context: Any, organizer: str, number: int, name: str
) -> None:
    world = context.world
    world.remove_during_send(organizer, name, _confirming(world, number))


@when('"{organizer}" 在這次送出有結果前，先後把 "{first}" 與 "{second}" 移出通知名單')
def step_remove_two_during_send(
    context: Any, organizer: str, first: str, second: str
) -> None:
    context.world.remove_two_during_send(organizer, first, second)


@when(
    '"{organizer}" 確認結束看診號碼 {number:d} 並移除 "{name}" 的同時，本人按確認加入'
)
def step_remove_confirming_while_opting_in(
    context: Any, organizer: str, number: int, name: str
) -> None:
    world = context.world
    world.remove_while_opting_in(organizer, name, _confirming(world, number))
    assert world.answer is not None
    assert world.opt_in_answer is not None


@then("移除被回覆完成，因此結束的追蹤是看診號碼 {number:d}")
def step_removal_ended(context: Any, number: int) -> None:
    world = context.world
    assert world.answer.status_code == 200, world.answer.text
    assert world.answer.json() == {"ended_visit_ids": [world.visit_ids[number]]}, (
        world.answer.text
    )
    assert world.removing not in world.roster()
    assert world.visit(number)["state"] == "ended"


@then("不必等這次送出有結果就得到答覆")
def step_answered_at_once(context: Any) -> None:
    world = context.world
    assert world.answered_before_release is True
    assert world.answer.status_code == 409, world.answer.text
    assert world.before_release["line_requests"] == 1, world.before_release


@then('"{organizer}" 被要求先確認，移除會結束下列追蹤：')
def step_asked_to_confirm(context: Any, organizer: str) -> None:
    world = context.world
    assert world.answer.status_code == 409, world.answer.text
    error = world.answer.json()["error"]
    assert error["code"] == "removal_needs_confirmation", world.answer.text
    expected = [
        {
            "visit_id": world.visit_ids[int(row["看診號碼"])],
            "date": row["看診日期"],
            "department_name": row["科別"],
            "room": row["診間"],
            "reason": REASONS[row["原因"]],
        }
        for row in context.table
    ]
    order = lambda item: item["visit_id"]  # noqa: E731
    assert sorted(error["visits"], key=order) == sorted(expected, key=order), (
        error["visits"],
        expected,
    )
    now = world.visit_recipients()
    assert world.removing in world.roster()
    # Another tab may have taken someone else off meanwhile; this person stays.
    for visit_id, (state, recipients) in world.before["visits"].items():
        assert now[visit_id][0] == state, (now, world.before["visits"])
        assert (world.removing in now[visit_id][1]) == (world.removing in recipients)
