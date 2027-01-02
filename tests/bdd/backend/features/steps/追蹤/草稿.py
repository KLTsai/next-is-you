from typing import Any

from behave import given, then, when

from support.drafts import TO_BE_CHOSEN, body_of, body_of_listed

REFUSALS = {
    "內容不完整或不正確": (400, {"error": {"code": "invalid_request"}}),
    "醫院尚未支援": (400, {"error": {"code": "hospital_unsupported"}}),
    "通知對象不能收 LINE 通知": (409, {"error": {"code": "ineligible_recipients"}}),
    "目前的狀態不能修正": (409, {"error": {"code": "visit_action_not_allowed"}}),
    "找不到這筆追蹤": (404, {"error": {"code": "visit_not_found"}}),
}


def _only_row(context: Any) -> dict[str, str]:
    (row,) = context.table
    return dict(row.items())


def _refused(world: Any, reason: str) -> None:
    status, body = REFUSALS[reason]
    assert world.answer.status_code == status, world.answer.text
    assert world.answer.json() == body, world.answer.text
    assert world.visits() == world.visits_before_save


@given("通知名單再加入 {count:d} 位家人")
def step_more_family(context: Any, count: int) -> None:
    world = context.world
    before = len(world.roster())
    world.add_more_family(count)
    assert len(world.roster()) == before + count


@given('看診號碼 {number:d} 的草稿列出需要處理的原因 "{reason}"')
def step_draft_carries_reason(context: Any, number: int, reason: str) -> None:
    world = context.world
    world.raise_reason(number, reason)
    assert world.reasons(number) == [reason]


@given('看診號碼 {number:d} 的草稿還沒選門診，並列出需要處理的原因 "{reason}"')
def step_unchosen_draft_carries_reason(context: Any, number: int, reason: str) -> None:
    world = context.world
    world.correct_field(world.organizer(), number, "門診", TO_BE_CHOSEN)
    world.raise_reason(number, reason)
    assert world.visit(number)["clinic_code"] is None
    assert world.reasons(number) == [reason]


@given("系統暫時存不進草稿的門診")
def step_clinic_cannot_be_stored(context: Any) -> None:
    context.world.fail_clinic_changes()


@when('"{name}" 建立下列草稿：')
def step_create(context: Any, name: str) -> None:
    world = context.world
    world.create_draft(name, body_of(_only_row(context), world.ids))


@when('"{name}" 建立草稿，"{column}" 是 "{text}"')
def step_create_with(context: Any, name: str, column: str, text: str) -> None:
    world = context.world
    world.create_draft(name, world.default_draft({column: text}))


@when('"{name}" 建立草稿，通知名單上的人全部選取')
def step_create_for_everyone(context: Any, name: str) -> None:
    world = context.world
    everyone = {"recipient_ids": world.roster()}
    world.create_draft(name, world.default_draft({}) | everyone)


@when('"{name}" 開啟看診號碼 {number:d} 的修正')
def step_open_correction(context: Any, name: str, number: int) -> None:
    context.world.open_correction(name, number)


@when('"{name}" 把看診號碼 {number:d} 的草稿修正成：')
def step_correct(context: Any, name: str, number: int) -> None:
    world = context.world
    world.correct_draft(name, number, body_of(_only_row(context), world.ids))


@when('"{name}" 修正看診號碼 {number:d} 的草稿，只改這一項：')
def step_correct_one(context: Any, name: str, number: int) -> None:
    row = _only_row(context)
    context.world.correct_field(name, number, row["欄位"], row["內容"])


@then("追蹤清單剛好有下列草稿：")
def step_drafts_are(context: Any) -> None:
    world = context.world
    listed = [body_of_listed(visit) for visit in world.visits().values()]
    expected = []
    for row in context.table:
        body = body_of(dict(row.items()), world.ids)
        expected.append(body | {"recipient_ids": sorted(body["recipient_ids"])})
    for bodies in (listed, expected):
        bodies.sort(key=lambda body: body["patient_number"])
    assert listed == expected, (listed, expected)
    assert {visit["state"] for visit in world.visits().values()} == {"draft"}
    assert world.line_requests() == []


@then("草稿的通知對象剛好是通知名單上的 {count:d} 位")
def step_draft_tells_everyone(context: Any, count: int) -> None:
    world = context.world
    (visit,) = world.visits().values()
    chosen = sorted(person["id"] for person in visit["recipients"])
    assert visit["state"] == "draft"
    assert chosen == world.roster()
    assert len(chosen) == count


@then("系統沒有向醫院讀取資料")
def step_hospital_not_read(context: Any) -> None:
    world = context.world
    assert world.answer.is_success, world.answer.text
    assert world.eye_clinic.requests == []


@then("修正帶入的看診號碼是 {number:d}")
def step_correction_holds(context: Any, number: int) -> None:
    world = context.world
    assert world.answer.status_code == 200, world.answer.text
    assert world.answer.json() == {"patient_number": number}
    assert world.visits() == world.visits_before_save


@then('"{name}" 的建立被拒絕，原因是 "{reason}"')
def step_create_refused(context: Any, name: str, reason: str) -> None:
    _refused(context.world, reason)


@then('"{name}" 的修正被拒絕，原因是 "{reason}"')
def step_correction_refused(context: Any, name: str, reason: str) -> None:
    _refused(context.world, reason)


@then('"{name}" 的修正沒有儲存')
def step_not_saved(context: Any, name: str) -> None:
    world = context.world
    assert world.answer.is_error, world.answer.text
    assert world.visits() == world.visits_before_save


@then("看診號碼 {number:d} 的草稿沒有列出需要處理的原因")
def step_no_reason(context: Any, number: int) -> None:
    world = context.world
    assert world.answer.is_success, world.answer.text
    assert world.visit(number)["state"] == "draft"
    assert world.reasons(number) == []


@then('看診號碼 {number:d} 的草稿仍列出需要處理的原因 "{reason}"')
def step_reason_stays(context: Any, number: int, reason: str) -> None:
    world = context.world
    assert world.answer.is_success, world.answer.text
    assert world.reasons(number) == [reason]


def _refused_as_duplicate(world: Any, number: int) -> None:
    assert world.answer.status_code == 409, world.answer.text
    assert world.answer.json() == {
        "error": {"code": "duplicate_visit", "visit_id": world.visit_ids[number]}
    }, world.answer.text
    assert world.visits() == world.visits_before_save


@then('"{name}" 的建立被拒絕，因為和看診號碼 {number:d} 重複')
def step_create_duplicate(context: Any, name: str, number: int) -> None:
    _refused_as_duplicate(context.world, number)


@then('"{name}" 的修正被拒絕，因為和看診號碼 {number:d} 重複')
def step_correction_duplicate(context: Any, name: str, number: int) -> None:
    _refused_as_duplicate(context.world, number)
