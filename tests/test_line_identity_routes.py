from __future__ import annotations

from dataclasses import fields
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalStore
from next_is_you.identity import IdentityRepository
from next_is_you.line_login import VerifiedLineIdentity
from next_is_you.persistence import VisitRepository
from worker import create_app
from line_identity_support import (
    FakeFriendship,
    FakeOAuth,
    FakeSendGate,
    SECRET,
    csrf,
    run,
    set_session,
)


def make_app(store: LocalStore, friendship: FakeFriendship):
    visit_repository = VisitRepository(store)
    return create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {"line-organizer", "line-captain"},
            "captain_subject": "line-captain",
        },
        line_client=FakeOAuth(),
        friendship_client=friendship,
        identity_repository=IdentityRepository(store),
        visit_repository=visit_repository,
        send_gate=FakeSendGate(visit_repository),
        clock=lambda: 1_000,
    )


def test_invitation_enrollment_checks_friendship_then_requires_explicit_consent():
    async def scenario():
        store = LocalStore()
        friendship = FakeFriendship(True)
        identity_repo = IdentityRepository(store)
        invite = await identity_repo.create_invitation(
            "line-organizer", "媽媽", datetime.fromtimestamp(1_000, timezone.utc)
        )
        app = make_app(store, friendship)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as http:
            start = await http.get("/auth/line", params={"invite": invite.token})
            params = parse_qs(urlparse(start.headers["location"]).query)
            assert params["scope"] == ["openid profile"]
            callback = await http.get(
                "/auth/line/callback",
                params={"code": "local-code", "state": params["state"][0]},
            )
            row = store.connection.execute(
                "SELECT * FROM recipients WHERE line_subject = 'line-recipient'"
            ).fetchone()
            assert callback.status_code == 303
            assert callback.headers["location"] == "/recipient/consent"
            assert friendship.tokens == ["transient-user-token"]
            assert row["active"] == 0
            assert row["display_name"] == "媽媽"
            assert row["consented_at"] is None
            assert row["friendship_checked_at"] is not None
            assert "transient-user-token" not in repr(dict(row))
            saved_invite = store.connection.execute(
                "SELECT token_hash FROM invitations"
            ).fetchone()[0]
            assert saved_invite == invite_hash(invite.token)
            assert saved_invite != invite.token
            reused = await http.get("/auth/line", params={"invite": invite.token})
            assert reused.status_code == 410

            opt_in = await http.post("/api/recipient/opt-in", headers=csrf(http))
            assert opt_in.status_code == 204
            opted_in = store.connection.execute(
                "SELECT active, consented_at FROM recipients WHERE line_subject = 'line-recipient'"
            ).fetchone()
            assert opted_in["active"] == 1
            assert opted_in["consented_at"] is not None

            denied = await http.post("/api/organizer/invitations", headers=csrf(http))
            assert denied.status_code == 403

        assert "transient-user-token" not in repr(
            store.connection.execute("SELECT * FROM recipients").fetchone()
        )

    run(scenario())


def test_failed_or_unknown_friendship_check_does_not_consume_invitation():
    async def scenario():
        for status in (False, None):
            store = LocalStore()
            identity_repo = IdentityRepository(store)
            invitation = await identity_repo.create_invitation(
                "line-organizer",
                "",
                datetime.fromtimestamp(1_000, timezone.utc),
            )
            friendship = FakeFriendship(status)
            app = make_app(store, friendship)
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="https://family.example"
            ) as http:
                start = await http.get(
                    "/auth/line", params={"invite": invitation.token}
                )
                state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
                callback = await http.get(
                    "/auth/line/callback", params={"code": "local-code", "state": state}
                )

            assert callback.status_code == (409 if status is False else 503)
            row = store.connection.execute(
                "SELECT used_at FROM invitations WHERE token_hash = ?",
                (invite_hash(invitation.token),),
            ).fetchone()
            assert row["used_at"] is None
            assert (
                store.connection.execute("SELECT COUNT(*) FROM recipients").fetchone()[
                    0
                ]
                == 0
            )

    run(scenario())


