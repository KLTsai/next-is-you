"""The 5-try cap and LINE's monthly limit, and the reasons they raise (#137).

Fixture/mock evidence: the real send gate and repository over LocalD1 with the
local-test LINE sender. It is not evidence about how LINE behaves.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from line_http_support import FakeBotInfo
from local_d1 import LocalD1
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.domain import ReadSkipped
from next_is_you.identity import IdentityRepository
from next_is_you.line_messaging import LinePushHttpResponse
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.reminder_decision import ORGANIZER_NOTICE_KINDS
from next_is_you.send_gate import SystemSendGate
from send_gate_support import (
    accept_database_edits,
    make_gate,
    seed,
    set_checked_in,
    tick,
)
from worker import create_app

MAY_NOT_HAVE_ARRIVED = "line_may_not_have_delivered"
MONTHLY_LIMIT = "line_monthly_limit"


def at(minute: int, hour: int = 13, day: str = "2026-09-27") -> str:
    return f"{day}T{hour:02d}:{minute:02d}:00Z"


async def a_gate(mode: str, **visit) -> tuple[LocalD1, SystemSendGate]:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, **visit)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode(mode)
    return database, gate


async def reasons(database: LocalD1, visit_id: str = "v1") -> list[str]:
    repository = VisitRepository(CloudflareD1Store(database))
    found = await repository.attention_reasons()
    return [reason.code for reason in found.get(visit_id, ())]


async def stored_visit(database: LocalD1) -> Mapping[str, Any] | None:
    return await VisitRepository(CloudflareD1Store(database)).get_visit("v1")


async def version(database: LocalD1) -> int:
    visit = await stored_visit(database)
    assert visit is not None
    return int(visit["version"])


@pytest.mark.asyncio
async def test_an_unknown_outcome_fails_after_five_tries_with_one_key() -> None:
    database, gate = await a_gate("unknown")

    for minute in range(4):
        await tick(gate, at(minute))
    (event,) = (await gate.test_snapshot())["events"]
    assert (event["outcome"], event["attempt_count"]) == ("unknown", 4)
    assert await reasons(database) == []
    before = await version(database)

    fifth = await tick(gate, at(4))
    await tick(gate, at(5))

    snapshot = await gate.test_snapshot()
    (event,) = snapshot["events"]
    assert (event["outcome"], event["attempt_count"]) == ("failed", 5)
    assert fifth["failed"] == 1
    assert len(snapshot["line_requests"]) == 5
    assert len({sent["retry_key"] for sent in snapshot["line_requests"]}) == 1
    assert await reasons(database) == [MAY_NOT_HAVE_ARRIVED]
    assert await version(database) == before + 1
    assert not snapshot["held"]


@pytest.mark.asyncio
async def test_a_fifth_try_cut_short_by_a_restart_is_not_sent_a_sixth_time() -> None:
    database, gate = await a_gate("unknown")
    for minute in range(4):
        await tick(gate, at(minute))
    await gate.set_test_line_mode("crash_once")
    with pytest.raises(asyncio.CancelledError):
        await tick(gate, at(4))

    await tick(gate, at(5))

    snapshot = await gate.test_snapshot()
    assert snapshot["events"][0]["outcome"] == "failed"
    assert len(snapshot["line_requests"]) == 5
    assert await reasons(database) == [MAY_NOT_HAVE_ARRIVED]
    assert not snapshot["held"]


@pytest.mark.asyncio
async def test_the_monthly_limit_fails_the_message_at_once() -> None:
    database, gate = await a_gate("monthly_limit")

    await tick(gate, at(0))
    await tick(gate, at(1))

    snapshot = await gate.test_snapshot()
    assert [event["outcome"] for event in snapshot["events"]] == ["failed"]
    assert len(snapshot["line_requests"]) == 1
    assert await reasons(database) == [MONTHLY_LIMIT]
    assert not snapshot["held"]
    assert (await gate.scheduler_status(at(1)))["line_monthly_limit"] is True


@pytest.mark.asyncio
async def test_a_later_send_that_succeeds_clears_the_monthly_limit() -> None:
    database, gate = await a_gate("monthly_limit")
    await tick(gate, at(0))
    before = await version(database)
    await gate.set_test_line_mode("accepted")
    # 8 ahead: the next reminder is due.
    await set_checked_in(gate, 8)

    await tick(gate, at(1))

    assert await reasons(database) == []
    assert await version(database) == before + 1
    assert (await gate.scheduler_status(at(1)))["line_monthly_limit"] is False


@pytest.mark.parametrize(
    ("when", "shown"),
    [
        # 23:59 Taipei on the last day of September.
        ("2026-09-30T15:59:00Z", [MONTHLY_LIMIT]),
        # Midnight in Taipei: the month, and LINE's count, start again.
        ("2026-09-30T16:00:00Z", []),
    ],
)
@pytest.mark.asyncio
async def test_the_monthly_limit_clears_when_the_taipei_month_turns(
    when: str, shown: list[str]
) -> None:
    database, gate = await a_gate("monthly_limit", visit_day="2026-09-30")
    await tick(gate, at(0, day="2026-09-30"))

    await gate.scheduled_tick(when)

    assert await reasons(database) == shown


@pytest.mark.asyncio
async def test_ending_the_visit_clears_the_delivery_reason_but_not_the_limit() -> None:
    database, gate = await a_gate("unknown")
    for minute in range(5):
        await tick(gate, at(minute))
    await gate.set_test_line_mode("monthly_limit")
    await set_checked_in(gate, 8)
    await tick(gate, at(5))
    assert await reasons(database) == [MONTHLY_LIMIT, MAY_NOT_HAVE_ARRIVED]

    assert await gate.stop_visit("v1", at(6)) == "ended"

    assert await reasons(database) == [MONTHLY_LIMIT]


@pytest.mark.asyncio
async def test_neither_reason_creates_an_organizer_notice() -> None:
    database, gate = await a_gate("unknown")
    for minute in range(6):
        await tick(gate, at(minute))
    await gate.set_test_line_mode("monthly_limit")
    await set_checked_in(gate, 8)
    await tick(gate, at(6))
    await tick(gate, at(7))

    kinds = {event["event_kind"] for event in (await gate.test_snapshot())["events"]}
    assert not kinds & set(ORGANIZER_NOTICE_KINDS)


@pytest.mark.asyncio
async def test_a_final_message_out_of_tries_keeps_its_reason_on_the_ended_visit() -> (
    None
):
    database, gate = await a_gate("accepted")
    await tick(gate, at(0))
    # The number leaves the list, which ends the visit with a final message.
    await gate.set_test_line_mode("unknown")
    assert await gate.set_test_observation(
        40, progress={"called_in_session": True, "numbers": [[1, "checked_in", None]]}
    )
    for minute in range(1, 10):
        await tick(gate, at(minute))

    (final,) = [
        event
        for event in (await gate.test_snapshot())["events"]
        if event["event_kind"].startswith("left_list")
    ]
    assert (final["outcome"], final["attempt_count"]) == ("failed", 5)
    assert await reasons(database) == [MAY_NOT_HAVE_ARRIVED]
    # A failed final message no longer holds back the visit's deletion.
    await gate.scheduled_tick("2026-09-29T17:00:00Z")
    assert await stored_visit(database) is None


ACKNOWLEDGE = "/api/organizer/visits/{}/attention-reasons/{}/acknowledge"
NOW = datetime(2026, 9, 27, 13, 10, tzinfo=timezone.utc)


@asynccontextmanager
async def an_organizer(
    database: LocalD1, gate: SystemSendGate
) -> AsyncIterator[tuple[AsyncClient, dict[str, str]]]:
    """A signed-in organizer of the Worker app over the gate's own database."""
    store = CloudflareD1Store(database)
    secret = "line-delivery-test-secret-with-at-least-32-bytes"
    app = create_app(
        settings={
            "session_secret": secret,
            "organizer_subjects": {"organizer"},
            "line_login_channel_id": "local",
            "line_login_channel_secret": "local-secret",
            "line_login_redirect_uri": "https://family.example/auth/line/callback",
        },
        identity_repository=IdentityRepository(store),
        visit_repository=VisitRepository(store),
        send_gate=gate,
        clock=NOW.timestamp,
    )
    session = issue_session("organizer", "organizer", secret, now=int(NOW.timestamp()))
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    ) as http:
        http.cookies.set(SESSION_COOKIE_NAME, session.value)
        http.cookies.set(CSRF_COOKIE_NAME, session.csrf_token)
        yield http, {"x-csrf-token": session.csrf_token}


