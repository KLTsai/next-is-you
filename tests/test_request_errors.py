"""Every access refusal answers a request-error code of its own (#428).

Fixture/mock evidence: the real Worker app over an in-memory store, no network.
The organizer page tells a lapsed sign-in, an account that is not an organizer
and an expired page apart by these codes.
"""

from __future__ import annotations

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, csrf, set_session
from local_d1 import LocalD1, LocalStore
from next_is_you.identity import IdentityRepository
from worker import create_app

ORGANIZER = "line-organizer"
READY = {
    "line_login_channel_id": "local-channel",
    "line_login_channel_secret": "local-channel-secret",
    "line_login_redirect_uri": "https://family.example/auth/line/callback",
    "session_secret": SECRET,
    "organizer_subjects": {ORGANIZER},
}
ORGANIZER_READ = ("GET", "/api/organizer/recipients")
ORGANIZER_WRITE = ("POST", "/api/organizer/invitations")
RECIPIENT_WRITE = ("POST", "/api/recipient/withdraw")


async def answer(
    route: tuple[str, str],
    *,
    settings=READY,
    subject: str | None = None,
    role: str = "organizer",
    csrf_header: str | None = "good",
    identity: bool = True,
):
    app = create_app(
        settings=settings,
        identity_repository=(
            IdentityRepository(LocalStore(LocalD1())) if identity else None
        ),
        clock=lambda: 1_000,
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    ) as browser:
        headers = {}
        if subject:
            set_session(browser, subject, role)
            if csrf_header == "good":
                headers = csrf(browser)
            elif csrf_header:
                headers = {"x-csrf-token": csrf_header}
        return await browser.request(*route, headers=headers)


def body(response):
    """The JSON the answer carries, or None for a bare status."""
    return response.json() if response.content else None


CASES = {
    "login_not_configured": (503, ORGANIZER_READ, {"settings": {}}),
    "session_expired": (401, ORGANIZER_READ, {}),
    "not_an_organizer": (403, ORGANIZER_WRITE, {"subject": "line-former"}),
    "page_expired": (
        403,
        ORGANIZER_WRITE,
        {"subject": ORGANIZER, "csrf_header": "stale"},
    ),
    "not_an_active_recipient": (
        403,
        RECIPIENT_WRITE,
        {"subject": "line-stranger", "role": "recipient"},
    ),
    "service_unavailable": (
        503,
        RECIPIENT_WRITE,
        {"subject": "line-stranger", "role": "recipient", "identity": False},
    ),
}


@pytest.mark.parametrize("code", CASES)
def test_each_access_refusal_answers_its_request_error_code_and_status(code):
    status, route, arguments = CASES[code]
    response = asyncio.run(answer(route, **arguments))
    assert response.status_code == status
    assert body(response) == {"error": {"code": code}}


def test_the_three_403_causes_answer_three_different_codes():
    codes = {
        body(asyncio.run(answer(CASES[code][1], **CASES[code][2])))["error"]["code"]
        for code in ("not_an_organizer", "page_expired", "not_an_active_recipient")
    }
    assert codes == {"not_an_organizer", "page_expired", "not_an_active_recipient"}


def test_a_failed_csrf_check_on_logout_answers_page_expired():
    response = asyncio.run(
        answer(
            ("POST", "/auth/logout"),
            subject=ORGANIZER,
            csrf_header="stale",
        )
    )
    assert response.status_code == 403
    assert body(response) == {"error": {"code": "page_expired"}}
