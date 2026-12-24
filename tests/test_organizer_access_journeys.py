"""What an organizer reads when access to the organizer page is refused (#428),
and what signing out does (#433).

Local integration (browser) evidence: the built page and the real Worker app over
SQLite, on a desktop and a phone screen. The LINE sign-in page is answered by the
test itself (a redirect back to the Worker's callback), so no request leaves the
local test server. It is not evidence about LINE: how LINE answers a real sign-in
is a live provider check.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser, set_cookie
from line_identity_support import FakeOAuth
from local_acceptance_support import NOW
from next_is_you.auth import CSRF_COOKIE_NAME
from next_is_you.persistence import VisitRepository

pytestmark = pytest.mark.usefixtures("built_ui")

SESSION_EXPIRED = "登入已過期，請重新登入。"
FIRST_VISIT = "請用 LINE 登入。"
SIGNED_OUT = "你已登出。"
SIGN_OUT_NOT_FINISHED = "登出未完成，請再按一次登出。"
NOT_AN_ORGANIZER = "這個 LINE 帳號不是設定者，請聯絡服務負責人。"
PAGE_EXPIRED = "頁面已過期，請重新載入。"
LINE_AUTHORIZE = "https://access.line.me/oauth2/v2.1/authorize"
READY_LINE_LOGIN = {
    "line_login_channel_id": "local-channel",
    "line_login_channel_secret": "local-channel-secret",
    "line_login_redirect_uri": "https://family.example/auth/line/callback",
}
DRAFT_ID = "saved-draft"
RECIPIENT_ID = "selected-family"


def seed_saved_draft(journey: Journey) -> None:
    async def seed() -> None:
        visits = VisitRepository(journey.database)
        await visits.create_draft(
            visit_id=DRAFT_ID,
            hospital="ntuh-main",
            visit_day=date(2026, 9, 28),
            department_code="MED",
            clinic_code="MED-A",
            clinic_session="afternoon",
            patient_number=85,
            now=NOW,
        )
        assert await visits.add_recipient(DRAFT_ID, RECIPIENT_ID, NOW)

    asyncio.run(seed())


def refresh(page: Page) -> None:
    page.get_by_role("button", name="重新整理", exact=True).click()


def set_csrf_cookie(page: Page, value: str) -> str:
    """Set the page's CSRF cookie; returns the value it had."""
    return set_cookie(page, CSRF_COOKIE_NAME, value)


def remove_from_organizer_list(journey: Journey) -> None:
    """The captain takes the signed-in account off the organizer list."""
    settings = journey.web.state.line_login_settings
    journey.web.state.line_login_settings = replace(
        settings, organizer_subjects=frozenset({"line-someone-else"})
    )


