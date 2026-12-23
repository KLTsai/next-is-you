"""The captain starts a pre-live read on the organizer page and reads its outcome (#426).

Local integration (browser) evidence: the built page, the real Worker app and
send gate over SQLite, on a desktop and a phone screen. The hospital is a
scripted source serving committed NTUH captures, so no request leaves the local
test server.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from pre_live_read_support import Source

pytestmark = pytest.mark.usefixtures("built_ui")

HEADING = "上線前試讀"


def journey(*, captain: str) -> Journey:
    journey = Journey()
    journey.settings = {"captain_subject": captain}
    journey.gate.ntuh_fetcher = Source()
    return journey


def test_the_captain_starts_a_read_and_sees_its_outcome(screen):
    site = journey(captain="niy006-synthetic-organizer")

    def steps(page: Page) -> None:
        section = page.get_by_role("region", name=HEADING)
        section.get_by_label("試讀科別").select_option(label="內科")
        section.get_by_label("試讀診次").select_option(label="早診")
        section.get_by_role("button", name="開始試讀").click()
        expect(section.get_by_role("status")).to_contain_text("上次試讀：內科・早診")
        expect(section.get_by_role("status")).to_contain_text("已讀到詳細頁。")
        # The choice stays across the repaint, and it can be started again.
        expect(section.get_by_label("試讀科別")).to_have_value("MED")
        expect(section.get_by_role("button", name="開始試讀")).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    run_in_browser(site, steps, screen)
    assert len(site.gate.ntuh_fetcher.requests) == 3


def test_an_organizer_who_is_not_the_captain_does_not_see_the_section(screen):
    site = journey(captain="someone-else")

    def steps(page: Page) -> None:
        expect(page.get_by_role("heading", name="叫號追蹤清單 0")).to_be_visible()
        expect(page.get_by_role("heading", name=HEADING)).to_have_count(0)

    run_in_browser(site, steps, screen)
