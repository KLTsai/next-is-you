"""How often an open organizer page asks about its visits (#192).

Cloudflare's Free plan allows 100,000 Worker requests a day, so a page left open
on a visit that stays `stopping` backs off: 2, 4, 8, 16, 32, then 60 seconds.
Fixture/mock evidence: a fake API and a fake browser clock, at desktop width.
"""

from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from organizer_page import POLL_JUMP_MS, FakeBackend, OrganizerPage, taipei_noon
from screens import SCREENS
from worktree_bootstrap import require_frontend_toolchain

VISITS = ("GET", "/api/organizer/visits")
OUT_OF_DATE_TEXT = "畫面可能不是最新狀態，將自動重試。"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def browser(tmp_path_factory):
    require_frontend_toolchain()
    dist = tmp_path_factory.mktemp("polling") / "dist"
    subprocess.run(
        ["npx", "vite", "build", "--outDir", str(dist), "--emptyOutDir"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser, dist
        browser.close()


@pytest.fixture
def organizer(browser):
    chromium, dist = browser
    page = chromium.new_context(**SCREENS["desktop"]).new_page()
    page.set_default_timeout(15_000)
    backend = FakeBackend(dist)
    organizer = OrganizerPage(page, backend, touch=False)
    # Real time must not fire the page's timers: only the test moves the clock.
    page.clock.pause_at(taipei_noon() + timedelta(seconds=1))
    try:
        yield organizer
    finally:
        organizer.close()


def open_page(organizer, *states: str) -> list[str]:
    ids = organizer.open(*states)
    # Let the answer to the page's own refresh land before counting requests.
    organizer.page.wait_for_timeout(200)
    return ids


def polls(organizer) -> int:
    return organizer.count_sent(*VISITS)


def api_requests(organizer) -> int:
    return sum(path.startswith("/api/") for _, path in organizer.sent)


def jump(organizer, ms: int) -> None:
    """Move the clock and let any answer land."""
    organizer.page.clock.fast_forward(ms)
    organizer.page.wait_for_timeout(30)


def expect_next_poll_after(organizer, wait_ms: int) -> None:
    before = polls(organizer)
    jump(organizer, wait_ms - 1)
    assert polls(organizer) == before, f"polled before {wait_ms} ms"
    jump(organizer, 1)
    assert polls(organizer) == before + 1, f"no poll after {wait_ms} ms"


def hide_the_page(organizer, hidden: bool) -> None:
    organizer.page.evaluate(
        """(hidden) => {
            Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
            document.dispatchEvent(new Event("visibilitychange"));
        }""",
        hidden,
    )
    organizer.page.wait_for_timeout(30)


def test_a_stuck_stopping_visit_is_polled_after_2_4_8_16_32_60_60_seconds_with_one_request_each(
    organizer,
):
    open_page(organizer, "stopping")
    requests = api_requests(organizer)
    for wait in (2, 4, 8, 16, 32, 60, 60):
        expect_next_poll_after(organizer, wait * 1000)
        # One poll is one request: the visits list, and nothing else.
        assert api_requests(organizer) == requests + 1
        requests += 1


def test_an_open_page_with_a_stuck_stopping_visit_makes_at_most_1500_requests_in_a_day(
    organizer,
):
    open_page(organizer, "stopping")
    before = api_requests(organizer)
    for _ in range(24 * 60):
        jump(organizer, 60_000)
    used = api_requests(organizer) - before
    assert 1_400 <= used <= 1_500, used


def test_pressing_stop_starts_the_waits_again_at_2_seconds(organizer):
    first, second = open_page(organizer, "active", "active")
    organizer.backend.hold_stop()
    organizer.press(organizer.stop_button(first))
    expect(organizer.state(first)).to_have_text("停止中")
    organizer.page.wait_for_timeout(200)
    for wait in (2, 4, 8):
        expect_next_poll_after(organizer, wait * 1000)
    # The next wait would be 16 seconds. Stopping the other visit starts over.
    organizer.press(organizer.stop_button(second))
    expect(organizer.state(second)).to_have_text("停止中")
    organizer.page.wait_for_timeout(200)
    expect_next_poll_after(organizer, 2000)
    expect_next_poll_after(organizer, 4000)


def test_during_a_send_interruption_every_wait_is_60_seconds(organizer):
    organizer.backend.sending_interrupted = True
    open_page(organizer, "stopping")
    for _ in range(3):
        expect_next_poll_after(organizer, 60_000)


def test_the_paused_state_arrives_with_the_visits_list_and_costs_no_request(
    organizer,
):
    """Fixture/mock: #160's `paused_services` rides on the one poll (#192)."""
    open_page(organizer, "stopping")
    header = organizer.page.locator("#service-status")
    expect(header).to_have_text("服務正常")
    before = len(organizer.sent)

    organizer.backend.sending_interrupted = True
    jump(organizer, 2000)

    expect(header).to_have_text("LINE 通知暫停發送")
    expect(organizer.page.locator("#paused-summary")).to_be_visible()
    organizer.press(organizer.page.locator("#paused-summary"))
    expect(organizer.page.get_by_role("dialog")).to_be_visible()
    assert organizer.sent[before:] == [VISITS]

    organizer.backend.sending_interrupted = False
    jump(organizer, 60_000)

    expect(header).to_have_text("服務正常")
    expect(organizer.page.locator("#paused-summary")).to_have_count(0)
    assert organizer.sent[before:] == [VISITS, VISITS]


def test_a_hidden_page_sends_nothing_and_polls_at_once_when_shown_again(organizer):
    [visit] = open_page(organizer, "stopping")
    hide_the_page(organizer, True)
    before = len(organizer.sent)
    for _ in range(10):
        jump(organizer, POLL_JUMP_MS)
    assert len(organizer.sent) == before
    # The stop finished while the page was hidden.
    organizer.backend.visits[0]["state"] = "ended"
    organizer.backend.visits[0]["end_reason"] = "organizer_stopped"
    hide_the_page(organizer, False)
    expect(organizer.state(visit)).to_have_text("已停止")
    assert polls(organizer) >= 1
    assert organizer.sent[before:] == [("GET", "/api/organizer/visits")]


def test_a_failed_poll_shows_the_notice_the_waits_go_on_and_the_next_success_clears_it(
    organizer,
):
    [visit] = open_page(organizer, "stopping")
    with organizer.failing(*VISITS):
        expect_next_poll_after(organizer, 2000)
        organizer.expect_status(OUT_OF_DATE_TEXT)
        expect(organizer.state(visit)).to_have_text("停止中")
        expect_next_poll_after(organizer, 4000)
        organizer.expect_status(OUT_OF_DATE_TEXT)
    organizer.backend.visits[0]["state"] = "ended"
    organizer.backend.visits[0]["end_reason"] = "organizer_stopped"
    expect_next_poll_after(organizer, 8000)
    organizer.expect_status_gone(OUT_OF_DATE_TEXT)
    expect(organizer.state(visit)).to_have_text("已停止")
    # Nothing is stopping any more: the page goes quiet.
    before = len(organizer.sent)
    jump(organizer, 10 * 60_000)
    assert len(organizer.sent) == before


def test_a_background_poll_answering_401_signs_the_page_out(organizer):
    open_page(organizer, "stopping")
    with organizer.failing(*VISITS, status=401):
        expect_next_poll_after(organizer, 2000)
        expect(organizer.page.get_by_text("登入已過期，請重新登入。")).to_be_visible()
        expect(organizer.page.locator("#visit-form")).to_have_count(0)
    before = len(organizer.sent)
    jump(organizer, 10 * 60_000)
    assert len(organizer.sent) == before


def test_shown_again_after_a_family_member_was_removed_elsewhere_the_list_drops_them(
    organizer,
):
    [visit] = open_page(organizer, "active")
    expect(organizer.card(visit)).to_contain_text("Synthetic recipient")
    hide_the_page(organizer, True)
    organizer.backend.visits[0]["recipients"] = []
    hide_the_page(organizer, False)
    expect(organizer.card(visit)).not_to_contain_text("Synthetic recipient")


def test_shown_again_while_typing_chinese_keeps_the_text_and_the_caret(organizer):
    [visit] = open_page(organizer, "active")
    label = organizer.field("member_label")
    label.focus()
    organizer.page.evaluate(
        """() => document.querySelector("#member-label").dispatchEvent(new Event("compositionstart"))"""
    )
    label.fill("媽媽")
    label.evaluate("field => field.setSelectionRange(1, 1)")
    hide_the_page(organizer, True)
    organizer.backend.visits[0]["state"] = "ended"
    organizer.backend.visits[0]["end_reason"] = "organizer_stopped"
    hide_the_page(organizer, False)
    assert polls(organizer) >= 1
    expect(label).to_have_value("媽媽")
    expect(label).to_be_focused()
    assert label.evaluate("field => field.selectionStart") == 1
    organizer.page.evaluate(
        """() => document.querySelector("#member-label").dispatchEvent(new Event("compositionend", { bubbles: true }))"""
    )
    jump(organizer, 1)
    expect(organizer.state(visit)).to_have_text("已停止")
    expect(label).to_have_value("媽媽")
    expect(label).to_be_focused()
    assert label.evaluate("field => field.selectionStart") == 1
