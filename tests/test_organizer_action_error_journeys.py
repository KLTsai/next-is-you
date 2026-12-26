"""What an organizer reads when an action is refused because the visit changed (#429).

Local integration (browser) evidence: the built page and the real Worker app and
send gate over SQLite, on a desktop and a phone screen. No request leaves the
local test server. It is not evidence about any real hospital or about LINE.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from local_acceptance_support import NOW
from organizer_page import confirm_stop
from next_is_you.persistence import VisitRepository

pytestmark = pytest.mark.usefixtures("built_ui")

VISIT_ID = "tracked-visit"
RECIPIENT_ID = "selected-family"
VISIT_ACTION_NOT_ALLOWED = "這筆追蹤的狀態已經變了，請重新載入看最新狀態。"
GENERIC_FAILURE = "操作未完成，請重新載入後再試。"


def seed_started_visit(journey: Journey) -> None:
    async def seed() -> None:
        visits = VisitRepository(journey.database)
        await visits.create_draft(
            visit_id=VISIT_ID,
            hospital="ntuh-main",
            visit_day=date(2026, 9, 27),
            department_code="MED",
            clinic_code="MED-A",
            clinic_session="afternoon",
            patient_number=85,
            now=NOW,
        )
        assert await visits.add_recipient(VISIT_ID, RECIPIENT_ID, NOW)
        assert await visits.lifecycle.start(VISIT_ID, NOW)

    asyncio.run(seed())


def return_to_draft(journey: Journey) -> None:
    """The visit went back to a draft while the page still lists it as running."""
    journey.database.connection.execute(
        "UPDATE visits SET state = 'draft' WHERE id = ?", (VISIT_ID,)
    )


def test_a_stop_on_a_visit_whose_state_changed_reads_the_state_changed_text(
    screen: dict,
) -> None:
    journey = Journey()
    seed_started_visit(journey)

    def steps(page: Page) -> None:
        card = page.locator(f'article[aria-labelledby="visit-{VISIT_ID}"]')
        stop = card.locator(f'[data-stop="{VISIT_ID}"]')
        expect(stop).to_be_visible()
        return_to_draft(journey)
        refused = lambda response: (  # noqa: E731
            response.url.endswith(f"/api/organizer/visits/{VISIT_ID}/stop")
            and not response.ok
        )
        with page.expect_response(refused) as sent:
            confirm_stop(page, stop)
        assert sent.value.status == 409
        assert sent.value.json() == {"error": {"code": "visit_action_not_allowed"}}
        expect(page.get_by_text(VISIT_ACTION_NOT_ALLOWED)).to_be_visible()
        expect(page.get_by_text(GENERIC_FAILURE)).to_have_count(0)
        # A failure reads as one: the warning style and an alert, not the green
        # success banner.
        warning = page.get_by_role("alert").filter(has_text=VISIT_ACTION_NOT_ALLOWED)
        expect(warning).to_have_class("message message-warning")
        expect(page.locator("p.message[role=status]")).to_have_count(0)
        # The page reloaded the list, so the card shows the state it now has.
        expect(card.locator(".state")).to_contain_text("草稿")
        expect(stop).to_have_count(0)

    run_in_browser(journey, steps, screen)
