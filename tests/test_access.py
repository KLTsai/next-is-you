"""The access module: who is asking, and may they do this (#258)."""

from __future__ import annotations

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, csrf, set_session
from local_d1 import LocalD1, LocalStore
from next_is_you.access import (
    AccessConfig,
    Action,
    ActorKind,
    Refusal,
    authorize,
    session_role,
)
from next_is_you.auth import issue_session
from next_is_you.identity import IdentityRepository
from worker import LineLoginSettings, create_app

NOW = 1_000
CAPTAIN = "line-captain"
ORGANIZER = "line-organizer"


def config(captain: str = "", ready: bool = True) -> AccessConfig:
    return AccessConfig(
        session_secret=SECRET,
        organizer_subjects=frozenset({ORGANIZER, CAPTAIN}),
        captain_subject=captain,
        login_ready=ready,
    )


def ask(
    action: Action,
    *,
    subject: str = ORGANIZER,
    kind: ActorKind = ActorKind.ORGANIZER,
    captain: str = "",
    csrf_ok: bool = True,
    csrf_required: bool = True,
    ready: bool = True,
    signed_in: bool = True,
    identity: IdentityRepository | None = None,
):
    session = issue_session(subject, session_role(kind), SECRET, now=NOW)
    return asyncio.run(
        authorize(
            action,
            config=config(captain, ready),
            session_cookie=session.value if signed_in else "",
            csrf_header=session.csrf_token if csrf_ok else "wrong",
            now=NOW,
            csrf=csrf_required,
            identity=identity,
        )
    )


def test_an_organizer_session_is_an_organizer_actor():
    decision = ask(Action.ORGANIZE)
    assert decision.allowed
    assert decision.actor.kind is ActorKind.ORGANIZER
    assert decision.actor.subject == ORGANIZER
    assert decision.actor.claims.role == "organizer"


def test_with_no_captain_secret_no_one_is_the_captain():
    decision = ask(Action.ORGANIZE, subject=CAPTAIN)
    assert decision.actor.kind is ActorKind.ORGANIZER


def test_the_captain_is_recognised_only_from_the_secret_and_stays_an_organizer():
    decision = ask(Action.ORGANIZE, subject=CAPTAIN, captain=CAPTAIN)
    assert decision.allowed
    assert decision.actor.kind is ActorKind.CAPTAIN
    assert decision.actor.is_organizer
    assert ask(Action.ORGANIZE, subject=ORGANIZER, captain=CAPTAIN).actor.kind is (
        ActorKind.ORGANIZER
    )


def test_the_captain_gets_every_refusal_an_organizer_gets():
    for kwargs, refusal in [
        ({"signed_in": False}, Refusal.SIGNED_OUT),
        ({"csrf_ok": False}, Refusal.CSRF_REJECTED),
        ({"ready": False}, Refusal.LOGIN_NOT_CONFIGURED),
    ]:
        organizer = ask(Action.ORGANIZE, **kwargs)
        captain = ask(Action.ORGANIZE, subject=CAPTAIN, captain=CAPTAIN, **kwargs)
        assert organizer.refusal is captain.refusal is refusal


def test_an_organizer_removed_from_the_list_is_refused():
    session = issue_session("line-former", "organizer", SECRET, now=NOW)
    decision = asyncio.run(
        authorize(
            Action.ORGANIZE,
            config=config(captain="line-former"),
            session_cookie=session.value,
            csrf_header=session.csrf_token,
            now=NOW,
            csrf=True,
        )
    )
    assert decision.refusal is Refusal.NOT_ALLOWED
    assert decision.actor is None


def test_a_recipient_is_not_an_organizer_and_an_organizer_is_not_a_recipient():
    assert (
        ask(Action.ORGANIZE, subject="line-r", kind=ActorKind.RECIPIENT).refusal
        is Refusal.NOT_ALLOWED
    )
    assert ask(Action.ACT_AS_RECIPIENT).refusal is Refusal.NOT_ALLOWED


def test_a_recipient_without_a_live_identity_store_is_unavailable():
    decision = ask(Action.ACT_AS_RECIPIENT, subject="line-r", kind=ActorKind.RECIPIENT)
    assert decision.refusal is Refusal.IDENTITY_UNAVAILABLE


def test_a_recipient_the_family_never_invited_is_refused():
    identity = IdentityRepository(LocalStore(LocalD1()))
    decision = ask(
        Action.ACT_AS_RECIPIENT,
        subject="line-stranger",
        kind=ActorKind.RECIPIENT,
        identity=identity,
    )
    assert decision.refusal is Refusal.NOT_AN_ACTIVE_RECIPIENT


def test_the_captain_comes_from_the_environment_secret_only():
    assert LineLoginSettings.from_mapping({}).captain_subject == ""
    assert (
        LineLoginSettings.from_mapping(
            {"CAPTAIN_LINE_ID": f" {CAPTAIN} "}
        ).captain_subject
        == CAPTAIN
    )


@pytest.mark.parametrize("captain", ["", CAPTAIN])
def test_a_route_answers_the_captain_as_it_answers_an_organizer(captain):
    app = create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {ORGANIZER, CAPTAIN},
            "captain_subject": captain,
        },
        identity_repository=IdentityRepository(LocalStore(LocalD1())),
        clock=lambda: NOW,
    )

    async def post(subject: str | None, headers: bool = True):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as browser:
            if subject:
                set_session(browser, subject, "organizer", now=NOW)
            return await browser.post(
                "/api/organizer/invitations",
                json={"member_label": "Mom"},
                headers=csrf(browser) if subject and headers else {},
            )

    organizer = asyncio.run(post(ORGANIZER))
    captain_answer = asyncio.run(post(CAPTAIN))
    assert organizer.status_code == captain_answer.status_code == 201
    assert asyncio.run(post(CAPTAIN, headers=False)).status_code == 403
    assert asyncio.run(post(None)).status_code == 401


def _logout_app(captain: str = ""):
    return create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {ORGANIZER, CAPTAIN},
            "captain_subject": captain,
        },
        identity_repository=IdentityRepository(LocalStore(LocalD1())),
        clock=lambda: NOW,
    )


def _logout(subject: str | None, role: str = "organizer", *, good_csrf: bool = True):
    async def run():
        async with AsyncClient(
            transport=ASGITransport(app=_logout_app(CAPTAIN)),
            base_url="https://family.example",
        ) as browser:
            headers = {}
            if subject:
                set_session(browser, subject, role, now=NOW)
                headers = csrf(browser) if good_csrf else {"x-csrf-token": "wrong"}
            return await browser.post("/auth/logout", headers=headers)

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("subject", "role", "good_csrf", "status"),
    [
        (None, "organizer", True, 403),
        (ORGANIZER, "organizer", False, 403),
        (ORGANIZER, "organizer", True, 204),
        (CAPTAIN, "organizer", True, 204),
        ("line-former", "organizer", True, 204),
        ("line-r", "recipient", True, 204),
    ],
)
def test_logout_ends_any_signed_session_and_refuses_the_rest_with_403(
    subject, role, good_csrf, status
):
    response = _logout(subject, role, good_csrf=good_csrf)
    assert response.status_code == status
    if status == 204:
        assert "max-age=0" in response.headers["set-cookie"].lower()