def test_only_the_organizer_flow_offers_the_official_account_as_a_friend():
    async def scenario():
        store = LocalStore()
        friendship = FakeFriendship(True)
        identity_repo = IdentityRepository(store)
        invite = await identity_repo.create_invitation(
            "line-organizer", "媽媽", datetime.fromtimestamp(1_000, timezone.utc)
        )
        app = make_app(store, friendship)
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as http:
            recipient_start = await http.get(
                "/auth/line", params={"invite": invite.token}
            )
            recipient_params = parse_qs(
                urlparse(recipient_start.headers["location"]).query
            )
            assert recipient_params["scope"] == ["openid profile"]

            organizer_start = await http.get("/auth/line")
            organizer_params = parse_qs(
                urlparse(organizer_start.headers["location"]).query
            )
            assert organizer_params["scope"] == ["openid profile"]
            assert organizer_params["bot_prompt"] == ["normal"]
            assert "bot_prompt" not in recipient_params

        assert not hasattr(VerifiedLineIdentity, "display_name")
        assert not hasattr(VerifiedLineIdentity, "picture_url")
        assert {f.name for f in fields(VerifiedLineIdentity)} == {
            "subject",
            "user_access_token",
        }

    run(scenario())


DRAFT_BODY = {
    "hospital": "ntuh-main",
    "date": "2026-09-28",
    "department_code": "MED",
    "clinic_code": "01/MED-A/OPD",
    "session": "morning",
    "patient_number": 45,
}


async def recipient_ids_per_visit(store: LocalStore) -> list[str]:
    """The recipient id on each (visit, recipient) row of the organizer's list."""
    return [
        row["recipient_id"] for row in await VisitRepository(store).organizer_visits()
    ]


def test_server_side_roles_and_selection_require_active_enrollment_and_consent():
    async def scenario():
        store = LocalStore()
        friendship = FakeFriendship(True)
        app = make_app(store, friendship)
        identity_repo = IdentityRepository(store)
        invitation = await identity_repo.create_invitation(
            "line-organizer", "Family", datetime.fromtimestamp(900, timezone.utc)
        )
        await identity_repo.recipients.accept_invitation(
            token_hash=invite_hash(invitation.token),
            line_subject="line-recipient",
            now=datetime.fromtimestamp(900, timezone.utc),
            friendship_checked_at=datetime.fromtimestamp(900, timezone.utc),
        )
        recipient_id = await identity_repo.recipient_id("line-recipient")
        assert recipient_id
        body = DRAFT_BODY | {"recipient_ids": [recipient_id]}

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as recipient:
            set_session(recipient, "line-recipient", "recipient")
            forbidden = await recipient.post(
                "/api/organizer/visits", json=body, headers=csrf(recipient)
            )
            assert forbidden.status_code == 403

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as organizer:
            set_session(organizer, "line-organizer", "organizer")
            not_yet_eligible = await organizer.post(
                "/api/organizer/visits", json=body, headers=csrf(organizer)
            )
            assert not_yet_eligible.status_code == 409
            assert not_yet_eligible.json() == {
                "error": {"code": "ineligible_recipients"}
            }
            assert await recipient_ids_per_visit(store) == []

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as recipient:
            set_session(recipient, "line-recipient", "recipient")
            opted_in = await recipient.post(
                "/api/recipient/opt-in", headers=csrf(recipient)
            )
            assert opted_in.status_code == 204

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as organizer:
            set_session(organizer, "line-organizer", "organizer")
            selected = await organizer.post(
                "/api/organizer/visits", json=body, headers=csrf(organizer)
            )
            assert selected.status_code == 201
            assert friendship.tokens == []
            assert await recipient_ids_per_visit(store) == [recipient_id]

    run(scenario())


