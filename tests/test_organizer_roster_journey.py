"""The organizer sees themselves in 通知名單 as 設定者（你） (#257).

Local integration (browser) evidence: the built page and the real Worker app over
SQLite. The organizer's recipient record is made by the same transition the
organizer sign-in takes (`organizer_signed_in`); the button "本機合成測試登入" only
issues the session. No request leaves the local test server. It is not evidence
about LINE: the friend offer is a live provider check.
"""

from __future__ import annotations

import asyncio

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from local_acceptance_support import NOW
from next_is_you.identity import IdentityRepository
from next_is_you.recipient_lifecycle import FriendshipCheck

pytestmark = pytest.mark.usefixtures("built_ui")

ORGANIZER = "niy006-synthetic-organizer"


def test_the_roster_shows_the_organizer_by_role_and_a_namesake_as_family(
    screen: dict,
) -> None:
    journey = Journey()
    journey.database.connection.execute(
        "UPDATE recipients SET display_name = '設定者' WHERE id = 'selected-family'"
    )
    asyncio.run(
        IdentityRepository(journey.database).recipients.organizer_signed_in(
            ORGANIZER, NOW, FriendshipCheck.FRIEND
        )
    )

    def steps(page: Page) -> None:
        members = page.locator(".members-panel .member-list li")
        expect(members).to_have_count(2)
        expect(members.nth(0).locator("span")).to_have_text("設定者（你）")
        expect(members.nth(1).locator("span")).to_have_text("設定者")
        # The organizer may remove themselves, as any member can.
        page.get_by_role("button", name="從通知名單移除 設定者（你）").click()
        expect(members).to_have_count(1)
        expect(members.nth(0).locator("span")).to_have_text("設定者")

    run_in_browser(journey, steps, screen)
    # Removing themselves leaves them off for good: the next sign-in adds nothing.
    asyncio.run(
        IdentityRepository(journey.database).recipients.organizer_signed_in(
            ORGANIZER, NOW, FriendshipCheck.FRIEND
        )
    )
    assert not asyncio.run(
        IdentityRepository(journey.database).recipient_is_active(ORGANIZER)
    )