async def shown_reasons(http: AsyncClient) -> list[dict[str, Any]]:
    listing = await http.get("/api/organizer/visits")
    assert listing.status_code == 200, listing.text
    (visit,) = listing.json()["visits"]
    return visit["attention_reasons"]


async def a_visit_with_both_reasons() -> tuple[LocalD1, SystemSendGate]:
    database, gate = await a_gate("unknown")
    for minute in range(5):
        await tick(gate, at(minute))
    await gate.set_test_line_mode("monthly_limit")
    await set_checked_in(gate, 8)
    await tick(gate, at(5))
    return database, gate


NAMED = {
    "code": MAY_NOT_HAVE_ARRIVED,
    "detail": {"recipient": "Synthetic recipient"},
    "actions": ["acknowledge"],
}
LIMIT = {"code": MONTHLY_LIMIT, "detail": None, "actions": []}


@pytest.mark.asyncio
async def test_acknowledging_clears_one_reason_and_answers_the_rest() -> None:
    database, gate = await a_visit_with_both_reasons()
    before = await version(database)

    async with an_organizer(database, gate) as (http, headers):
        assert await shown_reasons(http) == [LIMIT, NAMED]
        status = await http.get("/api/organizer/scheduler/status")
        assert status.json()["line_monthly_limit"] is True
        answer = await http.post(
            ACKNOWLEDGE.format("v1", MAY_NOT_HAVE_ARRIVED), headers=headers
        )
        again = await http.post(
            ACKNOWLEDGE.format("v1", MAY_NOT_HAVE_ARRIVED), headers=headers
        )
        shown = await shown_reasons(http)

    assert answer.status_code == 200
    assert answer.json() == {"attention_reasons": [LIMIT]}
    assert again.json() == {"attention_reasons": [LIMIT]}
    assert shown == [LIMIT]
    assert await version(database) == before + 1


