"""The paused service module owns whether this environment may send right now (#259)."""

import json
import re
from pathlib import Path
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalD1
from next_is_you.access import Actor, ActorKind
from next_is_you.auth import SESSION_COOKIE_NAME, SessionClaims, issue_session
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.paused_service import (
    PausedService,
    SendInterruption,
    SendInterruptionReason,
    may_change_send_interruption,
)
from send_gate_support import (
    LocalDurableStorage,
    make_gate,
    seed,
    set_checked_in,
    tick,
)
from worker import LineLoginSettings, create_app

LOCAL = {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"}
NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)


def service(storage=None, env=LOCAL) -> tuple[PausedService, LocalDurableStorage]:
    storage = storage or LocalDurableStorage()
    return PausedService(storage, env), storage


@pytest.mark.asyncio
async def test_a_fresh_environment_has_no_send_interruption():
    paused, _ = service()
    assert await paused.send_interruption() is None
    assert await paused.may_send() is True


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", list(SendInterruptionReason))
async def test_each_cause_records_its_reason_and_start_time(reason):
    paused, _ = service()
    assert await paused.interrupt_send(reason, NOW) is True
    assert await paused.send_interruption() == SendInterruption(
        reason.value, NOW.isoformat()
    )
    assert await paused.may_send() is False


@pytest.mark.asyncio
async def test_a_second_cause_keeps_the_first_and_goes_to_the_log_only(capsys):
    paused, _ = service()
    await paused.interrupt_send(SendInterruptionReason.MANUAL_HOLD, NOW)
    later = datetime(2026, 9, 27, 14, 0, tzinfo=timezone.utc)
    assert (
        await paused.interrupt_send(SendInterruptionReason.LEDGER_MISMATCH, later)
        is False
    )
    assert await paused.send_interruption() == SendInterruption(
        "manual_hold", NOW.isoformat()
    )
    logged = capsys.readouterr().out
    assert "send_interruption_ignored" in logged
    assert "d1_ledger_mismatch" in logged


@pytest.mark.asyncio
async def test_resume_ends_the_interruption_and_clears_its_reason_and_start_time():
    paused, _ = service()
    await paused.interrupt_send(SendInterruptionReason.LEDGER_MISMATCH, NOW)
    assert await paused.resume_send(NOW) is True
    assert await paused.send_interruption() is None
    assert await paused.may_send() is True
    await paused.interrupt_send(SendInterruptionReason.MANUAL_HOLD, NOW)
    assert await paused.send_interruption() == SendInterruption(
        "manual_hold", NOW.isoformat()
    )


def test_the_ledger_reason_texts_never_say_someone_changed_or_restored_the_record():
    for reason in (
        SendInterruptionReason.LEDGER_MISMATCH,
        SendInterruptionReason.LEDGER_CHANGED_DURING_SEND,
    ):
        assert "無法確認原因" in reason.text
        assert "還原" not in reason.text
        assert "有人" not in reason.text


@pytest.mark.asyncio
async def test_status_reports_the_reason_start_and_last_tick_and_clears_after_resume():
    gate = make_gate(LocalD1())
    await seed(gate)
    assert (await gate.scheduler_status())["last_tick_at"] is None
    await tick(gate, "2026-09-27T13:00:00Z")
    first = (await gate.scheduler_status())["last_tick_at"]
    await PausedService(gate.ctx.storage, gate.env).interrupt_send(
        SendInterruptionReason.OUTBOX_SETTLEMENT_MISSING, NOW
    )
    held = await gate.scheduler_status()
    assert held["interruption_reason"] == "outbox_settlement_missing"
    assert held["interruption_started_at"] == NOW.isoformat()
    await tick(gate, "2026-09-27T13:01:00Z")
    assert (await gate.scheduler_status())["last_tick_at"] > first
    await PausedService(gate.ctx.storage, gate.env).resume_send(NOW)
    cleared = await gate.scheduler_status()
    assert cleared["interruption_reason"] is None
    assert cleared["interruption_started_at"] is None
    assert cleared["interruption_reason_text"] is None


@pytest.mark.asyncio
async def test_resume_with_nothing_to_end_succeeds_and_writes_nothing():
    paused, storage = service()
    assert await paused.resume_send(NOW) is True
    assert storage.values == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("environment", [None, "production", "staging"])
async def test_resume_ends_the_interruption_on_a_deployed_environment(environment):
    env = {"NIY_ENVIRONMENT": environment} if environment else {}
    paused, _ = service(env=env)
    await paused.interrupt_send(SendInterruptionReason.LEDGER_MISMATCH, NOW)
    assert await paused.resume_send(NOW) is True
    assert await paused.send_interruption() is None
    # Resuming never makes an environment that is not live able to send.
    assert await paused.may_send() is False


@pytest.mark.asyncio
async def test_resume_with_nothing_to_end_does_not_trust_an_unseen_outside_change():
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    database.connection.execute("UPDATE visits SET near_last_current_number = 70")

    assert await gate.resume_after_reconciliation(True) is True

    assert (await tick(gate))["reason"] == "d1_ledger_mismatch"


