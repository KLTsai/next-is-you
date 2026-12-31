from typing import Any

from behave import given, when


@given('"{name}" 是已登入的設定者')
def step_signed_in_organizer(context: Any, name: str) -> None:
    world = context.world
    world.add_organizer(name)
    world.give_organizer_session(name)
    world.roster()
    assert world.visits() == {}


@given('設定者 "{name}" 自己的紀錄在通知名單上')
def step_organizer_on_list(context: Any, name: str) -> None:
    context.world.sign_in_as_recipient_organizer(name, captain=False)


@given('服務負責人 "{name}" 自己的紀錄在通知名單上')
def step_captain_on_list(context: Any, name: str) -> None:
    context.world.sign_in_as_recipient_organizer(name, captain=True)


@when('"{name}" 重新用 LINE 登入')
def step_sign_in_again(context: Any, name: str) -> None:
    context.world.sign_in_again(name)
