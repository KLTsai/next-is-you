"""Every organizer is also a recipient, from their own sign-in (#257)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import hashlib
import json
from datetime import datetime, timezone

from httpx import ASGITransport, AsyncClient

from line_identity_support import (
    FakeOAuth,
    FakeFriendship,
    FakeSendGate,
    SECRET,
    csrf,
    run,
)
from local_d1 import LocalD1, LocalStore
from next_is_you.identity import IdentityRepository
from next_is_you.recipient_lifecycle import FriendshipCheck
from next_is_you.organizer_recipient import record_organizer_sign_in
from next_is_you.persistence import VisitRepository
from send_gate_support import make_gate, seed, set_checked_in, tick
from worker import create_app

NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)

ORGANIZER = "line-organizer"


def _app(store: LocalStore, friendship: FakeFriendship, subject: str = ORGANIZER):
    visits = VisitRepository(store)
    return create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {ORGANIZER},
        },
        line_client=FakeOAuth(subject),
        friendship_client=friendship,
        identity_repository=IdentityRepository(store),
        visit_repository=visits,
        send_gate=FakeSendGate(visits),
        clock=lambda: 1_000,
    )


async def _sign_in(http: AsyncClient):
    start = await http.get("/auth/line")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    return await http.get(
        "/auth/line/callback", params={"code": "local-code", "state": state}
    )


def _rows(store: LocalStore):
    return store.connection.execute(
        "SELECT * FROM recipients WHERE line_subject = ?", (ORGANIZER,)
    ).fetchall()


def test_organizer_sign_in_creates_then_updates_the_recipient_record():
    async def scenario():
        store = LocalStore()
        friendship = FakeFriendship(True)
        async with AsyncClient(
            transport=ASGITransport(app=_app(store, friendship)),
            base_url="https://family.example",
        ) as http:
            first = await _sign_in(http)
            assert first.status_code == 303
            (row,) = _rows(store)
            assert (row["active"], row["is_organizer"]) == (1, 1)
            assert row["consented_at"] and row["friendship_checked_at"]
            assert friendship.tokens == ["transient-user-token"]

            friendship.result = False
            assert (await _sign_in(http)).status_code == 303
            (row,) = _rows(store)
            assert row["friendship_checked_at"] is None

            friendship.result = True
            await _sign_in(http)
            (row,) = _rows(store)
            assert row["friendship_checked_at"] is not None

    run(scenario())


def test_organizer_still_signs_in_when_the_friendship_check_fails():
    async def scenario():
        for result in (False, None):
            store = LocalStore()
            async with AsyncClient(
                transport=ASGITransport(app=_app(store, FakeFriendship(result))),
                base_url="https://family.example",
            ) as http:
                response = await _sign_in(http)
                assert response.status_code == 303
                assert response.headers["location"] == "/"
                (row,) = _rows(store)
                assert row["friendship_checked_at"] is None
                assert not await IdentityRepository(store).recipient_is_active(
                    ORGANIZER
                )

    run(scenario())


def test_an_unverified_friendship_is_logged_without_the_line_id(capsys):
    class Raising:
        async def check_friendship(self, _token: str):
            raise RuntimeError("secret detail")

    async def scenario():
        for friendship, reason in (
            (Raising(), "check_failed"),
            (FakeFriendship(None), "check_inconclusive"),
            (None, "no_friendship_client"),
        ):
            store = LocalStore()
            capsys.readouterr()
            friend = await record_organizer_sign_in(
                FakeSendGate(VisitRepository(store)),
                friendship,  # type: ignore[arg-type]
                line_subject=ORGANIZER,
                user_access_token="transient-user-token",
                now=NOW,
            )
            assert friend is False
            out = capsys.readouterr().out
            assert json.loads(out)["reason"] == reason
            assert ORGANIZER not in out and "transient" not in out
            assert "secret detail" not in out

    run(scenario())


def test_a_friend_is_not_logged(capsys):
    async def scenario():
        friend = await record_organizer_sign_in(
            FakeSendGate(VisitRepository(LocalStore())),
            FakeFriendship(True),
            line_subject=ORGANIZER,
            user_access_token="t",
            now=NOW,
        )
        assert friend is True
        assert capsys.readouterr().out == ""

    run(scenario())


def test_organizer_still_signs_in_when_the_friendship_check_raises():
    class Raising:
        async def check_friendship(self, _token: str):
            raise RuntimeError("LINE is down")

    async def scenario():
        store = LocalStore()
        async with AsyncClient(
            transport=ASGITransport(app=_app(store, Raising())),  # type: ignore[arg-type]
            base_url="https://family.example",
        ) as http:
            assert (await _sign_in(http)).status_code == 303
            (row,) = _rows(store)
            assert row["friendship_checked_at"] is None

    run(scenario())


def test_an_account_not_on_the_organizer_list_gets_no_recipient_record():
    async def scenario():
        store = LocalStore()
        async with AsyncClient(
            transport=ASGITransport(
                app=_app(store, FakeFriendship(True), subject="stranger")
            ),
            base_url="https://family.example",
        ) as http:
            assert (await _sign_in(http)).status_code != 303
        assert store.connection.execute("SELECT * FROM recipients").fetchall() == []

    run(scenario())


def test_signing_in_adds_the_organizer_to_no_visit():
    async def scenario():
        store = LocalStore()
        async with AsyncClient(
            transport=ASGITransport(app=_app(store, FakeFriendship(True))),
            base_url="https://family.example",
        ) as http:
            await _sign_in(http)
        assert (
            store.connection.execute("SELECT * FROM visit_recipients").fetchall() == []
        )

    run(scenario())


def test_the_roster_marks_the_organizer_by_role_and_a_namesake_is_a_family_member():
    async def scenario():
        store = LocalStore()
        store.connection.execute(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at)
            VALUES ('fam', 'line-family', '設定者', '2026-09-27T09:00:00Z',
            '2026-09-27T09:00:00Z', 1, '2026-09-27T09:00:00Z')"""
        )
        async with AsyncClient(
            transport=ASGITransport(app=_app(store, FakeFriendship(True))),
            base_url="https://family.example",
        ) as http:
            await _sign_in(http)
            roster = (await http.get("/api/organizer/recipients")).json()["recipients"]
        by_name = {row["display_name"]: row for row in roster}
        assert by_name[""]["is_organizer"] is True
        assert by_name["設定者"]["is_organizer"] is False

    run(scenario())


