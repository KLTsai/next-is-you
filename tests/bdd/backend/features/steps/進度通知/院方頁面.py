from typing import Any

from behave import given

from next_is_you.domain import NumberStatus, ReadFailed, ReadSkipped
from support.hospital_page import STATES
from support.world import CHECK_EVERY, VISIT_SCOPE

BEING_SEEN_ORDER = 27
CLINIC_ORDER = 20


@given("院方頁面顯示 {number:d} 號已報到，前面還有 {ahead:d} 人")
def step_queue(context: Any, number: int, ahead: int) -> None:
    page = context.world.show_page()
    page.show_queue(number, ahead)
    assert len(context.world.next_read_page().numbers) == ahead + 1


@given("院方頁面列出下列看診號碼：")
def step_numbers(context: Any) -> None:
    rows = [(int(row["看診號碼"]), row["狀態"]) for row in context.table]
    context.world.show_page().show_numbers(rows)
    assert len(context.world.next_read_page().numbers) == len(rows)


@given("院方頁面沒有列出任何看診號碼")
def step_no_numbers(context: Any) -> None:
    context.world.show_page().show(None)
    assert context.world.next_read_page().numbers is None


@given("院方頁面的已叫最大號是 {number:d}")
def step_highest_called(context: Any, number: int) -> None:
    context.world.hospital_page.change(highest_called_number=number)


@given("院方頁面的預計叫號有 {number:d} 號")
def step_expected(context: Any, number: int) -> None:
    context.world.hospital_page.expect_call(number)


@given("院方頁面的目前燈號是 {number:d}")
def step_light(context: Any, number: int) -> None:
    context.world.hospital_page.change(current_number=number)


@given("院方頁面不再顯示目前燈號")
def step_light_blank(context: Any) -> None:
    context.world.hospital_page.change(current_number=None)
    assert context.world.next_read().reason == "blank_after_call"


@given("門診還沒開始叫號")
def step_not_started(context: Any) -> None:
    context.world.hospital_page.change(current_number=None, called_in_session=False)
    assert context.world.next_read().reason == "clinic_not_started"


@given("這次讀到的院方頁面是 {minutes:d} 分鐘前的")
def step_read_earlier(context: Any, minutes: int) -> None:
    context.world.hospital_page.read_earlier(minutes)


@given(
    "院方頁面顯示此診依報到順序看診，{number:d} 號是報到順序 {order:d}，診間目前看到報到順序 {clinic:d}"
)
def step_check_in_order(context: Any, number: int, order: int, clinic: int) -> None:
    page = context.world.show_page()
    page.show_check_in_order(number, order, clinic=clinic)
    assert context.world.next_read().reason == "check_in_order"


@given(
    "院方頁面顯示此診依報到順序看診，{number:d} 號是報到順序 {order:d}，還沒有顯示過診間的報到順序"
)
def step_clinic_order_never_shown(context: Any, number: int, order: int) -> None:
    page = context.world.show_page()
    page.show_check_in_order(number, order, clinic=None)
    assert context.world.next_read().reason == "check_in_order"


@given("院方頁面顯示此診依報到順序看診，正在看 {number:d} 號")
def step_seeing(context: Any, number: int) -> None:
    context.world.show_page().show_seeing(number, BEING_SEEN_ORDER)
    assert context.world.next_read().reason == "check_in_order"


@given("診間改叫敬老號，院方頁面不再顯示診間的報到順序")
def step_senior(context: Any) -> None:
    context.world.hospital_page.call_a_senior()


@given("還不能確定這一診已開始叫號")
def step_call_unknown(context: Any) -> None:
    context.world.hospital_page.change(called_in_session=None)
    assert context.world.next_read_page().check_in_order


@given("還沒到這一診公告的開診時間")
def step_before_published_start(context: Any) -> None:
    context.world.hospital_page.change(before_published_start=True)


@given('院方頁面顯示 {number:d} 號的狀態是 "{state}"')
def step_status(context: Any, number: int, state: str) -> None:
    context.world.show_page().show_numbers([(number, state)])
    assert len(context.world.next_read_page().numbers) == 1


@given("院方頁面把 {number:d} 號標示成已叫最大號，但不能確定是否叫過")
def step_labelled(context: Any, number: int) -> None:
    context.world.hospital_page.change(labelled_highest_called=number)


@given('院方頁面顯示此診依報到順序看診，{number:d} 號的狀態是 "{state}"')
def step_order_status(context: Any, number: int, state: str) -> None:
    numbers = (NumberStatus(number, STATES[state]),)
    page = context.world.show_page()
    page.show_check_in_order_list(numbers, clinic=CLINIC_ORDER)
    assert context.world.next_read().reason == "check_in_order"


@given("院方頁面顯示此診依報到順序看診，沒有列出 {number:d} 號")
def step_order_without(context: Any, number: int) -> None:
    numbers = (NumberStatus(90, "checked_in", 30),)
    page = context.world.show_page()
    page.show_check_in_order_list(numbers, clinic=CLINIC_ORDER)
    listed = context.world.next_read_page().numbers
    assert number not in [item.number for item in listed]


@given("院方頁面顯示此診依報到順序看診，沒有列出任何看診號碼")
def step_order_no_numbers(context: Any) -> None:
    context.world.show_page().show_check_in_order_list(None, clinic=CLINIC_ORDER)
    assert context.world.next_read_page().numbers is None


@given("這次讀不到院方頁面")
def step_read_fails(context: Any) -> None:
    context.world.show_page().fail()
    assert isinstance(context.world.next_read(), ReadFailed)


@given("這次還不到讀取院方頁面的時間")
def step_not_due(context: Any) -> None:
    context.world.show_page().put_off()
    assert isinstance(context.world.next_read(), ReadSkipped)


@given("院方名單上找不到此診")
def step_card_missing(context: Any) -> None:
    context.world.show_page().lose_the_card()
    assert getattr(context.world.next_read(), "progress", None) is None


@given("院方名單上有兩個門診都符合此診")
def step_two_cards(context: Any) -> None:
    context.world.show_page().match_two_cards()
    assert isinstance(context.world.next_read(), ReadFailed)


@given("院方頁面的看診號碼清單是空的")
def step_empty_list(context: Any) -> None:
    context.world.show_page().show(())
    assert context.world.next_read_page().numbers == ()


@given("系統已連續 {times:d} 次讀不到院方頁面，沒有發出進度通知")
def step_reads_failed(context: Any, times: int) -> None:
    context.world.show_page().fail()
    for _ in range(times):
        context.world.check_without_reminding()


@given("這次拿到的是上一次檢查讀到的同一份頁面")
def step_same_page_again(context: Any) -> None:
    world = context.world
    last_check = world.clock.now - CHECK_EVERY
    before = world.hospital_page.answer(VISIT_SCOPE, last_check)
    world.hospital_page.hand_out_again(last_check)
    assert world.next_read() == before


@given("院方頁面出現系統看不懂的情況")
def step_unobserved(context: Any) -> None:
    context.world.hospital_page.show_something_unobserved()
    assert context.world.next_read().reason == "unobserved_situation"
