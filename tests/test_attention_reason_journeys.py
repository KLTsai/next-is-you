"""The organizer reads each attention reason on a draft card, then fixes it (#394).

Local integration (browser) evidence: the built page, the real Worker app, send
gate and daily recheck over SQLite, a synthetic hospital labelled "僅供測試" with
scripted answers, and the local-test fake LINE sender. No request leaves the
local test server. It is not evidence about any real hospital or about LINE.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, time, timedelta

import pytest
from playwright.sync_api import Page, expect

from attention_reason_cases import ATTENTION_REASON_CASES, AttentionReasonCase
from browser_journey_support import Journey, run_in_browser
from next_is_you import hospital_registry
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import (
    ClinicMatch,
    ClinicOption,
    ClinicRoster,
    ClinicSession,
    MatchKind,
    MatchQuery,
)
from next_is_you.persistence import VisitRepository
from next_is_you.storage import TAIPEI
from send_gate_support import accept_database_edits
from start_refusal_cases import DRAFT_ID, StartRefusalCase, seed_draft, usable_read
from synthetic_hospital import FULL_SCHEDULE_ID, scripted_schedule_entry
from taipei_time import taipei_day

# These journeys serve the built UI from dist/ through create_app.
pytestmark = pytest.mark.usefixtures("built_ui")

# What the picker offers when the organizer corrects the draft.
CORRECTED = ClinicRoster(
    True,
    (
        ClinicOption(
            session=ClinicSession.AFTERNOON,
            room="09",
            doctor="合成醫師甲",
            clinic_type="角膜",
            clinic_code="09/合成醫師甲/角膜",
            label="合成醫師甲・09 診",
        ),
    ),
    "ok",
)


def a_rechecked_draft(
    monkeypatch, case: AttentionReasonCase, roster: ClinicRoster
) -> Journey:
    """One draft three days out, after the daily recheck answered about it."""
    hospital = (
        FULL_SCHEDULE_ID,
        scripted_schedule_entry(case.answer, usable_read, roster=roster),
    )
    monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, *hospital)
    journey = Journey()
    journey.bind_scripted_schedule(hospital[1])
    # The page offers a day's clinics by the browser's own date, so the visit is
    # a few days from the real today.
    journey.now = datetime.combine(taipei_day(), time(14), TAIPEI)
    draft = StartRefusalCase(
        code=case.code,
        text=case.text,
        hospital=hospital,
        clinic_code=case.clinic_code,
        visit_day=taipei_day(3),
        now=journey.now,
    )
    asyncio.run(seed_draft(journey, DRAFT_ID, draft))
    # The daily recheck, in its hours.
    asyncio.run(journey.gate.scheduled_tick(journey.now.isoformat()))
    return journey


@pytest.mark.parametrize("case", ATTENTION_REASON_CASES, ids=lambda case: case.code)
def test_a_draft_card_shows_the_reason_until_the_organizer_corrects_it(
    monkeypatch, screen: dict, case: AttentionReasonCase
) -> None:
    journey = a_rechecked_draft(monkeypatch, case, CORRECTED)

    def steps(page: Page) -> None:
        page.get_by_role("button", name="展開草稿").click()
        card = page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        reasons = card.get_by_role("group", name="需要處理")
        expect(reasons.get_by_role("listitem")).to_have_count(1)
        expect(reasons.get_by_role("listitem").locator("strong")).to_have_text(
            case.text
        )
        expect(reasons.get_by_role("listitem").locator("span")).to_have_text(
            case.next_step
        )
        expect(card).not_to_contain_text("診次資料不相符")

        card.get_by_role("button", name="修正草稿").click()
        page.locator('#visit-form select[name="clinic_code"]').select_option(
            "09/合成醫師甲/角膜"
        )
        page.get_by_role("button", name="儲存草稿").click()
        expect(card.get_by_role("heading")).to_contain_text("09/合成醫師甲/角膜")
        expect(reasons).to_have_count(0)

    run_in_browser(journey, steps, screen)

    assert asyncio.run(journey.line_requests()) == []


def test_adding_a_recipient_while_the_clinic_list_is_unreadable_keeps_the_reason(
    monkeypatch, screen: dict
) -> None:
    """The one way to save a draft whose clinic the hospital no longer offers."""
    cancelled = ATTENTION_REASON_CASES[1]
    journey = a_rechecked_draft(
        monkeypatch, cancelled, ClinicRoster(False, (), "timeout")
    )
    journey.database.connection.execute(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
        friendship_checked_at, active, created_at)
        VALUES ('second', 'U00000000000000000000000000000002', 'Second family',
        '2026-09-27T00:00:00Z', '2026-09-27T00:00:00Z', 1, '2026-09-27T00:00:00Z')"""
    )

    def steps(page: Page) -> None:
        page.get_by_role("button", name="展開草稿").click()
        card = page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        card.get_by_role("button", name="修正草稿").click()
        page.get_by_role("checkbox", name="Second family").check()
        page.get_by_role("button", name="儲存草稿").click()
        expect(card).to_contain_text("Second family")
        expect(card.get_by_role("group", name="需要處理")).to_contain_text(
            cancelled.text
        )

    run_in_browser(journey, steps, screen)

    assert asyncio.run(journey.line_requests()) == []


