"""The paused state an open organizer page learns from its one poll (#192).

Fixture/mock evidence: a fake API and a fake browser clock, at desktop width.
"""

from __future__ import annotations

import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from organizer_page import FakeBackend, OrganizerPage, taipei_noon
from screens import SCREENS
from worktree_bootstrap import require_frontend_toolchain

VISITS = ("GET", "/api/organizer/visits")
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


def jump(organizer, ms: int) -> None:
    """Move the clock and let any answer land."""
    organizer.page.clock.fast_forward(ms)
    organizer.page.wait_for_timeout(30)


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