@pytest.mark.parametrize("code", [MONTHLY_LIMIT, "clinic_cancelled", "no_such_reason"])
@pytest.mark.asyncio
async def test_a_reason_that_cannot_be_acknowledged_is_refused(code: str) -> None:
    database, gate = await a_visit_with_both_reasons()
    before = await version(database)

    async with an_organizer(database, gate) as (http, headers):
        refused = await http.post(ACKNOWLEDGE.format("v1", code), headers=headers)
        shown = await shown_reasons(http)

    assert refused.status_code == 409
    assert refused.json() == {"error": {"code": "visit_action_not_allowed"}}
    assert shown == [LIMIT, NAMED]
    assert await version(database) == before


@pytest.mark.asyncio
async def test_acknowledging_needs_the_organizer_s_token_and_a_visit_that_exists() -> (
    None
):
    database, gate = await a_visit_with_both_reasons()

    async with an_organizer(database, gate) as (http, headers):
        forged = await http.post(ACKNOWLEDGE.format("v1", MAY_NOT_HAVE_ARRIVED))
        unknown = await http.post(
            ACKNOWLEDGE.format("nowhere", MAY_NOT_HAVE_ARRIVED), headers=headers
        )
        shown = await shown_reasons(http)

    assert forged.status_code == 403
    assert unknown.status_code == 404
    assert shown == [LIMIT, NAMED]


async def a_second_recipient(database: LocalD1, gate: SystemSendGate) -> None:
    database.connection.execute(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
        friendship_checked_at, active, created_at) VALUES
        ('r2', 'U00000000000000000000000000000002', '媽媽', ?, ?, 1, ?)""",
        (at(0), at(0), at(0)),
    )
    database.connection.execute(
        "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)"
        " VALUES ('v1', 'r2', ?)",
        (at(0),),
    )
    await accept_database_edits(gate)


@pytest.mark.asyncio
async def test_a_removed_recipient_is_no_longer_named() -> None:
    database, gate = await a_gate("unknown")
    await a_second_recipient(database, gate)
    for minute in range(5):
        await tick(gate, at(minute))

    async with an_organizer(database, gate) as (http, _):
        (both,) = await shown_reasons(http)
        assert await gate.remove_visit_recipient("v1", "r2", at(6)) == "done"
        (one,) = await shown_reasons(http)

    assert sorted(both["detail"]["recipient"].split("、")) == [
        "Synthetic recipient",
        "媽媽",
    ]
    assert one == NAMED


class NotDueReader:
    """The hospital's reader between two reads: no page, nothing to decide."""

    async def observe(self, scope, now):
        return ReadSkipped("not_due")

    async def observe_for_start(self, scope, now):
        return ReadSkipped("not_due")


@pytest.mark.asyncio
async def test_a_tick_with_no_read_to_judge_still_retries() -> None:
    database, gate = await a_gate("unknown")
    await tick(gate, at(0))
    gate.hospital_reader_override = NotDueReader()

    for minute in range(1, 5):
        await tick(gate, at(minute))

    (event,) = (await gate.test_snapshot())["events"]
    assert (event["outcome"], event["attempt_count"]) == ("failed", 5)
    assert await reasons(database) == [MAY_NOT_HAVE_ARRIVED]


