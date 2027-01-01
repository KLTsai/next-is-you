from typing import Any

from behave import given, then, when


@given('"{organizer}" 已把 "{name}" 放回通知名單')
def step_put_back_already(context: Any, organizer: str, name: str) -> None:
    context.world.ensure_put_back(organizer, name)


@given("寫入放回的資料會失敗")
def step_put_back_write_fails(context: Any) -> None:
    context.world.fail_put_back_writes()


@when('"{organizer}" 查看可以放回的設定者')
def step_look(context: Any, organizer: str) -> None:
    context.world.answer = context.world.read_list(organizer)


@when('"{organizer}" 把 "{name}" 放回通知名單')
def step_put_back(context: Any, organizer: str, name: str) -> None:
    context.world.put_back(organizer, context.world.put_back_key(name))


@when('"{organizer}" 放回一個從來沒有被移出的對象')
def step_put_back_unknown(context: Any, organizer: str) -> None:
    context.world.put_back(organizer, "nobody")


@then('"{organizer}" 看到可以放回的設定者剛好是：')
def step_offered(context: Any, organizer: str) -> None:
    expected = sorted((row["設定者"], row["本人"]) for row in context.table)
    actual = context.world.offered(organizer)
    assert actual == expected, (actual, expected)


@then('"{organizer}" 看不到任何可以放回的設定者')
def step_offered_nobody(context: Any, organizer: str) -> None:
    actual = context.world.withdrawn(organizer)
    assert actual == [], actual


@then('"{organizer}" 收到的通知名單資料沒有任何人的 LINE ID')
def step_list_has_no_line_id(context: Any, organizer: str) -> None:
    world = context.world
    answer = world.answer
    assert answer.status_code == 200, answer.text
    assert answer.json()["withdrawn_organizers"], answer.text
    world.assert_no_line_id(answer.text)
    again = world.read_list(organizer)
    assert again.status_code == 200, again.text
    world.assert_no_line_id(again.text)


@then("放回被回覆完成")
def step_put_back_done(context: Any) -> None:
    world = context.world
    assert world.answer.status_code == 204, world.answer.text
    assert world.answer.content == b""
    world.roster()


@then('"{organizer}" 的放回被拒絕，原因是不是服務負責人')
def step_put_back_refused(context: Any, organizer: str) -> None:
    world = context.world
    assert world.answer.status_code == 403, world.answer.text
    assert world.answer.json()["error"]["code"] == "not_captain", world.answer.text
    now = world.withdrawn(world.captain)
    assert now == world.withdrawn_before, (now, world.withdrawn_before)


@then("放回沒有完成")
def step_put_back_failed(context: Any) -> None:
    world = context.world
    assert world.answer.status_code == 500, world.answer.text
    world.roster()