@pytest.mark.asyncio
async def test_a_resume_that_fails_leaves_the_interruption_in_place(monkeypatch):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    assert await gate.hold_for_reconciliation()

    async def unreadable(*_args, **_kwargs):
        raise RuntimeError("D1 is unavailable")

    monkeypatch.setattr(VisitRepository, "scheduler_ledger_digest", unreadable)

    assert await gate.resume_after_reconciliation(True) is False
    assert (await gate.scheduler_status())["interruption_reason"] == "manual_hold"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (
            {"recovery_hold": True, "recovery_hold_reason": "d1_ledger_mismatch"},
            SendInterruption("d1_ledger_mismatch"),
        ),
        (
            {
                "recovery_hold": True,
                "recovery_hold_reason": "d1_ledger_changed_during_send",
            },
            SendInterruption("d1_ledger_changed_during_send"),
        ),
        ({"recovery_hold": True}, SendInterruption("", None)),
        ({"recovery_hold": True, "recovery_hold_reason": ""}, SendInterruption("")),
        ({"recovery_hold": False, "recovery_hold_reason": ""}, None),
        ({}, None),
    ],
)
async def test_an_interruption_stored_before_this_change_reads_the_same(
    stored, expected
):
    paused, _ = service(LocalDurableStorage(dict(stored)))
    assert await paused.send_interruption() == expected
    assert await paused.may_send() is (expected is None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env", "live"),
    [
        ({"NIY_LIVE": "true"}, True),
        ({"NIY_LIVE": "1"}, False),
        ({"NIY_LIVE": ""}, False),
        ({}, False),
        (LOCAL, False),
    ],
)
async def test_an_environment_is_live_only_by_its_committed_config(env, live):
    paused, _ = service(env=env)
    assert paused.live is live


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env", "can_send"),
    [
        ({"NIY_LIVE": "true"}, True),
        (LOCAL, True),
        ({}, False),
        ({"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "production"}, False),
    ],
)
async def test_only_a_live_or_local_test_environment_may_send(env, can_send):
    paused, _ = service(env=env)
    assert await paused.may_send() is can_send
    # Not being able to send is not an interruption.
    assert await paused.send_interruption() is None


@pytest.mark.parametrize(
    ("kind", "allowed"),
    [
        (ActorKind.ORGANIZER, False),
        (ActorKind.CAPTAIN, True),
        (ActorKind.RECIPIENT, False),
    ],
)
def test_only_the_captain_may_enter_or_end_a_send_interruption(kind, allowed):
    claims = SessionClaims("subject", kind.value, "csrf", 0)
    assert may_change_send_interruption(Actor(kind, claims)) is allowed


@pytest.mark.asyncio
async def test_with_an_interruption_entered_the_tick_sends_nothing_until_it_is_resumed():
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    paused = PausedService(gate.ctx.storage, gate.env)
    await paused.interrupt_send(SendInterruptionReason.LEDGER_MISMATCH, NOW)

    assert (await tick(gate))["held"] is True
    assert (await gate.test_snapshot())["line_requests"] == []
    assert await gate.send_interruption_rpc() != ""

    assert await paused.resume_send(NOW) is True
    assert await gate.send_interruption_rpc() == ""
    assert (await tick(gate, "2026-09-27T13:01:00Z"))["held"] is False
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_the_routes_report_and_end_an_interruption_entered_through_the_module():
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await PausedService(gate.ctx.storage, gate.env).interrupt_send(
        SendInterruptionReason.LEDGER_CHANGED_DURING_SEND, NOW
    )
    settings = LineLoginSettings(
        "fixture-id",
        "fixture-secret",
        "https://family.example/auth/line/callback",
        "fixture-session-signing-secret-at-least-32-bytes",
        frozenset({"organizer", "captain"}),
        "captain",
    )
    app = create_app(
        settings=settings,
        send_gate=gate,
        visit_repository=VisitRepository(CloudflareD1Store(database)),
        clock=lambda: 1000,
    )
    session = issue_session("captain", "organizer", settings.session_secret, now=1000)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    ) as client:
        client.cookies.set(SESSION_COOKIE_NAME, session.value)
        headers = {"x-csrf-token": session.csrf_token}
        listed = await client.get("/api/organizer/visits")
        assert json.loads(listed.content)["paused_services"]
        resumed = await client.post(
            "/api/organizer/scheduler/resume",
            json={"reconciled": True},
            headers=headers,
        )
        assert resumed.status_code == 204
        listed = await client.get("/api/organizer/visits")
        assert json.loads(listed.content)["paused_services"] == []
        held = await client.post(
            "/api/organizer/scheduler/recovery-hold", headers=headers
        )
        assert held.status_code == 204
        listed = await client.get("/api/organizer/visits")
        assert json.loads(listed.content)["paused_services"]


def test_only_the_paused_service_names_the_interruption_storage_keys():
    source = Path(__file__).parent.parent / "src"
    named = {
        path.name
        for path in source.rglob("*.py")
        if re.search(r"storage\.(get|put)\(\s*\"recovery_hold", path.read_text())
    }
    assert named == set()


@pytest.mark.asyncio
async def test_the_gates_manual_hold_records_its_reason_through_the_status():
    gate = make_gate(LocalD1())
    await seed(gate)
    await gate.hold_for_reconciliation()
    status = await gate.scheduler_status()
    assert status["interruption_reason"] == "manual_hold"
    assert status["interruption_started_at"]
