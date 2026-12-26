"""What an organizer sees on the organizer page, in a real browser (#182).

The page repaints itself wholesale while the organizer uses it. Every test here
runs against the fake API (fixture/mock) and against the local rehearsal Worker
(local integration), at desktop width and on a 390x844 touch screen. A failed
request and a published day's clinics are mocked with either.

Each test has its own page. The rehearsal Worker is shared, so tests name the
visits they added and never count all of them.
"""

from __future__ import annotations

import base64
import json
import itertools
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from organizer_page import (
    PUBLISHED_DAY,
    CLINIC,
    CLINIC_NAME,
    RECIPIENT_ID,
    SECOND_PRESS_WAIT_MS,
    STOPPED_TEXT,
    UNLISTED_DEPARTMENT,
    UNREADABLE_SOURCE_TEXT,
    FakeBackend,
    OrganizerPage,
    RehearsalBackend,
    lapsing_day,
    visit_day,
)
from screens import SCREENS
from taipei_time import TAIPEI, taipei_day
from rehearsal_support import rehearsal
from worktree_bootstrap import require_frontend_toolchain

REQUEST_FAILED_TEXT = "操作未完成，請重新載入後再試。"
SIGN_OUT_FAILED_TEXT = "登出未完成，請再按一次登出。"
OUT_OF_DATE_TEXT = "畫面可能不是最新狀態，將自動重試。"
INVITATION_LINK = re.compile(r"/auth/line\?invite=.+")
STOP_HINT = "看完診或不需要時按，停止後無法恢復。"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def organizer_browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield playwright, browser
        browser.close()


