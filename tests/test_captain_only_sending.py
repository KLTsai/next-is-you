"""Only the captain may interrupt or resume sending (#238).

Fixture/mock evidence: the Worker app over a local gate and local D1, with
explicit login settings. No network.
"""

from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from next_is_you.access import AccessConfig, CaptainUnavailableReason
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.paused_service import PausedService, SendInterruptionReason
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import LocalD1, make_gate, seed
from worker import LineLoginSettings, create_app

NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)

SECRET = "fixture-session-signing-secret-at-least-32-bytes"
HOLD = "/api/organizer/scheduler/recovery-hold"
RESUME = "/api/organizer/scheduler/resume"
BOTH = frozenset({"organizer", "captain"})


async def start(captain: str, subjects=BOTH):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    settings = LineLoginSettings(
        "fixture-id",
        "fixture-secret",
        "https://family.example/auth/line/callback",
        SECRET,
        subjects,
        captain,
    )
    app = create_app(
        settings=settings,
        send_gate=gate,
        visit_repository=VisitRepository(CloudflareD1Store(database)),
        clock=lambda: 1000,
    )
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    )
    return client, gate


def sign_in(client, subject):
    session = issue_session(subject, "organizer", SECRET, now=1000)
    client.cookies.set(SESSION_COOKIE_NAME, session.value)
    client.cookies.set(CSRF_COOKIE_NAME, session.csrf_token)
    return {"x-csrf-token": session.csrf_token}


async def interrupted(gate) -> bool:
    paused = PausedService(gate.ctx.storage, gate.env)
    return await paused.send_interruption() is not None


@pytest.mark.asyncio
async def test_an_organizer_who_is_not_the_captain_gets_not_captain_and_nothing_is_written():
    client, gate = await start("captain")
    async with client:
        headers = sign_in(client, "organizer")
        held = await client.post(HOLD, headers=headers)
        assert held.status_code == 403
        assert held.json() == {"error": {"code": "not_captain"}}
        assert not await interrupted(gate)

        await PausedService(gate.ctx.storage, gate.env).interrupt_send(
            SendInterruptionReason.LEDGER_MISMATCH, NOW
        )
        resumed = await client.post(RESUME, headers=headers, json={"reconciled": True})
        assert resumed.status_code == 403
        assert resumed.json() == {"error": {"code": "not_captain"}}
        assert await interrupted(gate)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("captain", "subjects", "reason"),
    [
        ("", BOTH, "captain_not_set"),
        ("captain", frozenset({"organizer"}), "captain_not_organizer"),
    ],
)
async def test_without_a_usable_captain_nobody_may_interrupt_or_resume(
    captain, subjects, reason
):
    client, gate = await start(captain, subjects)
    async with client:
        for subject in sorted(subjects):
            headers = sign_in(client, subject)
            for path, body in ((HOLD, None), (RESUME, {"reconciled": True})):
                answer = await client.post(path, headers=headers, json=body)
                assert answer.status_code == 403
                assert answer.json() == {"error": {"code": "captain_not_configured"}}
        assert not await interrupted(gate)
        sign_in(client, "organizer")
        status = (await client.get("/api/organizer/scheduler/status")).json()
        assert status["captain_unavailable_reason"] == reason


@pytest.mark.asyncio
async def test_status_reports_no_reason_when_the_captain_is_set():
    client, _ = await start("captain")
    async with client:
        sign_in(client, "organizer")
        status = (await client.get("/api/organizer/scheduler/status")).json()
        assert status["captain_unavailable_reason"] is None


@pytest.mark.asyncio
async def test_the_visits_response_says_is_captain_only_for_the_captain():
    client, _ = await start("captain")
    async with client:
        sign_in(client, "organizer")
        assert (await client.get("/api/organizer/visits")).json()["is_captain"] is False
        sign_in(client, "captain")
        assert (await client.get("/api/organizer/visits")).json()["is_captain"] is True


@pytest.mark.asyncio
async def test_the_captain_interrupts_and_resumes_sending():
    client, gate = await start("captain")
    async with client:
        headers = sign_in(client, "captain")
        assert (await client.post(HOLD, headers=headers)).status_code == 204
        assert await interrupted(gate)
        resumed = await client.post(RESUME, headers=headers, json={"reconciled": True})
        assert resumed.status_code == 204
        assert not await interrupted(gate)


def test_the_captain_unavailable_reason_names_each_missing_part():
    def reason(captain, subjects):
        config = AccessConfig(SECRET, frozenset(subjects), captain)
        return config.captain_unavailable_reason

    assert reason("", {"a"}) is CaptainUnavailableReason.NOT_SET
    assert reason("c", {"a"}) is CaptainUnavailableReason.NOT_ORGANIZER
    assert reason("c", {"a", "c"}) is None


@pytest.mark.asyncio
async def test_the_visits_response_gives_the_reason_and_start_time_to_the_captain_only():
    client, gate = await start("captain")
    await PausedService(gate.ctx.storage, gate.env).interrupt_send(
        SendInterruptionReason.LEDGER_MISMATCH, NOW
    )
    async with client:
        sign_in(client, "organizer")
        answered = (await client.get("/api/organizer/visits")).json()
        assert answered["paused_services"] == [{"notice": "send_interrupted"}]
        assert "sending_interrupted" not in answered

        sign_in(client, "captain")
        assert (await client.get("/api/organizer/visits")).json()[
            "paused_services"
        ] == [
            {
                "notice": "send_interrupted",
                "reason_text": "發送紀錄有變動，系統無法確認原因。",
                "started_at": NOW.isoformat(),
            }
        ]
