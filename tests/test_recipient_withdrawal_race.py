"""A withdrawal stays withdrawn when the same person's opt-in lands mid-withdrawal (#239)."""

from __future__ import annotations

import hashlib

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, csrf, set_session
from local_d1 import LocalD1, LocalStore
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from send_gate_support import make_gate, seed, set_checked_in, tick
from worker import create_app


def _subject(recipient_id: str) -> str:
    return "U" + hashlib.sha256(recipient_id.encode()).hexdigest()[:32]


@pytest.mark.asyncio
async def test_opt_in_landing_right_after_the_withdraw_update_cannot_undo_it() -> None:
    database = LocalD1()
    store = LocalStore(database)
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    app = create_app(
        settings={
            "line_login_channel_id": "local-channel",
            "line_login_channel_secret": "local-channel-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
            "session_secret": SECRET,
            "organizer_subjects": {"line-organizer"},
        },
        identity_repository=IdentityRepository(store),
        visit_repository=VisitRepository(store),
        send_gate=gate,
        clock=lambda: 1_000,
    )

    async with (
        AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as withdrawing,
        AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as opting_in,
    ):
        set_session(withdrawing, "line-organizer", "organizer")
        set_session(opting_in, _subject("r1"), "recipient")

        async def opt_in_request() -> None:
            await opting_in.post("/api/recipient/opt-in", headers=csrf(opting_in))

        database.run_after("UPDATE recipients SET active = 0", opt_in_request)
        withdrawn = await withdrawing.post(
            "/api/organizer/recipients/r1/withdraw",
            headers=csrf(withdrawing),
            json={"confirmed_visit_ids": ["v1"]},
        )

    assert withdrawn.status_code == 200
    assert database.pending_interleavings == 1  # one batch: nothing could land inside
    assert await IdentityRepository(store).recipient_id(_subject("r1")) is None
    assert await VisitRepository(store).selected_recipient_ids("v1") == set()
    await tick(gate)
    assert (await gate.test_snapshot())["line_requests"] == []
