"""The send gate and the organizer API follow the visit lifecycle (#251).

Fixture/mock evidence: the real send gate, scheduler and API routes over a local
database, with a fixed clock and a synthetic LINE transport.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from local_d1 import LocalD1, LocalStore
from next_is_you import visit_lifecycle
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.domain import ClinicSession
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from next_is_you.send_gate import SystemSendGate
from next_is_you.visit_lifecycle import RecipientRemoval
from ntuh_reader_support import (
    SCHEDULE_FIRST_VISIT,
    FakeSource,
    gate_with_visit,
    preflight_now,
    seed_ntuh_at,
)
from ntuh_reads import schedule, slot
from send_gate_support import LocalDurableStorage, make_gate, set_checked_in
from visit_states import add_draft, move_draft_to
from worker import create_app

SECRET = "visit-lifecycle-test-secret-with-32-bytes"
# 21:00 Asia/Taipei on the visit day, and that day's 23:59 cutoff.
BEFORE_CUTOFF = "2026-09-27T13:00:00Z"
AT_CUTOFF = "2026-09-27T15:59:00Z"
AFTER_CUTOFF = "2026-09-27T16:00:00Z"
NOW = datetime.fromisoformat("2026-09-27T13:00:00+00:00")


async def organizer(
    database: LocalD1, gate: SystemSendGate, now: datetime = NOW
) -> tuple[AsyncClient, dict[str, str]]:
    store = LocalStore(database)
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
        clock=now.timestamp,
    )
    http = AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    )
    session = issue_session("organizer", "organizer", SECRET, now=int(now.timestamp()))
    http.cookies.set(SESSION_COOKIE_NAME, session.value, domain="family.example")
    http.cookies.set(CSRF_COOKIE_NAME, session.csrf_token, domain="family.example")
    return http, {"x-csrf-token": session.csrf_token}


async def visit_in(
    state: str,
    *,
    end_reason: str = "organizer_stopped",
) -> tuple[LocalD1, SystemSendGate, VisitRepository]:
    """A visit of two recipients, with the gate holding its send record."""
    database = LocalD1()
    gate = make_gate(database)
    store = LocalStore(database)
    repository = VisitRepository(store)
    await add_draft(store, recipient_ids=("r1", "r2"))
    await move_draft_to(repository, state, end_reason=end_reason)
    return database, gate, repository


# One definition of what each state allows


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [False, True])
async def test_the_gate_and_the_stop_route_follow_the_stop_rule(
    monkeypatch, changed: bool
) -> None:
    database, gate, _ = await visit_in("ended")
    http, headers = await organizer(database, gate)
    if changed:
        monkeypatch.setattr(visit_lifecycle, "STOP_ACCEPTS", ("active", "stopping"))

    from_gate = await gate.stop_visit("v1", BEFORE_CUTOFF)
    answer = await http.post("/api/organizer/visits/v1/stop", headers=headers)

    assert from_gate == ("visit_action_not_allowed" if changed else "ended")
    assert answer.status_code == (409 if changed else 200)


REMOVAL = "/api/organizer/visits/v1/recipients/r2"


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [False, True])
async def test_the_gate_and_the_removal_route_follow_the_removal_rule(
    monkeypatch, changed: bool
) -> None:
    _, gate, _ = await visit_in("active")
    route_database, route_gate, _ = await visit_in("active")
    http, headers = await organizer(route_database, route_gate)
    if changed:
        monkeypatch.setattr(visit_lifecycle, "RECIPIENT_REMOVAL_FROM", ("draft",))

    from_gate = await gate.remove_visit_recipient("v1", "r2", BEFORE_CUTOFF)
    answer = await http.delete(REMOVAL, headers=headers)

    assert from_gate is (
        RecipientRemoval.NOT_ALLOWED if changed else RecipientRemoval.DONE
    )
    assert (answer.status_code, answer.content) == (
        (409, answer.content) if changed else (204, b"")
    )
    if changed:
        assert answer.json() == {"error": {"code": "visit_action_not_allowed"}}


@pytest.mark.asyncio
async def test_removing_a_recipient_at_the_organizer_path_takes_them_off_the_visit() -> (
    None
):
    database, gate, repository = await visit_in("active")
    http, headers = await organizer(database, gate)

    answer = await http.delete(REMOVAL, headers=headers)

    assert answer.status_code == 204
    assert await repository.selected_recipient_ids("v1") == {"r1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("state", visit_lifecycle.OPEN_STATES)
async def test_removing_a_recipient_twice_answers_done_both_times(state: str) -> None:
    database, gate, repository = await visit_in(state)
    http, headers = await organizer(database, gate)

    first = await http.delete(REMOVAL, headers=headers)
    again = await http.delete(REMOVAL, headers=headers)

    assert (first.status_code, again.status_code) == (204, 204)
    assert await repository.selected_recipient_ids("v1") == {"r1"}


@pytest.mark.asyncio
async def test_removing_someone_who_was_never_on_the_visit_answers_done() -> None:
    database, gate, repository = await visit_in("active")
    http, headers = await organizer(database, gate)

    answer = await http.delete(
        "/api/organizer/visits/v1/recipients/stranger", headers=headers
    )

    assert answer.status_code == 204
    assert await repository.selected_recipient_ids("v1") == {"r1", "r2"}


@pytest.mark.asyncio
@pytest.mark.parametrize("state", visit_lifecycle.OPEN_STATES)
async def test_removing_the_last_recipient_answers_visit_action_not_allowed(
    state: str,
) -> None:
    database, gate, repository = await visit_in(state)
    http, headers = await organizer(database, gate)
    assert (await http.delete(REMOVAL, headers=headers)).status_code == 204

    answer = await http.delete(
        "/api/organizer/visits/v1/recipients/r1", headers=headers
    )

    assert (answer.status_code, answer.json()) == (
        409,
        {"error": {"code": "visit_action_not_allowed"}},
    )
    assert await repository.selected_recipient_ids("v1") == {"r1"}


@pytest.mark.asyncio
async def test_removing_from_an_unknown_visit_answers_visit_not_found() -> None:
    database, gate, _ = await visit_in("active")
    http, headers = await organizer(database, gate)

    answer = await http.delete(
        "/api/organizer/visits/unknown/recipients/r1", headers=headers
    )

    assert (answer.status_code, answer.json()) == (
        404,
        {"error": {"code": "visit_not_found"}},
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "status", "body"),
    [
        (REMOVAL, 204, b""),
        (
            "/api/organizer/visits/v1/recipients/r1",
            409,
            b'{"error":{"code":"visit_action_not_allowed"}}',
        ),
        (
            "/api/organizer/visits/unknown/recipients/r1",
            404,
            b'{"error":{"code":"visit_not_found"}}',
        ),
    ],
)
async def test_the_removal_route_answers_an_outcome_delivered_as_a_plain_string(
    monkeypatch, path: str, status: int, body: bytes
) -> None:
    """The Durable Object RPC hands the Worker a `str`, not the gate's enum (#453)."""
    database, gate, repository = await visit_in("active")
    if path.endswith("/r1"):
        await repository.lifecycle.remove_recipient("v1", "r2")
    remove = gate.remove_visit_recipient

    async def across_rpc(*args: str) -> str:
        return str(await remove(*args))

    monkeypatch.setattr(gate, "remove_visit_recipient", across_rpc)
    http, headers = await organizer(database, gate)

    answer = await http.delete(path, headers=headers)

    assert (answer.status_code, answer.content) == (status, body)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/visits/v1/stop"),
        ("POST", "/api/visits/v1/recipients/r2"),
        ("DELETE", "/api/visits/v1/recipients/r2"),
    ],
)
async def test_the_legacy_visit_routes_are_gone(method: str, path: str) -> None:
    database, gate, repository = await visit_in("active")
    http, headers = await organizer(database, gate)

    answer = await http.request(method, path, headers=headers)

    assert answer.status_code == 404
    assert await repository.selected_recipient_ids("v1") == {"r1", "r2"}
    listed = await http.get("/api/organizer/visits", headers=headers)
    assert [(v["id"], v["state"]) for v in listed.json()["visits"]] == [
        ("v1", "active")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("end_reason", ["organizer_stopped", "day_over"])
async def test_an_ended_visit_is_never_reopened_for_correction(end_reason: str) -> None:
    database, gate, _ = await visit_in("ended", end_reason=end_reason)
    http, headers = await organizer(database, gate)
    before = database.connection.execute("SELECT * FROM visits").fetchall()
    body = {
        "hospital": "ntuh-main",
        "date": "2026-09-27",
        "department_code": "OPH",
        "clinic_code": "01/SYN-2/OPD",
        "session": "afternoon",
        "patient_number": 86,
        "recipient_ids": ["r1"],
    }

    read = await http.get(
        "/api/organizer/visits/v1/correction?version=1", headers=headers
    )
    saved = await http.patch(
        "/api/organizer/visits/v1", headers=headers, json=body | {"version": 1}
    )
    corrected = await http.post(
        "/api/organizer/visits/v1/correct", headers=headers, json=body
    )

    assert read.status_code == 409
    assert saved.status_code == 409
    assert corrected.status_code in (404, 405)
    assert database.connection.execute("SELECT * FROM visits").fetchall() == before


@pytest.mark.asyncio
@pytest.mark.usefixtures("serve_reader_values")
async def test_saving_editing_and_correcting_an_evening_draft_read_no_schedule() -> (
    None
):
    # Synthetic schedule: 11/10 lists no evening clinic. Only Start and the daily
    # recheck say so (#370).
    morning_only = schedule(
        slot(SCHEDULE_FIRST_VISIT, ClinicSession.MORNING, "05", "合成醫師乙", "網膜")
    )
    source = FakeSource(schedule=morning_only)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v1", SCHEDULE_FIRST_VISIT)
    http, headers = await organizer(database, gate, preflight_now())
    body = {
        "hospital": "ntuh-main",
        "date": SCHEDULE_FIRST_VISIT.isoformat(),
        "department_code": "OPH",
        "clinic_code": "03/合成醫師甲/角膜",
        "session": "evening",
        "patient_number": 86,
        "recipient_ids": ["r1"],
    }

    # Another patient number: two drafts cannot hold the same appointment.
    saved = await http.post(
        "/api/organizer/visits", headers=headers, json={**body, "patient_number": 88}
    )
    edited = await http.patch(
        "/api/organizer/visits/v1", headers=headers, json=body | {"version": 1}
    )
    loaded = await http.get(
        "/api/organizer/visits/v1/correction?version=2", headers=headers
    )
    corrected = await http.patch(
        "/api/organizer/visits/v1",
        headers=headers,
        json={**body, "patient_number": 87, "version": 2},
    )

    assert [r.status_code for r in (saved, edited, loaded, corrected)] == [
        201,
        200,
        200,
        200,
    ]
    assert source.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [False, True])
