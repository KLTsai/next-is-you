"""One Example's system: the real API and send gate over the shared local fakes.

Fixture/mock evidence: the database, Durable Object storage, LINE, hospital page
and clock are stand-ins; everything else is this repository's own code.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Coroutine

import pytest
from httpx import ASGITransport, AsyncClient, Response

from local_d1 import LocalD1
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import Clock, LocalDurableStorage, make_gate
from worker import create_app

SESSION_SECRET = "bdd-backend-secret-with-at-least-32-bytes"
ORGANIZER = "organizer"
START = "2026-09-27T21:00:00+08:00"
VISIT_DAY = "2026-09-27"
# Longest a single operation may take before the Example fails.
TIMEOUT_SECONDS = 5


class World:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.clock = Clock(START)
        self.monkeypatch = pytest.MonkeyPatch()
        self.clock.freeze_gate(self.monkeypatch)
        database = LocalD1()
        self.gate = make_gate(database, LocalDurableStorage())
        store = CloudflareD1Store(database)
        self.app = create_app(
            settings={
                "session_secret": SESSION_SECRET,
                "organizer_subjects": {ORGANIZER},
                "line_login_channel_id": "local",
                "line_login_channel_secret": "local-secret",
                "line_login_redirect_uri": "https://family.example/auth/line/callback",
            },
            identity_repository=IdentityRepository(store),
            visit_repository=VisitRepository(store),
            send_gate=self.gate,
            clock=lambda: int(self.clock()),
        )
        self.session: Any = None
        # Patient number to visit ID.
        self.visit_ids: dict[int, str] = {}
        # The answer to the last request a When step sent.
        self.answer: Response | None = None
        # The visits as they were just before the When step.
        self.before: dict[str, dict[str, Any]] = {}

    def close(self) -> None:
        self.monkeypatch.undo()
        self.loop.close()

    def run(self, work: Coroutine[Any, Any, Any]) -> Any:
        return self.loop.run_until_complete(asyncio.wait_for(work, TIMEOUT_SECONDS))

    # Organizer API

    def sign_in(self) -> None:
        self.session = issue_session(
            ORGANIZER, "organizer", SESSION_SECRET, now=int(self.clock())
        )

    def request(self, method: str, path: str) -> Response:
        async def send() -> Response:
            async with AsyncClient(
                # A real server answers 500 where the app raises.
                transport=ASGITransport(app=self.app, raise_app_exceptions=False),
                base_url="https://family.example",
                cookies={
                    SESSION_COOKIE_NAME: self.session.value,
                    CSRF_COOKIE_NAME: self.session.csrf_token,
                },
                headers={"x-csrf-token": self.session.csrf_token},
            ) as http:
                return await http.request(method, path)

        return self.run(send())

    def visits(self) -> dict[str, dict[str, Any]]:
        response = self.request("GET", "/api/organizer/visits")
        assert response.status_code == 200, response.text
        return {visit["id"]: visit for visit in response.json()["visits"]}

    def stop(self, number: int) -> Response:
        return self.request(
            "POST", f"/api/organizer/visits/{self.visit_ids[number]}/stop"
        )

    # Test setup through the gate's local test mode

    def script_line(self, mode: str) -> None:
        assert self.run(self.gate.set_test_line_mode(mode))

    def seed_running_visit(self, number: int) -> str:
        """Starts a visit with one recipient; answers the recipient's ID."""
        visit_id, recipient_id = f"visit-{number}", "recipient-1"
        assert self.run(
            self.gate.seed_test_visit(
                visit_id, recipient_id, VISIT_DAY, number, self.clock.now.isoformat()
            )
        )
        self.visit_ids[number] = visit_id
        return recipient_id


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))
