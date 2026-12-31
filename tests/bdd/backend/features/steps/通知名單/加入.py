from typing import Any

from behave import given, then, when


@given('"{name}" 已用邀請加入通知名單')
def step_joined(context: Any, name: str) -> None:
    world = context.world
    world.join_by_invitation(name)
    assert world.opt_in_answer.status_code == 204, world.opt_in_answer.text
    assert world.recipient_id(name) in world.roster()


@given('"{name}" 已接受邀請，還沒按確認加入')
def step_pending(context: Any, name: str) -> None:
    world = context.world
    world.accept_invitation(name)
    assert world.recipient_id(name) not in world.roster()


@when('"{name}" 用原本的登入按確認加入')
def step_opt_in(context: Any, name: str) -> None:
    context.world.opt_in(name)


@when('"{name}" 用新的邀請加入通知名單')
def step_join_again(context: Any, name: str) -> None:
    context.world.join_by_invitation(name)


@then('"{name}" 的確認加入被拒絕')
def step_opt_in_refused(context: Any, name: str) -> None:
    world = context.world
    answer = world.opt_in_answer
    assert answer.status_code == 403, answer.text
    assert answer.json()["error"]["code"] == "not_an_active_recipient", answer.text
    now = world.data_now()
    assert world.recipient_id(name) not in now["roster"], now
    assert now == {key: world.before[key] for key in ("roster", "visits")}, now