async def test_the_gate_follows_the_start_rule(monkeypatch, changed: bool) -> None:
    _, gate, _ = await visit_in("draft")
    await gate.set_test_observation(70)
    if changed:
        monkeypatch.setattr(visit_lifecycle, "START_FROM", ())

    result = await gate.start_visit("v1", BEFORE_CUTOFF)

    assert result == (
        {"error": "visit_action_not_allowed"} if changed else {"state": "active"}
    )


# One end step, inside the gate's guarded write on the send record


def use_clock(gate: SystemSendGate, *readings: str) -> list[str]:
    """Give the tick's scheduler these clock readings; the last one repeats."""
    left = list(readings)

    def clock() -> datetime:
        reading = left.pop(0) if len(left) > 1 else left[0]
        return datetime.fromisoformat(reading.replace("Z", "+00:00"))

    gate.clock = clock
    return left


async def running_visit() -> tuple[LocalD1, LocalDurableStorage, SystemSendGate]:
    database = LocalD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)
    assert await gate.seed_test_visit("v1", "r1", "2026-09-27", 85, BEFORE_CUTOFF)
    await set_checked_in(gate, 12)
    return database, storage, gate


def end_of(database: LocalD1) -> tuple[str, ...]:
    row = database.connection.execute(
        "SELECT state, end_reason, ended_at, delete_after FROM visits WHERE id = 'v1'"
    ).fetchone()
    return tuple(row)


