from typing import Any

from behave import given, then, when

from support.world import line_id


@given("院方頁面顯示 {number:d} 號已報到，前面還有 {ahead:d} 人")
def step_hospital_page(context: Any, number: int, ahead: int) -> None:
    context.world.page_shows_checked_in(number, ahead)


@given("系統已檢查看診進度並發出進度通知")
def step_reminded(context: Any) -> None:
    context.world.tick_and_expect_reminders()


@given("上一次檢查發出的進度通知，LINE 都沒有回覆是否收到")
def step_reminder_unanswered(context: Any) -> None:
    context.world.tick_without_line_answer()


@given('系統正在送出給 "{name}" 的進度通知')
def step_sending(context: Any, name: str) -> None:
    context.world.start_sending_to(name)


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
