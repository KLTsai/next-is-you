"""The organizer saves and updates a draft with a clinic code NTUH cannot read (#149).

Local integration (browser) evidence: the built page and the real Worker app
over SQLite, with a synthetic hospital labelled "僅供測試" that publishes no
clinic schedule, so the form asks for the clinic code by hand, and that reads
codes as NTUH's reader does. No request leaves the local test server.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from next_is_you import hospital_registry
from next_is_you.ntuh_reader import clinic_doctor
from synthetic_hospital import (
    SYNTHETIC_ID,
    SYNTHETIC_NAME,
    SyntheticSource,
    synthetic_entry,
)
from taipei_time import taipei_day

# These journeys serve the built UI from dist/ through create_app.
pytestmark = pytest.mark.usefixtures("built_ui")

REFUSAL = "讀不懂填寫的診間代碼，所以沒有儲存。請照院方進度頁的格式重新填寫。"
READABLE = "03/合成醫師甲/角膜"


def test_an_unreadable_clinic_code_shows_why_it_was_not_saved(
    monkeypatch, screen: dict
) -> None:
    entry = replace(synthetic_entry(SyntheticSource(None)), clinic_doctor=clinic_doctor)
    monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, SYNTHETIC_ID, entry)
    journey = Journey()
    day = taipei_day(40).isoformat()

    def steps(page: Page) -> None:
        page.locator("#visit-form").get_by_text(SYNTHETIC_NAME, exact=True).click()
        code = page.locator("input[name=clinic_code]")
        page.locator("input[name=date]").fill(day)
        code.fill("03/合成醫師甲")
        page.locator("input[name=patient_number]").fill("85")
        page.locator('input[name=recipient_ids][value="selected-family"]').check()
        page.get_by_role("button", name="建立草稿").click()
        expect(page.get_by_role("alert").filter(has_text=REFUSAL)).to_be_visible()
        assert journey.visits() == []
        # What was typed stays, so only the code needs fixing.
        expect(code).to_have_value("03/合成醫師甲")

        code.fill(READABLE)
        page.get_by_role("button", name="建立草稿").click()
        page.get_by_role("heading", name="已儲存草稿 1").wait_for()

        page.get_by_role("button", name="展開草稿").click()
        page.get_by_role("button", name="修正草稿").click()
        code.fill("角膜")
        page.get_by_role("button", name="儲存草稿").click()
        expect(page.get_by_role("alert").filter(has_text=REFUSAL)).to_be_visible()

    run_in_browser(journey, steps, screen)

    assert [row[2] for row in journey.visits()] == [READABLE]
    assert journey.outbound_events() == 0
