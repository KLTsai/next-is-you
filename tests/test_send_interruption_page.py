"""What the organizer page shows during a send interruption, in a real browser.

The header status, the summary line, the paused-service panel and one sentence
per visit card (#160, #506). Local integration evidence against the local
rehearsal Worker, at 360, 390 and 1280 px.
"""

from __future__ import annotations

import itertools
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from organizer_page import (
    RECIPIENT_ID,
    FakeBackend,
    OrganizerPage,
    RehearsalBackend,
    next_id,
    now,
    visit_day,
)
from rehearsal_support import rehearsal
from screens import SCREENS
from worktree_bootstrap import require_frontend_toolchain

ROOT = Path(__file__).resolve().parents[1]
HEADER = "LINE 通知暫停發送"
HEALTHY = "服務正常"
PANEL_ROW = (
    "家人暫時收不到 LINE 通知。恢復後，系統會重新讀取院方進度，再接著發 LINE 通知。"
)
CAPTAIN_HANDLES = "需要恢復時，由服務負責人處理。"
NOTHING_PAUSED = "目前沒有暫停中的服務"
MANUAL_HOLD_REASON = "手動暫停了發送。"
RESUME = "恢復發送 LINE 通知"
RESUME_PATH = "/api/organizer/scheduler/resume"
RESUMED = "已恢復發送 LINE 通知。"
CONSEQUENCE = "按錯了無法在手機上撤回"
REFUSED = "恢復發送沒有成功，發送仍然暫停，請稍後再試。"
UNANSWERED = "沒有收到回應，發送可能已經恢復。再按一次是安全的。"
CHANGED = "這項狀態已改變，請重新確認。"
NOT_SENT = "登入已過期，恢復沒有送出，請重新登入後再按一次。"

WIDTHS = {
    "narrow": {**SCREENS["phone"], "viewport": {"width": 360, "height": 780}},
    **SCREENS,
}


RESUME_REQUEST = """async () => {
    const csrf = document.cookie.match(/__Host-ny_csrf=([^;]*)/)[1];
    await fetch("/api/organizer/scheduler/resume", {
        method: "POST",
        headers: { "content-type": "application/json", "x-csrf-token": decodeURIComponent(csrf), "x-test-setup": "1" },
        body: JSON.stringify({ reconciled: true }),
    });
}"""


@pytest.fixture(scope="module")
def browser_and_worker(tmp_path_factory):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        with rehearsal(tmp_path_factory.mktemp("interruption")) as origin:
            controls = playwright.request.new_context()
            yield browser, origin, controls
            controls.dispose()
        browser.close()


@pytest.fixture
def open_organizer(browser_and_worker):
    """Returns a function that opens a signed-in organizer page of one size."""
    browser, origin, controls = browser_and_worker
    opened = []

    def open_at(width: str) -> OrganizerPage:
        backend = RehearsalBackend(origin, controls)
        context = browser.new_context(**WIDTHS[width])
        page = context.new_page()
        page.set_default_timeout(15_000)
        organizer = OrganizerPage(page, backend, touch=width != "desktop")
        opened.append(organizer)
        organizer.open()
        return organizer

    yield open_at
    for organizer in opened:
        try:
            sign_in(organizer, captain=True)
            # The worker is shared: the next test starts with sending resumed.
            organizer.page.evaluate(RESUME_REQUEST)
            organizer.backend.close()
        finally:
            organizer.close()


def sign_in(organizer: OrganizerPage, *, captain: bool) -> None:
    organizer.page.evaluate(
        """async (captain) => {
            await fetch("/__niy006_test/organizer-session", {
                method: "POST",
                headers: { "content-type": "application/json", "x-test-setup": "1" },
                body: JSON.stringify({ captain }),
            });
        }""",
        captain,
    )


