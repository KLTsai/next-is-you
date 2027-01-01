from datetime import timedelta
from typing import Any

from behave import given, then

from support.world import VISIT_DAY, at

END_OF_THE_VISIT_DAY = at(f"{VISIT_DAY}T23:59:00+08:00")


@given('現在是看診日的 "{time}"')
def step_time_of_day(context: Any, time: str) -> None:
    context.world.set_time(at(f"{VISIT_DAY}T{time}+08:00"))


@given('現在是看診日隔天的 "{time}"')
def step_time_of_next_day(context: Any, time: str) -> None:
    context.world.set_time(at(f"{VISIT_DAY}T{time}+08:00") + timedelta(days=1))


@given('這次檢查會在 "{stage}" 到 23:59')
def step_day_ends_during_check(context: Any, stage: str) -> None:
    context.world.reach_during_check(stage, END_OF_THE_VISIT_DAY)


@then("看診號碼 {number:d} 的追蹤和檢查前相同")
def step_unchanged(context: Any, number: int) -> None:
    world = context.world
    before = world.visits_before_check[world.visit_ids[number]]
    assert world.visit(number) == before


@then("追蹤結束了，這次檢查沒有向 LINE 送出任何通知")
def step_ended_silently(context: Any) -> None:
    world = context.world
    assert world.requests_in_check() == []
    (ended,) = [
        visit_id
        for visit_id, visit in world.visits_before_check.items()
        if visit["state"] == "active"
    ]
    assert world.visits()[ended]["state"] == "ended"
