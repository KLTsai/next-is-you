"""Fixture regressions for the production hold and runtime configuration boundary."""

import json

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalD1
from next_is_you.auth import SESSION_COOKIE_NAME, issue_session
from next_is_you.send_gate import SystemSendGate
from send_gate_support import (
    LocalContext,
    LocalDurableStorage,
    accept_database_edits,
    make_gate,
    seed,
    set_checked_in,
)
from worker import LineLoginSettings, create_app


@pytest.mark.parametrize(
    "name",
    [
        "LINE_LOGIN_CHANNEL_ID",
        "LINE_LOGIN_CHANNEL_SECRET",
        "LINE_LOGIN_REDIRECT_URI",
        "SESSION_SIGNING_SECRET",
    ],
)
@pytest.mark.parametrize("invalid", [None, "", "   ", True])
def test_missing_or_invalid_auth_values_fail_closed(name, invalid):
    values = {
        "LINE_LOGIN_CHANNEL_ID": "fixture-channel",
        "LINE_LOGIN_CHANNEL_SECRET": "fixture-secret",
        "LINE_LOGIN_REDIRECT_URI": "https://family.example/auth/line/callback",
        "SESSION_SIGNING_SECRET": "fixture-session-signing-secret-at-least-32-bytes",
        "ORGANIZER_LINE_SUBJECTS": "fixture-organizer",
    }
    assert not LineLoginSettings.from_mapping(values | {name: invalid}).ready


@pytest.mark.asyncio
@pytest.mark.parametrize("environment", [None, "production", "unknown"])
async def test_non_test_environment_cannot_send_even_with_test_flag_and_a_resume(
    environment,
):
    database = LocalD1()
    storage = LocalDurableStorage()
    rehearsal = make_gate(database, storage)
    await seed(rehearsal)
    await set_checked_in(rehearsal, 12)
    # An already active row from a restored dataset must also stay held.
    env = {"DB": database, "NIY006_LOCAL_TEST_MODE": "1"}
    if environment is not None:
        env["NIY_ENVIRONMENT"] = environment
    gate = SystemSendGate(LocalContext(storage), env)
    tick = await gate.scheduled_tick("2026-09-27T13:00:00Z")
    assert tick["held"] is True
    assert "requests_started" not in tick
    await gate.hold_for_reconciliation()
    assert await gate.resume_after_reconciliation(True)
    await gate.hold_for_reconciliation()
    restarted = SystemSendGate(LocalContext(storage), env)
    restarted_status = await restarted.scheduler_status()
    assert restarted_status.pop("interruption_started_at")
    assert restarted_status == {
        "held": True,
        "live": False,
        "recovery_hold": True,
        "interruption_reason": "manual_hold",
        "interruption_reason_text": "手動暫停了發送。",
        "captain_alert_failure": "captain_not_set",
        "last_tick_at": "2026-09-27T13:00:00+00:00",
        "hospital_reader_available": False,
        "line_unavailable_reason": "not_live",
        "line_monthly_limit": False,
        "reading_stops": [],
        "pre_live_read": {
            "available": True,
            "departments": [
                {"code": "OPH", "display_name": "眼科"},
                {"code": "MED", "display_name": "內科"},
            ],
            "sessions": ["morning", "afternoon", "evening"],
            "schedule_department": {"code": "MED", "display_name": "內科"},
            "last": None,
        },
    }
    assert (
        database.connection.execute("SELECT COUNT(*) FROM outbound_events").fetchone()[
            0
        ]
        == 0
    )
    with pytest.raises(RuntimeError, match="disabled"):
        await gate.set_test_observation(82)


@pytest.mark.asyncio
async def test_production_missing_reader_cannot_start_existing_draft():
    database = LocalD1()
    storage = LocalDurableStorage()
    rehearsal = make_gate(database, storage)
    await seed(rehearsal)
    database.connection.execute("UPDATE visits SET state = 'draft' WHERE id = 'v1'")
    # Refresh the fixture ledger after reshaping the draft.
    await accept_database_edits(rehearsal)
    gate = SystemSendGate(
        LocalContext(storage), {"DB": database, "NIY_ENVIRONMENT": "production"}
    )
    assert await gate.start_visit("v1", "2026-09-27T13:00:00Z") == {
        "error": "observation_unavailable"
    }
    assert (
        database.connection.execute("SELECT state FROM visits").fetchone()[0] == "draft"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "callback",
    [
        "https://family.example/wrong",
        "https://family.example/auth/line/callback?other=1",
        "https://family.example:bad/auth/line/callback",
        "https://other.example/auth/line/callback",
    ],
)
async def test_invalid_or_different_origin_runtime_callback_fails_closed(callback):
    env = {
        "NIY_ENVIRONMENT": "production",
        "LINE_LOGIN_CHANNEL_ID": "fixture-channel",
        "LINE_LOGIN_CHANNEL_SECRET": "fixture-secret",
        "LINE_LOGIN_REDIRECT_URI": callback,
        "SESSION_SIGNING_SECRET": "fixture-session-signing-secret-at-least-32-bytes",
        "ORGANIZER_LINE_SUBJECTS": "fixture-organizer",
    }
    app = create_app()

    async def runtime(scope, receive, send):
        await app({**scope, "env": env}, receive, send)

    async with AsyncClient(
        transport=ASGITransport(app=runtime), base_url="https://family.example"
    ) as client:
        assert (await client.get("/auth/line")).status_code == 503
        assert (
            await client.get("/auth/line/callback?code=fixture&state=fixture")
        ).status_code == 503


@pytest.mark.asyncio
async def test_scheduler_status_requires_allowlisted_organizer():
    database = LocalD1()
    gate = SystemSendGate(LocalContext(LocalDurableStorage()), {"DB": database})
    settings = LineLoginSettings(
        "fixture-id",
        "fixture-secret",
        "https://family.example/auth/line/callback",
        "fixture-session-signing-secret-at-least-32-bytes",
        frozenset({"organizer"}),
    )
    app = create_app(settings=settings, send_gate=gate, clock=lambda: 1000)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    ) as client:
        assert (await client.get("/api/organizer/scheduler/status")).status_code == 401
        for subject, role, expected in [
            ("outsider", "organizer", 403),
            ("recipient", "recipient", 403),
            ("organizer", "organizer", 200),
        ]:
            session = issue_session(subject, role, settings.session_secret, now=1000)
            client.cookies.set(SESSION_COOKIE_NAME, session.value)
            response = await client.get("/api/organizer/scheduler/status")
            assert response.status_code == expected
            if expected == 200:
                assert json.loads(response.content)["live"] is False


@pytest.mark.asyncio
async def test_sending_is_interrupted_only_by_a_recovery_hold_not_by_a_not_live_environment():
    database = LocalD1()
    storage = LocalDurableStorage()
    live_not_yet = SystemSendGate(LocalContext(storage), {"DB": database})
    # Not live holds sending, but it is not a send interruption.
    assert await live_not_yet.send_interruption_rpc() == ""
    env = {
        "DB": database,
        "NIY006_LOCAL_TEST_MODE": "1",
        "NIY_ENVIRONMENT": "local-test",
    }
    gate = SystemSendGate(LocalContext(storage), env)
    assert await gate.send_interruption_rpc() == ""
    await gate.hold_for_reconciliation()
    assert await gate.send_interruption_rpc() != ""
    assert await live_not_yet.send_interruption_rpc() != ""
    assert await gate.resume_after_reconciliation(True)
    assert await gate.send_interruption_rpc() == ""