def test_organizer_allowlist_and_csrf_are_rechecked_for_each_mutation():
    async def scenario():
        store = LocalStore()
        app = make_app(store, FakeFriendship())
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as client:
            set_session(client, "not-allowlisted", "organizer")
            denied = await client.post(
                "/api/organizer/invitations", headers=csrf(client)
            )
            assert denied.status_code == 403

            set_session(client, "line-organizer", "organizer")
            missing_csrf = await client.post("/api/organizer/invitations")
            assert missing_csrf.status_code == 403
            empty_body = await client.post(
                "/api/organizer/invitations", headers=csrf(client)
            )
            malformed_body = await client.post(
                "/api/organizer/invitations", headers=csrf(client), content=b"{"
            )
            assert empty_body.status_code == 400
            assert malformed_body.status_code == 400
            created = await client.post(
                "/api/organizer/invitations",
                headers=csrf(client),
                json={"member_label": "爸爸"},
            )

        assert created.status_code == 201
        assert (
            store.connection.execute("SELECT member_label FROM invitations").fetchone()[
                0
            ]
            == "爸爸"
        )
        assert created.json()["invitation_url"].startswith(
            "https://family.example/auth/line?invite="
        )
        assert (
            store.connection.execute("SELECT COUNT(*) FROM invitations").fetchone()[0]
            == 1
        )

    run(scenario())


def test_scheduler_recovery_controls_require_organizer_csrf_and_explicit_resume():
    async def scenario():
        store = LocalStore()
        app = make_app(store, FakeFriendship())
        gate = app.state.send_gate
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as client:
            set_session(client, "line-captain", "organizer")

            denied = await client.post("/api/organizer/scheduler/recovery-hold")
            assert denied.status_code == 403
            assert gate.held is False

            held = await client.post(
                "/api/organizer/scheduler/recovery-hold", headers=csrf(client)
            )
            assert held.status_code == 204
            assert gate.held is True

            missing_confirmation = await client.post(
                "/api/organizer/scheduler/resume", headers=csrf(client), json={}
            )
            assert missing_confirmation.status_code == 400
            assert gate.held is True

            wrong_csrf = await client.post(
                "/api/organizer/scheduler/resume",
                headers={"x-csrf-token": "wrong"},
                json={"reconciled": True},
            )
            assert wrong_csrf.status_code == 403
            assert gate.held is True

            resumed = await client.post(
                "/api/organizer/scheduler/resume",
                headers=csrf(client),
                json={"reconciled": True},
            )
            assert resumed.status_code == 204
            assert gate.held is False

            already_running = await client.post(
                "/api/organizer/scheduler/resume",
                headers=csrf(client),
                json={"reconciled": True},
            )
            assert already_running.status_code == 409

    run(scenario())


def test_withdrawal_revokes_recipient_session_authority():
    async def scenario():
        store = LocalStore()
        app = make_app(store, FakeFriendship())
        identity_repo = IdentityRepository(store)
        invitation = await identity_repo.create_invitation(
            "line-organizer", "Family", datetime.fromtimestamp(900, timezone.utc)
        )
        await identity_repo.recipients.accept_invitation(
            token_hash=invite_hash(invitation.token),
            line_subject="line-recipient",
            now=datetime.fromtimestamp(900, timezone.utc),
            friendship_checked_at=datetime.fromtimestamp(900, timezone.utc),
        )
        await identity_repo.recipients.opt_in(
            "line-recipient", datetime.fromtimestamp(1_000, timezone.utc)
        )

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as client:
            set_session(client, "line-organizer", "organizer")
            roster = await client.get("/api/organizer/recipients")
            [family] = roster.json()["recipients"]
            withdrawn = await client.post(
                f"/api/organizer/recipients/{family['id']}/withdraw",
                headers=csrf(client),
            )
            set_session(client, "line-recipient", "recipient")
            denied = await client.post("/api/recipient/opt-in", headers=csrf(client))

        assert withdrawn.status_code == 200
        assert denied.status_code == 403
        assert (
            store.connection.execute("SELECT COUNT(*) FROM recipients").fetchone()[0]
            == 0
        )

    run(scenario())