def resume_as_captain(organizer: OrganizerPage) -> None:
    """Resume from the panel, which stays open and says nothing is paused."""
    sign_in(organizer, captain=True)
    refresh(organizer)
    organizer.press(summary(organizer))
    press_resume_twice(organizer)
    expect(panel(organizer)).to_contain_text(RESUMED)


def press_resume_twice(organizer: OrganizerPage) -> None:
    organizer.press(panel(organizer).get_by_role("button", name=RESUME))
    wait_out_the_double_tap(organizer)
    organizer.press(panel(organizer).get_by_role("button", name="確定"))


def wait_out_the_double_tap(organizer: OrganizerPage) -> None:
    """A second press within 600 ms of the first is ignored."""
    organizer.page.wait_for_timeout(700)


def refresh(organizer: OrganizerPage) -> None:
    with organizer.page.expect_response("**/api/organizer/visits"):
        organizer.press(organizer.button("重新整理"))


def header(organizer: OrganizerPage):
    return organizer.page.locator("#service-status")


def summary(organizer: OrganizerPage):
    return organizer.page.locator("#paused-summary")


def panel(organizer: OrganizerPage):
    return organizer.page.get_by_role("dialog", name="暫停中的服務")


def expect_fits_the_width(organizer: OrganizerPage) -> None:
    assert organizer.overflow() == {"scroll": 0, "clipped": []}
    assert panel(organizer).evaluate(
        "element => element.scrollWidth <= element.clientWidth"
    )


@pytest.mark.parametrize("width", WIDTHS)
def test_with_no_running_visit_the_whole_page_says_sending_is_paused_until_resume(
    open_organizer, width
):
    organizer = open_organizer(width)
    expect(header(organizer)).to_have_text(HEALTHY)

    organizer.backend.control("hold")
    refresh(organizer)

    expect(header(organizer)).to_have_text(HEADER)
    expect(summary(organizer)).to_have_text(HEADER)
    expect(panel(organizer)).to_be_hidden()

    organizer.press(summary(organizer))

    expect(panel(organizer)).to_contain_text(PANEL_ROW)
    expect(panel(organizer)).to_contain_text(CAPTAIN_HANDLES)
    expect(panel(organizer)).not_to_contain_text(MANUAL_HOLD_REASON)
    expect(panel(organizer).get_by_role("button")).to_have_text(["關閉"])
    expect_fits_the_width(organizer)
    organizer.press(panel(organizer).get_by_role("button", name="關閉"))
    expect(panel(organizer)).to_be_hidden()
    expect(summary(organizer)).to_be_focused()

    sign_in(organizer, captain=True)
    refresh(organizer)
    organizer.press(summary(organizer))

    expect(panel(organizer)).to_contain_text(PANEL_ROW)
    reason = panel(organizer).locator(".paused-reason")
    expect(reason).to_contain_text(MANUAL_HOLD_REASON)
    expect(reason).to_contain_text("開始時間：")
    expect(panel(organizer)).not_to_contain_text(CAPTAIN_HANDLES)
    expect_fits_the_width(organizer)

    organizer.press(panel(organizer).get_by_role("button", name=RESUME))
    expect(panel(organizer)).to_contain_text(CONSEQUENCE)
    expect_fits_the_width(organizer)
    wait_out_the_double_tap(organizer)
    organizer.press(panel(organizer).get_by_role("button", name="確定"))

    expect(panel(organizer)).to_contain_text(RESUMED)
    expect(panel(organizer).get_by_role("button")).to_have_text(["關閉"])
    expect(header(organizer)).to_have_text(HEALTHY)
    expect(summary(organizer)).to_have_count(0)
    organizer.press(panel(organizer).get_by_role("button", name="關閉"))
    expect(panel(organizer)).to_be_hidden()
    assert organizer.count_sent("POST", RESUME_PATH) == 1


