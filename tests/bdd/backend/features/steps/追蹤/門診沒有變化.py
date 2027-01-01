from datetime import datetime
from typing import Any

from behave import given, then, when

from support.storage import outbound_events
from support.world import VISIT_DAY, at


def on_visit_day(time: str) -> datetime:
    return at(f"{VISIT_DAY}T{time}:00+08:00")


@given('臺大總院眼科門診的看診號碼 {number:d} 正在追蹤中，通知對象是 "{name}"')
def step_followed(context: Any, number: int, name: str) -> None:
    context.world.follow_eye_clinic(number, name)


@given('門診在 "{time}" 開始叫號，系統已經讀到')
def step_calling(context: Any, time: str) -> None:
    context.world.start_calling(on_visit_day(time))


@given('門診在 "{time}" 開始叫號，系統送出的進度通知，LINE 沒有回覆是否收到')
def step_calling_unanswered(context: Any, time: str) -> None:
    world = context.world
    world.run(world.gate.set_test_line_mode("unknown"))
    world.start_calling(on_visit_day(time))
    world.run(world.gate.set_test_line_mode("accepted"))
    outcomes = [event["outcome"] for event in outbound_events(world.database)]
    assert "unknown" in outcomes, outcomes


@given("院方頁面顯示診間已有人報到，還沒開始叫號")
def step_not_called(context: Any) -> None:
    page = context.world.eye_clinic.page()
    assert page.current_light is None
    assert any(item.state == "checked_in" for item in page.numbers)


@given("院方頁面從第一次讀取就顯示叫過號")
def step_called_from_the_start(context: Any) -> None:
    site = context.world.eye_clinic
    assert site.requests == []
    site.start_calling()
    assert site.page().current_light is not None


@given('系統已每分鐘檢查到 "{time}"，追蹤仍在進行')
def step_checked_until(context: Any, time: str) -> None:
    context.world.check_until_still_running(on_visit_day(time))


@given('院方頁面只有 "{item}" 變了')
def step_one_change(context: Any, item: str) -> None:
    context.world.eye_clinic.change(item)


@given("院方頁面的名單不再列出 {number:d} 號")
def step_number_dropped(context: Any, number: int) -> None:
    context.world.eye_clinic.drop_number(number)


@given("醫院網站沒有回應")
def step_site_down(context: Any) -> None:
    site = context.world.eye_clinic
    context.world.read_the_eye_clinic()
    assert not site.is_down()
    site.go_down()
    assert site.is_down()


@given("醫院網站恢復回應，頁面和之前相同")
def step_site_back(context: Any) -> None:
    site = context.world.eye_clinic
    assert site.is_down()
    site.come_back()
    assert site.page().current_light is not None


@given("系統失去了讀過的門診資料")
def step_memory_lost(context: Any) -> None:
    stored = context.world.gate.ctx.storage.values
    assert stored
    stored.clear()


@given("系統在下一次檢查要結束追蹤，但資料沒有存成功")
def step_end_not_saved(context: Any) -> None:
    context.world.fail_to_save_the_end()


@when('系統每分鐘檢查看診進度，直到 "{time}"')
def step_check_until(context: Any, time: str) -> None:
    context.world.check_until(on_visit_day(time))


@then("看診號碼 {number:d} 的追蹤結束後，系統沒有再向醫院讀取")
def step_no_more_reads(context: Any, number: int) -> None:
    world = context.world
    assert world.visit(number)["state"] == "ended"
    assert world.reads_at_end
    assert len(world.eye_clinic.requests) == world.reads_at_end
