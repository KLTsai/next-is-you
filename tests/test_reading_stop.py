"""A hospital that refuses or redirects a read is left alone (#260, #529).

Fixture/mock evidence: the paused service module, the send gate, the Worker app
and the reader object over local storage and scripted pages. The clear endpoint
tests are local integration. No network.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from functools import partial

import pytest
from httpx import ASGITransport, AsyncClient

from line_http_support import FakeBotInfo, RecordingLineTransport
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.domain import Redirect, RosterQuery, SourceRefused
from next_is_you.ntuh_reader import (
    STATE_KEY,
    FetchedPage,
    SCHEDULE_PATH,
)
from next_is_you.paused_service import (
    PausedService,
    ReadingStopReason,
    SendInterruptionReason,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.schedule_reader_client import BINDING, ReaderWorkerSchedule
from ntuh_detail_support import running_visit, tick_at
from ntuh_reader_support import (
    DAY,
    PAGE,
    FakeSource,
    TwoPageSource,
    counts,
    gate_with_visit,
    seed_ntuh_at,
    taipei,
)
from ntuh_reads import progress
from send_gate_support import LocalDurableStorage
from stepped_start_support import schedule_source
from worker import LineLoginSettings, create_app

pytestmark = pytest.mark.usefixtures("serve_reader_values")

HOSPITAL = "ntuh-main"
LOCAL = {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"}
NOW = taipei(14, 0)
TOMORROW = NOW + timedelta(days=1)
REFUSAL = SourceRefused()
REDIRECT = SourceRefused(Redirect(302, same_host=False, same_path=False))
# A redirect target that carries a link ID, which no record may keep.
MOVED = FetchedPage(
    302, "", location="https://elsewhere.example/Detail?ServiceIDSE=987654"
)


def service(alert=None) -> tuple[PausedService, LocalDurableStorage]:
    storage = LocalDurableStorage()
    return PausedService(storage, LOCAL, alert=alert), storage


def paused_of(gate) -> PausedService:
    return PausedService(gate.ctx.storage, gate.env)


async def stop_of(gate, now=NOW):
    return await paused_of(gate).reading_stop(HOSPITAL, now)


# The module's own transitions


@pytest.mark.asyncio
async def test_a_refusal_holds_until_cleared_and_a_redirect_until_the_day_ends():
    refused, _ = service()
    redirected, _ = service()
    await refused.stop_reading(HOSPITAL, REFUSAL, NOW)
    await redirected.stop_reading(HOSPITAL, REDIRECT, NOW)

    a_month_on = NOW + timedelta(days=30)
    await refused.end_reading_stops_before(a_month_on.date())
    assert await refused.reading_stop(HOSPITAL, a_month_on) is not None
    assert await redirected.reading_stop(HOSPITAL, taipei(23, 59)) is not None
    assert await redirected.reading_stop(HOSPITAL, TOMORROW) is None
    assert await redirected.end_reading_stops_before(TOMORROW.date())

    await refused.clear_reading_stop(HOSPITAL)
    assert await refused.reading_stop(HOSPITAL, NOW) is None


@pytest.mark.asyncio
async def test_a_stop_in_force_writes_nothing_and_a_refusal_replaces_a_redirect():
    paused, storage = service()
    assert await paused.stop_reading(HOSPITAL, REDIRECT, NOW)
    before = dict(storage.values)
    assert not await paused.stop_reading(HOSPITAL, REDIRECT, NOW)
    assert storage.values == before

    assert await paused.stop_reading(HOSPITAL, REFUSAL, NOW)
    stop = await paused.reading_stop(HOSPITAL, TOMORROW)
    assert stop is not None and stop.reason is ReadingStopReason.REFUSED
    assert not await paused.stop_reading(HOSPITAL, REDIRECT, NOW)


@pytest.mark.asyncio
async def test_clearing_or_cleaning_with_no_stop_writes_nothing():
    paused, storage = service()
    await paused.clear_reading_stop(HOSPITAL)
    assert not await paused.end_reading_stops_before(DAY)
    assert storage.values == {}


@pytest.mark.asyncio
async def test_a_stop_alerts_once_and_a_failed_alert_is_kept():
    sent: list[str] = []

    async def alert(text: str) -> str | None:
        sent.append(text)
        return "line_refused"

    paused, _ = service(alert)
    await paused.stop_reading(HOSPITAL, REFUSAL, NOW)
    await paused.stop_reading(HOSPITAL, REFUSAL, NOW)

    assert sent == [
        "已停止讀取臺大醫院總院。\n原因：院方拒絕讀取。在你清除之前不會再讀。"
    ]
    stop = await paused.reading_stop(HOSPITAL, NOW)
    assert stop is not None and stop.alert_failure == "line_refused"


# Every read through the send gate


REFUSALS = {
    "list 401": TwoPageSource(FetchedPage(401, ""), progress()),
    "list 403": TwoPageSource(FetchedPage(403, ""), progress()),
    "list 451": TwoPageSource(FetchedPage(451, ""), progress()),
    "list challenge": TwoPageSource("<p>請輸入驗證碼</p>", progress()),
    "detail 403": TwoPageSource(PAGE, FetchedPage(403, "")),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", REFUSALS)
async def test_after_a_refused_read_no_read_requests_the_hospital_until_cleared(name):
    blueprint = REFUSALS[name]
    source = TwoPageSource(blueprint.listed, blueprint.detail)
    database, gate = await running_visit(source)
    await tick_at(gate, 14, 0)
    stop = await stop_of(gate)
    assert stop is not None and stop.reason is ReadingStopReason.REFUSED
    requested = len(source.requests)

    await tick_at(gate, 14, 5)
    for later in (NOW, TOMORROW):
        await gate.scheduled_tick(later.isoformat())
        picked = await gate.list_clinics(
            HOSPITAL, "OPH", later.date().isoformat(), later.isoformat()
        )
        assert picked["reason"] == "hospital_reading_stopped"
        assert await gate.may_read_hospital(HOSPITAL, later.isoformat()) is False
    await seed_ntuh_at(database, gate, "s", TOMORROW.date())
    await gate.stop_visit("v", NOW.isoformat())
    started = await gate.start_visit("s", TOMORROW.isoformat())

    assert started == {"error": "hospital_reading_stopped"}
    assert len(source.requests) == requested
    assert counts(database, "s")[:2] == ("unavailable", "access_denied")


@pytest.mark.asyncio
async def test_a_refused_schedule_page_stops_the_progress_reads_and_the_save_works():
    source = FakeSource(PAGE, schedule=FetchedPage(403, ""))
    database, gate = await gate_with_visit(source)
    tomorrow = TOMORROW.date().isoformat()
    await gate.list_clinics(HOSPITAL, "OPH", tomorrow, NOW.isoformat())
    assert await stop_of(gate, TOMORROW) is not None
    requested = len(source.requests)

    await seed_ntuh_at(database, gate, "v", DAY)
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start("v", taipei(14, 1))
    await tick_at(gate, 14, 2)
    saved = await gate.update_draft_rpc(
        '{"visit_id": "none", "hospital": "ntuh-main", "visit_day": "2026-12-01",'
        ' "department_code": "OPH", "clinic_code": "a/b/c",'
        ' "clinic_session": "morning", "patient_number": 1, "recipient_ids": [],'
        f' "now": "{NOW.isoformat()}", "version": 1}}'
    )

    assert "hospital_reading" not in saved
    assert len(source.requests) == requested


@pytest.mark.asyncio
@pytest.mark.parametrize("page", ["list", "detail", "schedule"])
async def test_a_redirect_stops_the_day_and_records_no_link_id(page):
    if page == "schedule":
        source = FakeSource(PAGE, schedule=MOVED)
        database, gate = await gate_with_visit(source)
        await gate.list_clinics(
            HOSPITAL, "OPH", TOMORROW.date().isoformat(), NOW.isoformat()
        )
    else:
        source = TwoPageSource(
            MOVED if page == "list" else PAGE,
            MOVED if page == "detail" else progress(),
        )
        database, gate = await running_visit(source)
        await tick_at(gate, 14, 0)

    stop = await stop_of(gate)
    assert stop is not None and stop.reason is ReadingStopReason.REDIRECTED
    assert stop.redirect == Redirect(302, same_host=False, same_path=False)
    record = gate.ctx.storage.values["hospital_reading_stops"]
    assert "987654" not in record and "elsewhere" not in record
    assert await stop_of(gate, TOMORROW) is None
    await gate.scheduled_tick(TOMORROW.isoformat())
    assert await stop_of(gate, TOMORROW) is None


@pytest.mark.asyncio
async def test_a_refusal_a_page_driven_step_meets_is_recorded_without_the_page():
    from stepped_start_support import SteppedStartHarness

    harness = await SteppedStartHarness.with_draft(
        schedule_source(FetchedPage(403, ""))
    )
    now = harness.clock.now.isoformat()
    step = await ReaderWorkerSchedule(harness.namespace).advance(
        HOSPITAL,
        "OPH",
        partial(harness.gate.may_read_hospital, HOSPITAL, now),
        on_refused=lambda refused: harness.gate.record_reading_refusal(
            HOSPITAL, refused.code(), now
        ),
    )

    assert step == "done"
    assert await stop_of(harness.gate, harness.clock.now) is not None


@pytest.mark.asyncio
async def test_clearing_reads_afresh_and_a_new_refusal_stops_again():
    source = TwoPageSource(FetchedPage(403, ""), progress())
    _, gate = await running_visit(source)
    await tick_at(gate, 14, 0)
    requested = len(source.requests)

    assert await gate.clear_reading_stop(HOSPITAL, taipei(14, 1).isoformat())
    assert await stop_of(gate) is None
    await tick_at(gate, 14, 1)
    assert len(source.requests) > requested
    assert await stop_of(gate) is not None


@pytest.mark.asyncio
async def test_clearing_drops_the_stored_schedule_read_and_the_last_progress_read():
    source = FakeSource(PAGE, schedule=schedule_source().schedule)
    database, gate = await gate_with_visit(source)
    tomorrow = TOMORROW.date().isoformat()

    async def pick() -> dict:
        return await gate.list_clinics(HOSPITAL, "OPH", tomorrow, NOW.isoformat())

    def schedule_requests() -> int:
        return sum(r.url.startswith(SCHEDULE_PATH) for r in source.requests)

    await pick()
    await pick()
    assert schedule_requests() == 1
    await seed_ntuh_at(database, gate, "v", DAY)
    assert await VisitRepository(CloudflareD1Store(database)).lifecycle.start(
        "v", taipei(14, 1)
    )
    await tick_at(gate, 14, 2)
    await paused_of(gate).stop_reading(HOSPITAL, REFUSAL, NOW)

    assert await gate.clear_reading_stop(HOSPITAL, NOW.isoformat())

    assert '"result"' not in gate.ctx.storage.values[STATE_KEY]
    await pick()
    assert schedule_requests() == 2


@pytest.mark.asyncio
async def test_a_reader_that_cannot_forget_leaves_the_stop():
    _, gate = await gate_with_visit(FakeSource(PAGE))
    gate.env[BINDING] = object()
    await paused_of(gate).stop_reading(HOSPITAL, REFUSAL, NOW)

    assert not await gate.clear_reading_stop(HOSPITAL, NOW.isoformat())
    assert await stop_of(gate) is not None


@pytest.mark.asyncio
async def test_clearing_a_hospital_that_is_not_stopped_answers_success():
    _, gate = await gate_with_visit(FakeSource(PAGE))
    assert await gate.clear_reading_stop(HOSPITAL, NOW.isoformat())


@pytest.mark.asyncio
async def test_a_visit_day_check_and_a_recheck_leave_the_visit_as_it_is():
    source = TwoPageSource(PAGE, progress())
    database, gate = await running_visit(source)
    await seed_ntuh_at(database, gate, "d", DAY + timedelta(days=3))
    await paused_of(gate).stop_reading(HOSPITAL, REFUSAL, NOW)
    repository = VisitRepository(CloudflareD1Store(database))
    before = [await repository.get_visit(visit) for visit in ("v", "d")]

    await tick_at(gate, 11, 45)
    await tick_at(gate, 15, 0)

    after = [await repository.get_visit(visit) for visit in ("v", "d")]
    kept = ("state", "version", "clinic_code")
    assert [[row[key] for key in kept] for row in after] == [
        [row[key] for key in kept] for row in before
    ]
    assert source.requests == []


# The alert and the status endpoint


CAPTAIN = "U" + "1" * 32


@pytest.mark.asyncio
async def test_the_alert_goes_to_the_captain_only_and_the_status_shows_the_stop():
    source = TwoPageSource(FetchedPage(403, ""), progress())
    _, gate = await running_visit(source)
    line = RecordingLineTransport()
    gate.env |= {
        "NIY_ENVIRONMENT": "staging",
        "NIY_LIVE": "true",
        "CAPTAIN_LINE_ID": CAPTAIN,
        "ORGANIZER_LINE_SUBJECTS": CAPTAIN,
        "LINE_BOT_BASIC_ID": "@111aaaaa",
        "LINE_CHANNEL_ACCESS_TOKEN": "fixture-token",
    }
    gate.line_transport = line
    gate.line_bot_info = FakeBotInfo({"fixture-token": "@111aaaaa"})
    await tick_at(gate, 14, 0)
    await tick_at(gate, 14, 5)

    alerts = [push for push in line.pushes() if push["to"] == CAPTAIN]
    assert len(alerts) == 1
    status = await gate.scheduler_status(NOW.isoformat())
    (stop,) = status["reading_stops"]
    assert (stop["hospital"], stop["reason"], stop["alert_failure"]) == (
        HOSPITAL,
        "refused",
        None,
    )


# The clear endpoint


SECRET = "fixture-session-signing-secret-at-least-32-bytes"
CLEAR = f"/api/organizer/hospitals/{HOSPITAL}/reading-stop/clear"
RESUME = "/api/organizer/scheduler/resume"


async def app_client(captain: str = "captain"):
    database, gate = await gate_with_visit(FakeSource(PAGE))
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
        send_gate=gate,
        visit_repository=VisitRepository(CloudflareD1Store(database)),
        clock=lambda: int(NOW.timestamp()),
    )
    client = AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    )
    return client, gate


def sign_in(client, subject):
    now = int(NOW.timestamp())
    session = issue_session(subject, "organizer", SECRET, now=now)
    client.cookies.set(SESSION_COOKIE_NAME, session.value)
    client.cookies.set(CSRF_COOKIE_NAME, session.csrf_token)
    return {"x-csrf-token": session.csrf_token}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("captain", "code"),
    [("captain", "not_captain"), ("", "captain_not_configured")],
)
async def test_only_the_captain_may_clear_a_stop(captain, code):
    client, gate = await app_client(captain)
    await paused_of(gate).stop_reading(HOSPITAL, REFUSAL, NOW)
    async with client:
        answer = await client.post(CLEAR, headers=sign_in(client, "organizer"))

    assert answer.status_code == 403
    assert answer.json() == {"error": {"code": code}}
    assert await stop_of(gate) is not None


@pytest.mark.asyncio
async def test_clearing_and_resuming_sending_leave_each_other_alone():
    client, gate = await app_client()
    paused = paused_of(gate)
    await paused.stop_reading(HOSPITAL, REFUSAL, NOW)
    await paused.interrupt_send(SendInterruptionReason.MANUAL_HOLD, NOW)
    async with client:
        headers = sign_in(client, "captain")
        resumed = await client.post(RESUME, headers=headers, json={"reconciled": True})
        assert resumed.status_code == 204
        assert await stop_of(gate) is not None

        await paused.interrupt_send(SendInterruptionReason.MANUAL_HOLD, NOW)
        for _ in range(2):
            assert (await client.post(CLEAR, headers=headers)).status_code == 204

    assert await stop_of(gate) is None
    assert await paused.send_interruption() is not None


@pytest.mark.asyncio
async def test_a_late_alert_answer_never_turns_a_refusal_back_into_a_redirect():
    release = asyncio.Event()

    async def alert(text: str) -> str | None:
        if "今天" in text:
            await release.wait()
        return None

    paused, _ = service(alert)
    redirected = asyncio.create_task(paused.stop_reading(HOSPITAL, REDIRECT, NOW))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    await paused.stop_reading(HOSPITAL, REFUSAL, NOW)
    release.set()
    await redirected

    stop = await paused.reading_stop(HOSPITAL, TOMORROW)
    assert stop is not None and stop.reason is ReadingStopReason.REFUSED


@pytest.mark.asyncio
async def test_a_challenge_on_the_selector_page_stops_the_hospital():
    source = FakeSource(PAGE, selector="<p>請輸入驗證碼</p>")
    _, gate = await running_visit(source)
    await tick_at(gate, 14, 0)

    stop = await stop_of(gate)
    assert stop is not None and stop.reason is ReadingStopReason.REFUSED


@pytest.mark.asyncio
@pytest.mark.parametrize("asked_by", ["step", "start", "picker"])
async def test_a_refusal_the_readers_alarm_met_is_told_to_the_next_page(asked_by):
    from reader_recheck_support import RecheckHarness
    from stepped_start_support import LISTED

    source = schedule_source(FetchedPage(403, ""))
    harness = RecheckHarness(source)
    await harness.tick(LISTED)  # arms the read job
    await harness.fire_alarms()  # the alarm meets the refusal

    class Namespace:
        def getByName(self, name: str):
            return harness.worker

    client = ReaderWorkerSchedule(Namespace())
    requested = len(source.requests)
    told: list[SourceRefused] = []

    async def may_read() -> bool:
        return True

    async def record(refused: SourceRefused) -> None:
        told.append(refused)

    if asked_by == "step":
        since = harness.clock.now.isoformat()
        await client.advance(HOSPITAL, "OPH", may_read, since, on_refused=record)
    elif asked_by == "start":
        answer = await client.start_clinic(LISTED, harness.clock.now, False)
        told += [answer] if isinstance(answer, SourceRefused) else []
    else:
        query = RosterQuery(HOSPITAL, "OPH", LISTED.visit_date)
        read = await client.picker_read(query, harness.clock.now, None)
        told += [] if read is None else [read.sessions]

    assert told == [REFUSAL]
    assert len(source.requests) == requested