DRAFT_NUMBERS = itertools.count(200)
ACTIVE_SENTENCE = (
    "LINE 通知暫停發送中，這筆追蹤暫時不會發通知。恢復後會先重新讀取院方進度。"
)
ACTIVE_NOTE = "仍可按停止追蹤。"
STOPPED_SENTENCE = "已停止追蹤，不會再發新的 LINE 通知。"
DRAFT_SENTENCE = "現在可以開始，但要等恢復發送後才會發 LINE 通知。"


def expect_one_sentence(card, sentence: str) -> None:
    """The card says its state once: in the stop row, a state line or the note
    under it. The hint beside the recipients is not about the state."""
    expect(
        card.locator(".stop-row p, .inline-state, :scope > .gate-note")
    ).to_have_text([sentence])


def add_running_visit(organizer: OrganizerPage, *, patient_number: int) -> str:
    """A second visit that is not finished needs a number of its own."""
    visit_id = f"interruption-{next_id()}"
    organizer.backend.control(
        "seed",
        visit_id=visit_id,
        recipient_id=RECIPIENT_ID,
        visit_day=visit_day(),
        patient_number=patient_number,
        now=now(),
    )
    return visit_id


def show_page_with_twelve_ahead(organizer: OrganizerPage) -> None:
    """Twelve numbers ahead of patient 85: the reminder is due."""
    organizer.backend.control(
        "observation",
        current_number=70,
        trustworthy=True,
        progress={
            "called_in_session": True,
            "numbers": [[number, "checked_in", None] for number in range(73, 86)],
        },
    )


def add_visit_with_unsettled_send(organizer: OrganizerPage) -> str:
    """A running visit whose LINE request has no recorded result, so a Stop leaves
    it `stopping` until a tick runs with sending not interrupted."""
    visit_id = organizer.backend.add_visit("active")
    organizer.backend.control("line-mode", mode="crash_once")
    show_page_with_twelve_ahead(organizer)
    organizer.page.evaluate(
        "async () => { await fetch('/__niy006_test/alarm', { method: 'POST', headers: { 'x-test-setup': '1' } }); }"
    )
    return visit_id


def add_stuck_stopping_visit(organizer: OrganizerPage) -> str:
    visit_id = add_visit_with_unsettled_send(organizer)
    assert organizer.backend.control("stop", visit_id=visit_id, now=now()) == {
        "state": "stopping"
    }
    organizer.backend.set_source_readable(True)
    return visit_id


def show_drafts(organizer: OrganizerPage) -> None:
    organizer.press(organizer.button("展開草稿"))


@pytest.mark.parametrize("width", WIDTHS)
def test_during_an_interruption_each_card_keeps_exactly_one_sentence(
    open_organizer, width
):
    organizer = open_organizer(width)
    stopping = add_stuck_stopping_visit(organizer)
    organizer.backend.control("hold")
    # The Worker keeps every draft, so each width's needs its own number.
    draft = organizer.backend.add_numbered_draft(next(DRAFT_NUMBERS))
    running = add_running_visit(organizer, patient_number=90)
    refresh(organizer)
    show_drafts(organizer)

    expect_one_sentence(organizer.card(running), ACTIVE_SENTENCE)
    expect(
        organizer.card(running).locator(".stop-row > div:not(.stop-action) > small")
    ).to_have_text(ACTIVE_NOTE)
    expect(organizer.stop_button(running)).to_be_enabled()
    expect_one_sentence(organizer.card(stopping), STOPPED_SENTENCE)
    expect_one_sentence(organizer.card(draft), DRAFT_SENTENCE)
    expect(organizer.start_button(draft)).to_be_enabled()
    assert organizer.overflow() == {"scroll": 0, "clipped": []}

    resume_as_captain(organizer)
    organizer.press(panel(organizer).get_by_role("button", name="關閉"))

    expect(header(organizer)).to_have_text(HEALTHY)
    expect(summary(organizer)).to_have_count(0)
    for text in (ACTIVE_SENTENCE, ACTIVE_NOTE, DRAFT_SENTENCE):
        expect(organizer.page.locator("#app")).not_to_contain_text(text)
    expect(organizer.card(running).locator(".stop-row p")).to_contain_text("追蹤中。")
    # The stop finishes on the first tick, and the card's sentence stays.
    organizer.backend.control("tick", now=now())
    refresh(organizer)
    expect(organizer.state(stopping)).to_have_text("已停止")
    expect_one_sentence(organizer.card(stopping), STOPPED_SENTENCE)


