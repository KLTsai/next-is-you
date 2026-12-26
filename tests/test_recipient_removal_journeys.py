"""What an organizer sees after removing someone from a visit or the recipient list (#430).

Removing is done once the person is not there: the page refreshes and the name is
gone, also when someone else already removed them.

Local integration (browser) evidence: the built page and the real Worker app and
send gate over SQLite, on a desktop and a phone screen. "Another tab" is the
page's own session calling the removal route. No request leaves the local test
server. It is not evidence about LINE.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from local_acceptance_support import NOW, NOW_TEXT
from next_is_you.auth import CSRF_COOKIE_NAME
from next_is_you.identity import IdentityRepository
from next_is_you.recipient_lifecycle import FriendshipCheck
from next_is_you.persistence import VisitRepository

pytestmark = pytest.mark.usefixtures("built_ui")

VISIT_ID = "tracked-visit"
ORGANIZER = "niy006-synthetic-organizer"
FIRST = "selected-family"
SECOND = "tagalong-family"
VISIT_ACTION_NOT_ALLOWED = "這筆追蹤的狀態已經變了，請重新載入看最新狀態。"
GENERIC_FAILURE = "操作未完成，請重新載入後再試。"
REMOVING = "正在移除通知對象…"


def seed_two_recipients(journey: Journey) -> None:
    journey.database.connection.execute(
        """INSERT INTO recipients (
            id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at
        ) VALUES (?, 'U00000000000000000000000000000002', 'Second family',
            ?, ?, 1, ?)""",
        (SECOND, NOW_TEXT, NOW_TEXT, NOW_TEXT),
    )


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
        for recipient_id in (FIRST, SECOND):
            assert await visits.add_recipient(VISIT_ID, recipient_id, NOW)
        assert await visits.lifecycle.start(VISIT_ID, NOW)

    asyncio.run(seed())


def another_tab_calls(page: Page, method: str, path: str) -> int:
    """The same signed-in session sends the request, as a second tab would."""
    cookies = {cookie["name"]: cookie["value"] for cookie in page.context.cookies()}
    return page.evaluate(
        """async ([method, path, token]) =>
            (await fetch(path, {method, headers: {"x-csrf-token": token}})).status""",
        [method, path, cookies[CSRF_COOKIE_NAME]],
    )


def press(page: Page, screen: dict, locator) -> None:
    locator.tap() if screen.get("has_touch") else locator.click()


def visit_card(page: Page):
    return page.locator(f'article[aria-labelledby="visit-{VISIT_ID}"]')


def removal_of(page: Page, method: str, path_end: str):
    return page.expect_response(
        lambda response: (
            response.request.method == method and response.url.endswith(path_end)
        )
    )


def test_removing_a_recipient_from_a_visit_takes_the_name_off_the_card(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)
    seed_started_visit(journey)

    def steps(page: Page) -> None:
        card = visit_card(page)
        names = card.locator(".recipient-summary li span")
        expect(names).to_have_text(["Selected family", "Second family"])
        with removal_of(
            page, "DELETE", f"/api/organizer/visits/{VISIT_ID}/recipients/{SECOND}"
        ) as sent:
            press(
                page,
                screen,
                card.get_by_role("button", name="移除通知對象 Second family"),
            )
        assert sent.value.status == 204
        expect(page.get_by_text("已移除通知對象。")).to_be_visible()
        expect(names).to_have_text(["Selected family"])
        expect(card.get_by_text("Second family")).to_have_count(0)

    run_in_browser(journey, steps, screen)
    assert journey.stored_visit(VISIT_ID)["recipients"] == [FIRST]


def test_a_stopping_visit_offers_removal_for_every_recipient_but_the_last(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)
    seed_started_visit(journey)
    # As a Stop leaves it while a LINE request has no recorded result.
    journey.database.connection.execute(
        "UPDATE visits SET state = 'stopping' WHERE id = ?", (VISIT_ID,)
    )

    def steps(page: Page) -> None:
        card = visit_card(page)
        expect(card.locator(".state")).to_have_text("停止中")
        removes = card.get_by_role("button", name=re.compile("^移除通知對象 "))
        expect(removes).to_have_count(2)
        press(
            page, screen, card.get_by_role("button", name="移除通知對象 Second family")
        )
        expect(card.locator(".recipient-summary li span")).to_have_text(
            ["Selected family"]
        )
        expect(removes).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_removing_a_recipient_who_is_already_gone_from_a_visit_is_done(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)
    seed_started_visit(journey)

    def steps(page: Page) -> None:
        card = visit_card(page)
        names = card.locator(".recipient-summary li span")
        expect(names).to_have_text(["Selected family", "Second family"])
        path = f"/api/organizer/visits/{VISIT_ID}/recipients/{SECOND}"
        assert another_tab_calls(page, "DELETE", path) == 204
        # This page still lists the person.
        expect(names).to_have_count(2)
        with removal_of(page, "DELETE", path) as sent:
            press(
                page,
                screen,
                card.get_by_role("button", name="移除通知對象 Second family"),
            )
        assert sent.value.status == 204
        expect(page.get_by_text("已移除通知對象。")).to_be_visible()
        expect(names).to_have_text(["Selected family"])
        expect(page.get_by_text(GENERIC_FAILURE)).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_removing_what_became_the_last_recipient_reads_the_state_changed_text(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)
    seed_started_visit(journey)

    def steps(page: Page) -> None:
        card = visit_card(page)
        names = card.locator(".recipient-summary li span")
        expect(names).to_have_count(2)
        other = f"/api/organizer/visits/{VISIT_ID}/recipients/{SECOND}"
        assert another_tab_calls(page, "DELETE", other) == 204
        with removal_of(
            page, "DELETE", f"/api/organizer/visits/{VISIT_ID}/recipients/{FIRST}"
        ) as sent:
            press(
                page,
                screen,
                card.get_by_role("button", name="移除通知對象 Selected family"),
            )
        assert sent.value.status == 409
        assert sent.value.json() == {"error": {"code": "visit_action_not_allowed"}}
        expect(page.get_by_text(VISIT_ACTION_NOT_ALLOWED)).to_be_in_viewport(ratio=1)
        expect(page.get_by_text(GENERIC_FAILURE)).to_have_count(0)
        # The reloaded card keeps the one recipient it has left.
        expect(names).to_have_text(["Selected family"])
        expect(page.get_by_text(REMOVING)).to_have_count(0)

    run_in_browser(journey, steps, screen)
    assert journey.stored_visit(VISIT_ID)["recipients"] == [FIRST]


def test_a_removal_that_failed_shows_only_its_failure_where_it_can_be_read(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)
    seed_started_visit(journey)

    def steps(page: Page) -> None:
        card = visit_card(page)
        path = f"/api/organizer/visits/{VISIT_ID}/recipients/{SECOND}"
        page.route(f"**{path}", lambda route: route.fulfill(status=503, body="{}"))
        press(
            page,
            screen,
            card.get_by_role("button", name="移除通知對象 Second family"),
        )
        expect(page.get_by_text(GENERIC_FAILURE)).to_be_in_viewport(ratio=1)
        expect(page.get_by_text(REMOVING)).to_have_count(0)
        expect(card.locator(".recipient-summary li span")).to_have_count(2)

    run_in_browser(journey, steps, screen)


def test_removing_someone_from_the_recipient_list_takes_them_off_the_list(
    screen: dict,
) -> None:
    journey = Journey()
    seed_two_recipients(journey)

    def steps(page: Page) -> None:
        members = page.locator(".members-panel .member-list li span")
        expect(members).to_have_text(["Second family", "Selected family"])
        with removal_of(
            page, "POST", f"/api/organizer/recipients/{SECOND}/withdraw"
        ) as sent:
            press(
                page,
                screen,
                page.get_by_role("button", name="從通知名單移除 Second family"),
            )
        assert sent.value.status == 204
        expect(page.get_by_text("已從通知名單移除。")).to_be_visible()
        expect(members).to_have_text(["Selected family"])

    run_in_browser(journey, steps, screen)


def test_removing_someone_already_off_the_recipient_list_is_done(screen: dict) -> None:
    journey = Journey()
    seed_two_recipients(journey)

    def steps(page: Page) -> None:
        members = page.locator(".members-panel .member-list li span")
        expect(members).to_have_count(2)
        path = f"/api/organizer/recipients/{SECOND}/withdraw"
        assert another_tab_calls(page, "POST", path) == 204
        # This page still lists the person.
        expect(members).to_have_count(2)
        with removal_of(page, "POST", path) as sent:
            press(
                page,
                screen,
                page.get_by_role("button", name="從通知名單移除 Second family"),
            )
        assert sent.value.status == 204
        expect(page.get_by_text("已從通知名單移除。")).to_be_visible()
        expect(members).to_have_text(["Selected family"])
        expect(page.get_by_text(GENERIC_FAILURE)).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_the_organizers_own_entry_leaves_the_list_also_when_it_is_already_gone(
    screen: dict,
) -> None:
    journey = Journey()
    asyncio.run(
        IdentityRepository(journey.database).recipients.organizer_signed_in(
            ORGANIZER, NOW, FriendshipCheck.FRIEND
        )
    )
    own = journey.database.connection.execute(
        "SELECT id FROM recipients WHERE line_subject = ?", (ORGANIZER,)
    ).fetchone()[0]

    def steps(page: Page) -> None:
        members = page.locator(".members-panel .member-list li span")
        expect(members).to_have_text(["設定者（你）", "Selected family"])
        path = f"/api/organizer/recipients/{own}/withdraw"
        with removal_of(page, "POST", path) as sent:
            press(
                page,
                screen,
                page.get_by_role("button", name="從通知名單移除 設定者（你）"),
            )
        assert sent.value.status == 204
        expect(members).to_have_text(["Selected family"])
        # A second removal of the same entry, as from another tab, is done too.
        assert another_tab_calls(page, "POST", path) == 204

    run_in_browser(journey, steps, screen)
