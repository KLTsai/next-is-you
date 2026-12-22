"""Browser acceptance for the two setup states no browser test proved (#116).

Local integration evidence with synthetic hospitals, each labelled
"（僅供測試）". They are not evidence that any real hospital is supported. Each is
registered only for the duration of its test, so neither is reachable in staging
or production. No request leaves the local test server.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page, expect

from next_is_you import hospital_registry
from next_is_you.domain import (
    ClinicMatch,
    ClinicOption,
    ClinicRoster,
    ClinicSession,
    MatchKind,
)
from synthetic_hospital import (
    FULL_SCHEDULE_ID,
    FULL_SCHEDULE_NAME,
    UNSUPPORTED_ID,
    UNSUPPORTED_NAME,
    full_schedule_entry,
    unsupported_entry,
)
from browser_journey_support import Journey, run_in_browser
from taipei_time import taipei_day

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


def test_an_unreadable_clinic_list_saves_a_draft_with_its_clinic_to_be_chosen(
    monkeypatch, journey: Journey, screen: dict
) -> None:
    failed_day = taipei_day(5).isoformat()
    unpublished_day = taipei_day(40).isoformat()
    rosters = {
        failed_day: ClinicRoster(False, (), "timeout"),
        unpublished_day: ClinicRoster(
            False,
            (),
            "visit_date_out_of_schedule_window",
            schedule_end=taipei_day(14),
        ),
    }
    listed = ClinicOption(
        session=ClinicSession.AFTERNOON,
        room="09",
        doctor="合成醫師甲",
        clinic_type="角膜",
        clinic_code="09/合成醫師甲/角膜",
        label="合成醫師甲・09 診",
    )
    reads: list[str] = []
    entry = full_schedule_entry(
        rosters,
        reads,
        ClinicMatch(MatchKind.MATCHED, clinic_code=listed.clinic_code),
    )
    monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, FULL_SCHEDULE_ID, entry)
    journey.bind_scripted_schedule(entry)

    def save_without_a_clinic(page: Page, day: str, notice: str) -> None:
        page.locator("#visit-form").get_by_text(FULL_SCHEDULE_NAME, exact=True).click()
        page.locator("input[name=date]").fill(day)
        expect(page.locator(".edit-notice").first).to_contain_text(notice)
        expect(page.locator(".edit-notice").first).to_contain_text("待選門診")
        expect(page.locator("[name=clinic_code]")).to_have_count(0)
        page.locator("select[name=session]").select_option("morning")
        page.locator("input[name=patient_number]").fill("85")
        page.locator('input[name=recipient_ids][value="selected-family"]').check()
        page.get_by_role("button", name="建立草稿").click()

    def steps(page: Page) -> None:
        # A failed read, then a day the hospital has not published.
        save_without_a_clinic(page, failed_day, "讀取院方名單逾時。")
        page.get_by_role("heading", name="已儲存草稿 1").wait_for()
        save_without_a_clinic(page, unpublished_day, "目前只公布到")
        page.get_by_role("heading", name="已儲存草稿 2").wait_for()

        page.get_by_role("button", name="展開草稿").click()
        card = page.locator("article", has_text=failed_day)
        expect(card.get_by_role("heading")).to_contain_text("待選門診")
        card.get_by_role("button", name="重新檢查並開始").click()
        expect(card.get_by_role("alert")).to_have_text(
            "還沒選擇門診，所以沒有開始追蹤。請按「修正草稿」選擇醫師。"
        )

        # The hospital's list reads again: pick the clinic, save and start.
        rosters[failed_day] = ClinicRoster(True, (listed,), "ok")
        page.reload()
        page.get_by_role("button", name="展開草稿").click()
        card.get_by_role("button", name="修正草稿").click()
        page.locator("#visit-form select[name=clinic_code]").select_option(
            listed.clinic_code
        )
        page.get_by_role("button", name="儲存草稿").click()
        expect(card.get_by_role("heading")).to_contain_text(listed.clinic_code)
        card.get_by_role("button", name="重新檢查並開始").click()
        expect(card.locator(".state")).to_contain_text("追蹤中")

    run_in_browser(journey, steps, screen)

    assert sorted(set(reads)) == sorted([failed_day, unpublished_day])
    assert sorted(journey.visits(), key=lambda row: row[1]) == [
        (FULL_SCHEDULE_ID, failed_day, listed.clinic_code, "active"),
        (FULL_SCHEDULE_ID, unpublished_day, None, "draft"),
    ]
    assert journey.outbound_events() == 0