@pytest.mark.asyncio
async def test_acknowledging_clears_no_name_the_page_had_not_shown() -> None:
    database, gate = await a_gate("unknown")
    for minute in range(5):
        await tick(gate, at(minute))
    acknowledge = ACKNOWLEDGE.format("v1", MAY_NOT_HAVE_ARRIVED)

    async with an_organizer(database, gate) as (http, headers):
        (seen,) = await shown_reasons(http)
        assert seen == NAMED
        # The second recipient's message runs out of tries behind the open page.
        await a_second_recipient(database, gate)
        for minute in range(5, 10):
            await tick(gate, at(minute))
        before = await version(database)

        stale = await http.post(
            acknowledge, headers=headers, json={"detail": seen["detail"]}
        )
        (both,) = stale.json()["attention_reasons"]
        kept = await version(database)
        fresh = await http.post(
            acknowledge, headers=headers, json={"detail": both["detail"]}
        )

    assert stale.status_code == 200
    assert both["detail"] == {"recipient": "Synthetic recipient、媽媽"}
    assert kept == before
    assert fresh.json() == {"attention_reasons": []}
    assert await version(database) == before + 1


@pytest.mark.asyncio
async def test_acknowledging_a_reason_that_has_since_grown_removes_nothing() -> None:
    database, gate = await a_gate("unknown")
    for minute in range(5):
        await tick(gate, at(minute))
    repository = VisitRepository(CloudflareD1Store(database))
    (read,) = (await repository.attention_reasons())["v1"]
    await a_second_recipient(database, gate)
    for minute in range(5, 10):
        await tick(gate, at(minute))
    before = await version(database)

    await repository.acknowledge_attention_reason("v1", read)

    assert await reasons(database) == [MAY_NOT_HAVE_ARRIVED]
    assert await version(database) == before


class LineByRecipient:
    """LINE's HTTP boundary, answering each recipient with their own status."""

    def __init__(self) -> None:
        self.status: dict[str, int] = {}

    async def post(self, url: str, *, headers: dict[str, str], body: str):
        status = self.status[json.loads(body)["to"]]
        return LinePushHttpResponse(
            status_code=status,
            body='{"message":"You have reached your monthly limit."}'
            if status == 429
            else "",
            request_id="fixture",
        )


@pytest.mark.asyncio
async def test_a_retry_line_had_already_accepted_does_not_clear_the_limit() -> None:
    database, gate = await a_gate("unknown")
    await a_second_recipient(database, gate)
    await tick(gate, at(0))
    line = LineByRecipient()
    gate.env.update(
        NIY006_LOCAL_TEST_MODE="0",
        NIY_ENVIRONMENT="staging",
        NIY_LIVE="true",
        LINE_BOT_BASIC_ID="@111aaaaa",
        LINE_CHANNEL_ACCESS_TOKEN="fixture-token",
    )
    gate.line_transport = line
    gate.line_bot_info = FakeBotInfo({"fixture-token": "@111aaaaa"})
    gate.hospital_reader_override = NotDueReader()
    subjects = dict(
        database.connection.execute("SELECT id, line_subject FROM recipients")
    )
    line.status = {subjects["r1"]: 500, subjects["r2"]: 429}
    await tick(gate, at(1))
    assert await reasons(database) == [MONTHLY_LIMIT]

    # LINE's answer to a retry key it accepted before.
    line.status = {subjects["r1"]: 409}
    answered = await tick(gate, at(2))

    assert answered["accepted"] == 1
    outcomes = dict(
        database.connection.execute("SELECT recipient_id, outcome FROM outbound_events")
    )
    assert outcomes == {"r1": "accepted", "r2": "failed"}
    assert await reasons(database) == [MONTHLY_LIMIT]
    assert (await gate.scheduler_status(at(2)))["line_monthly_limit"] is True


@pytest.mark.asyncio
async def test_the_status_keeps_the_limit_after_its_visit_is_deleted() -> None:
    database, gate = await a_gate("monthly_limit", visit_day="2026-09-10")
    await tick(gate, at(0, day="2026-09-10"))
    assert await gate.stop_visit("v1", at(1, day="2026-09-10")) == "ended"
    await gate.scheduled_tick(at(2, day="2026-09-12"))
    assert await stored_visit(database) is None

    async def limited(when: str) -> bool:
        return (await gate.scheduler_status(when))["line_monthly_limit"]

    assert await limited(at(3, day="2026-09-12"))
    # The last minute of September in Taipei, and the first of October.
    assert await limited("2026-09-30T15:59:00Z")
    assert not await limited("2026-09-30T16:00:00Z")

    await seed(gate, visit_id="v2", visit_day="2026-09-20", now=at(0, day="2026-09-20"))
    await gate.set_test_line_mode("accepted")
    sent = await tick(gate, at(1, day="2026-09-20"))

    assert sent["accepted"] == 1
    assert not await limited(at(1, day="2026-09-20"))