@pytest.fixture(scope="module", params=["fake", "rehearsal"])
def organizer_service(request, tmp_path_factory, organizer_browser):
    """Returns a function that makes the backend for one page."""
    work = tmp_path_factory.mktemp(request.param)
    if request.param == "fake":
        # Built here, so the suite never judges a stale dist/.
        require_frontend_toolchain()
        dist = work / "dist"
        subprocess.run(
            ["npx", "vite", "build", "--outDir", str(dist), "--emptyOutDir"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        yield lambda: FakeBackend(dist)
        return
    playwright, _ = organizer_browser
    with rehearsal(work) as origin:
        controls = playwright.request.new_context()
        yield lambda: RehearsalBackend(origin, controls)
        controls.dispose()


@pytest.fixture(params=SCREENS)
def organizer(request, organizer_browser, organizer_service):
    _, browser = organizer_browser
    backend = organizer_service()
    context = browser.new_context(**SCREENS[request.param])
    page = context.new_page()
    page.set_default_timeout(15_000)
    organizer = OrganizerPage(page, backend, touch=request.param == "phone")
    try:
        yield organizer
        backend.close()
    finally:
        organizer.close()


def test_closing_a_page_while_a_poll_is_answered_leaves_playwright_usable(
    organizer_browser,
):
    # A repaint poll goes through the route handler, which fetches the real
    # answer and then reads its body. Closing the page between the two used to
    # leave Playwright holding the handler's "Response has been disposed", which
    # it raised at the next call: the module's controls.dispose() in CI.
    polled, answer = threading.Event(), threading.Event()

    class Worker(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def do_GET(self) -> None:
            if self.path == "/api/organizer/visits":
                polled.set()
                answer.wait(5)
                kind, body = "application/json", json.dumps({"visits": []})
            else:
                kind, body = (
                    "text/html",
                    "<script>fetch('/api/organizer/visits')</script>",
                )
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Worker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    playwright, browser = organizer_browser
    controls = playwright.request.new_context()
    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        # A protocol test about closing a page mid-poll, not a layout test: one screen.
        page = browser.new_context(**SCREENS["desktop"]).new_page()
        organizer = OrganizerPage(page, RehearsalBackend(origin, controls), touch=False)
        page.goto(origin)
        for _ in range(100):
            if polled.is_set():
                break
            page.wait_for_timeout(50)
        assert polled.is_set(), "the page never polled"
        answer.set()
        # Blocks Playwright's dispatcher: the fetch finishes, but the handler
        # reads the body only once the close below is under way.
        time.sleep(0.5)
        organizer.close()
    finally:
        controls.dispose()
        server.shutdown()
        server.server_close()


def test_the_page_clock_stays_inside_the_taipei_day_whatever_the_time_is(organizer):
    """Each repaint jumps the page's clock a minute ahead. Started from the real
    time, a run in the last minutes before Taipei midnight carried the page into
    the next day: the date a test chose as tomorrow became today, its form text
    changed length, and the page grew or shrank under a scroll position (CI run
    of 13c206a). The page starts at noon instead."""
    organizer.open("stopping")
    organizer.wait_for_repaints(3)

    moment = organizer.page.evaluate("() => new Date().toISOString()")
    now = datetime.fromisoformat(moment).astimezone(TAIPEI)
    assert now.date() == taipei_day()
    assert now.hour == 12, now


FIELDS = [
    ("member_label", False),
    ("hospital", False),
    ("department_code", False),
    ("date", False),
    ("clinic_code", False),
    ("session", False),
    ("patient_number", False),
    ("recipient_ids", False),
    pytest.param("clinic_code", True, id="published-clinic_code"),
]
each_field = pytest.mark.parametrize(("name", "published"), FIELDS)


def open_with_field(organizer, name, published=False):
    """The dashboard repainting every second, with every form field shown."""
    if published:
        organizer.publish_the_day()
    else:
        organizer.type_the_clinic()
    # Stopped visits make the page long enough to scroll any field off screen.
    organizer.open("ended", "ended", "ended", "stopping")
    organizer.field("date").fill(visit_day())
    organizer.field("clinic_code").wait_for()
    return organizer.field(name)


@each_field
def test_slow_scrolling_with_a_focused_field_is_never_pulled_back(
    organizer, name, published
):
    field = open_with_field(organizer, name, published)
    # At the screen edge it leaves by, so the scroll takes it off screen. More
    # room than the scroll needs, so that a jump ahead cannot hide there.
    organizer.bring_to(field, "start")
    down = organizer.scroll_max - organizer.scroll_y >= 600
    if not down:
        organizer.bring_to(field, "end")
        assert organizer.scroll_y >= 600
    field.focus()
    start = organizer.scroll_y
    organizer.take_scroll_trail()

    organizer.scroll_slowly(480 if down else -480)
    organizer.wait_for_repaints(1)

    trail = [start, *organizer.take_scroll_trail()]
    ahead = [y - start if down else start - y for y in trail]
    assert ahead == sorted(ahead), trail
    # A finger moves a few pixels before the page starts to follow it.
    assert 440 <= ahead[-1] <= 480, trail
    assert organizer.is_off_screen(field)
    expect(field).to_be_focused()


@each_field
def test_a_focused_field_that_is_off_screen_does_not_move_the_page(
    organizer, name, published
):
    field = open_with_field(organizer, name, published)
    field.focus()
    off_screen = 0
    for target in (0, organizer.scroll_max):
        rest = organizer.scroll_to(target)
        off_screen += organizer.is_off_screen(field)
        organizer.wait_for_repaints(1)
        assert organizer.scroll_y == rest
        expect(field).to_be_focused()
    assert off_screen, "the field was never off screen"


@pytest.mark.parametrize("name", ["member_label", "clinic_code", "patient_number"])
def test_typing_across_repaints_keeps_every_character_and_the_caret(organizer, name):
    field = open_with_field(organizer, name)
    organizer.press(field)
    for digit in "12345":
        organizer.type(digit)
        organizer.wait_for_repaints(1)
    expect(field).to_have_value("12345")

    for _ in range(3):
        organizer.page.keyboard.press("ArrowLeft")
    organizer.wait_for_repaints(1)
    organizer.type("9")
    organizer.wait_for_repaints(1)
    expect(field).to_have_value("129345")

    # The "93" after the caret's two digits, selected and then typed over.
    organizer.page.keyboard.press("ArrowLeft")
    organizer.page.keyboard.press("Shift+ArrowRight")
    organizer.page.keyboard.press("Shift+ArrowRight")
    organizer.wait_for_repaints(1)
    organizer.type("7")
    expect(field).to_have_value("12745")
    expect(field).to_be_focused()


@pytest.mark.parametrize("name", ["member_label", "clinic_code"])
def test_a_word_being_composed_keeps_its_candidates_across_polls(organizer, name):
    """With an input method (Chinese, Japanese, Korean), the typed sounds stay
    open for a pick of the word until it is committed; a repaint ends that."""
    field = open_with_field(organizer, name)
    organizer.press(field)
    field.evaluate("field => { field.sameElement = true; }")
    ime = organizer.page.context.new_cdp_session(organizer.page)
    ime.send(
        "Input.imeSetComposition",
        {"text": "ㄇㄚ", "selectionStart": 2, "selectionEnd": 2},
    )
    organizer.wait_for_polls(3)
    # Still the same field, still composing: the candidates can be picked from.
    assert field.evaluate("field => field.sameElement === true")
    expect(field).to_be_focused()
    expect(field).to_have_value("ㄇㄚ")

    ime.send("Input.insertText", {"text": "媽"})
    expect(field).to_have_value("媽")
    organizer.wait_for_repaints(1)
    expect(field).to_have_value("媽")
    expect(field).to_be_focused()


def test_choices_survive_repaints(organizer):
    organizer.open("stopping")
    entered = organizer.enter_everything()
    organizer.wait_for_repaints(2)
    assert organizer.entered() == entered


def test_a_doctor_chosen_from_the_published_clinics_survives_repaints(organizer):
    doctors = open_with_field(organizer, "clinic_code", published=True)
    # The last of them: the form never starts on it.
    chosen = doctors.locator("option").last.get_attribute("value")
    expect(doctors).not_to_have_value(chosen)
    doctors.select_option(chosen)
    entered = organizer.form_values()
    organizer.wait_for_repaints(2)
    expect(doctors).to_have_value(chosen)
    assert organizer.form_values() == entered


# Setup form


def test_the_note_before_the_day_is_chosen_stands_apart_from_the_next_field(organizer):
    organizer.open("ended")
    form = organizer.page.locator("#visit-form")
    note = form.get_by_text("請先選擇科別與看診日期。", exact=True)
    expect(note).to_be_visible()
    next_label = form.get_by_text("看診號碼", exact=True)
    gap = organizer.box(next_label)["top"] - organizer.box(note)["bottom"]
    assert gap >= 8


def test_the_official_source_link_looks_the_same_on_the_form_as_on_a_card(organizer):
    organizer.type_the_clinic()
    [visit] = organizer.open("active")
    organizer.field("date").fill(visit_day())
    expect(organizer.field("clinic_code")).to_be_visible()
    name = "開啟院方官方來源（新分頁）"
    on_card = organizer.card(visit).get_by_role("link", name=name)
    on_form = organizer.page.locator("#visit-form").get_by_role("link", name=name)
    expect(on_card).to_be_visible()
    expect(on_form).to_be_visible()
    card_selector = f'article[aria-labelledby="visit-{visit}"] a[target="_blank"]'
    for style in ("color", "font-weight"):
        # The dashboard repaints and replaces the card's link, and a replaced
        # link reads as "". Read both links in one step and poll until they
        # are both present and equal.
        organizer.page.wait_for_function(
            """([card, form, style]) => {
                const read = (selector) => {
                    const link = document.querySelector(selector);
                    return link ? getComputedStyle(link).getPropertyValue(style) : "";
                };
                const [onCard, onForm] = [read(card), read(form)];
                return onCard !== "" && onCard === onForm;
            }""",
            arg=[card_selector, "#visit-form .source-ref a", style],
        )
    # Only the words are the link, as on the card, not the whole row.
    row = organizer.page.locator("#visit-form .source-ref")
    assert organizer.box(on_form)["width"] < organizer.box(row)["width"]


PATIENT_NUMBER_HELP = "僅供這筆追蹤使用；已儲存草稿會顯示看診號碼，方便辨識。"
CLINIC_CODE_HELP = (
    "比對忽略大小寫、空白、標點；上面的即時預覽顯示系統讀到的內容供你核對。"
)
DOCTOR_HELP = (
    "只列出該日該科排班的醫師；診間與診次自動帶入。"
    "院方可能調整排班，系統每天會重新核對，按開始時也會再核對一次。"
)

INCOMPLETE_DAY_HELP = (
    "院方這天的門診表有門診讀不出來，名單可能少了醫師；找不到時請稍後再試。"
)


def expect_named(field, name, description):
    """The field is called by its visible name alone; its helper and any shown
    error describe it."""
    expect(field).to_have_accessible_name(name)
    expect(field).to_have_accessible_description(description)


def press_field_name(organizer, name, field):
    form = organizer.page.locator("#visit-form")
    organizer.press(form.get_by_text(name, exact=True))
    expect(field).to_be_focused()


def test_the_typed_clinic_and_number_fields_are_named_by_their_names_alone(organizer):
    organizer.type_the_clinic()
    organizer.open("ended")
    number = organizer.field("patient_number")
    expect_named(number, "看診號碼", PATIENT_NUMBER_HELP)
    organizer.field("date").fill(visit_day())
    clinic = organizer.field("clinic_code")
    expect_named(clinic, "診間代碼", CLINIC_CODE_HELP)
    clinic.fill(CLINIC)
    expect(organizer.page.locator("#clinic-preview")).to_be_visible()
    expect_named(clinic, "診間代碼", CLINIC_CODE_HELP)
    press_field_name(organizer, "診間代碼", clinic)
    press_field_name(organizer, "看診號碼", number)


PAST_DATE_TEXT = "看診日期已過，請選擇今天或之後的日期。"


def test_a_submitted_past_date_says_it_is_past_once(organizer):
    organizer.open("ended")
    form = organizer.page.locator("#visit-form")
    sentence = form.get_by_text(PAST_DATE_TEXT, exact=True)
    organizer.field("date").fill(lapsing_day())
    # Before submitting, the notice is the only hint that the date is past.
    expect(sentence).to_have_count(1)
    expect(form.locator(".edit-notice")).to_have_text(PAST_DATE_TEXT)
    organizer.field("patient_number").fill("88")
    organizer.press(organizer.button("建立草稿"))
    # Once the field's own error says it, the notice above does not repeat it.
    error = form.get_by_role("alert")
    expect(error).to_have_text(PAST_DATE_TEXT)
    expect(sentence).to_have_count(1)
    expect(sentence).to_have_attribute("role", "alert")


def test_the_published_doctor_field_is_named_by_its_name_alone(organizer):
    doctors = open_with_field(organizer, "clinic_code", published=True)
    expect_named(doctors, "醫師 / 診間", DOCTOR_HELP)
    doctors.select_option(index=1)
    details = organizer.page.get_by_role(
        "group", name="院方公布的此診的資料", exact=True
    )
    expect(details).to_be_visible()
    expect(details).to_contain_text("合成醫師乙")
    expect_named(doctors, "醫師 / 診間", DOCTOR_HELP)
    press_field_name(organizer, "醫師 / 診間", doctors)

    # The list offers only published clinics and the browser asks for one, so
    # the page's own error shows only once that browser check is taken away.
    doctors.select_option("")
    organizer.field("patient_number").fill("88")
    doctors.evaluate("field => { field.required = false; }")
    organizer.press(organizer.button("建立草稿"))
    error = organizer.page.locator("#visit-form").get_by_role("alert")
    expect(error).to_have_text("請選擇醫師。")
    # The error describes the field after its helper, never names it.
    expect_named(doctors, "醫師 / 診間", f"{DOCTOR_HELP} 請選擇醫師。")


def test_a_doctor_list_with_a_clinic_that_did_not_read_says_it_may_lack_one(
    organizer,
):
    organizer.publish_the_day(incomplete=True)
    organizer.open("ended")
    organizer.field("date").fill(visit_day())
    doctors = organizer.field("clinic_code")
    expect_named(doctors, "醫師 / 診間", f"{DOCTOR_HELP}{INCOMPLETE_DAY_HELP}")


PAST_DATE_ERROR = "看診日期已過，請選擇今天或之後的日期。"


def test_the_department_date_and_session_fields_are_named_by_their_names_alone(
    organizer,
):
    organizer.type_the_clinic()
    organizer.open("ended")
    department = organizer.field("department_code")
    date = organizer.field("date")
    expect(department).to_have_accessible_name("科別")
    expect(date).to_have_accessible_name("看診日期")
    press_field_name(organizer, "科別", department)
    press_field_name(organizer, "看診日期", date)

    # With a typed clinic the session is chosen by hand.
    date.fill(lapsing_day())
    session = organizer.field("session")
    expect(session).to_be_visible()
    expect(session).to_have_accessible_name("診次")
    press_field_name(organizer, "診次", session)

    organizer.field("clinic_code").fill(CLINIC)
    organizer.field("patient_number").fill("88")
    organizer.press(organizer.button("建立草稿"))
    error = organizer.page.locator("#visit-form").get_by_role("alert")
    expect(error).to_have_text(PAST_DATE_ERROR)
    expect(error).to_be_visible()
    expect_named(date, "看診日期", PAST_DATE_ERROR)
    expect(department).to_have_accessible_name("科別")
    expect(session).to_have_accessible_name("診次")
    press_field_name(organizer, "看診日期", date)


# Success

# The rehearsal Worker keeps every saved draft, and no two open visits share an
# appointment, so each test that saves one takes its own patient number.
SAVED_NUMBERS = (str(number) for number in itertools.count(101))


def test_saving_a_draft_shows_the_result_and_keeps_the_scroll_position(organizer):
    organizer.open("ended")
    drafts = organizer.page.locator("#saved-drafts-list article")
    before = drafts.count()
    number = next(SAVED_NUMBERS)
    organizer.fill_visit_form(number)
    with organizer.keeps_scroll_position(organizer.button("建立草稿")) as save:
        organizer.press(save)
        organizer.expect_status("草稿已建立。建立草稿不會開始追蹤或傳送通知。")
        expect(drafts).to_have_count(before + 1)
        expect(organizer.button("建立草稿")).to_be_enabled()
    organizer.press(organizer.button("展開草稿"))
    expect(drafts.filter(has_text=number)).to_have_count(1)
    expect(organizer.field("patient_number")).to_have_value("")


def test_starting_a_visit_shows_the_result_and_keeps_the_scroll_position(organizer):
    [draft, _] = organizer.open("draft", "ended")
    organizer.press(organizer.button("展開草稿"))
    with organizer.keeps_scroll_position(organizer.start_button(draft)) as start:
        organizer.press(start)
        organizer.expect_status("服務已回覆啟動成功。")
        expect(organizer.state(draft)).to_have_text("追蹤中")


def expect_outcome_in_view(organizer, text: str) -> None:
    """The outcome is wholly on the screen as the organizer left it (#457)."""
    expect(organizer.page.get_by_text(text)).to_be_in_viewport(ratio=1)


def expect_start_check_texts_gone(organizer) -> None:
    for pending in ("正在確認門診表…", "正在檢查可信院方觀察…", "檢查中…"):
        expect(organizer.page.get_by_text(pending)).to_have_count(0)


def test_the_outcome_of_saving_a_new_draft_is_in_view(organizer):
    organizer.open("ended")
    organizer.fill_visit_form(next(SAVED_NUMBERS))
    organizer.press(organizer.button("建立草稿"))

    expect(organizer.button("建立草稿")).to_be_enabled()
    expect_outcome_in_view(organizer, "草稿已建立。建立草稿不會開始追蹤或傳送通知。")
    expect(organizer.page.get_by_text("正在儲存草稿…")).to_have_count(0)


def test_the_outcome_of_saving_an_edited_draft_is_in_view(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    organizer.press(
        organizer.card(draft).get_by_role("button", name="修正草稿", exact=True)
    )
    expect(organizer.button("儲存草稿")).to_be_enabled()
    # A number of its own: the rehearsal keeps the draft this leaves behind.
    organizer.field("patient_number").fill(next(SAVED_NUMBERS))
    organizer.press(organizer.button("儲存草稿"))

    expect(organizer.button("建立草稿")).to_be_visible()
    expect_outcome_in_view(
        organizer, "草稿修改已儲存。請在已儲存草稿按「檢查並開始」。"
    )
    expect(organizer.page.get_by_text("正在儲存草稿…")).to_have_count(0)


def test_the_outcome_of_starting_a_visit_is_in_view(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    organizer.press(organizer.start_button(draft))

    expect(organizer.state(draft)).to_have_text("追蹤中")
    expect_outcome_in_view(organizer, "服務已回覆啟動成功。")
    expect_start_check_texts_gone(organizer)


def test_the_reason_a_start_was_refused_is_in_view(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    organizer.backend.set_source_readable(False)
    organizer.press(organizer.start_button(draft))

    expect(organizer.start_button(draft)).to_have_text("檢查並開始")
    expect_outcome_in_view(organizer, UNREADABLE_SOURCE_TEXT)
    expect_start_check_texts_gone(organizer)

    # Started after all: the rehearsal keeps any draft a test leaves behind.
    organizer.backend.set_source_readable(True)
    organizer.press(organizer.start_button(draft))
    expect(organizer.state(draft)).to_have_text("追蹤中")


def test_the_running_list_counts_only_running_visits(organizer):
    [ended, running] = organizer.open("ended", "active")

    section = organizer.page.get_by_role("region", name="進行中 1", exact=True)
    expect(section.get_by_role("article")).to_have_count(1)
    expect(organizer.card(running)).to_be_visible()
    expect(section.locator(f'[aria-labelledby="visit-{ended}"]')).to_have_count(0)
    expect(organizer.page.get_by_text("叫號追蹤清單")).to_have_count(0)


def test_ended_visits_sit_in_their_own_section_and_collapse_to_a_count(organizer):
    [ended, running] = organizer.open("ended", "active")
    section = organizer.page.get_by_role("region", name=re.compile(r"^已結束 \d+$"))
    card = organizer.ended_card(ended)

    # Open to begin with, and nothing on an ended card to act on.
    expect(card).to_be_visible()
    expect(card.get_by_role("button")).to_have_count(0)
    expect(card).to_contain_text("看診號碼")
    expect(card).to_contain_text(re.compile(r"\d\d/\d\d \d\d:\d\d 清除"))
    expect(organizer.page.get_by_text("已停止", exact=True)).to_have_count(0)
    cards = section.get_by_role("article").count()

    organizer.press(organizer.button("收合已結束"))

    expect(card).to_be_hidden()
    expect(organizer.heading(f"已結束 {cards}")).to_be_visible()
    with organizer.repainting():
        organizer.press(organizer.button("重新整理"))
    expect(card).to_be_hidden()

    organizer.press(organizer.button("展開已結束"))
    expect(card).to_be_visible()


def test_every_card_offers_only_its_own_actions(organizer):
    if not isinstance(organizer.backend, FakeBackend):
        pytest.skip("only the fake backend adds every end reason and its reasons")
    reasons = ["organizer_stopped", "day_over", "number_left_list", "clinic_quiet"]
    organizer.backend.open(organizer.page)
    expect(organizer.button("重新整理")).to_be_visible()
    draft = organizer.backend.add_visit("draft")
    running = organizer.backend.add_visit("active")
    ended = [organizer.backend.add_visit("ended", reason) for reason in reasons]
    organizer.backend.carry_delivery_reasons(ended[0])
    organizer.press(organizer.button("重新整理"))
    organizer.press(organizer.button("展開草稿"))

    def buttons(visit_id):
        return organizer.card(visit_id).get_by_role("button")

    expect(buttons(draft)).to_have_text(["修正草稿", "檢查並開始"])
    expect(buttons(running)).to_have_text(["停止追蹤"])
    # An ended card offers 知道了 for reason 13, and says nothing of the limit.
    expect(buttons(ended[0])).to_have_text(["知道了"])
    expect(organizer.ended_card(ended[0])).to_contain_text("可能沒有送到")
    expect(organizer.ended_card(ended[0])).not_to_contain_text("下個月")
    for visit_id in ended[1:]:
        expect(buttons(visit_id)).to_have_count(0)


def test_the_link_to_a_visit_that_has_since_ended_opens_the_ended_list(organizer):
    if not isinstance(organizer.backend, FakeBackend):
        pytest.skip("only the fake backend can answer this duplicate refusal")
    [other, draft] = organizer.open("active", "draft")
    refusal = {"error": {"code": "duplicate_visit", "visit_id": other}}
    organizer.page.route(
        "**/start",
        lambda route: route.fulfill(
            status=409, content_type="application/json", body=json.dumps(refusal)
        ),
    )
    organizer.press(organizer.button("展開草稿"))
    organizer.press(organizer.start_button(draft))
    link = organizer.card(draft).get_by_role("link", name="前往那一筆叫號追蹤")
    expect(link).to_be_visible()

    # It ends, and its card moves to a list the organizer then collapses.
    organizer.backend.end_day_over_now(other)
    organizer.press(organizer.button("重新整理"))
    organizer.press(organizer.button("收合已結束"))
    organizer.press(link)

    expect(organizer.ended_card(other)).to_be_in_viewport()


def test_the_deletion_time_is_shown_in_taipei_time(organizer):
    if not isinstance(organizer.backend, FakeBackend):
        pytest.skip("only the fake backend fixes the deletion time")
    [visit] = organizer.open("ended")

    # 06:30 UTC.
    expect(organizer.ended_card(visit)).to_contain_text("11/28 14:30 清除")


def test_one_press_on_stop_sends_nothing_and_cancel_goes_back(organizer):
    [visit] = organizer.open("active")

    organizer.press(organizer.stop_button(visit))
    card = organizer.card(visit)
    expect(card).to_contain_text("停止後無法恢復，要再追蹤得重新設定一筆。")
    expect(organizer.confirm_stop_button(visit)).to_have_text("確定停止")
    # A held Enter key repeats: it lands on 取消.
    expect(organizer.cancel_stop_button(visit)).to_be_focused()
    # The step survives a repaint.
    with organizer.repainting():
        organizer.press(organizer.button("重新整理"))
    expect(organizer.confirm_stop_button(visit)).to_be_visible()

    organizer.page.wait_for_timeout(SECOND_PRESS_WAIT_MS)
    organizer.press(organizer.cancel_stop_button(visit))

    expect(organizer.stop_button(visit)).to_have_text("停止追蹤")
    expect(organizer.confirm_stop_button(visit)).to_have_count(0)
    assert organizer.count_sent("POST", "/stop") == 0


def test_the_confirm_step_keeps_its_focus_through_a_background_repaint(organizer):
    if not isinstance(organizer.backend, FakeBackend):
        pytest.skip("only the fake backend holds a running and a stopping visit")
    # A stopping visit keeps the page polling, and so repainting.
    [visit, _] = organizer.open("active", "stopping")

    organizer.press(organizer.stop_button(visit))
    organizer.wait_for_repaints(2)

    expect(organizer.cancel_stop_button(visit)).to_be_focused()


def test_a_quick_double_press_on_stop_sends_nothing(organizer):
    [visit] = organizer.open("active")

    organizer.press(organizer.stop_button(visit))
    organizer.press(organizer.confirm_stop_button(visit))

    expect(organizer.confirm_stop_button(visit)).to_be_visible()
    assert organizer.count_sent("POST", "/stop") == 0


def test_a_confirmed_stop_sends_once_and_shows_that_it_is_pending(organizer):
    [visit] = organizer.open("active")

    with organizer.holding("POST", "/stop"):
        organizer.stop(visit)
        expect(organizer.card(visit)).to_contain_text("停止請求處理中…")
        organizer.expect_repeat_presses_ignored(
            organizer.stop_button(visit), "POST", "/stop"
        )
    organizer.expect_ended(visit)
    assert organizer.count_sent("POST", "/stop") == 1


def test_a_stop_that_fails_says_so_on_its_card_and_can_be_pressed_again(organizer):
    [visit] = organizer.open("active")

    with organizer.failing("POST", "/stop"):
        organizer.stop(visit)
        expect(organizer.card(visit).get_by_role("alert")).to_have_text(
            REQUEST_FAILED_TEXT
        )
    organizer.stop(visit)
    organizer.expect_ended(visit)


def test_the_confirm_step_goes_when_the_visit_stops_running_meanwhile(organizer):
    visit = organizer.open_day_over_candidate()
    organizer.press(organizer.stop_button(visit))
    organizer.backend.end_day_over_now(visit)
    with organizer.repainting():
        organizer.press(organizer.button("重新整理"))

    organizer.expect_ended(visit, "看診日期已過")
    expect(organizer.confirm_stop_button(visit)).to_have_count(0)


def test_a_draft_offers_check_and_start_before_and_after_a_first_check(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    expect(organizer.start_button(draft)).to_have_text("檢查並開始")
    organizer.backend.set_source_readable(False)
    organizer.press(organizer.start_button(draft))
    expect_outcome_in_view(organizer, UNREADABLE_SOURCE_TEXT)
    expect(organizer.start_button(draft)).to_have_text("檢查並開始")
    expect(organizer.page.get_by_text("重新檢查並開始")).to_have_count(0)

    organizer.backend.set_source_readable(True)
    organizer.press(organizer.start_button(draft))
    expect(organizer.state(draft)).to_have_text("追蹤中")


def test_a_running_visit_is_named_with_the_agreed_words_through_its_stop(organizer):
    [visit] = organizer.open("active")
    expect(organizer.heading("叫號追蹤")).to_be_visible()
    running = organizer.page.get_by_role("heading", name=re.compile(r"^進行中 \d+$"))
    expect(running).to_be_visible()
    members_heading = organizer.heading("通知名單")
    # One line, also on a phone.
    assert organizer.box(members_heading)["height"] <= 40
    expect(organizer.state(visit)).to_have_text("追蹤中")
    stop = organizer.stop_button(visit)
    expect(stop).to_have_text("停止追蹤")
    expect(stop).to_have_accessible_description(STOP_HINT)
    hint = organizer.card(visit).get_by_text(STOP_HINT, exact=True)
    expect(hint).to_be_visible()
    layout = organizer.stop_layout(visit)
    # The button keeps one line's height, with the hint directly under it.
    assert layout["height"] <= 60, layout
    assert 0 <= layout["gap"] <= 12, layout

    organizer.stop(visit)
    organizer.expect_ended(visit)
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        STOPPED_TEXT
    )
    expect(organizer.card(visit).get_by_role("status")).to_have_text(STOPPED_TEXT)


def test_a_day_over_visit_shows_its_own_sentence(organizer):
    visit = organizer.open_day_over_candidate()
    organizer.backend.end_day_over_now(visit)
    organizer.press(organizer.button("重新整理"))

    organizer.expect_ended(visit, "看診日期已過")


def test_a_visit_whose_number_left_the_list_says_so_and_asks_for_no_correction(
    organizer,
):
    [visit] = organizer.open("active")
    organizer.backend.take_number_off_the_list(visit)
    organizer.press(organizer.button("重新整理"))

    card = organizer.ended_card(visit)
    expect(card.locator(".state")).to_have_count(0)
    expect(card.get_by_role("status")).to_have_text("看診號碼已不在候診名單上。")
    for prompt in ("確認日期", "診次是否正確", "修正"):
        expect(card).not_to_contain_text(prompt)


def test_a_visit_whose_clinic_went_quiet_says_so_and_asks_for_no_correction(
    organizer,
):
    [visit] = organizer.open("active")
    organizer.backend.end_as_quiet(visit)
    organizer.press(organizer.button("重新整理"))

    card = organizer.ended_card(visit)
    expect(card.locator(".state")).to_have_count(0)
    expect(card.get_by_role("status")).to_have_text(
        "門診看起來已結束（一小時沒有變化）。"
    )
    for prompt in ("確認日期", "診次是否正確", "修正"):
        expect(card).not_to_contain_text(prompt)


def test_stop_on_a_visit_the_day_already_ended_names_the_day_over(organizer):
    visit = organizer.open_day_over_candidate()
    organizer.press(organizer.stop_button(visit))
    organizer.page.wait_for_timeout(SECOND_PRESS_WAIT_MS)
    organizer.backend.end_day_over_before_stop(visit)

    organizer.press(organizer.confirm_stop_button(visit))

    organizer.expect_ended(visit, "看診日期已過")
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        "看診日期已過"
    )


def test_a_running_visit_shows_the_highest_called_on_its_card(organizer):
    [visit] = organizer.open("active")
    expect(organizer.card(visit)).to_contain_text("尚無可用的號碼觀察")
    organizer.backend.show_highest_called(visit, 27)
    organizer.page.reload()
    expect(organizer.card(visit)).to_contain_text("已叫最大號 27")
    expect(organizer.card(visit)).not_to_contain_text("尚無可用的號碼觀察")


def test_creating_an_invitation_shows_the_link_and_keeps_the_scroll_position(organizer):
    organizer.open("ended")
    organizer.field("member_label").fill("媽媽")
    with organizer.keeps_scroll_position(organizer.button("邀請家人")) as invite:
        organizer.press(invite)
        link = organizer.page.get_by_label("邀請連結（限一次使用）")
        expect(link).to_have_value(INVITATION_LINK)
    expect(organizer.field("member_label")).to_have_value("")


def test_signing_out_shows_the_login_screen_and_a_reload_does_not_bring_the_page_back(
    organizer,
):
    organizer.open("ended")
    organizer.press(organizer.button("登出"))
    expect(organizer.page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
    expect(organizer.page.locator("#visit-form")).to_have_count(0)
    assert organizer.count_sent("POST", "/auth/logout") == 1
    organizer.page.reload()
    expect(organizer.page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
    expect(organizer.page.locator("#visit-form")).to_have_count(0)


def test_a_failed_sign_out_keeps_the_page_signed_in_says_so_and_the_next_sign_out_works(
    organizer,
):
    [visit] = organizer.open("ended")
    entered = organizer.enter_everything()
    with organizer.failing("POST", "/auth/logout"):
        organizer.press(organizer.button("登出"))
        # No catalog code came back, so the text names the next step: press again.
        expect(organizer.page.get_by_role("alert")).to_have_text(SIGN_OUT_FAILED_TEXT)
        expect(
            organizer.page.get_by_role("link", name="使用 LINE Login")
        ).to_have_count(0)
        organizer.expect_ended(visit)
        assert organizer.entered() == entered

    organizer.press(organizer.button("登出"))
    expect(organizer.page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
    expect(organizer.page.get_by_text(SIGN_OUT_FAILED_TEXT)).to_have_count(0)


# Pending


def test_a_pending_start_check_says_so_and_ignores_repeat_presses(organizer):
    # A stopping visit repaints the page while the start check is pending.
    [draft, stopping] = organizer.open("draft", "stopping")
    organizer.press(organizer.button("展開草稿"))
    start = organizer.start_button(draft)
    with organizer.holding("POST", "/start"):
        organizer.press(start)
        organizer.wait_for_repaints(2)
        expect(start).to_have_text("檢查中…")
        expect(organizer.card(draft)).to_contain_text("正在檢查可信院方觀察…")
        organizer.expect_repeat_presses_ignored(start, "POST", "/start")
        expect(organizer.state(draft)).not_to_have_text("追蹤中")
        # One visit may run at a time, so the start succeeds once this one is over.
        organizer.backend.settle_stop()
        organizer.wait_for_polls(1)
        organizer.expect_ended(stopping)
    expect(organizer.state(draft)).to_have_text("追蹤中")


def test_a_pending_stop_request_says_so_and_ignores_repeat_presses(organizer):
    [visit] = organizer.open("active")
    stop = organizer.stop_button(visit)
    with organizer.holding("POST", "/stop"):
        organizer.stop(visit)
        expect(organizer.state(visit)).to_have_text("停止中")
        with organizer.repainting():
            organizer.press(organizer.button("重新整理"))
        expect(organizer.card(visit)).to_contain_text("停止請求處理中…")
        organizer.expect_repeat_presses_ignored(stop, "POST", "/stop")
    organizer.expect_ended(visit)


def test_a_pending_invitation_says_so_and_ignores_repeat_presses(organizer):
    # A stopping visit repaints the page while the invitation is pending.
    organizer.open("stopping")
    organizer.field("member_label").fill("媽媽")
    invite = organizer.page.locator("#invite-member")
    with organizer.holding("POST", "/invitations"):
        organizer.press(invite)
        expect(invite).to_have_text("建立邀請中…")
        organizer.wait_for_repaints(2)
        expect(invite).to_have_text("建立邀請中…")
        expect(organizer.field("member_label")).to_have_value("媽媽")
        organizer.expect_repeat_presses_ignored(invite, "POST", "/invitations")
    expect(invite).to_have_text("邀請家人")


# Failure, and recovery without a reload


def test_a_failed_start_gives_its_reason_and_the_next_start_works(organizer):
    [draft] = organizer.open("draft")
    entered = organizer.enter_everything()
    organizer.press(organizer.button("展開草稿"))
    organizer.backend.set_source_readable(False)
    organizer.press(organizer.start_button(draft))
    alert = organizer.card(draft).get_by_role("alert")
    expect(alert).to_have_text(UNREADABLE_SOURCE_TEXT)
    expect(organizer.state(draft)).to_contain_text("草稿")
    assert organizer.entered() == entered

    organizer.backend.set_source_readable(True)
    organizer.press(organizer.start_button(draft))
    expect(organizer.state(draft)).to_have_text("追蹤中")
    expect(alert).to_have_count(0)
    assert organizer.entered() == entered
    organizer.expect_never_reloaded()


def expect_start_refusal_without_its_card(organizer, day, text):
    """The organizer reads which visit and why, until the next refresh."""
    alert = organizer.page.get_by_role("alert")
    expect(alert).to_contain_text(text)
    expect(alert).to_contain_text(
        f"{day} · {organizer.listed_department()} · {CLINIC_NAME} · 午診"
    )
    expect(alert).to_be_in_viewport()
    organizer.press(organizer.button("重新整理"))
    expect(alert).to_have_count(0)
    organizer.expect_never_reloaded()


def test_starting_a_draft_that_was_deleted_meanwhile_says_why(organizer):
    organizer.open("ended")
    draft = organizer.backend.add_lapsing_draft()
    organizer.press(organizer.button("重新整理"))
    organizer.press(organizer.button("展開草稿"))
    start = organizer.start_button(draft)
    expect(start).to_be_enabled()

    organizer.backend.expire_lapsing_drafts()
    organizer.press(start)

    expect(organizer.card(draft)).to_have_count(0)
    expect_start_refusal_without_its_card(
        organizer, lapsing_day(), "找不到這筆追蹤，請重新載入。"
    )


def test_starting_a_draft_that_was_started_meanwhile_shows_it_started(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    start = organizer.start_button(draft)
    expect(start).to_be_enabled()

    organizer.backend.start_elsewhere(draft)
    organizer.press(start)

    organizer.expect_status("服務已回覆啟動成功。")
    expect(organizer.state(draft)).to_have_text("追蹤中")
    expect(organizer.page.get_by_role("alert")).to_have_count(0)


def test_a_failed_refresh_says_so_and_the_next_refresh_works(organizer):
    [visit] = organizer.open("ended")
    entered = organizer.enter_everything()
    service = organizer.page.locator("#service-status")
    with organizer.failing("GET", "/api/organizer/visits"):
        organizer.press(organizer.button("重新整理"))
        organizer.expect_status(REQUEST_FAILED_TEXT)
        expect(service).to_have_text("服務不可用")
        assert organizer.entered() == entered

    organizer.press(organizer.button("重新整理"))
    expect(service).to_have_text("服務正常")
    expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_have_count(0)
    organizer.expect_ended(visit)
    assert organizer.entered() == entered
    organizer.expect_never_reloaded()


def test_a_failed_invitation_says_so_and_the_next_invitation_works(organizer):
    organizer.open("ended")
    entered = organizer.enter_everything()
    invite = organizer.button("邀請家人")
    with organizer.failing("POST", "/invitations"):
        organizer.press(invite)
        alert = organizer.page.get_by_role("alert")
        expect(alert).to_have_text(REQUEST_FAILED_TEXT)
        assert organizer.entered() == entered

    organizer.press(invite)
    expect(organizer.page.get_by_label("邀請連結（限一次使用）")).to_be_visible()
    expect(alert).to_have_count(0)
    assert organizer.entered() == {**entered, "member_label": ""}
    organizer.expect_never_reloaded()


def test_a_failed_save_says_so_and_the_next_save_works(organizer):
    organizer.open("ended")
    entered = organizer.enter_everything(next(SAVED_NUMBERS))
    with organizer.failing("POST", "/api/organizer/visits"):
        organizer.press(organizer.button("建立草稿"))
        # A failure is an alert in the warning style, not the success banner.
        alert = organizer.page.get_by_role("alert")
        expect(alert).to_have_text(REQUEST_FAILED_TEXT)
        expect(alert).to_have_class("message message-warning")
        assert organizer.entered() == entered

    organizer.press(organizer.button("建立草稿"))
    organizer.expect_status("草稿已建立。建立草稿不會開始追蹤或傳送通知。")
    expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_have_count(0)
    organizer.expect_never_reloaded()


def fail_a_save(organizer) -> None:
    with organizer.failing("POST", "/api/organizer/visits"):
        organizer.press(organizer.button("建立草稿"))
        expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_be_visible()


def test_a_refused_correction_replaces_the_failure_of_the_last_save(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    organizer.enter_everything()
    fail_a_save(organizer)

    organizer.press(
        organizer.card(draft).get_by_role("button", name="修正草稿", exact=True)
    )
    expect_outcome_in_view(
        organizer, "目前設定尚未儲存。請先儲存或取消修正，再開啟其他追蹤。"
    )
    expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_have_count(0)

    # Started after all: the rehearsal keeps any draft a test leaves behind.
    organizer.press(organizer.start_button(draft))
    expect(organizer.state(draft)).to_have_text("追蹤中")


def test_a_save_the_form_refuses_takes_away_the_failure_of_the_last_save(organizer):
    organizer.open("ended")
    organizer.enter_everything()
    failure = organizer.page.get_by_text(REQUEST_FAILED_TEXT)
    save = organizer.button("建立草稿")

    # The browser itself refuses an empty number.
    fail_a_save(organizer)
    organizer.field("patient_number").fill("")
    organizer.press(save)
    expect(failure).to_have_count(0)
    expect(organizer.field("patient_number")).to_be_focused()

    organizer.field("patient_number").fill("88")
    fail_a_save(organizer)
    organizer.field("recipient_ids").uncheck()
    organizer.press(save)
    expect_outcome_in_view(organizer, "請輸入完整診次資料並選擇至少一位通知對象。")
    expect(failure).to_have_count(0)

    organizer.field("recipient_ids").check()
    fail_a_save(organizer)
    organizer.field("date").fill(lapsing_day())
    organizer.press(save)
    expect(organizer.page.locator("#visit-form").get_by_role("alert")).to_have_text(
        PAST_DATE_TEXT
    )
    expect(failure).to_have_count(0)


def test_an_invitation_takes_away_the_failure_of_the_last_save(organizer):
    organizer.open("ended")
    organizer.enter_everything()
    fail_a_save(organizer)

    organizer.press(organizer.button("邀請家人"))
    expect(organizer.page.get_by_label("邀請連結（限一次使用）")).to_be_visible()
    expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_have_count(0)


UNREACHABLE_TEXT = "連不到叫號追蹤服務，請稍後再試。"


def test_an_unreachable_service_is_said_in_the_picker_and_what_was_typed_stays(
    organizer,
):
    organizer.open("ended", "stopping")
    organizer.field("member_label").fill("媽媽")
    department = organizer.field("department_code")
    department.select_option(department.locator("option").last.get_attribute("value"))
    organizer.field("patient_number").fill("88")
    organizer.field("recipient_ids").check()
    with organizer.unreachable("GET", "/clinics"):
        organizer.field("date").fill(visit_day())
        expect(organizer.page.get_by_text(UNREACHABLE_TEXT, exact=True)).to_be_visible()
        # No pretence that the hospital had nothing: no manual entry, no saving.
        expect(organizer.page.get_by_label("診間代碼")).to_have_count(0)
        expect(organizer.page.get_by_label("診次")).to_have_count(0)
        expect(organizer.page.get_by_text("已切換為手動輸入")).to_have_count(0)
        expect(organizer.button("建立草稿")).to_be_disabled()
        form = dict(organizer.entered()["form"])
        assert form["date"] == visit_day()
        assert form["patient_number"] == "88"
        assert form["recipient_ids"] == RECIPIENT_ID
        assert organizer.entered()["member_label"] == "媽媽"
        # Repainting while the service stays down keeps the text and the values.
        organizer.wait_for_repaints(1)
        expect(organizer.page.get_by_text(UNREACHABLE_TEXT, exact=True)).to_be_visible()
        assert dict(organizer.entered()["form"])["patient_number"] == "88"

    # The service is back: asking again lists the day's clinics.
    organizer.publish_the_day()
    organizer.press(organizer.button("再試一次"))
    expect(organizer.field("clinic_code").locator("option")).to_have_count(3)
    expect(organizer.page.get_by_text(UNREACHABLE_TEXT, exact=True)).to_have_count(0)
    assert dict(organizer.entered()["form"])["patient_number"] == "88"
    organizer.expect_never_reloaded()


def _type_a_day_and_fail_the_picker(organizer, **failure):
    organizer.open("ended", "stopping")
    department = organizer.field("department_code")
    department.select_option(department.locator("option").last.get_attribute("value"))
    organizer.field("patient_number").fill("88")
    organizer.field("recipient_ids").check()
    return organizer.failing("GET", "/clinics", **failure)


def test_an_answer_with_a_catalog_code_shows_its_own_text_in_the_picker(organizer):
    with _type_a_day_and_fail_the_picker(organizer, code="service_unavailable"):
        organizer.field("date").fill(visit_day())
        expect(
            organizer.page.get_by_text("目前無法使用提醒服務。", exact=True)
        ).to_be_visible()
        expect(organizer.page.get_by_text(UNREACHABLE_TEXT, exact=True)).to_have_count(
            0
        )
        expect(organizer.page.get_by_label("診間代碼")).to_have_count(0)
        expect(organizer.button("建立草稿")).to_be_disabled()
    organizer.publish_the_day()
    organizer.press(organizer.button("再試一次"))
    expect(organizer.field("clinic_code").locator("option")).to_have_count(3)
    organizer.expect_never_reloaded()


def test_an_answer_without_a_catalog_code_is_not_called_unreachable(organizer):
    with _type_a_day_and_fail_the_picker(organizer, status=500):
        organizer.field("date").fill(visit_day())
        expect(
            organizer.page.get_by_text("操作未完成，請重新載入後再試。", exact=True)
        ).to_be_visible()
        expect(organizer.page.get_by_text(UNREACHABLE_TEXT, exact=True)).to_have_count(
            0
        )
        expect(organizer.button("再試一次")).to_be_visible()


LOADING_TEXT = "正在讀取臺大門診表…"


def _choose_a_department_and_day(organizer) -> None:
    department = organizer.field("department_code")
    department.select_option(department.locator("option").last.get_attribute("value"))
    organizer.field("date").fill(visit_day())


def test_the_picker_shows_the_stored_read_with_its_time(organizer):
    organizer.open("ended")
    midnight = datetime.combine(taipei_day(), datetime.min.time(), TAIPEI)
    organizer.answer_the_picker(
        {**PUBLISHED_DAY, "schedule_read_at": midnight.isoformat()}
    )
    _choose_a_department_and_day(organizer)

    expect(organizer.field("clinic_code").locator("option")).to_have_count(3)
    label = organizer.page.get_by_text("門診表更新於 00:00", exact=True)
    expect(label).to_be_visible()
    doctor_label = organizer.page.get_by_text("醫師 / 診間", exact=True)
    assert organizer.box(label)["bottom"] <= organizer.box(doctor_label)["top"]


def test_a_stored_read_and_its_time_stay_shown_after_a_new_read_fails(organizer):
    organizer.open("ended")
    midnight = datetime.combine(taipei_day(), datetime.min.time(), TAIPEI)
    earlier = midnight - timedelta(hours=8)
    target = {
        "hospital": "synthetic",
        "department_code": "SYN",
        "since": midnight.isoformat(),
        "for": "picker",
    }
    # The first ask needs a read; after its step the service has only the
    # stored one.
    organizer.answer_the_picker(
        {"schedule_read": target},
        {**PUBLISHED_DAY, "schedule_read_at": earlier.isoformat()},
    )
    _choose_a_department_and_day(organizer)

    expect(organizer.field("clinic_code").locator("option")).to_have_count(3)
    label = f"門診表更新於 {earlier.month}/{earlier.day} 16:00"
    expect(organizer.page.get_by_text(label, exact=True)).to_be_visible()
    assert organizer.count_sent("POST", "/schedule-read") == 1


def test_the_picker_says_it_is_reading_while_it_waits(organizer):
    organizer.open("ended")
    organizer.publish_the_day()
    with organizer.holding("GET", "/clinics"):
        _choose_a_department_and_day(organizer)
        form = organizer.page.locator("#visit-form")
        expect(form.get_by_text(LOADING_TEXT, exact=True)).to_be_visible()
        expect(form.locator(".spinner")).to_be_visible()


def test_a_picker_with_no_read_shows_why_and_saves_the_clinic_to_be_chosen(organizer):
    organizer.open("ended")
    organizer.answer_the_picker(
        {"available": False, "reason": "timeout", "clinics": []}
    )
    organizer.field("member_label").fill("媽媽")
    organizer.field("patient_number").fill("88")
    organizer.field("recipient_ids").check()
    _choose_a_department_and_day(organizer)

    notice = organizer.page.locator("#visit-form .edit-notice")
    expect(notice).to_contain_text("讀取院方名單逾時。可以先儲存草稿")
    expect(organizer.page.locator(".schedule-read-at")).to_have_count(0)
    organizer.press(organizer.button("建立草稿"))
    # The saved draft, in the list of drafts, names no clinic.
    expect(
        organizer.page.locator("#app article h3").filter(has_text="待選門診")
    ).to_have_count(1)


# Cancellation and stop


def expect_card_names(organizer, visit_id, department: str) -> None:
    card = organizer.card(visit_id)
    expect(card.locator("h3")).to_have_text(
        f"{visit_day()} · {department} · {CLINIC_NAME}"
    )
    expect(card.locator(".visit-session")).to_have_text("午診")
    row = card.locator("dt", has_text="科別・診間・診次").locator("xpath=..")
    expect(row.locator("dd")).to_have_text(f"{department}・{CLINIC_NAME}・午診")
    # No internal code on any card: department, session or composite clinic.
    for text in organizer.page.locator(".visit-card").all_inner_texts():
        # A slash before anything but a digit: the dates of 最近檢查 have some.
        assert not re.search(r"OPH|morning|afternoon|evening|/(?!\d)", text), text


def test_a_card_names_its_department_and_session_in_chinese(organizer):
    [draft] = organizer.open("draft")
    organizer.press(organizer.button("展開草稿"))
    department = organizer.listed_department()
    expect_card_names(organizer, draft, department)

    organizer.press(organizer.start_button(draft))

    expect(organizer.state(draft)).to_have_text("追蹤中")
    expect_card_names(organizer, draft, department)


def test_a_department_missing_from_the_hospital_list_is_shown_as_stored(organizer):
    organizer.open("ended")
    draft = organizer.backend.add_unlisted_department_draft()
    organizer.press(organizer.button("重新整理"))
    organizer.press(organizer.button("展開草稿"))
    try:
        expect_card_names(organizer, draft, UNLISTED_DEPARTMENT)
    finally:
        # The rehearsal Worker is shared: a draft left behind refuses the
        # same draft of the next screen.
        organizer.backend.start_elsewhere(draft)


def test_an_ended_visit_offers_no_correction(organizer):
    [visit] = organizer.open("ended")
    card = organizer.card(visit)

    expect(organizer.card(visit)).to_be_visible()
    expect(card.get_by_role("button", name="修正後重新檢查")).to_have_count(0)
    expect(card.get_by_role("button", name="修正後重新啟動")).to_have_count(0)
    expect(card).not_to_contain_text("修正日期或診次")
    expect(organizer.page.get_by_text("修正已停止的追蹤")).to_have_count(0)
    expect(organizer.page.get_by_text("修正已結束的追蹤")).to_have_count(0)


def test_only_a_running_visit_says_its_last_recipient_keeps_it_going(organizer):
    # ADR 0009: an ended visit is never restarted, so only a running card
    # explains why its last recipient stays.
    # The day-over case is in test_rehearsal_expired_reminder_offers_no_correction.
    hint = "至少保留一位通知對象，才能繼續追蹤。"
    stopped, running = organizer.open("ended", "active")

    expect(organizer.card(running)).to_contain_text(hint)
    expect(organizer.card(stopped)).not_to_contain_text(hint)


def test_stopping_a_running_visit_follows_it_until_it_has_stopped(organizer):
    [visit] = organizer.open("active")
    entered = organizer.enter_everything()
    organizer.backend.hold_stop()
    organizer.stop(visit)
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        STOPPED_TEXT
    )
    expect(organizer.state(visit)).to_have_text("停止中")
    organizer.wait_for_repaints(2)
    expect(organizer.state(visit)).to_have_text("停止中")

    with organizer.failing("GET", "/api/organizer/visits"):
        organizer.wait_for_polls(1)
        organizer.expect_status(OUT_OF_DATE_TEXT)
        expect(organizer.state(visit)).to_have_text("停止中")

    organizer.backend.settle_stop()
    organizer.wait_for_polls(1)
    organizer.expect_status_gone(OUT_OF_DATE_TEXT)
    organizer.expect_ended(visit)
    # The outcome said so from the press, and still does.
    outcome = organizer.page.locator("#app > .outcomes > .message")
    expect(outcome).to_have_text(STOPPED_TEXT)
    expect(outcome).to_be_in_viewport(ratio=1)
    expect(organizer.stop_button(visit)).to_have_count(0)
    assert organizer.entered() == entered
    organizer.expect_never_reloaded()


def test_a_stop_that_finishes_leaves_the_outcome_of_a_later_action(organizer):
    [visit] = organizer.open("active")
    organizer.enter_everything()
    organizer.backend.hold_stop()
    organizer.stop(visit)
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        STOPPED_TEXT
    )
    expect(organizer.state(visit)).to_have_text("停止中")
    fail_a_save(organizer)

    organizer.backend.settle_stop()
    organizer.wait_for_polls(1)
    organizer.expect_ended(visit)
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        REQUEST_FAILED_TEXT
    )


# Layout


def test_the_dashboard_fits_the_screen_width_with_no_clipped_control(organizer):
    # Family members read the organizer page on a 390px phone (#432): the page
    # never scrolls sideways and no button, link or field leaves the screen.
    [draft, running] = organizer.open("draft", "active")
    try:
        # The recipient list (通知名單) and the form are on the page too.
        expect(organizer.heading("通知名單")).to_be_visible()
        organizer.enter_everything()
        organizer.press(organizer.button("展開草稿"))
        expect(organizer.card(draft)).to_be_visible()
        expect(organizer.start_button(draft)).to_be_visible()
        expect(organizer.stop_button(running)).to_be_visible()

        overflow = organizer.overflow()
        assert overflow["scroll"] <= 0, overflow
        assert overflow["clipped"] == [], overflow
    finally:
        # The rehearsal Worker is shared: a draft left behind refuses the
        # same draft of the next screen. Starting it needs the other visit of
        # its clinic stopped first.
        organizer.stop(running)
        organizer.expect_ended(running)
        organizer.backend.start_elsewhere(draft)


def test_the_recipient_list_adds_no_divider_inside_its_field(organizer):
    [visit] = organizer.open("ended")
    wrapper = organizer.card(visit).locator(".recipient-summary").locator("xpath=..")

    expect(wrapper).to_have_css("border-top-width", "0px")
    expect(wrapper).to_have_css("padding-top", "0px")


def test_typed_clinic_entry_offers_only_the_sessions_the_hospital_offers(organizer):
    # No clinic schedule: the clinic is typed. The catalog names early and
    # afternoon only; an evening needs the published schedule to list it (#183).
    organizer.type_the_clinic()
    organizer.open("ended")
    organizer.field("date").fill(visit_day())
    organizer.field("clinic_code").wait_for()
    choices = organizer.field("session").locator("option")
    expect(choices).to_have_text(["早診", "午診"])


def test_the_note_under_the_form_makes_no_claim_about_running_visits(organizer):
    organizer.open("ended")

    expect(organizer.page.locator("#visit-form + .gate-note")).to_have_text(
        "儲存只會建立或更新草稿。連結不代表已查詢院方資料。"
    )


FOCUS_RING = "rgb(135, 185, 162) solid 3px"


def test_the_date_field_keeps_one_focus_ring_on_each_of_its_keyboard_stops(organizer):
    organizer.open("ended")
    date = organizer.field("date")
    # The refresh that open() pressed may still repaint, and a repaint sends the
    # focus back to the field's year: tab only once the page is still.
    organizer.page.evaluate(
        """() => new Promise((still) => {
            let timer = setTimeout(still, 500);
            new MutationObserver(() => {
                clearTimeout(timer);
                timer = setTimeout(still, 500);
            }).observe(document.querySelector("#app"), { childList: true });
        })"""
    )
    organizer.field("department_code").focus()

    # Year, month, day, then the calendar button inside the field.
    for _ in range(4):
        organizer.page.keyboard.press("Tab")
        expect(date).to_be_focused()
        expect(date).to_have_css("outline", FOCUS_RING)

    # The button's own mark is drawn inside the browser's shadow tree, out of
    # reach of computed styles, so it is read from the pixels.
    # A clipped page shot: the page repaints itself, which would detach an
    # element shot's target.
    # Only the field's right end, where the button is: a focused year, month or
    # day has the same highlight further left.
    box = date.bounding_box()
    box = {**box, "x": box["x"] + box["width"] - 48, "width": 48}
    ring, highlight = count_blues(organizer.page, organizer.page.screenshot(clip=box))
    assert ring == 0, "the calendar button draws a second focus ring"
    assert highlight > 50, "nothing shows that the calendar button has focus"


def count_blues(page, png: bytes) -> list[int]:
    """Pixels of a solid focus-ring blue, and of the pale blue of a highlight."""
    return page.evaluate(
        """async (url) => {
            const image = new Image();
            image.src = url;
            await image.decode();
            const canvas = new OffscreenCanvas(image.width, image.height);
            const context = canvas.getContext("2d");
            context.drawImage(image, 0, 0);
            const { data } = context.getImageData(0, 0, image.width, image.height);
            let ring = 0;
            let highlight = 0;
            for (let at = 0; at < data.length; at += 4) {
                const [red, green, blue] = data.slice(at, at + 3);
                if (red < 80 && green < 150 && blue > 170) ring++;
                if (red > 140 && red < 210 && green > 190 && blue > 235) highlight++;
            }
            return [ring, highlight];
        }""",
        "data:image/png;base64," + base64.b64encode(png).decode(),
    )


def test_the_forms_selects_look_like_its_inputs_on_keyboard_focus(organizer):
    organizer.open("ended")
    organizer.field("date").fill(visit_day())
    organizer.field("clinic_code").wait_for()
    selects = organizer.page.locator("#visit-form select")

    assert selects.count() == 2
    for select in selects.all():
        expect(select).to_have_css("font-size", "16px")
        select.focus()
        organizer.page.keyboard.press("Shift+Tab")
        organizer.page.keyboard.press("Tab")
        expect(select).to_be_focused()
        expect(select).to_have_css("outline", FOCUS_RING)


def test_a_card_heading_never_breaks_inside_the_doctors_name(organizer):
    [draft] = organizer.open("draft")
    try:
        organizer.press(organizer.button("展開草稿"))
        heading = organizer.card(draft).locator("h3")
        expect(heading).to_contain_text("合成醫師甲")
        lines = heading.evaluate(
            """(heading, name) => {
                const walker = document.createTreeWalker(heading, 4);
                for (let node; (node = walker.nextNode()); ) {
                    const at = node.data.indexOf(name);
                    if (at < 0) continue;
                    const range = document.createRange();
                    range.setStart(node, at);
                    range.setEnd(node, at + name.length);
                    return range.getClientRects().length;
                }
            }""",
            "合成醫師甲",
        )
        assert lines == 1
    finally:
        # The rehearsal Worker is shared: a draft left behind refuses the
        # same draft of the next screen.
        organizer.backend.start_elsewhere(draft)


@pytest.mark.parametrize("path", ["/", "/recipient-consent.html"])
def test_each_page_declares_an_icon_that_loads(organizer, path):
    organizer.open("ended")
    organizer.page.goto(organizer.backend.origin + path)
    icon = organizer.page.locator('link[rel="icon"]')

    expect(icon).to_have_attribute("href", "/favicon.svg")
    status = organizer.page.evaluate("async () => (await fetch('/favicon.svg')).status")
    assert status == 200
