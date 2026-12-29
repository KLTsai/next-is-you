"""The organizer reads what the visit-day reads found on a running card (#544).

Local integration (browser) evidence: the built page, the real Worker app and
send gate over SQLite, with each reason and its source read stored as a tick
leaves them (`test_visit_day_card_reasons.py` covers the tick). No request leaves
the local test server. It is not evidence about any real hospital or about LINE.
"""

from __future__ import annotations

import asyncio

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from next_is_you.attention_reason_writes import still_running
from next_is_you.attention_reasons import AttentionReason
from next_is_you.persistence import VisitRepository
from send_gate_support import accept_database_edits, seed

pytestmark = pytest.mark.usefixtures("built_ui")


def a_running_visit_with(reason: str, status: str, source_reason: str) -> Journey:
    journey = Journey()

    async def run() -> None:
        await seed(journey.gate)
        visits = VisitRepository(journey.database)
        await visits.set_source_read("v1", status, source_reason)
        await visits.raise_attention_reason(
            "v1",
            AttentionReason(reason),
            guard=still_running("v1"),
            now=journey.now,
        )
        await accept_database_edits(journey.gate)

    asyncio.run(run())
    return journey


def test_several_cards_show_their_text_and_action(screen: dict) -> None:
    journey = a_running_visit_with(
        "clinic_cards_ambiguous", "invalid", "ambiguous_match"
    )

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        reasons = card.get_by_role("group", name="需要處理")
        expect(reasons.locator("li strong")).to_have_text(
            "今天有多個門診符合，系統不猜，不會發進度通知"
        )
        expect(reasons.locator("li span")).to_have_text(
            "請停止這筆追蹤，重新建立並選擇門診。"
        )
        expect(card.get_by_role("button", name="知道了")).to_have_count(0)
        # The reason says what to do; the source line does not say otherwise.
        expect(card).not_to_contain_text("請重新選擇門診")

    run_in_browser(journey, steps, screen)


def test_a_card_not_found_shows_only_the_source_read_line(screen: dict) -> None:
    journey = a_running_visit_with(
        "clinic_card_missing", "unavailable", "card_not_found"
    )

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        expect(card).to_contain_text(
            "今天院方名單上找不到此診，系統會繼續找。請向診間確認"
        )
        expect(card.get_by_role("group", name="需要處理")).to_have_count(0)
        expect(card.get_by_role("button", name="知道了")).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_a_substitute_is_the_source_read_line_until_acknowledged(
    screen: dict,
) -> None:
    journey = a_running_visit_with(
        "clinic_substitute_doctor", "usable", "substitute_doctor"
    )
    line = "今天由其他醫師代診，追蹤照常。請確認是否仍要前往"

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        expect(card).to_contain_text(line)
        expect(card.get_by_role("group", name="需要處理")).to_have_count(0)
        button = card.get_by_role("button", name="知道了")
        button.tap() if screen.get("has_touch") else button.click()
        expect(button).to_have_count(0)
        page.reload()
        expect(card).to_contain_text(line)
        expect(button).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_a_substitute_to_acknowledge_is_still_said_after_a_read_that_says_else(
    screen: dict,
) -> None:
    journey = a_running_visit_with(
        "clinic_substitute_doctor", "unavailable", "empty_result"
    )

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        expect(card).to_contain_text("來源沒有可用資料")
        expect(card).to_contain_text("今天由其他醫師代診")
        button = card.get_by_role("button", name="知道了")
        button.tap() if screen.get("has_touch") else button.click()
        expect(card).not_to_contain_text("今天由其他醫師代診")
        expect(card).to_contain_text("來源沒有可用資料")

    run_in_browser(journey, steps, screen)


def test_several_cards_keep_saying_an_unacknowledged_substitute(screen: dict) -> None:
    journey = a_running_visit_with(
        "clinic_substitute_doctor", "invalid", "ambiguous_match"
    )

    async def several() -> None:
        await VisitRepository(journey.database).raise_attention_reason(
            "v1",
            AttentionReason("clinic_cards_ambiguous"),
            guard=still_running("v1"),
            now=journey.now,
        )
        await accept_database_edits(journey.gate)

    asyncio.run(several())

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        expect(card).to_contain_text("有多個門診符合 · 今天由其他醫師代診")
        expect(card.get_by_role("button", name="知道了")).to_have_count(1)

    run_in_browser(journey, steps, screen)


def test_several_cards_do_not_hide_a_later_failed_read(screen: dict) -> None:
    journey = a_running_visit_with("clinic_cards_ambiguous", "unavailable", "timeout")

    def steps(page: Page) -> None:
        card = page.locator('article[aria-labelledby="visit-v1"]')
        expect(card.get_by_role("group", name="需要處理")).to_be_visible()
        expect(card).not_to_contain_text("來源狀態有多個門診符合")
        expect(card).to_contain_text("逾時")

    run_in_browser(journey, steps, screen)
