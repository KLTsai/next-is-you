"""Browser acceptance for the two setup states no browser test proved (#116).

Local integration evidence with synthetic hospitals, each labelled
"（僅供測試）". They are not evidence that any real hospital is supported. Each is
registered only for the duration of its test, so neither is reachable in staging
or production. No request leaves the local test server.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from next_is_you import hospital_registry
from next_is_you.domain import ClinicRoster
from synthetic_hospital import (
    FULL_SCHEDULE_ID,
    FULL_SCHEDULE_NAME,
    UNSUPPORTED_ID,
    UNSUPPORTED_NAME,
    full_schedule_entry,
    unsupported_entry,
)
from browser_journey_support import Journey, run_in_browser

# These journeys serve the built UI from dist/ through create_app.
pytestmark = pytest.mark.usefixtures("built_ui")


@pytest.fixture
def journey() -> Iterator[Journey]:
    yield Journey()


def test_unsupported_hospital_cannot_be_selected_or_saved(
    monkeypatch, journey: Journey, screen: dict
) -> None:
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY, UNSUPPORTED_ID, unsupported_entry()
    )

    def steps(page: Page) -> None:
        choice = page.locator("label.choice", has_text=UNSUPPORTED_NAME)
        assert choice.locator("input[name=hospital]").is_disabled()
        assert choice.locator(".choice-note").inner_text() == "尚未支援"
        # Selecting it is impossible: forcing the click leaves it unchecked.
        choice.locator("span").first.click(force=True)
        assert not choice.locator("input[name=hospital]").is_checked()
        # The form stays on the hospital it started with.
        assert (
            page.locator("input[name=hospital]:checked").get_attribute("value")
            != UNSUPPORTED_ID
        )

    run_in_browser(journey, steps, screen)

    assert [row for row in journey.visits() if row[0] == UNSUPPORTED_ID] == []
    assert journey.visits() == []
    assert journey.outbound_events() == 0


def test_failed_clinic_schedule_read_falls_back_to_manual_entry(
    monkeypatch, journey: Journey, screen: dict
) -> None:
    failed_day = (date.today() + timedelta(days=5)).isoformat()
    unpublished_day = (date.today() + timedelta(days=40)).isoformat()
    rosters = {
        failed_day: ClinicRoster(False, (), "timeout"),
        unpublished_day: ClinicRoster(
            False,
            (),
            "visit_date_out_of_schedule_window",
            schedule_end=date.today() + timedelta(days=14),
        ),
    }
    reads: list[str] = []
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        FULL_SCHEDULE_ID,
        full_schedule_entry(rosters, reads),
    )

    def fill_and_save(page: Page, clinic_code: str) -> None:
        page.locator("input[name=clinic_code]").fill(clinic_code)
        page.locator("input[name=patient_number]").fill("85")
        page.locator('input[name=recipient_ids][value="selected-family"]').check()
        page.get_by_role("button", name="建立草稿").click()

    def steps(page: Page) -> None:
        page.locator("#visit-form").get_by_text(FULL_SCHEDULE_NAME, exact=True).click()

        # A failed read: the reader's notice, then manual entry, never an
        # empty doctor dropdown.
        page.locator("input[name=date]").fill(failed_day)
        expect(page.locator(".edit-notice").first).to_contain_text(
            "讀取院方名單逾時，已切換為手動輸入。"
        )
        page.locator("input[name=clinic_code]").wait_for()
        assert page.locator("select[name=clinic_code]").count() == 0
        fill_and_save(page, "A-12")
        page.get_by_role("heading", name="已儲存草稿 1").wait_for()

        # A day the hospital has not published: its own notice, same fallback.
        # Saving resets the form to the default hospital, so choose it again.
        page.locator("#visit-form").get_by_text(FULL_SCHEDULE_NAME, exact=True).click()
        page.locator("input[name=date]").fill(unpublished_day)
        expect(page.locator(".edit-notice").first).to_contain_text("目前只公布到")
        page.locator("input[name=clinic_code]").wait_for()
        assert page.locator("select[name=clinic_code]").count() == 0
        fill_and_save(page, "B-34")
        page.get_by_role("heading", name="已儲存草稿 2").wait_for()

    run_in_browser(journey, steps, screen)

    assert sorted(set(reads)) == sorted([failed_day, unpublished_day])
    assert sorted(journey.visits()) == sorted(
        [
            (FULL_SCHEDULE_ID, failed_day, "A-12", "draft"),
            (FULL_SCHEDULE_ID, unpublished_day, "B-34", "draft"),
        ]
    )
    assert journey.outbound_events() == 0
