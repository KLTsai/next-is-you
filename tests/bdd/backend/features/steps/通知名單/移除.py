from typing import Any

from behave import given, then, when

from support import storage
from support.world import line_id


@given('"{name}" 已被移出通知名單')
def step_removed(context: Any, name: str) -> None:
    context.world.ensure_removed(name)


@given('"{organizer}" 已對 "{name}" 送出過移除')
def step_removal_was_sent(context: Any, organizer: str, name: str) -> None:
    world = context.world
    answer = world.run(world.send_removal(organizer, world.recipient_id(name)))
    assert answer.status_code == 200, answer.text


@given("寫入移除的資料會失敗")
def step_removal_write_fails(context: Any) -> None:
    context.world.fail_removal_writes()


@given("發送紀錄涵蓋的資料在系統外被改過")
def step_edited_outside(context: Any) -> None:
    context.world.edit_outside_the_gate()


@when('"{organizer}" 把 "{name}" 移出通知名單')
def step_remove(context: Any, organizer: str, name: str) -> None:
    context.world.remove(organizer, context.world.recipient_id(name))


@when('"{organizer}" 移除一個從來沒有在通知名單上的對象')
def step_remove_unknown(context: Any, organizer: str) -> None:
    context.world.remove(organizer, "nobody")


@when('"{organizer}" 在這次送出有結果前把 "{name}" 移出通知名單')
def step_remove_during_send(context: Any, organizer: str, name: str) -> None:
    context.world.remove_during_send(organizer, name)


@when('"{organizer}" 移除 "{name}" 的同時，本人按確認加入')
def step_remove_while_opting_in(context: Any, organizer: str, name: str) -> None:
    context.world.remove_while_opting_in(organizer, name)
    assert context.world.answer is not None
    assert context.world.opt_in_answer is not None


@then("移除被回覆完成")
def step_removal_done(context: Any) -> None:
    world = context.world
    assert world.answer.status_code == 200, world.answer.text
    assert world.answer.json() == {"ended_visit_ids": []}, world.answer.text
    assert world.removing not in world.roster()


@then("移除沒有完成")
def step_removal_failed(context: Any) -> None:
    world = context.world
    assert world.answer.status_code == 500, world.answer.text
    now = world.data_now()
    assert now == {key: world.before[key] for key in ("roster", "visits")}, now


@then("移除等到這次送出有結果後才完成")
def step_removal_waited(context: Any) -> None:
    world = context.world
    assert world.answered_before_release is False
    # 200 from the recipient list, 204 from one visit.
    assert world.answer.status_code in (200, 204), world.answer.text
    before_release = dict(world.before_release)
    assert before_release.pop("line_requests") == 1, world.before_release
    assert before_release == {key: world.before[key] for key in ("roster", "visits")}, (
        world.before_release
    )
    assert world.run(world.gate.test_snapshot())["held"] is False


@then('"{name}" 的 LINE ID 已經刪除')
def step_line_id_erased(context: Any, name: str) -> None:
    world = context.world
    target = world.recipient_id(name)
    rows = storage.recipient_rows(world.database)
    assert not [
        row
        for row in rows
        if row["id"] == target or row["line_subject"] == line_id(name)
    ], rows
    assert line_id(name) not in storage.withdrawn_line_ids(world.database)
    others = [row for row in world.before["rows"] if row["id"] != target]
    assert others and all(row in rows for row in others), rows


@then('"{name}" 的發送紀錄已經刪除')
def step_events_erased(context: Any, name: str) -> None:
    world = context.world
    target = world.recipient_id(name)
    events = storage.outbound_events(world.database)
    assert not [e for e in events if e["recipient_id"] == target], events
    links = storage.visit_recipients(world.database)
    assert not [e for e in links if e["recipient_id"] == target], links
    others = [e for e in world.before["events"] if e["recipient_id"] != target]
    assert others and all(e in events for e in others), events


@then("服務紀錄沒有任何人的 LINE ID")
def step_log_has_no_line_id(context: Any) -> None:
    world = context.world
    answer = world.answer
    # A removal answers 200 or refuses an organizer; a put-back answers 204.
    assert answer.status_code in {200, 204} or (
        answer.status_code == 409
        and answer.json()["error"]["code"] == "organizer_not_removable"
    ), answer.text
    assert world.service_log is not None
    world.assert_no_line_id(world.service_log)
    world.assert_no_line_id(answer.text)


REFUSALS = {
    "設定者不能移除": (409, "organizer_not_removable"),
    "不是設定者": (403, "not_an_organizer"),
    "確認的內容格式錯誤": (400, "invalid_request"),
}


@given('設定者 "{name}" 以前已被移出通知名單')
def step_removed_in_the_past(context: Any, name: str) -> None:
    context.world.ensure_removed_in_the_past(name)


@given('"{name}" 現在收不到 LINE 通知')
def step_unreachable(context: Any, name: str) -> None:
    context.world.make_unreachable(name)


@given('"{name}" 又回到設定者名單上')
def step_organizer_again(context: Any, name: str) -> None:
    world = context.world
    world.add_organizer(name)
    assert world.recipient_id(name) not in world.roster()


@when('"{organizer}" 帶著格式錯誤的確認內容，把 "{name}" 移出通知名單')
def step_remove_malformed(context: Any, organizer: str, name: str) -> None:
    world = context.world
    world.remove(
        organizer, world.recipient_id(name), body={"confirmed_visit_ids": "85"}
    )


@when('"{name}" 要求自己退出通知名單')
def step_remove_self(context: Any, name: str) -> None:
    context.world.ask_to_leave(name)


@when('"{organizer}" 查看通知名單')
def step_read_list(context: Any, organizer: str) -> None:
    context.world.answer = context.world.read_list(organizer)


@then('"{name}" 的移除被拒絕，原因是 "{reason}"')
def step_removal_refused(context: Any, name: str, reason: str) -> None:
    world = context.world
    status, code = REFUSALS[reason]
    assert world.answer.status_code == status, world.answer.text
    assert world.answer.json()["error"]["code"] == code, world.answer.text
    now = world.data_now()
    assert now == {key: world.before[key] for key in ("roster", "visits")}, now


@then('可以移出通知名單的人剛好是 "{names}"')
def step_removable(context: Any, names: str) -> None:
    world = context.world
    response = world.read_list(world.organizer())
    assert response.status_code == 200, response.text
    actual = sorted(
        item["id"]
        for item in response.json()["recipients"]
        if item["actions"] == ["remove"]
    )
    expected = sorted(world.recipient_id(name) for name in names.split("、"))
    assert actual == expected, (actual, expected, world.ids)
    assert all(
        item["actions"] == []
        for item in response.json()["recipients"]
        if item["id"] not in expected
    ), response.text


@then('"{name}" 沒有自己退出通知名單的功能可以用')
def step_no_self_removal(context: Any, name: str) -> None:
    world = context.world
    assert world.answer.status_code == 404, world.answer.text
    assert world.recipient_id(name) in world.roster()
    now = world.data_now()
    assert now == {key: world.before[key] for key in ("roster", "visits")}, now
