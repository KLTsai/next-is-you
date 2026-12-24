from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalStore
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from line_identity_support import (
    FakeFriendship,
    FakeOAuth,
    FakeSendGate,
    SECRET,
    csrf,
    run,
    set_session,
)
from worker import create_app

READY_SETTINGS = {
    "line_login_channel_id": "local-channel",
    "line_login_channel_secret": "local-channel-secret",
    "line_login_redirect_uri": "https://family.example/auth/line/callback",
    "session_secret": SECRET,
    "organizer_subjects": {"line-organizer"},
}
INTERNAL_DETAILS = (
    "detail",
    "Invitation",
    "LINE Login",
    "not configured",
    "unavailable",
    "authorized",
    "verified",
    "official account",
)


class FailingOAuth:
    async def verify_login(self, **_kwargs):
        raise RuntimeError("LINE said no")


def make_app(store, *, settings=READY_SETTINGS, oauth=None, friendship=None):
    visits = VisitRepository(store)
    return create_app(
        settings=settings,
        line_client=oauth or FakeOAuth(),
        friendship_client=friendship,
        identity_repository=IdentityRepository(store),
        visit_repository=visits,
        send_gate=FakeSendGate(visits),
        clock=lambda: 1_000,
    )


def client_for(app) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    )


async def new_invitation(store) -> str:
    invitation = await IdentityRepository(store).create_invitation(
        "line-organizer", "媽媽", datetime.fromtimestamp(1_000, timezone.utc)
    )
    return invitation.token


def state_of(start) -> str:
    return parse_qs(urlparse(start.headers["location"]).query)["state"][0]


