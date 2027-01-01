from typing import Any

from behave import given, then, when

from support.visit_list import ACTIONS, LINKS, READ_RESULTS, taipei_time


@given('"{name}" 是另一位已登入的設定者')
def step_other_organizer(context: Any, name: str) -> None:
    world = context.world
    world.add_organizer(name)
    world.give_organizer_session(name)
    assert world.read_list(name).status_code == 200


@given('"{name}" 已建立看診號碼 {number:d} 的草稿')
def step_draft_of(context: Any, name: str, number: int) -> None:
    world = context.world
    world.create_draft(name, world.default_draft({"看診號碼": str(number)}))
    assert world.answer.status_code == 201, world.answer.text
    world.visit_ids[number] = world.answer.json()["id"]
    assert world.visit(number)["state"] == "draft"


@when('"{name}" 查看追蹤清單')
def step_view(context: Any, name: str) -> None:
    context.world.view_visits(name)


def _numbers(world: Any) -> list[int]:
    return [visit["patient_number"] for visit in world.viewed]


@then('追蹤清單剛好有看診號碼 "{numbers}"')
def step_exactly(context: Any, numbers: str) -> None:
    expected = [int(number) for number in numbers.split("、")]
    assert sorted(_numbers(context.world)) == expected


@then('追蹤清單由上到下是看診號碼 "{numbers}"')
def step_in_order(context: Any, numbers: str) -> None:
    expected = [int(number) for number in numbers.split("、")]
    assert _numbers(context.world) == expected


@then('看診號碼 {number:d} 可以做的動作剛好是 "{actions}"')
def step_actions(context: Any, number: int, actions: str) -> None:
    expected = (
        [] if actions == "無" else [ACTIONS[name] for name in actions.split("、")]
    )
    assert context.world.viewed_visit(number)["actions"] == expected


@then('看診號碼 {number:d} 的門診稱呼是 "{name}"')
def step_clinic_name(context: Any, number: int, name: str) -> None:
    assert context.world.viewed_visit(number)["clinic_picker_name"] == name


@then('看診號碼 {number:d} 附上 "{hospital}" 官方的看診進度網址')
def step_link(context: Any, number: int, hospital: str) -> None:
    assert context.world.viewed_visit(number)["source_url"] == LINKS[hospital]


@then("看診號碼 {number:d} 最近讀到的看診進度是：")
def step_latest_read(context: Any, number: int) -> None:
    (row,) = context.table
    visit = context.world.viewed_visit(number)
    highest = visit["observation"]["highest_called"]
    assert {
        "已叫最大號": "無" if highest is None else str(highest),
        "檢查時間": taipei_time(visit["observation"]["checked_at"]),
        "結果": visit["source_read"],
    } == {
        "已叫最大號": row["已叫最大號"],
        "檢查時間": row["檢查時間"],
        "結果": READ_RESULTS[row["結果"]],
    }


@then('看診號碼 {number:d} 仍列出已叫最大號 {highest:d}，讀取結果是 "{result}"')
def step_keeps_highest(context: Any, number: int, highest: int, result: str) -> None:
    visit = context.world.viewed_visit(number)
    assert visit["observation"]["highest_called"] == highest
    assert visit["source_read"] == READ_RESULTS[result]


@then("看診號碼 {number:d} 的訊息傳送結果是：")
def step_delivery(context: Any, number: int) -> None:
    (row,) = context.table
    assert context.world.viewed_visit(number)["notification"] == {
        "count": int(row["總數"]),
        "accepted": int(row["LINE 收下"]),
        "issues": int(row["需要留意"]),
    }


@then('看診號碼 {number:d} 的清除時間是 "{time}"')
def step_deletion_time(context: Any, number: int, time: str) -> None:
    visit = context.world.viewed_visit(number)
    assert visit["state"] == "ended"
    assert taipei_time(visit["delete_after"]) == time