def test_a_start_during_an_interruption_sends_one_message_after_resume(
    open_organizer,
):
    organizer = open_organizer("desktop")
    draft = organizer.backend.add_visit("draft")
    organizer.backend.control("hold")
    refresh(organizer)
    show_drafts(organizer)
    before = len(line_requests(organizer))

    with organizer.holding("POST", "/start"):
        organizer.press(organizer.start_button(draft))
        expect(organizer.card(draft).locator(".inline-state")).to_have_text(
            "正在檢查可信院方觀察…"
        )
        expect(organizer.card(draft)).not_to_contain_text(DRAFT_SENTENCE)

    expect(organizer.state(draft)).to_have_text("追蹤中")
    expect_one_sentence(organizer.card(draft), ACTIVE_SENTENCE)
    see_twelve_ahead(organizer)
    assert len(line_requests(organizer)) == before

    resume_as_captain(organizer)
    # Twelve numbers ahead of patient 85: the reminder is due, and only once.
    see_twelve_ahead(organizer)
    see_twelve_ahead(organizer)

    assert len(line_requests(organizer)) == before + 1


def test_a_stop_during_an_interruption_says_it_has_stopped_not_that_it_waits(
    open_organizer,
):
    organizer = open_organizer("phone")
    running = add_visit_with_unsettled_send(organizer)
    organizer.press(organizer.stop_button(running))
    expect(organizer.state(running)).to_have_text("停止中")
    organizer.backend.control("hold")
    # The page's own poll brings the interruption; a press would clear the outcome.
    organizer.wait_for_polls(1)

    expect(header(organizer)).to_have_text(HEADER)
    expect(organizer.state(running)).to_have_text("停止中")
    expect(organizer.page.locator("#app > .outcomes > .message")).to_have_text(
        STOPPED_SENTENCE
    )
    expect_one_sentence(organizer.card(running), STOPPED_SENTENCE)
    expect(organizer.page.locator("#app")).not_to_contain_text("等候關閉確認")
    assert organizer.overflow() == {"scroll": 0, "clipped": []}
    # The Worker is shared: finish this Stop before the next test.
    resume_as_captain(organizer)
    organizer.backend.control("tick", now=now())


def test_a_draft_whose_start_failed_during_an_interruption_says_only_why(
    open_organizer,
):
    organizer = open_organizer("phone")
    draft = organizer.backend.add_numbered_draft(next(DRAFT_NUMBERS))
    organizer.backend.control("hold")
    organizer.backend.set_source_readable(False)
    refresh(organizer)
    show_drafts(organizer)
    expect_one_sentence(organizer.card(draft), DRAFT_SENTENCE)

    organizer.press(organizer.start_button(draft))

    expect(organizer.card(draft).get_by_role("alert")).to_contain_text("維持草稿")
    expect(organizer.card(draft)).not_to_contain_text(DRAFT_SENTENCE)
    expect(
        organizer.card(draft).locator(".inline-state, :scope > .gate-note")
    ).to_have_count(1)


def see_twelve_ahead(organizer: OrganizerPage) -> None:
    """A tick on the visit day reads a page where patient 85's reminder is due."""
    show_page_with_twelve_ahead(organizer)
    noon = datetime.fromisoformat(visit_day()).replace(hour=4, tzinfo=timezone.utc)
    organizer.backend.control("tick", now=noon.isoformat())


def line_requests(organizer: OrganizerPage) -> list:
    return organizer.backend.control("snapshot")["line_requests"]


