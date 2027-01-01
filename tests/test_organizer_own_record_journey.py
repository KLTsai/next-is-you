"""The organizer page says when the organizer's own record cannot be reached (#488).

Local integration (browser) evidence: the built page and the real Worker app over
SQLite. The record is made by the transition the organizer sign-in takes; the
button "本機合成測試登入" only issues the session. It is not evidence about LINE.
"""

from __future__ import annotations

import asyncio

import pytest
from playwright.sync_api import Page, Route, expect

from browser_journey_support import Journey, run_in_browser
from local_acceptance_support import NOW
from next_is_you.identity import IdentityRepository
from next_is_you.recipient_lifecycle import FriendshipCheck
from screens import PHONE

pytestmark = pytest.mark.usefixtures("built_ui")

ORGANIZER = "niy006-synthetic-organizer"


def _journey(*checks: FriendshipCheck, captain: bool = False, removed: bool = False):
    journey = Journey()
    if captain:
        journey.settings["captain_subject"] = ORGANIZER
    identity = IdentityRepository(journey.database)

    async def prepare() -> None:
        for check in checks:
            await identity.recipients.organizer_signed_in(ORGANIZER, NOW, check)
        if removed:
            # Removed by an earlier version, which let an organizer leave.
            journey.database.connection.execute(
                "DELETE FROM recipients WHERE line_subject = ?", (ORGANIZER,)
            )
            journey.database.connection.execute(
                "INSERT INTO withdrawn_organizers (line_subject) VALUES (?)",
                (ORGANIZER,),
            )

    asyncio.run(prepare())
    return journey


@pytest.mark.parametrize(
    ("checks", "text"),
    [
        (
            (FriendshipCheck.FRIEND, FriendshipCheck.UNKNOWN),
            "剛才查不到你的 LINE 好友狀態，請重新登入再試一次。",
        ),
        (
            (FriendshipCheck.NOT_FRIEND,),
            "你目前收不到 LINE 通知，因為還沒加官方帳號為好友，或已封鎖。"
            "請加好友或解除封鎖後，重新登入。",
        ),
        ((), "你目前收不到 LINE 通知，因為查不到你的好友狀態。請重新登入再試一次。"),
    ],
    ids=["check-failed", "not-friend", "never-verified"],
)
def test_each_unreachable_state_says_why_and_offers_to_sign_in_again(checks, text):
    def steps(page: Page) -> None:
        notice = page.locator(".own-record")
        expect(notice.locator("p")).to_have_text(text)
        expect(notice.get_by_role("link", name="重新登入")).to_have_attribute(
            "href", "/auth/line"
        )

    run_in_browser(_journey(*checks), steps, PHONE)


def test_a_record_that_can_be_sent_to_shows_no_notice():
    def steps(page: Page) -> None:
        expect(page.locator(".members-panel .member-list li")).to_have_count(2)
        expect(page.locator(".own-record")).to_have_count(0)

    run_in_browser(_journey(FriendshipCheck.FRIEND), steps, PHONE)


def test_an_organizer_off_the_list_who_is_not_the_captain_is_given_no_action():
    def steps(page: Page) -> None:
        notice = page.locator(".own-record")
        expect(notice.locator("p")).to_have_text(
            "你已移出通知名單，不會收到 LINE 通知。要加回請聯絡服務負責人。"
        )
        expect(notice.locator("a, button")).to_have_count(0)
        expect(page.get_by_role("button", name="加回通知名單")).to_have_count(0)

    run_in_browser(_journey(FriendshipCheck.FRIEND, removed=True), steps, PHONE)


def test_the_captain_puts_themselves_back_with_pending_and_failure_shown():
    held: list[Route] = []

    def steps(page: Page) -> None:
        notice = page.locator(".own-record")
        expect(notice.locator("p")).to_have_text(
            "你已移出通知名單，不會收到 LINE 通知。"
        )
        page.route("**/put-back", lambda route: held.append(route))
        button = notice.locator("button")
        button.click()
        expect(button).to_have_text("加回中…")
        expect(button).to_be_disabled()

        held.pop().fulfill(status=503, body="{}")
        expect(page.locator(".outcomes [role=alert]")).to_be_visible()
        expect(button).to_have_text("加回通知名單")
        expect(button).to_be_enabled()

        page.unroute("**/put-back")
        page.get_by_role("button", name="加回通知名單 設定者（你）").click()
        expect(page.get_by_text("已加回通知名單，下次登入後生效。")).to_be_visible()
        expect(notice.locator("p")).to_have_text(
            "你目前收不到 LINE 通知，因為查不到你的好友狀態。請重新登入再試一次。"
        )
        expect(page.locator(".withdrawn-organizer")).to_have_count(0)

    run_in_browser(
        _journey(FriendshipCheck.FRIEND, captain=True, removed=True), steps, PHONE
    )