async def assert_send_record_is_saved(
    database: LocalD1,
    storage: LocalDurableStorage,
    gate: SystemSendGate,
    next_tick: str,
) -> None:
    repository = VisitRepository(LocalStore(database))
    assert storage.values["scheduler_ledger_digest"] == (
        await repository.scheduler_ledger_digest()
    )
    result = await gate.scheduled_tick(next_tick)
    assert result["held"] is False
    assert await gate.send_interruption_rpc() == ""


@pytest.mark.asyncio
async def test_a_stop_ends_through_the_end_step() -> None:
    database, storage, gate = await running_visit()

    assert await gate.stop_visit("v1", BEFORE_CUTOFF) == "ended"

    assert end_of(database) == (
        "ended",
        "organizer_stopped",
        "2026-09-27T13:00:00Z",
        "2026-09-29T13:00:00Z",
    )
    await assert_send_record_is_saved(database, storage, gate, "2026-09-27T13:01:00Z")


@pytest.mark.asyncio
async def test_a_stop_during_a_send_ends_through_the_end_step_once_it_settles() -> None:
    database, storage, gate = await running_visit()
    await gate.set_test_line_mode("wait")
    tick = asyncio.create_task(gate.scheduled_tick(BEFORE_CUTOFF))
    await gate.wait_test_request_started()

    assert await gate.stop_visit("v1", BEFORE_CUTOFF) == "stopping"
    assert end_of(database)[0] == "stopping"
    await gate.release_test_request()
    result = await tick

    assert result["held"] is False
    assert end_of(database) == (
        "ended",
        "organizer_stopped",
        "2026-09-27T13:00:00Z",
        "2026-09-29T13:00:00Z",
    )
    await assert_send_record_is_saved(database, storage, gate, "2026-09-27T13:01:00Z")