def test_the_open_panel_keeps_focus_and_scroll_through_refreshes_and_polls(
    open_organizer,
):
    organizer = open_organizer("phone")
    stopping = add_stuck_stopping_visit(organizer)
    organizer.backend.control("hold")
    sign_in(organizer, captain=True)
    # Short enough that the panel has to scroll.
    organizer.page.set_viewport_size({"width": 390, "height": 260})
    refresh(organizer)
    organizer.press(summary(organizer))
    resume = panel(organizer).get_by_role("button", name=RESUME)
    resume.focus()
    scrolled = panel(organizer).evaluate("element => element.scrollTop")
    assert scrolled > 0, "the panel does not scroll at this height"

    organizer.wait_for_repaints(2)  # the stopping poll
    with organizer.repainting():  # a background refresh: the page is shown again
        organizer.page.evaluate(
            "() => document.dispatchEvent(new Event('visibilitychange'))"
        )

    expect(panel(organizer)).to_be_visible()
    expect(resume).to_be_focused()
    assert panel(organizer).evaluate("element => element.scrollTop") == scrolled
    # Tab goes round inside the panel.
    close = panel(organizer).get_by_role("button", name="關閉")
    organizer.page.keyboard.press("Tab")
    expect(close).to_be_focused()
    organizer.page.keyboard.press("Shift+Tab")
    expect(resume).to_be_focused()

    organizer.page.keyboard.press("Escape")

    expect(panel(organizer)).to_be_hidden()
    expect(summary(organizer)).to_be_focused()
    organizer.wait_for_repaints(1)
    expect(summary(organizer)).to_be_focused()
    expect(organizer.state(stopping)).to_have_text("停止中")
    organizer.page.evaluate(RESUME_REQUEST)
    organizer.backend.control("tick", now=now())


@pytest.mark.parametrize("held", [True, False], ids=["paused", "nothing-paused"])
def test_the_alert_link_opens_the_panel_after_signing_in(browser_and_worker, held):
    browser, origin, controls = browser_and_worker
    backend = RehearsalBackend(origin, controls)
    if held:
        backend.control("hold")
    context = browser.new_context(**SCREENS["phone"])
    page = context.new_page()
    organizer = OrganizerPage(page, backend, touch=True)
    try:
        page.goto(f"{origin}/?panel=paused-service")
        expect(panel(organizer)).to_be_hidden()
        organizer.press(page.get_by_role("button", name="本機合成測試登入"))

        expect(panel(organizer)).to_contain_text(PANEL_ROW if held else NOTHING_PAUSED)
        organizer.press(panel(organizer).get_by_role("button", name="關閉"))
        refresh(organizer)
        expect(panel(organizer)).to_be_hidden()
    finally:
        sign_in(organizer, captain=True)
        if held:
            page.evaluate(RESUME_REQUEST)
        organizer.close()