def test_a_running_visit_returned_to_draft_is_corrected_and_started_again(
    monkeypatch, screen: dict
) -> None:
    """The daily recheck finds a running visit's clinic cancelled (#483)."""
    cancelled = ATTENTION_REASON_CASES[1]
    journey = a_rechecked_draft(
        monkeypatch,
        replace(cancelled, answer=ClinicMatch(MatchKind.MATCHED)),
        CORRECTED,
    )
    scripted = journey.bindings["SCHEDULE_READER"].object.reader

    def steps(page: Page) -> None:
        card = page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        reasons = card.get_by_role("group", name="需要處理")
        start = card.get_by_role("button", name="檢查並開始")
        stop = card.get_by_role("button", name="停止追蹤")
        page.get_by_role("button", name="展開草稿").click()
        start.click()
        expect(stop).to_be_visible()

        # The next day's recheck, then the organizer opens the page again.
        scripted.answer = cancelled.answer
        # The app's own clock stays, so the organizer's sign-in still holds.
        tomorrow = journey.now + timedelta(days=1)
        # On its own thread: Playwright already runs a loop on this one.
        with ThreadPoolExecutor(max_workers=1) as other:
            other.submit(
                asyncio.run, journey.gate.scheduled_tick(tomorrow.isoformat())
            ).result()
        page.reload()
        page.get_by_role("button", name="展開草稿").click()
        expect(reasons.get_by_role("listitem").locator("strong")).to_have_text(
            cancelled.text
        )
        expect(stop).to_have_count(0)
        expect(card).to_contain_text("Selected family")

        scripted.answer = ClinicMatch(MatchKind.MATCHED)
        card.get_by_role("button", name="修正草稿").click()
        page.locator('#visit-form select[name="clinic_code"]').select_option(
            "09/合成醫師甲/角膜"
        )
        page.get_by_role("button", name="儲存草稿").click()
        expect(card.get_by_role("heading")).to_contain_text("09/合成醫師甲/角膜")
        expect(reasons).to_have_count(0)
        start.click()
        expect(stop).to_be_visible()

    run_in_browser(journey, steps, screen)


def test_a_visit_returned_for_a_moved_doctor_names_the_room_until_restarted(
    monkeypatch, screen: dict
) -> None:
    """A visit-day read found the doctor in another room (#545)."""
    moved = AttentionReason("doctor_moved", {"room": "09 診", "session": "morning"})
    journey = a_rechecked_draft(
        monkeypatch,
        replace(ATTENTION_REASON_CASES[1], answer=ClinicMatch(MatchKind.MATCHED)),
        CORRECTED,
    )
    visits = VisitRepository(journey.database)

    async def returned() -> None:
        assert await visits.lifecycle.start(DRAFT_ID, journey.now)
        stored = journey.stored_visit(DRAFT_ID)
        clinic = MatchQuery(
            hospital=stored["hospital"],
            department_code=stored["department_code"],
            visit_date=date.fromisoformat(stored["visit_date"]),
            session=ClinicSession(stored["clinic_session"]),
            clinic_code=stored["clinic_code"],
        )
        await visits.return_to_draft(DRAFT_ID, clinic, moved, journey.now)
        await accept_database_edits(journey.gate)

    asyncio.run(returned())

    def steps(page: Page) -> None:
        page.get_by_role("button", name="展開草稿").click()
        card = page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        reasons = card.get_by_role("group", name="需要處理")
        expect(reasons.get_by_role("listitem").locator("strong")).to_have_text(
            "這位醫師這天改到早診 09 診"
        )

        card.get_by_role("button", name="修正草稿").click()
        page.locator('#visit-form select[name="clinic_code"]').select_option(
            "09/合成醫師甲/角膜"
        )
        page.get_by_role("button", name="儲存草稿").click()
        expect(card.get_by_role("heading")).to_contain_text("09/合成醫師甲/角膜")
        expect(reasons).to_have_count(0)
        card.get_by_role("button", name="檢查並開始").click()
        expect(card.get_by_role("button", name="停止追蹤")).to_be_visible()

    run_in_browser(journey, steps, screen)
