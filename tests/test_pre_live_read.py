"""The captain's pre-live read of one real detail page (#426).

Fixture/mock evidence: the Worker app over a send gate that is not live, a local
D1 and a scripted source serving committed NTUH captures. No network.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalD1
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.domain import ClinicScope, ClinicSession
from next_is_you.hospital_registry import ReaderDeps, RegistryHospitalReader
from next_is_you.ntuh_reader import (
    DETAIL_PATH,
    LIGHT_TABLE_URL,
    FetchedPage,
    selector_page_url,
)
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStop,
    ReadSource,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from ntuh_reader_support import TwoPageSource, taipei
from pre_live_read_support import UNLINKED_LIST, hospital
from send_gate_support import LocalContext, LocalDurableStorage
from worker import LineLoginSettings, create_app

SECRET = "fixture-session-signing-secret-at-least-32-bytes"
ROUTE = "/api/organizer/pre-live-read"
STATUS = "/api/organizer/scheduler/status"
NOW = taipei(8, 30)
MARKER = "niy_pre_live_read"


ONE_READ = [selector_page_url().split("?")[0], LIGHT_TABLE_URL, DETAIL_PATH]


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


def outcome_of(outcome: str, department: str = "MED", session: str = "morning"):
    return {
        "outcome": outcome,
        "department_code": department,
        "session": session,
        "started_at": "2026-10-22T00:30:00+00:00",
    }


@pytest.mark.asyncio
async def test_an_organizer_who_is_not_the_captain_reads_nothing():
    site = Site(hospital())
    site.sign_in("organizer")
    answer = await site.read()
    assert answer.status_code == 403
    assert answer.json() == {"error": {"code": "not_captain"}}
    assert site.source.requests == []


@pytest.mark.asyncio
async def test_without_a_usable_captain_nobody_reads():
    site = Site(hospital(), captain="")
    for subject in ("organizer", "captain"):
        site.sign_in(subject)
        answer = await site.read()
        assert answer.status_code == 403
        assert answer.json() == {"error": {"code": "captain_not_configured"}}
    assert site.source.requests == []


@pytest.mark.asyncio
async def test_one_start_reads_the_three_pages_once_and_opens_nothing_else():
    site = Site(hospital())
    before = await site.shown()
    assert before == {
        "available": True,
        "departments": [
            {"code": "OPH", "display_name": "眼科"},
            {"code": "MED", "display_name": "內科"},
        ],
        "sessions": ["morning", "afternoon", "evening"],
        "schedule_department": {"code": "MED", "display_name": "內科"},
        "last": None,
    }

    answer = await site.read()

    assert answer.status_code == 200
    assert answer.json() == outcome_of("read")
    assert (await site.shown())["last"] == outcome_of("read")
    assert site.urls == ONE_READ
    assert dict(site.source.requests[1].headers)["Referer"] == selector_page_url()
    assert "DeptCode=MED" in (site.source.requests[1].body or "")

    # A tick, the picker and Start still read nothing: the environment is not live.
    await site.gate.scheduled_tick(taipei(9, 30).isoformat())
    clinics = await site.gate.list_clinics(
        "ntuh-main", "OPH", "2026-10-22", NOW.isoformat()
    )
    assert clinics["available"] is False
    assert await site.gate.may_read_hospital() is False
    assert site.urls == ONE_READ

    await site.read()
    assert site.urls == ONE_READ * 2


@pytest.mark.asyncio
async def test_the_picker_and_start_still_refuse_internal_medicine():
    site = Site(hospital())
    catalog = (await site.client.get("/api/organizer/hospitals")).json()
    assert catalog["hospitals"][0]["departments"] == [
        {"code": "OPH", "display_name": "眼科"}
    ]
    step = await site.client.post(
        "/api/organizer/schedule-read",
        headers=site.headers,
        json={"hospital": "ntuh-main", "department_code": "MED", "since": ""},
    )
    assert step.status_code == 400
    reader = RegistryHospitalReader(ReaderDeps(LocalDurableStorage(), site.source))
    scope = ClinicScope(
        "ntuh-main", NOW.date(), "MED", "03診/合成醫師甲/約診", ClinicSession.MORNING
    )
    refused = await reader.observe_for_start(scope, NOW)
    assert refused.reason == "scope_mismatch"
    assert site.source.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("pages", "outcome"),
    [
        ({"listed": UNLINKED_LIST}, "no_detail_link"),
        ({"listed": FetchedPage(500, "")}, "failed"),
        ({"detail": FetchedPage(500, "")}, "failed"),
        ({"detail": "<html>changed</html>"}, "failed"),
        ({"listed": FetchedPage(403, "")}, "refused"),
        ({"detail": FetchedPage(302, "")}, "refused"),
    ],
)
async def test_each_outcome_is_answered_and_shown_on_status(pages, outcome):
    site = Site(hospital(**pages))
    answer = await site.read()
    assert answer.json() == outcome_of(outcome)
    assert (await site.shown())["last"] == outcome_of(outcome)


@pytest.mark.asyncio
async def test_a_read_still_going_after_its_time_limit_is_ended_as_timed_out():
    assert SystemSendGate.pre_live_read_seconds == 60
    site = Site(hospital(hold=asyncio.Event()))
    site.gate.pre_live_read_seconds = 0.05
    answer = await site.read()
    assert answer.json() == outcome_of("timed_out")
    assert (await site.shown())["last"] == outcome_of("timed_out")
    assert len(site.source.requests) == 1


@pytest.mark.asyncio
async def test_a_second_start_while_one_is_running_is_refused():
    site = Site(hospital(hold=asyncio.Event()))
    running = asyncio.create_task(site.read())
    await site.requested()
    assert (await site.shown())["last"] == outcome_of("running")

    second = await site.read()

    assert second.status_code == 409
    assert second.json() == {"error": {"code": "pre_live_read_running"}}
    site.source.hold.set()
    assert (await running).json() == outcome_of("read")
    assert site.urls == ONE_READ


@pytest.mark.asyncio
async def test_a_read_the_runtime_cut_off_is_shown_as_failed():
    """A Worker stopped for its CPU never writes an end; status does not say running."""
    site = Site(hospital(hold=asyncio.Event()))
    running = asyncio.create_task(site.read())
    await site.requested()
    # The object that comes back holds the same storage and no running read.
    restarted = SystemSendGate(LocalContext(site.storage), site.gate.env)
    status = await restarted.scheduler_status()
    assert status["pre_live_read"]["last"] == outcome_of("failed")
    site.source.hold.set()
    await running


@pytest.mark.asyncio
async def test_a_refusal_stops_that_source_for_the_day_and_records_nothing_more():
    site = Site(hospital(listed=FetchedPage(403, "")))
    await site.read()
    paused = PausedService(site.storage, site.gate.env)
    source = ReadSource("ntuh-main", "MED", ClinicSession.MORNING)
    stop = await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, source, NOW.date())
    assert stop == ReadingStop("access_denied")
    assert await paused.send_interruption() is None
    assert (
        await paused.reading_stop(ReadEntry.CLINIC_PICKER, source, NOW.date()) is None
    )
    requested = len(site.source.requests)

    # The stop holds this source back, as after any refused read.
    assert (await site.read()).json() == outcome_of("refused")
    assert len(site.source.requests) == requested
    # Another session is another source.
    await site.read(session="afternoon")
    assert len(site.source.requests) > requested


@pytest.mark.asyncio
async def test_every_log_line_of_the_read_carries_the_marker(capsys):
    site = Site(hospital(detail=FetchedPage(403, "")))
    capsys.readouterr()
    await site.read()
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        json.dumps(
            {
                "marker": MARKER,
                "event": "pre_live_read_started",
                "department_code": "MED",
                "session": "morning",
            }
        ),
        json.dumps(
            {
                "marker": MARKER,
                "event": "pre_live_read_ended",
                "department_code": "MED",
                "session": "morning",
                "outcome": "refused",
            }
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "env",
    [
        {"NIY_LIVE": "true"},
        # The local rehearsal without the real reader never contacts the hospital.
        {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"},
    ],
)
async def test_an_environment_that_cannot_run_one_refuses_and_reads_nothing(env):
    site = Site(hospital(), env=env)
    answer = await site.read()
    assert answer.status_code == 409
    assert answer.json() == {"error": {"code": "pre_live_read_unavailable"}}
    assert (await site.shown())["available"] is False
    assert site.source.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"department_code": "SURG", "session": "morning"},
        {"department_code": "MED", "session": "night"},
        {"department_code": "MED"},
        [],
    ],
)
async def test_a_department_or_session_outside_the_list_is_invalid(body):
    site = Site(hospital())
    answer = await site.client.post(ROUTE, headers=site.headers, json=body)
    assert answer.status_code == 400
    assert answer.json() == {"error": {"code": "invalid_request"}}
    assert site.source.requests == []