@pytest.fixture(scope="module")
def built_page(tmp_path_factory):
    require_frontend_toolchain()
    dist = tmp_path_factory.mktemp("interruption-fake") / "dist"
    subprocess.run(
        ["npx", "vite", "build", "--outDir", str(dist), "--emptyOutDir"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return dist


@pytest.fixture
def fake_captain(browser_and_worker, built_page):
    """A captain's page over the fake API, sending interrupted (fixture/mock)."""
    browser, _, _ = browser_and_worker
    opened = []

    def open_in(mode: str) -> OrganizerPage:
        backend = FakeBackend(built_page)
        backend.captain, backend.mode = True, mode
        backend.sending_interrupted = True
        page = browser.new_context(**SCREENS["desktop"]).new_page()
        organizer = OrganizerPage(page, backend, touch=False)
        opened.append(organizer)
        organizer.open()
        organizer.press(summary(organizer))
        return organizer

    yield open_in
    for organizer in opened:
        organizer.close()


def resume_button(organizer: OrganizerPage):
    return panel(organizer).get_by_role("button", name=RESUME)


def confirm_button(organizer: OrganizerPage):
    return panel(organizer).get_by_role("button", name="確定")


def show_page_again(organizer: OrganizerPage) -> None:
    """The captain comes back to the tab, which reads the visits once (#192)."""
    organizer.page.evaluate(
        "() => document.dispatchEvent(new Event('visibilitychange'))"
    )


def test_the_first_press_does_not_send_and_cancel_returns_to_the_row(fake_captain):
    organizer = fake_captain("deployed")
    expect(panel(organizer).locator(".paused-reason")).to_contain_text(
        f"{MANUAL_HOLD_REASON}開始時間：2026/09/27 14:03"
    )

    organizer.press(resume_button(organizer))

    expect(panel(organizer)).to_contain_text(CONSEQUENCE)
    wait_out_the_double_tap(organizer)
    organizer.press(panel(organizer).get_by_role("button", name="取消"))
    expect(resume_button(organizer)).to_be_enabled()
    expect(panel(organizer)).not_to_contain_text(CONSEQUENCE)
    assert organizer.count_sent("POST", RESUME_PATH) == 0


def test_a_quick_second_press_is_ignored_and_the_resume_is_sent_once(fake_captain):
    organizer = fake_captain("deployed")
    organizer.press(resume_button(organizer))

    organizer.press(confirm_button(organizer))

    expect(panel(organizer)).to_contain_text(CONSEQUENCE)
    assert organizer.count_sent("POST", RESUME_PATH) == 0

    wait_out_the_double_tap(organizer)
    with organizer.holding("POST", RESUME_PATH):
        confirm_button(organizer).dblclick()
        pending = panel(organizer).get_by_role("button", name="恢復中…")
        organizer.expect_repeat_presses_ignored(pending, "POST", RESUME_PATH)
        organizer.press(panel(organizer).get_by_role("button", name="關閉"))
        expect(summary(organizer)).to_have_text("LINE 通知恢復中…")
        organizer.press(summary(organizer))
        expect(pending).to_be_disabled()

    expect(panel(organizer)).to_contain_text(RESUMED)
    expect(summary(organizer)).to_have_count(0)
    organizer.press(panel(organizer).get_by_role("button", name="關閉"))
    expect(panel(organizer)).to_be_hidden()


@pytest.mark.parametrize(
    ("status", "code", "said"),
    [
        (409, "send_resume_refused", REFUSED),
        (None, None, UNANSWERED),
        (502, None, UNANSWERED),
    ],
    ids=["refused", "no-answer", "answer-of-another-server"],
)
def test_a_failed_resume_keeps_the_row_and_says_so(fake_captain, status, code, said):
    organizer = fake_captain("deployed")
    failing = (
        organizer.unreachable("POST", RESUME_PATH)
        if status is None
        else organizer.failing("POST", RESUME_PATH, status, code)
    )

    with failing:
        press_resume_twice(organizer)
        expect(panel(organizer).get_by_role("alert")).to_have_text(said)

    expect(panel(organizer).locator(".paused-reason")).to_contain_text(
        MANUAL_HOLD_REASON
    )
    expect(resume_button(organizer)).to_be_enabled()
    press_resume_twice(organizer)
    expect(panel(organizer)).to_contain_text(RESUMED)


def test_an_unanswered_resume_that_went_through_shows_as_resumed(fake_captain):
    organizer = fake_captain("deployed")

    with organizer.unreachable("POST", RESUME_PATH):
        organizer.backend.sending_interrupted = False
        press_resume_twice(organizer)
        expect(panel(organizer)).to_contain_text(RESUMED)

    expect(panel(organizer)).not_to_contain_text(UNANSWERED)


@pytest.mark.parametrize(
    ("status", "code", "said"),
    [(None, None, UNANSWERED), (409, "send_resume_refused", REFUSED)],
    ids=["no-answer", "refused"],
)
def test_a_failed_resume_shows_as_resumed_once_a_later_read_finds_it_ended(
    fake_captain, status, code, said
):
    organizer = fake_captain("deployed")
    failing = (
        organizer.unreachable("POST", RESUME_PATH)
        if status is None
        else organizer.failing("POST", RESUME_PATH, status, code)
    )
    with failing, organizer.unreachable("GET", "/api/organizer/visits"):
        press_resume_twice(organizer)
        expect(panel(organizer).get_by_role("alert")).to_have_text(said)
    organizer.backend.sending_interrupted = False

    show_page_again(organizer)

    expect(panel(organizer)).to_contain_text(RESUMED)
    expect(panel(organizer)).not_to_contain_text(NOTHING_PAUSED)
    expect(panel(organizer).get_by_role("alert")).to_have_count(0)


@pytest.mark.parametrize("read", ["the-reload", "a-later-read"])
def test_a_failed_resume_is_not_said_of_the_interruption_that_replaced_it(
    fake_captain, read
):
    organizer = fake_captain("deployed")
    later = "2026-09-27T07:10:00+00:00"
    with organizer.unreachable("POST", RESUME_PATH):
        if read == "the-reload":
            organizer.backend.interrupted_at = later
        press_resume_twice(organizer)
        if read == "a-later-read":
            expect(panel(organizer).get_by_role("alert")).to_have_text(UNANSWERED)
            organizer.backend.interrupted_at = later
            show_page_again(organizer)

    expect(panel(organizer).get_by_role("status")).to_have_text(CHANGED)
    expect(panel(organizer).locator(".paused-since")).to_contain_text("15:10")
    expect(panel(organizer).get_by_role("alert")).to_have_count(0)
    expect(resume_button(organizer)).to_be_enabled()


def test_the_confirm_step_puts_focus_on_cancel(fake_captain):
    organizer = fake_captain("deployed")

    organizer.press(resume_button(organizer))

    expect(panel(organizer).get_by_role("button", name="取消")).to_be_focused()


def test_an_interruption_ending_during_the_confirm_step_cancels_it(fake_captain):
    organizer = fake_captain("deployed")
    organizer.press(resume_button(organizer))
    organizer.backend.sending_interrupted = False

    show_page_again(organizer)

    expect(panel(organizer).get_by_role("status")).to_have_text(CHANGED)
    expect(panel(organizer)).to_contain_text(NOTHING_PAUSED)
    expect(confirm_button(organizer)).to_have_count(0)
    assert organizer.count_sent("POST", RESUME_PATH) == 0


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [
        ("GET", "/api/organizer/visits", 401, "session_expired"),
        ("POST", RESUME_PATH, 401, "session_expired"),
        ("POST", RESUME_PATH, 403, "page_expired"),
    ],
    ids=["a-poll-during-confirm", "the-resume", "a-stale-page"],
)
def test_signed_out_during_a_resume_says_it_was_not_sent_and_reopens_the_panel(
    open_organizer, method, path, status, code
):
    organizer = open_organizer("phone")
    organizer.backend.control("hold")
    sign_in(organizer, captain=True)
    refresh(organizer)
    organizer.press(summary(organizer))
    organizer.press(resume_button(organizer))

    with organizer.failing(method, path, status, code):
        if method == "GET":
            show_page_again(organizer)
        else:
            wait_out_the_double_tap(organizer)
            organizer.press(confirm_button(organizer))
        expect(organizer.page.locator(".login-panel")).to_contain_text(NOT_SENT)

    expect(panel(organizer)).to_be_hidden()
    expect(
        organizer.page.get_by_role("link", name="使用 LINE Login")
    ).to_have_attribute("href", "/auth/line?panel=paused-service")
    organizer.press(organizer.button("本機合成測試登入"))
    expect(panel(organizer)).to_contain_text(PANEL_ROW)