# The scheduler's four day-over call sites, reached by what its clock reads:
# once per visit while preparing the tick, then before the attempt and again
# before the request of each send. Each site gives the tick time, the readings,
# and how many visits the tick reports as expired by the chores and closed while
# preparing; the two send sites report neither.
DAY_OVER_SITES = {
    "lifecycle chores": (AT_CUTOFF, (AT_CUTOFF,), 1, 0),
    "preparing the tick": (BEFORE_CUTOFF, (AT_CUTOFF,), 0, 1),
    "before the attempt": (BEFORE_CUTOFF, (BEFORE_CUTOFF, AT_CUTOFF), 0, 0),
    "before the request": (
        BEFORE_CUTOFF,
        (BEFORE_CUTOFF, BEFORE_CUTOFF, AT_CUTOFF),
        0,
        0,
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("site", DAY_OVER_SITES)
async def test_every_day_over_call_site_ends_through_the_end_step(site: str) -> None:
    tick_time, readings, expired, closed = DAY_OVER_SITES[site]
    database, storage, gate = await running_visit()
    left = use_clock(gate, *readings)

    result = await gate.scheduled_tick(tick_time)

    # Each reading up to the cutoff was taken, so the named site is the one.
    assert left == [AT_CUTOFF]
    assert result["held"] is False
    assert result["requests_started"] == 0
    assert (result["visits_expired"], result["closed"]) == (expired, closed)
    assert end_of(database) == (
        "ended",
        "day_over",
        "2026-09-27T15:59:00Z",
        "2026-09-29T15:59:00Z",
    )
    await assert_send_record_is_saved(database, storage, gate, AFTER_CUTOFF)


@pytest.mark.asyncio
@pytest.mark.parametrize("end_reason", ["organizer_stopped", "day_over"])
async def test_removing_a_recipient_from_an_ended_visit_is_refused_with_no_write(
    end_reason: str,
) -> None:
    database, gate, repository = await visit_in("ended", end_reason=end_reason)
    http, headers = await organizer(database, gate)
    before = list(database.connection.iterdump())

    answer = await http.delete(REMOVAL, headers=headers)

    assert answer.status_code == 409
    assert answer.json() == {"error": {"code": "visit_action_not_allowed"}}
    assert await repository.selected_recipient_ids("v1") == {"r1", "r2"}
    assert list(database.connection.iterdump()) == before
