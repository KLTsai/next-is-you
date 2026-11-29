"""A withdrawal stays withdrawn when the same person's opt-in lands mid-withdrawal (#239)."""

from __future__ import annotations

import hashlib

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, csrf, set_session
from local_d1 import LocalD1, LocalStore
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from send_gate_support import make_gate, seed, tick
from worker import create_app


def _subject(recipient_id: str) -> str:
    return "U" + hashlib.sha256(recipient_id.encode()).hexdigest()[:32]


@pytest.mark.asyncio
async def test_opt_in_landing_right_after_the_withdraw_update_cannot_undo_it() -> None:
    database = LocalD1()
    store = LocalStore(database)
    gate = make_gate(database)
    await seed(gate)
    await gate.set_test_observation(82)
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
        set_session(withdrawing, _subject("r1"), "recipient")
        set_session(opting_in, _subject("r1"), "recipient")

        async def opt_in_request() -> None:
            await opting_in.post("/api/recipient/opt-in", headers=csrf(opting_in))

        database.run_after("UPDATE recipients SET active = 0", opt_in_request)
        withdrawn = await withdrawing.post(
            "/api/recipient/withdraw", headers=csrf(withdrawing)
        )

    assert withdrawn.status_code == 204
    assert len(database._interleavings) == 1  # one batch: nothing could land inside
    assert await IdentityRepository(store).recipient_id(_subject("r1")) is None
    assert await VisitRepository(store).selected_recipient_ids("v1") == set()
    await tick(gate)
    assert (await gate.test_snapshot())["line_requests"] == []


@pytest.mark.asyncio
async def test_opt_in_landing_between_statements_cannot_revive_a_withdrawn_recipient() -> None:
    database = LocalD1()
    store = LocalStore(database)
    gate = make_gate(database)
    await seed(gate)
    database.connection.execute(
        "UPDATE recipients SET active = 0 WHERE id = 'r1' AND consented_at IS NOT NULL"
    )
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
    landed: list[int] = []

    async with (
        AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as first,
        AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        ) as second,
    ):
        set_session(first, _subject("r1"), "recipient")
        set_session(second, _subject("r1"), "recipient")

        async def opt_in_request() -> None:
            response = await second.post(
                "/api/recipient/opt-in", headers=csrf(second)
            )
            landed.append(response.status_code)

        database.run_after("SELECT", opt_in_request)
        outer = await first.post("/api/recipient/opt-in", headers=csrf(first))

    assert landed == [409]
    assert outer.status_code == 409
    assert not database._interleavings
    row = database.connection.execute(
        "SELECT active, consented_at FROM recipients WHERE id = 'r1'"
    ).fetchone()
    assert row["active"] == 0 and row["consented_at"] is not None