def assert_plain_page(response, status: int, cause: str, next_step: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers.get("cache-control") == "no-store"
    text = response.text
    assert '<html lang="zh-Hant">' in text
    assert cause in text
    assert next_step in text
    assert "本服務非醫院官方服務" in text
    for leaked in INTERNAL_DETAILS:
        assert leaked not in text


def test_start_with_unusable_invitation_shows_plain_page():
    async def scenario():
        store = LocalStore()
        async with client_for(make_app(store)) as http:
            response = await http.get("/auth/line", params={"invite": "nope"})
        assert_plain_page(response, 410, "邀請連結已失效", "聯絡設定者重新發送邀請連結")

    run(scenario())


def test_start_with_invitation_while_sign_in_is_not_configured_shows_plain_page():
    async def scenario():
        store = LocalStore()
        async with client_for(make_app(store, settings={})) as http:
            response = await http.get("/auth/line", params={"invite": "any"})
        assert_plain_page(response, 503, "LINE 登入目前無法使用", "稍後再試")

    run(scenario())


def test_organizer_start_while_sign_in_is_not_configured_shows_plain_page():
    async def scenario():
        async with client_for(make_app(LocalStore(), settings={})) as http:
            response = await http.get("/auth/line")
        assert_plain_page(response, 503, "LINE 登入目前無法使用", "稍後再試")

    run(scenario())


def test_callback_while_sign_in_is_not_configured_shows_plain_page():
    async def scenario():
        async with client_for(make_app(LocalStore(), settings={})) as http:
            response = await http.get("/auth/line/callback")
        assert_plain_page(response, 503, "LINE 登入目前無法使用", "稍後再試")

    run(scenario())


def test_callback_without_a_matching_sign_in_shows_plain_page():
    async def scenario():
        async with client_for(make_app(LocalStore())) as http:
            response = await http.get(
                "/auth/line/callback", params={"code": "c", "state": "s"}
            )
        assert_plain_page(response, 401, "無法確認你的 LINE 登入", "重新開啟")

    run(scenario())


def test_callback_without_friendship_client_shows_plain_page():
    async def scenario():
        store = LocalStore()
        token = await new_invitation(store)
        async with client_for(make_app(store, friendship=None)) as http:
            start = await http.get("/auth/line", params={"invite": token})
            response = await http.get(
                "/auth/line/callback",
                params={"code": "c", "state": state_of(start)},
            )
        assert_plain_page(response, 503, "暫時無法確認", "稍後再開啟邀請連結")

    run(scenario())


@pytest.mark.parametrize(
    ("is_friend", "status", "cause", "next_step"),
    [
        (None, 503, "暫時無法確認", "稍後再開啟邀請連結"),
        (False, 409, "還沒有加入官方帳號", "加入官方帳號為好友後"),
    ],
)
def test_callback_with_missing_or_unverifiable_friendship_shows_plain_page(
    is_friend, status, cause, next_step
):
    async def scenario():
        store = LocalStore()
        token = await new_invitation(store)
        app = make_app(store, friendship=FakeFriendship(is_friend))
        async with client_for(app) as http:
            start = await http.get("/auth/line", params={"invite": token})
            response = await http.get(
                "/auth/line/callback",
                params={"code": "c", "state": state_of(start)},
            )
        assert_plain_page(response, status, cause, next_step)

    run(scenario())


def test_callback_for_an_invitation_used_in_the_meantime_shows_plain_page():
    async def scenario():
        store = LocalStore()
        token = await new_invitation(store)
        app = make_app(store, friendship=FakeFriendship(True))
        async with client_for(app) as first, client_for(app) as second:
            first_start = await first.get("/auth/line", params={"invite": token})
            second_start = await second.get("/auth/line", params={"invite": token})
            joined = await first.get(
                "/auth/line/callback",
                params={"code": "c", "state": state_of(first_start)},
            )
            response = await second.get(
                "/auth/line/callback",
                params={"code": "c", "state": state_of(second_start)},
            )
        assert joined.status_code == 303
        assert_plain_page(response, 410, "邀請連結已失效", "聯絡設定者重新發送邀請連結")

    run(scenario())


def test_failure_pages_clear_the_login_transaction_cookie():
    async def scenario():
        async with client_for(make_app(LocalStore(), oauth=FailingOAuth())) as http:
            start = await http.get("/auth/line")
            response = await http.get(
                "/auth/line/callback",
                params={"code": "c", "state": state_of(start)},
            )
        assert "Max-Age=0" in response.headers["set-cookie"]

    run(scenario())


def test_api_routes_keep_their_json_error_bodies():
    async def scenario():
        async with client_for(make_app(LocalStore())) as http:
            set_session(http, "line-organizer", "organizer")
            response = await http.post("/api/organizer/invitations", headers=csrf(http))
        assert response.status_code == 400
        assert response.headers["content-type"].startswith("application/json")
        assert response.json() == {"error": {"code": "invalid_request"}}

    run(scenario())


NOT_FINISHED = "登入沒有完成，請再試一次。"
LINE_UNAVAILABLE = "LINE 登入目前無法使用，請稍後再試。"
WRONG_ACCOUNT = "這個 LINE 帳號不是設定者。請換一個帳號登入，或聯絡服務負責人。"


def retry_link_of(response) -> str:
    link = re.search(r'<a [^>]*href="([^"]+)"[^>]*>重新登入</a>', response.text)
    assert link, "no 重新登入 link"
    return unescape(link[1])


@pytest.mark.parametrize(
    ("app_options", "callback", "status", "text", "retry"),
    [
        pytest.param(
            {},
            {"error": "access_denied"},
            401,
            NOT_FINISHED,
            "/auth/line",
            id="cancelled",
        ),
        pytest.param(
            {"oauth": FailingOAuth()},
            {"code": "c"},
            401,
            NOT_FINISHED,
            "/auth/line",
            id="not-verified",
        ),
        pytest.param(
            {"oauth": FakeOAuth("line-someone-else")},
            {"code": "c"},
            403,
            WRONG_ACCOUNT,
            "/auth/line?switch=1",
            id="another-account",
        ),
    ],
)
@pytest.mark.parametrize("panel", [False, True])
def test_a_failed_organizer_sign_in_says_what_happened_and_offers_a_retry(
    app_options, callback, status, text, retry, panel
):
    async def scenario():
        async with client_for(make_app(LocalStore(), **app_options)) as http:
            params = {"panel": "paused-service"} if panel else {}
            start = await http.get("/auth/line", params=params)
            response = await http.get(
                "/auth/line/callback", params={**callback, "state": state_of(start)}
            )
        assert response.status_code == status
        assert text in response.text
        assert "邀請連結" not in response.text
        kept = "panel=paused-service"
        expected = retry
        if panel:
            expected += ("&" if "?" in retry else "?") + kept
        assert retry_link_of(response) == expected

    run(scenario())


@pytest.mark.parametrize("path", ["/auth/line", "/auth/line/callback"])
def test_an_organizer_sign_in_that_is_unavailable_offers_a_retry(path):
    async def scenario():
        async with client_for(make_app(LocalStore())) as http:
            start = await http.get("/auth/line")
        settings = {**READY_SETTINGS, "line_login_channel_secret": ""}
        async with client_for(make_app(LocalStore(), settings=settings)) as broken:
            broken.cookies.update(http.cookies)
            response = await broken.get(
                path, params={"code": "c", "state": state_of(start)}
            )
        assert response.status_code == 503
        assert LINE_UNAVAILABLE in response.text
        assert retry_link_of(response) == "/auth/line"

    run(scenario())


def test_the_retry_after_another_account_asks_line_to_show_its_sign_in_screen():
    async def scenario():
        async with client_for(make_app(LocalStore())) as http:
            plain = await http.get("/auth/line")
            switch = await http.get("/auth/line", params={"switch": "1"})
        assert "prompt" not in parse_qs(urlparse(plain.headers["location"]).query)
        query = parse_qs(urlparse(switch.headers["location"]).query)
        assert query["prompt"] == ["login"]

    run(scenario())


@pytest.mark.parametrize(
    "callback", [{"error": "access_denied"}, {"code": "c"}], ids=["cancel", "reject"]
)
def test_a_failed_invitation_sign_in_still_points_back_to_the_invitation(callback):
    async def scenario():
        store = LocalStore()
        token = await new_invitation(store)
        async with client_for(make_app(store, oauth=FailingOAuth())) as http:
            start = await http.get("/auth/line", params={"invite": token})
            response = await http.get(
                "/auth/line/callback", params={**callback, "state": state_of(start)}
            )
        assert_plain_page(response, 401, "無法確認你的 LINE 登入", "重新開啟邀請連結")
        assert "重新登入" not in response.text

    run(scenario())
