"""What an organizer sees on the organizer page, in a real browser (#182).

The page repaints itself wholesale while the organizer uses it. Every test here
runs against the fake API (fixture/mock) and against the local rehearsal Worker
(local integration), at desktop width and on a 390x844 touch screen. A failed
request and a published day's clinics are mocked with either.

Each test has its own page. The rehearsal Worker is shared, so tests name the
visits they added and never count all of them.
"""

from __future__ import annotations

import json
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
INVITATION_LINK = re.compile(r"/auth/line\?invite=.+")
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


def fail_a_save(organizer) -> None:
    with organizer.failing("POST", "/api/organizer/visits"):
        organizer.press(organizer.button("建立草稿"))
        expect(organizer.page.get_by_text(REQUEST_FAILED_TEXT)).to_be_visible()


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


def test_only_a_running_visit_says_its_last_recipient_keeps_it_going(organizer):
    # ADR 0009: an ended visit is never restarted, so only a running card
    # explains why its last recipient stays.
    # The day-over case is in test_rehearsal_expired_reminder_offers_no_correction.
    hint = "至少保留一位通知對象，才能繼續追蹤。"
    stopped, running = organizer.open("ended", "active")

    expect(organizer.card(running)).to_contain_text(hint)
    expect(organizer.card(stopped)).not_to_contain_text(hint)


# Layout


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


@pytest.mark.parametrize("path", ["/", "/recipient-consent.html"])
def test_each_page_declares_an_icon_that_loads(organizer, path):
    organizer.open("ended")
    organizer.page.goto(organizer.backend.origin + path)
    icon = organizer.page.locator('link[rel="icon"]')

    expect(icon).to_have_attribute("href", "/favicon.svg")
    status = organizer.page.evaluate("async () => (await fetch('/favicon.svg')).status")
    assert status == 200
