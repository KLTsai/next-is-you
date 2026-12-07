"""The organizer presses Start and waits for the clinic schedule read (#368).

Local integration (browser) evidence: the built page, the real Worker app, send
gate and reader object over SQLite, the committed 眼科 capture served by a
scripted source (ADR 0006) and the local-test fake LINE sender. The reader is
called in process, not over a Durable Object binding. No request leaves the
local test server.
"""

from __future__ import annotations

import asyncio
import threading

import pytest
from playwright.sync_api import Page, expect

from next_is_you.ntuh_reader import SCHEDULE_PATH, FetchedPage
from next_is_you.persistence import VisitRepository
from browser_journey_support import Journey, run_in_browser
from reader_alarm_support import CAPTURE_NOW, FakeClock
from stepped_start_support import LISTED, ReaderNamespace, schedule_source

pytestmark = pytest.mark.usefixtures("built_ui")

DRAFT = "stepped-draft"
READING = "正在確認門診表…"
UNFINISHED = "門診表還沒讀完，請再按一次重新檢查並開始。"
REFUSED = "暫時無法驗證醫師排班（院方頁回應異常），請稍後再試。"


class _HeldNamespace(ReaderNamespace):
    """The reader namespace whose steps wait until the test lets them go."""

    def __init__(self, source, held: bool) -> None:
        super().__init__(source, FakeClock(CAPTURE_NOW))
        self.release = threading.Event()
        if not held:
            self.release.set()
        advance = self.worker.advance_rpc

        async def held_advance(request_json: str) -> str:
            while not self.release.is_set():
                await asyncio.sleep(0.05)
            return await advance(request_json)

        self.worker.advance_rpc = held_advance


def _journey(source, *, held: bool = False) -> tuple[Journey, _HeldNamespace]:
    journey = Journey()
    journey.now = CAPTURE_NOW
    namespace = _HeldNamespace(source, held)
    journey.bind_schedule_reader(namespace)
    journey.gate.ntuh_fetcher = source

    async def seed() -> None:
        visits = VisitRepository(journey.database)
        await visits.create_draft(
            visit_id=DRAFT,
            hospital=LISTED.hospital,
            visit_day=LISTED.visit_date,
            department_code=LISTED.department_code,
            clinic_code=LISTED.clinic_code,
            clinic_session=LISTED.session.value,
            patient_number=6,
            now=CAPTURE_NOW,
        )
        assert await visits.add_recipient(DRAFT, "selected-family", CAPTURE_NOW)

    asyncio.run(seed())
    return journey, namespace


def _press_start(page: Page, screen: dict):
    page.get_by_role("button", name="展開草稿").click()
    card = page.locator(f'article[aria-labelledby="visit-{DRAFT}"]')
    start = card.locator(f'[data-start="{DRAFT}"]')
    expect(start).to_be_enabled()
    start.tap() if screen.get("has_touch") else start.click()
    return card, start


def test_start_shows_that_it_is_checking_the_schedule_then_starts(screen) -> None:
    source = schedule_source()
    journey, namespace = _journey(source, held=True)

    def steps(page: Page) -> None:
        card, _ = _press_start(page, screen)
        expect(card.get_by_text(READING)).to_be_visible()
        expect(card.locator(f'[data-start="{DRAFT}"]')).to_be_disabled()
        namespace.release.set()
        expect(page.get_by_text("服務已回覆啟動成功。")).to_be_visible()
        expect(page.get_by_text(READING)).to_have_count(0)

    run_in_browser(journey, steps, screen)

    assert journey.stored_visit(DRAFT)["state"] == "active"
    assert sum(r.url.startswith(SCHEDULE_PATH) for r in source.requests) == 1


def test_a_read_not_complete_in_30_seconds_leaves_the_draft(screen) -> None:
    journey, namespace = _journey(schedule_source(), held=True)

    def steps(page: Page) -> None:
        page.clock.install()
        card, start = _press_start(page, screen)
        expect(card.get_by_text(READING)).to_be_visible()
        page.clock.fast_forward(31_000)
        expect(card.get_by_role("alert")).to_have_text(UNFINISHED)
        expect(card.locator(".state")).to_contain_text("草稿")
        expect(card).to_contain_text("尚無院方觀察")
        expect(start).to_be_enabled()
        namespace.release.set()

    run_in_browser(journey, steps, screen)

    assert journey.stored_visit(DRAFT)["state"] == "draft"


def test_a_page_the_hospital_refused_shows_the_hospital_text(screen) -> None:
    journey, _ = _journey(schedule_source(FetchedPage(403, "")))

    def steps(page: Page) -> None:
        card, start = _press_start(page, screen)
        expect(card.get_by_role("alert")).to_have_text(REFUSED)
        expect(start).to_be_enabled()

    run_in_browser(journey, steps, screen)

    assert journey.stored_visit(DRAFT)["state"] == "draft"
