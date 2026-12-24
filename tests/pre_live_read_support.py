"""The hospital and site of the pre-live read tests (#426, #427)."""

from __future__ import annotations

import asyncio

from httpx import ASGITransport, AsyncClient

from local_d1 import LocalD1
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from ntuh_captures_support import CAPTURES
from ntuh_reader_support import TwoPageSource, taipei
from send_gate_support import LocalContext, LocalDurableStorage
from worker import LineLoginSettings, create_app


SECRET = "fixture-session-signing-secret-at-least-32-bytes"
ROUTE = "/api/organizer/pre-live-read"
STATUS = "/api/organizer/scheduler/status"
NOW = taipei(8, 30)
MARKER = "niy_pre_live_read"


def capture(name: str) -> str:
    return (CAPTURES / f"{name}.html").read_text(encoding="utf-8")


CAPTURED_LIST = capture("list_med_am_2026-11-25_1015")
# The captured list with its first two cards (01 診, 02 診) linking nowhere, so
# the first linked card is 03 診, the room of the captured detail page.
LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked", 2)
DETAIL = capture("detail_med03_2026-11-25_1015")
# The capture's cards with no link to a detail page.
UNLINKED_LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked")


def hospital(listed=LIST, detail=DETAIL, **options) -> TwoPageSource:
    """The captured pages; `options` as `TwoPageSource` takes them."""
    return TwoPageSource(listed, detail, **options)


def _with_env(app, env):
    """The app as the Worker runs it, with `env` on every request."""

    async def wrapped(scope, receive, send):
        await app({**scope, "env": env}, receive, send)

    return wrapped


class Site:
    def __init__(
        self,
        source: TwoPageSource,
        *,
        env=None,
        captain: str = "captain",
        now=None,
        bindings=None,
    ) -> None:
        self.now = now or (lambda: NOW)
        self.source = source
        self.database = LocalD1()
        self.storage = LocalDurableStorage()
        self.gate = SystemSendGate(
            LocalContext(self.storage), {"DB": self.database, **(env or {})}
        )
        self.gate.ntuh_fetcher = source
        settings = LineLoginSettings(
            "fixture-id",
            "fixture-secret",
            "https://family.example/auth/line/callback",
            SECRET,
            frozenset({"organizer", "captain"}),
            captain,
        )
        app = create_app(
            settings=settings,
            send_gate=self.gate,
            visit_repository=VisitRepository(CloudflareD1Store(self.database)),
            clock=lambda: self.now().timestamp(),
        )
        if bindings is not None:
            app = _with_env(app, bindings)
        self.client = AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        )
        self.headers: dict[str, str] = {}
        self.sign_in("captain")

    def sign_in(self, subject: str) -> None:
        session = issue_session(
            subject, "organizer", SECRET, now=int(self.now().timestamp())
        )
        self.client.cookies.set(SESSION_COOKIE_NAME, session.value)
        self.client.cookies.set(CSRF_COOKIE_NAME, session.csrf_token)
        self.headers = {"x-csrf-token": session.csrf_token}

    async def read(self, department: str = "MED", session: str = "morning"):
        return await self.client.post(
            ROUTE,
            headers=self.headers,
            json={"department_code": department, "session": session},
        )

    async def requested(self) -> None:
        """Wait until a read has asked the source for its first page."""

        async def first_request() -> None:
            while not self.source.requests:
                await asyncio.sleep(0.001)

        await asyncio.wait_for(first_request(), 5)

    @property
    def urls(self) -> list[str]:
        return [request.url.split("?")[0] for request in self.source.requests]

    async def shown(self) -> dict:
        return (await self.client.get(STATUS)).json()["pre_live_read"]
