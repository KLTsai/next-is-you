"""The Stop route answers the send gate's outcome (#265).

Fixture/mock evidence: the real API routes over the real send gate and the local
database, with the local test LINE transport holding a request in flight.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from local_d1 import LocalD1
from send_gate_support import make_gate, seed, set_checked_in
from worker import create_app

SECRET = "stop-routes-test-secret-with-at-least-32-bytes"
NOW = "2026-09-27T13:00:00Z"

ROUTE = "/api/organizer/visits/{}/stop"


@pytest.fixture
def route() -> str:
    return ROUTE


def organizer(database: LocalD1, gate: SystemSendGate) -> AsyncClient:
    now = int(datetime.fromisoformat(NOW).timestamp())
    store = CloudflareD1Store(database)
    app = create_app(
        settings={
            "session_secret": SECRET,
            "organizer_subjects": {"organizer"},
            "line_login_channel_id": "local",
            "line_login_channel_secret": "local-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
        },
        identity_repository=IdentityRepository(store),
        visit_repository=VisitRepository(store),
        send_gate=gate,
        clock=lambda: now,
    )
    session = issue_session("organizer", "organizer", SECRET, now=now)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://family.example",
        cookies={
            SESSION_COOKIE_NAME: session.value,
            CSRF_COOKIE_NAME: session.csrf_token,
        },
        headers={"x-csrf-token": session.csrf_token},
    )


async def running() -> tuple[LocalD1, SystemSendGate]:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    return database, gate


@asynccontextmanager
async def message_in_flight(gate: SystemSendGate):
    """A tick holding its LINE request open until the block ends."""
    await gate.set_test_line_mode("wait")
    tick = asyncio.create_task(gate.scheduled_tick(NOW))
    await gate.wait_test_request_started()
    try:
        yield
    finally:
        await gate.release_test_request()
        await tick


def state(database: LocalD1, visit_id: str = "v1") -> str:
    return database.connection.execute(
        "SELECT state FROM visits WHERE id = ?", (visit_id,)
    ).fetchone()[0]


async def stop(database: LocalD1, gate: SystemSendGate, route: str, visit_id="v1"):
    async with organizer(database, gate) as http:
        response = await http.post(route.format(visit_id))
    return response.status_code, response.json()


@pytest.mark.asyncio
async def test_a_stop_during_a_send_on_a_changed_send_record_answers_stopping(
    route: str,
) -> None:
    database, gate = await running()
    async with message_in_flight(gate):
        # Changed outside the gate, so the send record no longer matches.
        database.connection.execute(
            "UPDATE visits SET near_last_current_number = 70 WHERE id = 'v1'"
        )

        assert await stop(database, gate, route) == (200, {"state": "stopping"})

    status = await gate.scheduler_status()
    assert status["interruption_reason"] == "d1_ledger_mismatch"
    sent = (await gate.test_snapshot())["line_requests"]
    assert await gate.resume_after_reconciliation(True)
    await gate.scheduled_tick("2026-09-27T13:01:00Z")
    async with organizer(database, gate) as http:
        (listed,) = (await http.get("/api/organizer/visits")).json()["visits"]
    assert (listed["state"], listed["end_reason"]) == ("ended", "organizer_stopped")
    assert (await gate.test_snapshot())["line_requests"] == sent


@pytest.mark.asyncio
async def test_a_stopped_visit_answers_stopped(route: str) -> None:
    database, gate = await running()

    assert await stop(database, gate, route) == (200, {"state": "ended"})
    assert state(database) == "ended"


@pytest.mark.asyncio
async def test_a_stop_during_a_send_answers_stopping(route: str) -> None:
    database, gate = await running()
    async with message_in_flight(gate):
        assert await stop(database, gate, route) == (200, {"state": "stopping"})


@pytest.mark.asyncio
async def test_an_unknown_visit_answers_404(route: str) -> None:
    database, gate = await running()

    assert await stop(database, gate, route, "unknown") == (
        404,
        {"error": {"code": "visit_not_found"}},
    )


@pytest.mark.asyncio
async def test_a_draft_answers_409(route: str) -> None:
    database, gate = await running()
    async with organizer(database, gate) as http:
        created = await http.post(
            "/api/organizer/visits",
            json={
                "hospital": "ntuh-main",
                "date": "2026-09-27",
                "department_code": "SYN",
                "clinic_code": "01/SYN-1/OPD",
                "session": "afternoon",
                "patient_number": 90,
                "recipient_ids": ["r1"],
            },
        )
    assert created.status_code == 201

    assert await stop(database, gate, route, created.json()["id"]) == (
        409,
        {"error": {"code": "visit_action_not_allowed"}},
    )