def test_a_lapsed_sign_in_returns_to_the_login_screen_and_keeps_saved_drafts(
    screen: dict,
) -> None:
    journey = Journey()
    seed_saved_draft(journey)

    def steps(page: Page) -> None:
        page.locator("#member-label").fill("媽媽")
        page.context.clear_cookies()
        refresh(page)
        expect(page.get_by_text(SESSION_EXPIRED)).to_be_visible()
        expect(page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
        expect(page.locator("#visit-form")).to_have_count(0)
        # A reload is still a lapsed sign-in, not a first visit.
        page.reload()
        expect(page.get_by_text(SESSION_EXPIRED)).to_have_class(
            "message message-warning"
        )
        # Signing in again: what was typed is gone, the saved draft is not.
        page.get_by_role("button", name="本機合成測試登入").click()
        expect(page.locator("#visit-form")).to_be_visible()
        expect(page.locator("#member-label")).to_have_value("")
        page.get_by_role("button", name="展開草稿").click()
        expect(
            page.locator(f'article[aria-labelledby="visit-{DRAFT_ID}"]')
        ).to_be_visible()

    run_in_browser(journey, steps, screen)


def test_an_account_that_is_not_an_organizer_reads_the_not_an_organizer_text(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        remove_from_organizer_list(journey)
        refresh(page)
        expect(page.get_by_text(NOT_AN_ORGANIZER)).to_be_visible()
        expect(page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
        expect(page.get_by_text(SESSION_EXPIRED)).to_have_count(0)
        expect(page.locator("#visit-form")).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_a_failed_csrf_check_reads_the_page_expired_text_and_a_reload_recovers(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        token = set_csrf_cookie(page, "token-of-an-older-sign-in")
        page.locator("#member-label").fill("媽媽")
        page.get_by_role("button", name="邀請家人").click()
        expect(page.get_by_text(PAGE_EXPIRED)).to_be_visible()
        expect(page.get_by_text(NOT_AN_ORGANIZER)).to_have_count(0)
        # Still on the organizer page: nothing but the request was refused.
        expect(page.locator("#visit-form")).to_be_visible()
        set_csrf_cookie(page, token)
        page.reload()
        expect(page.locator("#visit-form")).to_be_visible()
        expect(page.get_by_text(PAGE_EXPIRED)).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_signing_out_ends_the_session_and_a_reload_does_not_bring_it_back(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
        expect(page.locator("#visit-form")).to_have_count(0)
        page.reload()
        expect(page.get_by_role("link", name="使用 LINE Login")).to_be_visible()
        expect(page.locator("#visit-form")).to_have_count(0)
        # The organizer API itself no longer answers this browser.
        refused = page.evaluate(
            """async () => {
                const response = await fetch("/api/organizer/visits");
                return [response.status, (await response.json()).error.code];
            }"""
        )
        assert refused == [401, "session_expired"]

    run_in_browser(journey, steps, screen)


def test_a_first_visit_and_a_sign_out_do_not_say_the_sign_in_lapsed(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        def expect_notice(text: str) -> None:
            expect(page.get_by_text(text)).to_have_class("message")
            expect(page.get_by_text(SESSION_EXPIRED)).to_have_count(0)

        expect_notice(FIRST_VISIT)
        page.get_by_role("button", name="本機合成測試登入").click()
        page.get_by_role("button", name="登出", exact=True).click()
        expect_notice(SIGNED_OUT)
        page.reload()
        expect_notice(SIGNED_OUT)

    run_in_browser(journey, steps, screen, sign_in=False)


@pytest.mark.parametrize("answered", [True, False], ids=["answered", "failed"])
@pytest.mark.parametrize("path", ["visits", "scheduler/status"])
def test_a_read_that_ends_after_the_sign_out_does_not_undo_it(
    screen: dict, path: str, answered: bool
) -> None:
    journey = Journey()
    # Only the captain's page reads the scheduler status.
    journey.settings = {"captain_subject": "niy006-synthetic-organizer"}

    def steps(page: Page) -> None:
        held = []
        url = f"**/api/organizer/{path}"
        page.route(url, lambda route: held.append((route, route.fetch())))
        with page.expect_request(url):
            refresh(page)
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_text(SIGNED_OUT)).to_be_visible()
        [(route, response)] = held
        assert response.status == 200
        if answered:
            route.fulfill(response=response)
        else:
            route.abort()
        page.wait_for_timeout(300)
        expect(page.get_by_text(SIGNED_OUT)).to_have_class("message")
        expect(page.locator("#visit-form")).to_have_count(0)
        page.unroute(url)
        page.reload()
        expect(page.get_by_text(SIGNED_OUT)).to_have_class("message")

    run_in_browser(journey, steps, screen)


def test_a_sign_out_after_the_session_lapsed_is_a_sign_out(screen: dict) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        expect(page.locator("#visit-form")).to_be_visible()
        page.context.clear_cookies()
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_text(SIGNED_OUT)).to_be_visible()
        expect(page.get_by_text(PAGE_EXPIRED)).to_have_count(0)

    run_in_browser(journey, steps, screen)


def test_a_sign_out_that_gets_no_answer_stays_signed_in_and_says_to_press_again(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        page.route("**/auth/logout", lambda route: route.abort())
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_role("alert")).to_have_text(SIGN_OUT_NOT_FINISHED)
        expect(page.locator("#visit-form")).to_be_visible()
        page.unroute("**/auth/logout")
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_text(SIGNED_OUT)).to_be_visible()

    run_in_browser(journey, steps, screen)


def test_a_sign_out_refused_for_a_failed_csrf_check_says_the_page_expired_and_stays_signed_in(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        token = set_csrf_cookie(page, "token-of-an-older-sign-in")
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_role("alert")).to_have_text(PAGE_EXPIRED)
        expect(page.get_by_role("link", name="使用 LINE Login")).to_have_count(0)
        expect(page.locator("#visit-form")).to_be_visible()
        # Nothing was signed out: a reload still shows the organizer page, and
        # the next sign-out works.
        set_csrf_cookie(page, token)
        page.reload()
        expect(page.locator("#visit-form")).to_be_visible()
        expect(page.get_by_text(PAGE_EXPIRED)).to_have_count(0)
        page.get_by_role("button", name="登出", exact=True).click()
        expect(page.get_by_role("link", name="使用 LINE Login")).to_be_visible()

    run_in_browser(journey, steps, screen)


def open_line_sign_in(page: Page, origin: str, callback_query: str) -> None:
    """Press 使用 LINE Login, with LINE's own page replaced by a return to the callback.

    The Worker answers `/auth/line` for real (its redirect to LINE and the
    sign-in cookie). The test then sends the browser back to the callback with
    `callback_query`, where `{state}` stands for the state the Worker put in the
    LINE address. The browser never requests LINE.
    """

    def line_answers(route) -> None:
        worker = route.fetch(max_redirects=0)
        assert worker.status == 302
        redirect = worker.headers["location"]
        assert redirect.startswith(LINE_AUTHORIZE)
        state = parse_qs(urlsplit(redirect).query)["state"][0]
        query = callback_query.format(state=state)
        route.fulfill(
            response=worker,
            headers={
                **worker.headers,
                "location": f"{origin}/auth/line/callback?{query}",
            },
        )

    page.route(re.compile(r"/auth/line(\?[^/]*)?$"), line_answers)
    page.get_by_role("link", name="使用 LINE Login").click()


def test_the_login_error_page_for_a_sign_in_that_is_not_configured(
    screen: dict,
) -> None:
    journey = Journey()

    def steps(page: Page) -> None:
        with page.expect_response("**/auth/line") as sent:
            page.get_by_role("link", name="使用 LINE Login").click()
        assert sent.value.status == 503
        expect(page.get_by_text("LINE 登入目前無法使用，請稍後再試。")).to_be_visible()
        expect(page.get_by_role("link", name="重新登入")).to_be_visible()

    run_in_browser(journey, steps, screen, sign_in=False)


def test_the_login_error_page_for_a_sign_in_that_cannot_be_verified(
    screen: dict,
) -> None:
    journey = Journey()
    journey.settings = READY_LINE_LOGIN

    def steps(page: Page) -> None:
        origin = page.url.rstrip("/")
        # The organizer cancels on LINE's page, so LINE returns an error.
        with page.expect_response("**/auth/line/callback**") as sent:
            open_line_sign_in(page, origin, "error=access_denied&state={state}")
        assert sent.value.status == 401
        expect(page.get_by_text("登入沒有完成，請再試一次。")).to_be_visible()
        expect(page.get_by_role("link", name="重新登入")).to_be_visible()

    run_in_browser(journey, steps, screen, sign_in=False)


def test_the_login_error_page_for_a_line_account_that_is_not_an_organizer(
    screen: dict,
) -> None:
    journey = Journey()
    journey.settings = READY_LINE_LOGIN
    journey.line_client = FakeOAuth("line-someone-else")

    def steps(page: Page) -> None:
        origin = page.url.rstrip("/")
        with page.expect_response("**/auth/line/callback**") as sent:
            open_line_sign_in(page, origin, "code=c&state={state}")
        assert sent.value.status == 403
        expect(page.get_by_text("這個 LINE 帳號不是設定者。")).to_be_visible()
        expect(page.get_by_role("link", name="重新登入")).to_have_attribute(
            "href", "/auth/line?switch=1"
        )

    run_in_browser(journey, steps, screen, sign_in=False)


@pytest.mark.parametrize(
    ("opened", "returned_to"),
    [
        ("/?panel=paused-service", "/?panel=paused-service"),
        # Any other value on the page is not carried into the sign-in.
        ("/?panel=//other.example", "/"),
    ],
)
def test_signing_in_from_the_alert_link_returns_to_the_same_page(
    screen: dict, opened: str, returned_to: str
) -> None:
    journey = Journey()
    journey.settings = READY_LINE_LOGIN
    journey.line_client = FakeOAuth("niy006-synthetic-organizer")

    def steps(page: Page) -> None:
        origin = page.url.rstrip("/")
        page.goto(origin + opened)
        open_line_sign_in(page, origin, "code=c&state={state}")
        expect(page.locator("#visit-form")).to_be_visible()
        expect(page).to_have_url(origin + returned_to)

    run_in_browser(journey, steps, screen, sign_in=False)
