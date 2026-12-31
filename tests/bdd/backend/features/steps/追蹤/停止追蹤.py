from typing import Any

from behave import then, when

from support.world import at

END_REASONS = {"設定者停止": "organizer_stopped"}


@when('"{name}" 停止看診號碼 {number:d} 的追蹤')
def step_stop(context: Any, name: str, number: int) -> None:
    world = context.world
    world.before = world.visits()
    world.answer = world.stop(number)


@then('看診號碼 {number:d} 的追蹤已結束，原因是 "{reason}"')
def step_ended(context: Any, number: int, reason: str) -> None:
    world = context.world
    assert world.answer.status_code == 200, world.answer.text
    assert world.answer.json() == {"state": "ended"}
    visits = world.visits()
    visit = visits.pop(world.visit_ids[number])
    assert (visit["state"], visit["end_reason"]) == ("ended", END_REASONS[reason])
    assert visit["actions"] == []
    # 48 hours after the Example's clock, 2026-09-27 21:00 in Taipei.
    assert at(visit["delete_after"]) == at("2026-09-29T21:00:00+08:00")
    del world.before[world.visit_ids[number]]
    assert visits == world.before
