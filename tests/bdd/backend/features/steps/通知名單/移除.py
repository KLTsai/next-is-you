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
    assert answer.status_code == 204, answer.text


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
    assert world.answer.status_code == 204, world.answer.text
    assert world.answer.content == b""
    world.roster()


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
    assert world.answer.status_code == 204, world.answer.text
    assert len(world.line_requests()) == 1, world.line_requests()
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
    assert world.answer.status_code == 204, world.answer.text
    assert world.service_log is not None
    world.assert_no_line_id(world.service_log)