def test_an_organizer_removing_themselves_stays_off_after_signing_in_again():
    async def scenario():
        store = LocalStore()
        async with AsyncClient(
            transport=ASGITransport(app=_app(store, FakeFriendship(True))),
            base_url="https://family.example",
        ) as http:
            await _sign_in(http)
            (row,) = _rows(store)
            removed = await http.post(
                f"/api/organizer/recipients/{row['id']}/withdraw", headers=csrf(http)
            )
            assert removed.status_code == 204
            assert _rows(store) == []
            # Already off the list is done too, not an error.
            again = await http.post(
                f"/api/organizer/recipients/{row['id']}/withdraw", headers=csrf(http)
            )
            assert again.status_code == 204

            assert (await _sign_in(http)).status_code == 303
            assert _rows(store) == []
            roster = (await http.get("/api/organizer/recipients")).json()["recipients"]
            assert roster == []

    run(scenario())


def test_a_reminder_goes_only_to_the_recipients_added_to_the_visit():
    async def scenario():
        database = LocalD1()
        gate = make_gate(database)
        await seed(gate)
        await set_checked_in(gate, 12)
        await IdentityRepository(LocalStore(database)).recipients.organizer_signed_in(
            ORGANIZER, NOW, FriendshipCheck.FRIEND
        )
        assert await IdentityRepository(LocalStore(database)).recipient_is_active(
            ORGANIZER
        )

        await tick(gate)

        requests = (await gate.test_snapshot())["line_requests"]
        assert len(requests) == 1
        # The seeded visit's recipient is the only one pushed to.
        to = "U" + hashlib.sha256(b"r1").hexdigest()[:32]
        assert json.loads(requests[0]["body"])["to"] == to

    run(scenario())
