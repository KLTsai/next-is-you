"""The organizer meets the duplicate and out-of-date refusals (#151).

Local integration (browser) evidence: the built page, the real Worker app and
send gate over SQLite, and a synthetic hospital labelled "僅供測試" with scripted
schedule answers. No request leaves the local test server. The Start refusal of
a duplicate is a case in `start_refusal_cases.py`.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from next_is_you import hospital_registry
from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSession, MatchQuery
from next_is_you.persistence import VisitRepository
from start_refusal_cases import (
    CLINIC_CODE,
    DRAFT_ID,
    StartRefusalCase,
    full_schedule_registration,
    seed_draft,
)
from synthetic_hospital import FULL_SCHEDULE_ID
from taipei_time import taipei_day

# These journeys serve the built UI from dist/ through create_app.
pytestmark = pytest.mark.usefixtures("built_ui")

DUPLICATE = "已經有一筆同一天、同診次、同門診、同看診號碼的叫號追蹤。"
OUT_OF_DATE = "這筆追蹤的狀態已經變了，請重新載入看最新狀態。"
CANCELLED = "院方公告此診停診"
EDITED_ID = "draft-being-edited"
# Ahead of the browser's real clock, which the setup form checks the day against.
VISIT_DAY = taipei_day(40)


def journey_with_drafts(monkeypatch, *drafts: tuple[str, int]) -> Journey:
    registration = full_schedule_registration()
    monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, *registration)
    journey = Journey()
    journey.bind_scripted_schedule(registration[1])
    case = StartRefusalCase(code="", text="", visit_day=VISIT_DAY)
    for visit_id, patient_number in drafts:
        asyncio.run(seed_draft(journey, visit_id, case, patient_number))
    return journey


def open_correction(page: Page, visit_id: str) -> None:
    page.get_by_role("button", name="展開草稿").click()
    page.locator(f'[data-edit="{visit_id}"]').click()
    # The form holds the draft only once its details have loaded.
    expect(page.get_by_role("heading", name="修正草稿")).to_be_visible()


def test_saving_a_duplicate_links_to_the_existing_visit(
    monkeypatch, screen: dict
) -> None:
    journey = journey_with_drafts(monkeypatch, (DRAFT_ID, 85), (EDITED_ID, 86))

    def steps(page: Page) -> None:
        open_correction(page, EDITED_ID)
        number = page.locator("input[name=patient_number]")
        number.fill("85")
        page.get_by_role("button", name="儲存草稿").click()
        alert = page.get_by_role("alert").filter(has_text=DUPLICATE)
        expect(alert).to_be_visible()
        # What was typed stays, so only the number needs fixing.
        expect(number).to_have_value("85")

        page.get_by_role("button", name="收合草稿").click()
        alert.get_by_role("link", name="前往那一筆叫號追蹤").click()
        expect(
            page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        ).to_be_in_viewport()
        # The edited draft keeps its own number.
        expect(
            page.locator(f'article[aria-labelledby="visit-{EDITED_ID}"]')
        ).to_contain_text("86")

    run_in_browser(journey, steps, screen)


@pytest.mark.parametrize("action", ["save", "start", "correction"])
def test_an_out_of_date_draft_shows_why_and_is_not_overwritten(
    monkeypatch, screen: dict, action: str
) -> None:
    journey = journey_with_drafts(monkeypatch, (DRAFT_ID, 85))

    def recheck_finds_it_cancelled() -> None:
        raising = VisitRepository(journey.database).raise_attention_reason(
            DRAFT_ID,
            AttentionReason("clinic_cancelled"),
            guard=still_the_draft_of(
                DRAFT_ID,
                MatchQuery(
                    hospital=FULL_SCHEDULE_ID,
                    department_code="OPH",
                    visit_date=VISIT_DAY,
                    session=ClinicSession.AFTERNOON,
                    clinic_code=CLINIC_CODE,
                ),
            ),
            now=journey.now,
        )
        # Playwright already runs an event loop on this thread.
        with ThreadPoolExecutor(max_workers=1) as elsewhere:
            elsewhere.submit(asyncio.run, raising).result()

    def steps(page: Page) -> None:
        card = page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        if action == "save":
            open_correction(page, DRAFT_ID)
            page.locator("input[name=patient_number]").fill("90")
            recheck_finds_it_cancelled()
            page.get_by_role("button", name="儲存草稿").click()
        else:
            page.get_by_role("button", name="展開草稿").click()
            expect(card).to_be_visible()
            recheck_finds_it_cancelled()
            name = "重新檢查並開始" if action == "start" else "修正草稿"
            card.get_by_role("button", name=name).click()
        alert = page.get_by_role("alert").filter(has_text=OUT_OF_DATE)
        expect(alert).to_be_visible()
        expect(alert).to_contain_text(f"目前需要處理：{CANCELLED}")
        if action == "save":
            expect(alert).to_contain_text("剛才的修改沒有儲存。")
        # The card now shows the reason, and the form is not editing the draft.
        expect(card.get_by_role("group", name="需要處理")).to_contain_text(CANCELLED)
        expect(page.get_by_role("heading", name="修正草稿")).to_have_count(0)
        # Nothing was overwritten.
        expect(card).to_contain_text("85")
        expect(card.locator(".state")).to_contain_text("草稿")

    run_in_browser(journey, steps, screen)