def test_organizer_can_withdraw_recipient_from_roster_and_block_future_sends():
    async def scenario():
        store = LocalStore()
        app = make_app(store, FakeFriendship())
        identity_repo = IdentityRepository(store)
        invitation = await identity_repo.create_invitation(
            "line-organizer", "Family", datetime.fromtimestamp(900, timezone.utc)
        )
        await identity_repo.recipients.accept_invitation(
            token_hash=invite_hash(invitation.token),
            line_subject="line-recipient",
            now=datetime.fromtimestamp(900, timezone.utc),
            friendship_checked_at=datetime.fromtimestamp(900, timezone.utc),
        )
        await identity_repo.recipients.opt_in(
            "line-recipient", datetime.fromtimestamp(1_000, timezone.utc)
        )
        recipient_id = await identity_repo.recipient_id("line-recipient")
        assert recipient_id
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as client:
            set_session(client, "not-allowlisted", "organizer")
            denied = await client.post(
                f"/api/organizer/recipients/{recipient_id}/withdraw",
                headers=csrf(client),
            )
            assert denied.status_code == 403

            set_session(client, "line-organizer", "organizer")
            missing_csrf = await client.post(
                f"/api/organizer/recipients/{recipient_id}/withdraw"
            )
            assert missing_csrf.status_code == 403

            withdrawn = await client.post(
                f"/api/organizer/recipients/{recipient_id}/withdraw",
                headers=csrf(client),
            )
            assert withdrawn.status_code == 200

            already_withdrawn = await client.post(
                f"/api/organizer/recipients/{recipient_id}/withdraw",
                headers=csrf(client),
            )
            assert already_withdrawn.status_code == 200

            roster = await client.get("/api/organizer/recipients")
            assert roster.json()["recipients"] == []

            blocked = await client.post(
                "/api/organizer/visits",
                json=DRAFT_BODY | {"recipient_ids": [recipient_id]},
                headers=csrf(client),
            )
            assert blocked.status_code == 409
            assert blocked.json() == {"error": {"code": "ineligible_recipients"}}

        assert (
            store.connection.execute("SELECT COUNT(*) FROM recipients").fetchone()[0]
            == 0
        )

    run(scenario())


def invite_hash(token: str) -> str:
    from next_is_you.identity import hash_invitation

    return hash_invitation(token)


def organizer_login_lands_on(start_url: str) -> str:
    """Sign the organizer in from this `/auth/line` URL; where the return leads."""

    async def scenario():
        app = make_app(LocalStore(), FakeFriendship(True))
        app.state.line_oauth_client = FakeOAuth("line-organizer")
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as http:
            start = await http.get(start_url)
            authorize = urlparse(start.headers["location"])
            parameters = parse_qs(authorize.query)
            # The request never picks LINE's redirect either.
            assert authorize.netloc == "access.line.me"
            assert parameters["redirect_uri"] == [
                "https://family.example/auth/line/callback"
            ]
            callback = await http.get(
                "/auth/line/callback",
                params={"code": "local-code", "state": parameters["state"][0]},
            )
            assert callback.status_code == 303
            return callback.headers["location"]

    return run(scenario())


def test_an_organizer_sign_in_keeps_the_panel_parameter():
    assert (
        organizer_login_lands_on("/auth/line?panel=paused-service")
        == "/?panel=paused-service"
    )


@pytest.mark.parametrize(
    "start_url",
    [
        "/auth/line",
        # Another target in the panel parameter itself.
        "/auth/line?panel=https://other.example/",
        "/auth/line?panel=//other.example",
        "/auth/line?panel=%2F%2Fother.example",
        "/auth/line?panel=%252F%252Fother.example",
        "/auth/line?panel=%5C%5Cother.example",
        "/auth/line?panel=/recipient/consent",
        "/auth/line?panel=paused-service%26next%3D//other.example",
        "/auth/line?panel=paused-service%0d%0aLocation:%20//other.example",
        "/auth/line?panel=PAUSED-SERVICE",
        "/auth/line?panel=",
        # Return targets under other names are not read at all.
        "/auth/line?next=https://other.example/",
        "/auth/line?return_to=//other.example",
        "/auth/line?redirect=%2F%2Fother.example",
        "/auth/line?redirect_uri=https://other.example/auth/line/callback",
    ],
)
def test_any_other_return_target_lands_on_the_plain_organizer_page(start_url):
    assert organizer_login_lands_on(start_url) == "/"


def test_the_callback_takes_no_return_target_of_its_own():
    async def scenario():
        app = make_app(LocalStore(), FakeFriendship(True))
        app.state.line_oauth_client = FakeOAuth("line-organizer")
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as http:
            start = await http.get("/auth/line")
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
            callback = await http.get(
                "/auth/line/callback",
                params={
                    "code": "local-code",
                    "state": state,
                    "panel": "paused-service",
                    "next": "//other.example",
                },
            )
            assert callback.headers["location"] == "/"

    run(scenario())
