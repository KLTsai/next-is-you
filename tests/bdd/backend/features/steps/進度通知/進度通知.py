from typing import Any

from behave import given, then, when

from support.storage import outbound_events
from support.world import line_id


@given("系統已檢查看診進度並發出進度通知")
def step_reminded(context: Any) -> None:
    context.world.tick_and_expect_reminders()


@given("系統已檢查過看診進度，沒有發出進度通知")
def step_checked_without_reminding(context: Any) -> None:
    context.world.check_without_reminding()


@given("上一次檢查發出的進度通知，LINE 都沒有回覆是否收到")
def step_reminder_unanswered(context: Any) -> None:
    context.world.tick_without_line_answer()


@given('系統正在送出給 "{name}" 的進度通知')
def step_sending(context: Any, name: str) -> None:
    context.world.start_sending_to(name)


@given("系統正在送出第一位通知對象的進度通知，另一位的還沒送出")
def step_sending_the_first(context: Any) -> None:
    context.world.start_sending_to_the_first_of_two()


@given("一則進度通知傳送到一半中斷，另一位通知對象的還沒送出")
def step_send_interrupted(context: Any) -> None:
    context.world.interrupt_a_send()


@given("LINE 已收下正在送出的進度通知")
def step_line_has_accepted(context: Any) -> None:
    world = context.world
    world.let_line_accept()
    outcomes = {event["outcome"] for event in outbound_events(world.database)}
    assert outcomes and "in_flight" not in outcomes, outcomes


@when("LINE 收下正在送出的進度通知")
def step_line_accepts(context: Any) -> None:
    context.world.let_line_accept()


@when("系統檢查看診進度")
def step_tick(context: Any) -> None:
    context.world.tick()


@then('移除後發給 "{name}" 的 LINE 通知剛好 {count:d} 則')
def step_sent_after_removal(context: Any, name: str, count: int) -> None:
    world = context.world
    assert world.line_requests_at_removal is not None
    after = world.line_requests()[world.line_requests_at_removal :]
    mine = [item for item in after if world.sent_to(item) == line_id(name)]
    assert len(mine) == count, after


@then('"{name}" 只收到 1 則進度通知，內容是 "{text}"')
def step_one_reminder(context: Any, name: str, text: str) -> None:
    world = context.world
    assert len(world.line_requests()) == 1, world.line_requests()
    assert world.texts_sent_to(name) == [text], world.texts_sent_to(name)
    assert world.is_followed_for(name)


@then('"{name}" 沒有收到進度通知')
def step_no_reminder(context: Any, name: str) -> None:
    world = context.world
    assert world.reads_in_check, "the check read no page"
    assert world.texts_sent_to(name) == [], world.texts_sent_to(name)
    assert world.is_followed_for(name)


@then('這次檢查發給 "{name}" 1 則進度通知，內容是 "{text}"')
def step_one_reminder_in_check(context: Any, name: str, text: str) -> None:
    world = context.world
    sent = world.requests_in_check()
    assert len(sent) == 1, sent
    assert world.texts_sent_to(name, sent) == [text], sent
    assert world.is_followed_for(name)


@then('這次檢查沒有發進度通知給 "{name}"')
def step_no_reminder_in_check(context: Any, name: str) -> None:
    world = context.world
    assert world.reads_in_check, "the check read no page"
    sent = world.requests_in_check()
    assert world.texts_sent_to(name, sent) == [], sent
    assert world.is_followed_for(name)
