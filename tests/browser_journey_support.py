"""A scripted browser journey over the built UI, shared by the journeys that drive Chromium."""

from __future__ import annotations

import json
import threading
import time
from typing import Any
import uvicorn
from playwright.sync_api import sync_playwright
from local_d1 import LocalD1, LocalStore
from local_worker import loopback_listener
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from next_is_you.send_gate import SystemSendGate
from send_gate_support import LocalContext
from local_acceptance_support import (
    LocalTestBindingApp,
    NOW,
    NOW_TEXT,
    SECRET,
)
from worker import create_app


class RegistryReaderBindingApp(LocalTestBindingApp):
    """Local test binding that also routes reads through the hospital registry."""

    def __init__(self, app: Any, bindings: dict[str, Any]) -> None:
        super().__init__(app)
        # Added to the Worker's env, such as the schedule reader namespace.
        self.bindings = bindings

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["path"].startswith(("/__niy006_test/", "/api/", "/auth/")):
            scope = {
                **scope,
                "env": {
                    "NIY006_LOCAL_TEST_MODE": "1",
                    "NIY_ENVIRONMENT": "local-test",
                    "NTUH_READER_ENABLED": "1",
                    **self.bindings,
                },
            }
            await self.app(scope, receive, send)
            return
        await self.app(scope, receive, send)


class Journey:
    def __init__(self) -> None:
        self.database = LocalStore()
        self.requested: list[str] = []
        self.bindings: dict[str, Any] = {}
        self.database.connection.execute(
            """INSERT INTO recipients (
                id, line_subject, display_name, consented_at,
                friendship_checked_at, active, created_at
            ) VALUES ('selected-family', 'U00000000000000000000000000000001',
                'Selected family', ?, ?, 1, ?)""",
            (NOW_TEXT, NOW_TEXT, NOW_TEXT),
        )
        # A test changes these before the server starts.
        self.now = NOW
        # Extra Worker settings, such as a configured LINE Login (#428).
        self.settings: dict[str, Any] = {}
        self.line_client: Any = None
        self.gate = SystemSendGate(
            LocalContext(),
            {
                "DB": self.database.database,
                "NIY006_LOCAL_TEST_MODE": "1",
                "NIY_ENVIRONMENT": "local-test",
                "NTUH_READER_ENABLED": "1",
            },
        )

    def app(self) -> Any:
        self.web = create_app(
            settings={
                "session_secret": SECRET,
                "organizer_subjects": {"niy006-synthetic-organizer"},
                **self.settings,
            },
            line_client=self.line_client,
            identity_repository=IdentityRepository(self.database),
            visit_repository=VisitRepository(self.database),
            send_gate=self.gate,
            clock=lambda: self.now.timestamp(),
        )
        return RegistryReaderBindingApp(self.web, self.bindings)

    def bind_schedule_reader(self, namespace: Any) -> None:
        """The schedule is read in a reader Worker, bound to the gate and the Worker."""
        self.bindings["SCHEDULE_READER"] = namespace
        self.gate.env["SCHEDULE_READER"] = namespace

    def bind_scripted_schedule(self, entry: Any) -> None:
        """A reader object that answers a synthetic hospital's schedule as it scripts (#418)."""
        from next_is_you.hospital_registry import ReaderDeps
        from scripted_reader_support import ScriptedReaderNamespace

        reader = entry.make_reader(ReaderDeps(storage=None, fetch=None))
        self.bind_schedule_reader(ScriptedReaderNamespace(reader))

    def unbind_gate(self) -> None:
        """The Worker serves on with no send gate binding."""
        self.web.state.send_gate = None

    def visits(self) -> list[tuple[Any, ...]]:
        rows = self.database.connection.execute(
            "SELECT hospital, visit_date, clinic_code, state FROM visits"
        ).fetchall()
        return [tuple(row) for row in rows]

    def stored_visit(self, visit_id: str) -> dict[str, Any]:
        """The visit's row and recipients, without what its last read recorded."""
        row = self.database.connection.execute(
            "SELECT * FROM visits WHERE id = ?", (visit_id,)
        ).fetchone()
        recipients = self.database.connection.execute(
            """SELECT recipient_id FROM visit_recipients
            WHERE visit_id = ? ORDER BY recipient_id""",
            (visit_id,),
        ).fetchall()
        stored = {
            column: row[column]
            for column in row.keys()
            if not column.startswith("latest_source_read_")
        }
        return stored | {"recipients": [item[0] for item in recipients]}

    def deactivate_recipient(self) -> None:
        """The recipient can no longer receive reminders."""
        self.database.connection.execute(
            "UPDATE recipients SET active = 0 WHERE id = 'selected-family'"
        )

    def diverge_send_record(self) -> None:
        """The gate's send record no longer matches the database."""
        self.gate.ctx.storage.values["scheduler_ledger_digest"] = "another dataset"

    def hide_visits_from_gate(self) -> None:
        """The gate reads a database without the visits the page lists."""
        self.gate.env["DB"] = LocalD1()

    async def line_requests(self) -> list[dict[str, Any]]:
        """What the local-test fake LINE sender was asked to send."""
        return json.loads(await self.gate.ctx.storage.get("test_line_requests") or "[]")

    def outbound_events(self) -> int:
        return self.database.connection.execute(
            "SELECT COUNT(*) FROM outbound_events"
        ).fetchone()[0]


def set_cookie(page: Any, name: str, value: str) -> str:
    """Set a cookie as the app's own script would; returns the value it had."""
    return page.evaluate(
        """([name, value]) => {
            const before = document.cookie.split("; ").find((c) => c.startsWith(name + "="));
            document.cookie = `${name}=${value}; Path=/; Secure; SameSite=Lax`;
            return before ? before.slice(name.length + 1) : "";
        }""",
        [name, value],
    )


def run_in_browser(
    journey: Journey, steps: Any, screen: dict, *, sign_in: bool = True
) -> None:
    """Serve the journey's app, open it in Chromium and run `steps(page)`.

    `sign_in` presses the local synthetic login first; a journey about signing
    in passes False and starts on the login screen.
    """
    with loopback_listener() as (listener, origin):
        server = uvicorn.Server(
            uvicorn.Config(journey.app(), log_level="error", lifespan="off")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started, "local HTTP test server did not start"

        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(**screen)
                context.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(origin)
                        else route.abort()
                    ),
                )
                page = context.new_page()
                page.on(
                    "request", lambda request: journey.requested.append(request.url)
                )
                page.goto(origin, wait_until="networkidle")
                if sign_in:
                    page.get_by_role("button", name="本機合成測試登入").click()
                    page.locator("#visit-form").wait_for()
                steps(page)
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive(), "local HTTP test server did not stop"

    assert all(url.startswith(origin) for url in journey.requested)
