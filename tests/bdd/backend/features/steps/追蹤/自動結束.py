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


@given("系統結束追蹤時送出的通知，LINE 都沒有回覆是否收到")
def step_final_unanswered(context: Any) -> None:
    context.world.end_while_telling("unknown")


@given("系統結束追蹤時送出的通知，LINE 都已收下")
def step_final_accepted(context: Any) -> None:
    context.world.end_while_telling("accepted")


def texts_by_person(world: Any) -> dict[str, list[str]]:
    """What each recipient of the ended visit got in the latest check."""
    visit = world.followed()
    assert visit["state"] == "ended", visit
    names = {recipient_id: name for name, recipient_id in world.ids.items()}
    requests = world.requests_in_check()
    told = {
        names[person["id"]]: world.texts_sent_to(names[person["id"]], requests)
        for person in visit["recipients"]
    }
    assert sum(map(len, told.values())) == len(requests), requests
    return told


@then("追蹤已結束，這次檢查沒有向 LINE 送出任何通知")
def step_ended_silently(context: Any) -> None:
    assert not any(texts_by_person(context.world).values())
    assert context.world.requests_in_check() == []


@then('追蹤已結束，這次檢查發給每位通知對象各 1 則 LINE 通知，內容是 "{text}"')
def step_ended_telling_everyone(context: Any, text: str) -> None:
    told = texts_by_person(context.world)
    assert told and all(texts == [text] for texts in told.values()), told


@then('追蹤已結束，這次檢查只發給 "{name}" 1 則 LINE 通知，內容是 "{text}"')
def step_ended_telling_one(context: Any, name: str, text: str) -> None:
    told = texts_by_person(context.world)
    assert told.pop(name) == [text]
    assert told and not any(told.values()), told
