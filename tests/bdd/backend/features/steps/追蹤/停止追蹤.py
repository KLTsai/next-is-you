from datetime import datetime, timedelta
from typing import Any

from behave import given, then, when

from support.world import STATES, at, line_id

END_REASONS = {
    "設定者停止": "organizer_stopped",
    "看診日期已過": "day_over",
    "看診號碼已不在候診名單上": "number_left_list",
    "門診一小時沒有變化": "clinic_quiet",
    "移除後沒有人收得到通知": "recipients_removed",
}
REFUSALS = {
    "目前的狀態不能停止": (409, "visit_action_not_allowed"),
    "找不到這筆追蹤": (404, "visit_not_found"),
}
# 檢查時間 in `dsl.md`, and the end the day-over rule records, in Taipei.
AFTER_THE_VISIT_DAY = "2026-09-28T00:00:00+08:00"
END_OF_THE_VISIT_DAY = "2026-09-27T23:59:00+08:00"
KEPT_AFTER_THE_END = timedelta(hours=48)


@given('"{name}" 已停止看診號碼 {number:d} 的追蹤')
def step_already_stopped(context: Any, name: str, number: int) -> None:
    context.world.ensure_stopped(name, number)


@given('"{name}" 停止過看診號碼 {number:d} 的追蹤，但資料只儲存到一半')
def step_saved_halfway(context: Any, name: str, number: int) -> None:
    context.world.stop_saved_halfway(name, number)


@given("看診號碼 {number:d} 的追蹤已因看診日期已過而結束")
def step_day_over(context: Any, number: int) -> None:
    world = context.world
    world.move_clock_to(at(AFTER_THE_VISIT_DAY))
    visit = world.visit(number)
    assert (visit["state"], visit["end_reason"]) == ("ended", "day_over"), visit


@given("看診號碼 {number:d} 的追蹤已結束滿 48 小時並刪除")
def step_deleted(context: Any, number: int) -> None:
    world = context.world
    world.ensure_stopped(world.organizer(), number)
    world.move_clock_to(world.clock.now + KEPT_AFTER_THE_END)
    assert world.visit(number) is None


@when('"{name}" 停止看診號碼 {number:d} 的追蹤')
def step_stop(context: Any, name: str, number: int) -> None:
    context.world.stop(name, number)


@then('停止被回覆 "{result}"')
def step_answered(context: Any, result: str) -> None:
    world = context.world
    assert world.answer.status_code == 200, world.answer.text
    assert world.answer.json() == {"state": STATES[result]}
    assert world.visit(world.stopped)["state"] == STATES[result]


@then('看診號碼 {number:d} 的追蹤已結束，原因是 "{reason}"')
def step_ended(context: Any, number: int, reason: str) -> None:
    world = context.world
    visit = world.visit(number)
    assert (visit["state"], visit["end_reason"]) == ("ended", END_REASONS[reason])
    assert visit["actions"] == []
    ended_at: datetime = (
        at(END_OF_THE_VISIT_DAY)
        if reason == "看診日期已過"
        else world.ended_at or world.clock.now
    )
    assert at(visit["delete_after"]) == ended_at + KEPT_AFTER_THE_END, visit


@then("看診號碼 {number:d} 的追蹤正在停止")
def step_stopping(context: Any, number: int) -> None:
    visit = context.world.visit(number)
    assert (visit["state"], visit["end_reason"]) == ("stopping", None), visit
    assert visit["delete_after"] is None
    assert not {"stop", "edit", "start"} & set(visit["actions"]), visit


@then('停止後發給 "{name}" 的 LINE 通知剛好 {count:d} 則')
def step_sent_after_stop(context: Any, name: str, count: int) -> None:
    world = context.world
    assert world.line_requests_at_stop is not None
    after = world.line_requests()[world.line_requests_at_stop :]
    mine = [item for item in after if world.sent_to(item) == line_id(name)]
    assert len(mine) == count, after


@then('"{name}" 的停止被拒絕，原因是 "{reason}"')
def step_refused(context: Any, name: str, reason: str) -> None:
    world = context.world
    status, code = REFUSALS[reason]
    assert world.answer.status_code == status, world.answer.text
    assert world.answer.json() == {"error": {"code": code}}
    assert world.visits() == world.visits_before_stop
