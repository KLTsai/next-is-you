"""An organizer's sign-in never changes the send record outside the send gate (#434)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, FakeFriendship, FakeOAuth
from local_d1 import LocalD1
from next_is_you.identity import IdentityRepository
from next_is_you.organizer_recipient import record_organizer_sign_in
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import make_gate, seed, set_checked_in, tick
from worker import create_app

ORGANIZER = "line-organizer"
NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)


async def _gate_with_organizer_recipient(state: str):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    database.connection.execute(
        "UPDATE recipients SET line_subject = ?, is_organizer = 1 WHERE id = 'r1'",
        (ORGANIZER,),
    )
    if state != "active":
        database.connection.execute(
            """UPDATE visits SET state = 'ended', end_reason = 'organizer_stopped',
            ended_at = '2026-09-27T12:59:00Z', delete_after = '2026-09-29T12:59:00Z'
            WHERE id = 'v1'"""
        )
    # The setup edits above are the test's own: reconcile so the gate saves them.
    assert await gate.hold_for_reconciliation()
    assert await gate.resume_after_reconciliation(True)
    await tick(gate)
    assert await gate.send_interruption_rpc() == ""
    return database, gate


def _checked_at(database: LocalD1):
    return database.connection.execute(
        "SELECT friendship_checked_at FROM recipients WHERE line_subject = ?",
        (ORGANIZER,),
    ).fetchone()[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["active", "ended"])
async def test_signing_in_again_does_not_interrupt_sending(state: str) -> None:
    database, gate = await _gate_with_organizer_recipient(state)

    checks = ((True, True), (None, True), (False, False), (None, False), (True, True))
    for step, (result, verified) in enumerate(checks, start=1):
        await record_organizer_sign_in(
            gate,
            FakeFriendship(result),
            line_subject=ORGANIZER,
            user_access_token="t",
            now=NOW + timedelta(minutes=step),
        )
        await tick(gate, (NOW + timedelta(minutes=step, seconds=30)).isoformat())

        assert await gate.send_interruption_rpc() == ""
        assert (_checked_at(database) is not None) is verified


@pytest.mark.asyncio
async def test_a_failed_gate_call_still_completes_and_logs_without_the_identity(
    capsys,
) -> None:
    class Failing:
        async def organizer_signed_in(self, *_args) -> None:
            raise RuntimeError(f"{ORGANIZER} transient-token")

    friend = await record_organizer_sign_in(
        Failing(),
        FakeFriendship(True),
        line_subject=ORGANIZER,
        user_access_token="transient-token",
        now=NOW,
    )

    out = capsys.readouterr().out
    assert friend is True
    assert json.loads(out)["reason"] == "record_failed"
    assert ORGANIZER not in out and "transient" not in out


@pytest.mark.asyncio
async def test_the_login_callback_records_the_sign_in_through_the_real_gate() -> None:
    database, gate = await _gate_with_organizer_recipient("active")
    database.connection.execute(
        "UPDATE recipients SET friendship_checked_at = NULL WHERE line_subject = ?",
        (ORGANIZER,),
    )
    assert await gate.hold_for_reconciliation()
    assert await gate.resume_after_reconciliation(True)
    store = CloudflareD1Store(database)
    app = create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {ORGANIZER},
        },
        line_client=FakeOAuth(ORGANIZER),
        friendship_client=FakeFriendship(True),
        identity_repository=IdentityRepository(store),
        visit_repository=VisitRepository(store),
        send_gate=gate,
        clock=lambda: int(NOW.timestamp()),
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    ) as http:
        start = await http.get("/auth/line")
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        callback = await http.get(
            "/auth/line/callback", params={"code": "local-code", "state": state}
        )
    await tick(gate, (NOW + timedelta(minutes=1)).isoformat())

    assert callback.status_code == 303
    assert _checked_at(database) is not None
    assert await gate.send_interruption_rpc() == ""
