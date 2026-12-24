"""The organizer reads reasons 13 and 14 on a visit card and presses 知道了 (#137).

Local integration (browser) evidence: the built page, the real Worker app and
send gate over SQLite, and the local-test fake LINE sender answering with
scripted outcomes. No request leaves the local test server. It is not evidence
about any real hospital or about LINE.
"""

from __future__ import annotations

import asyncio

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from send_gate_support import seed, set_checked_in, tick

pytestmark = pytest.mark.usefixtures("built_ui")


def a_visit_with_both_delivery_reasons() -> Journey:
    """A running visit: one reminder out of tries, the next met LINE's limit."""
    journey = Journey()
    # The scripted reader in place of a hospital's.
    journey.gate.env["NTUH_READER_ENABLED"] = "0"

    async def run() -> None:
        await seed(journey.gate)
        await set_checked_in(journey.gate, 12)
        await journey.gate.set_test_line_mode("unknown")
        for minute in range(5):
            await tick(journey.gate, f"2026-09-27T13:0{minute}:00Z")
        await journey.gate.set_test_line_mode("monthly_limit")
        await set_checked_in(journey.gate, 8)
        await tick(journey.gate, "2026-09-27T13:05:00Z")

    asyncio.run(run())
    return journey


MAY_NOT_HAVE_ARRIVED = "LINE 通知可能沒有送到 Synthetic recipient"
MONTHLY_LIMIT = "本月 LINE 訊息額度已用完"


def test_a_running_visit_shows_both_reasons_until_acknowledged(screen: dict) -> None:
    journey = a_visit_with_both_delivery_reasons()

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        reasons = card.get_by_role("group", name="需要處理")
        expect(reasons.locator("li strong")).to_have_text(
            [MONTHLY_LIMIT, MAY_NOT_HAVE_ARRIVED]
        )
        # Only the one that asks nothing more than to be read has the button.
        button = reasons.get_by_role("button", name="知道了")
        expect(button).to_have_count(1)
        button.tap() if screen.get("has_touch") else button.click()
        expect(reasons.locator("li strong")).to_have_text([MONTHLY_LIMIT])
        expect(reasons.get_by_role("button")).to_have_count(0)
        page.reload()
        expect(reasons.locator("li strong")).to_have_text([MONTHLY_LIMIT])

    run_in_browser(journey, steps, screen)


def test_a_failed_acknowledgement_says_so_and_keeps_the_reason(screen: dict) -> None:
    journey = a_visit_with_both_delivery_reasons()

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        button = card.get_by_role("button", name="知道了")
        page.route(
            "**/acknowledge",
            lambda route: route.fulfill(
                status=503, json={"error": {"code": "service_unavailable"}}
            ),
        )
        button.tap() if screen.get("has_touch") else button.click()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(card).to_contain_text(MAY_NOT_HAVE_ARRIVED)
        expect(button).to_be_enabled()

    run_in_browser(journey, steps, screen)
