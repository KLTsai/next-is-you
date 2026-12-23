"""What a family member reads when 確認加入 is refused on the consent page (#459).

Local integration (browser) evidence: the built consent page on a phone screen and
the real Worker app over SQLite, with synthetic data. The refusals the Worker can
be made to give are real ones; an answer without a code is fulfilled by the test.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from playwright.sync_api import Page, expect

from browser_journey_support import Journey, run_in_browser
from local_acceptance_support import NOW, NOW_TEXT, SECRET
from next_is_you.access import ActorKind, session_role
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from screens import PHONE

pytestmark = pytest.mark.usefixtures("built_ui")

NOT_ON_THE_LIST = "這個 LINE 帳號不在通知名單上，請聯絡服務負責人。"
PAGE_EXPIRED = "頁面已過期，請重新載入。"
SESSION_EXPIRED = "登入已過期，請重新登入。"
INVITATION_EXPIRED = "這個邀請連結已經失效，請聯絡設定者重新發送邀請連結。"
ALREADY_JOINED = "這個帳號已經加入過，或目前無法完成確認。可以關閉這個頁面了。"
TRY_AGAIN = "目前無法完成加入，請稍後再試一次。"
ACCOUNT = "line-synthetic-family-member"


def sign_in_as_family_member(page: Page) -> None:
    """Give the browser the session LINE Login would give an invited account."""
    session = issue_session(
        ACCOUNT,
        session_role(ActorKind.RECIPIENT),
        SECRET,
        now=int(NOW.timestamp()),
    )
    page.evaluate(
        """cookies => {
            for (const [name, value] of cookies) {
                document.cookie = `${name}=${value}; Path=/; Secure; SameSite=Lax`;
            }
        }""",
        [
            [SESSION_COOKIE_NAME, session.value],
            [CSRF_COOKIE_NAME, session.csrf_token],
        ],
    )


def refused_opt_in(arrange: Callable[[Journey, Page], None], text: str) -> None:
    """Open the consent page as a family member, press 確認加入 and read `text`."""
    journey = Journey()

    def steps(page: Page) -> None:
        sign_in_as_family_member(page)
        page.goto(f"{page.url.rstrip('/')}/recipient-consent.html")
        arrange(journey, page)
        page.get_by_role("button", name="確認加入").click()
        alert = page.get_by_role("alert")
        expect(alert).to_have_text(text)
        # Only the caller's own account is spoken of: no other recipient is named.
        expect(page.locator("#consent-app")).not_to_contain_text("Selected family")
        expect(page.get_by_role("button", name="確認加入")).to_be_enabled()

    run_in_browser(journey, steps, PHONE, sign_in=False)


def not_on_the_recipient_list(_journey: Journey, _page: Page) -> None:
    """The signed-in account was never invited."""


def failed_csrf_check(_journey: Journey, page: Page) -> None:
    page.evaluate(
        "name => { document.cookie = `${name}=older; Path=/; Secure; SameSite=Lax`; }",
        CSRF_COOKIE_NAME,
    )


def lapsed_session(_journey: Journey, page: Page) -> None:
    page.context.clear_cookies()


def already_joined(journey: Journey, _page: Page) -> None:
    journey.database.connection.execute(
        """INSERT INTO recipients (
            id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at
        ) VALUES ('joined', ?, '媽媽', ?, ?, 1, ?)""",
        (ACCOUNT, NOW_TEXT, NOW_TEXT, NOW_TEXT),
    )


def answered(status: int, body: str) -> Callable[[Journey, Page], None]:
    def arrange(_journey: Journey, page: Page) -> None:
        page.route(
            "**/api/recipient/opt-in",
            lambda route: route.fulfill(status=status, body=body),
        )

    return arrange


@pytest.mark.parametrize(
    ("arrange", "text"),
    [
        pytest.param(not_on_the_recipient_list, NOT_ON_THE_LIST, id="not-on-list"),
        pytest.param(failed_csrf_check, PAGE_EXPIRED, id="page-expired"),
        pytest.param(lapsed_session, SESSION_EXPIRED, id="session-expired"),
    ],
)
def test_a_refusal_with_a_code_reads_that_codes_text(
    arrange: Callable[[Journey, Page], None], text: str
) -> None:
    refused_opt_in(arrange, text)


@pytest.mark.parametrize(
    ("arrange", "text"),
    [
        pytest.param(already_joined, ALREADY_JOINED, id="409"),
        pytest.param(answered(401, ""), INVITATION_EXPIRED, id="401-no-body"),
        pytest.param(
            answered(403, '{"detail": "Forbidden"}'), INVITATION_EXPIRED, id="403"
        ),
        pytest.param(
            answered(403, '{"error": {"code": "not_an_organizer"}}'),
            INVITATION_EXPIRED,
            id="403-other-code",
        ),
        pytest.param(answered(500, "<html>error</html>"), TRY_AGAIN, id="500"),
        pytest.param(answered(403, "null"), INVITATION_EXPIRED, id="403-null"),
    ],
)
def test_an_answer_without_one_of_those_codes_keeps_the_status_text(
    arrange: Callable[[Journey, Page], None], text: str
) -> None:
    refused_opt_in(arrange, text)
