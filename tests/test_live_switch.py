"""Fixture/mock regressions for the live switch (#237).

An environment is live (GLOSSARY.md: Live) only when its committed config
says so. Live means it reads the hospital and sends LINE messages together;
not live means it does neither, except for the captain's pre-live read and the
send interruption alert (#240). A live environment still sends nothing while
its LINE token is missing or belongs to another Official Account, and the
status says why.
"""

from __future__ import annotations

from typing import Any

import pytest

from line_http_support import FakeBotInfo, RecordingLineTransport
from local_d1 import LocalD1
from next_is_you.send_gate import SystemSendGate
from ntuh_reader_support import (
    DAY,
    FakeSource,
    PAGE,
    active_visit,
    driven_gate,
    seed_ntuh,
    taipei,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import LocalContext, LocalDurableStorage
from visit_states import store_reminder

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

STAGING_ACCOUNT = "@111aaaaa"
PRODUCTION_ACCOUNT = "@222bbbbb"


TOKENS = {
    "staging-token": STAGING_ACCOUNT,
    "production-token": PRODUCTION_ACCOUNT,
    "unreadable-token": None,
}


def staging_env(database: LocalD1, **overrides: Any) -> dict[str, Any]:
    env: dict[str, Any] = {
        "DB": database,
        "NIY_ENVIRONMENT": "staging",
        "NIY006_LOCAL_TEST_MODE": "0",
        "NIY_LIVE": "true",
        "LINE_BOT_BASIC_ID": STAGING_ACCOUNT,
        "LINE_CHANNEL_ACCESS_TOKEN": "staging-token",
    }
    env.update(overrides)
    return {name: value for name, value in env.items() if value is not None}


async def live_gate(*, reminder_due: bool = False, **overrides: Any):
    """A live gate with a running visit; `reminder_due` queues a reminder to send."""
    database = LocalD1()
    source = FakeSource(PAGE)
    line = RecordingLineTransport()
    bot_info = FakeBotInfo(TOKENS)
    gate = SystemSendGate(
        LocalContext(LocalDurableStorage()), staging_env(database, **overrides)
    )
    gate.ntuh_fetcher = source
    gate.line_transport = line
    gate.line_bot_info = bot_info
    await active_visit(database, gate)
    if reminder_due:
        # A list read lists no numbers, so the reader owes no one a reminder.
        repository = VisitRepository(CloudflareD1Store(database))
        assert 1 == await store_reminder(repository, "checked_in", visit_id="d1")
    return gate, source, line, bot_info


def sent_events(gate: SystemSendGate) -> int:
    database = gate.env["DB"]
    return database.connection.execute(
        "SELECT COUNT(*) FROM outbound_events"
    ).fetchone()[0]


@pytest.mark.asyncio
async def test_live_environment_reads_the_hospital_and_sends() -> None:
    gate, source, line, _ = await live_gate(reminder_due=True)

    result = await gate.scheduled_tick(taipei(15, 2).isoformat())

    assert result["held"] is False
    assert source.urls, "a live environment reads the hospital"
    assert result["accepted"] == 1
    assert len(line.requests) == 1
    assert line.requests[0]["headers"]["Authorization"] == "Bearer staging-token"
    status = await gate.scheduler_status()
    assert status["live"] is True
    assert status["held"] is False
    assert status["hospital_reader_available"] is True
    assert status["line_unavailable_reason"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("live", [None, "false", "", "1", "yes", "TRUE", " true"])
async def test_not_live_environment_neither_reads_nor_sends_even_with_a_token(
    live,
) -> None:
    gate, source, line, bot_info = await live_gate(NIY_LIVE=live)

    result = await gate.scheduled_tick(taipei(15, 2).isoformat())

    assert result["held"] is True
    assert source.urls == []
    assert line.requests == []
    assert bot_info.lookups == []
    assert sent_events(gate) == 0
    status = await gate.scheduler_status()
    assert status == {
        "held": True,
        "live": False,
        "recovery_hold": False,
        "interruption_reason": None,
        "interruption_reason_text": None,
        "interruption_started_at": None,
        "captain_alert_failure": None,
        "last_tick_at": "2026-10-22T07:02:00+00:00",
        "hospital_reader_available": False,
        "line_unavailable_reason": "not_live",
        "line_monthly_limit": False,
        "reading_stops": [],
        "pre_live_read": {
            "available": True,
            "departments": [
                {"code": "OPH", "display_name": "眼科"},
                {"code": "MED", "display_name": "內科"},
            ],
            "sessions": ["morning", "afternoon", "evening"],
            "schedule_department": {"code": "MED", "display_name": "內科"},
            "last": None,
        },
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"LINE_CHANNEL_ACCESS_TOKEN": None}, "line_token_missing"),
        ({"LINE_CHANNEL_ACCESS_TOKEN": "   "}, "line_token_missing"),
        (
            {"LINE_CHANNEL_ACCESS_TOKEN": "production-token"},
            "line_token_other_account",
        ),
        ({"LINE_BOT_BASIC_ID": None}, "line_account_not_committed"),
        (
            {"LINE_CHANNEL_ACCESS_TOKEN": "unreadable-token"},
            "line_account_unverified",
        ),
    ],
)
async def test_live_environment_without_its_own_line_token_sends_nothing_and_says_why(
    overrides, reason
) -> None:
    gate, source, line, _ = await live_gate(**overrides)

    result = await gate.scheduled_tick(taipei(15, 2).isoformat())

    assert result["held"] is True
    assert result["line_unavailable_reason"] == reason
    assert line.requests == []
    assert source.urls == []
    assert sent_events(gate) == 0
    status = await gate.scheduler_status()
    assert status["live"] is True
    assert status["held"] is True
    assert status["line_unavailable_reason"] == reason


@pytest.mark.asyncio
async def test_a_verified_token_is_looked_up_once_until_it_changes() -> None:
    gate, _, line, bot_info = await live_gate(reminder_due=True)

    await gate.scheduled_tick(taipei(15, 2).isoformat())
    await gate.scheduled_tick(taipei(15, 3).isoformat())
    assert bot_info.lookups == ["staging-token"]

    gate.env["LINE_CHANNEL_ACCESS_TOKEN"] = "production-token"
    result = await gate.scheduled_tick(taipei(15, 4).isoformat())
    assert result["line_unavailable_reason"] == "line_token_other_account"
    assert bot_info.lookups == ["staging-token", "production-token"]
    assert len(line.requests) == 1


async def live_draft(**overrides: Any):
    """A live gate holding one draft and no running visit."""
    database = LocalD1()
    source = FakeSource(PAGE)
    gate = driven_gate(
        LocalContext(LocalDurableStorage()), staging_env(database, **overrides)
    )
    gate.ntuh_fetcher = source
    gate.line_transport = RecordingLineTransport()
    gate.line_bot_info = FakeBotInfo(TOKENS)
    await seed_ntuh(database, gate, "d1")
    return gate, source


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"NIY_LIVE": "false"},
        {"LINE_CHANNEL_ACCESS_TOKEN": None},
        {"LINE_CHANNEL_ACCESS_TOKEN": "production-token"},
    ],
    ids=["not live", "no token", "other account token"],
)
async def test_start_and_the_picker_read_no_hospital_while_nothing_can_be_sent(
    overrides,
) -> None:
    # Reading and sending go together: a visit started now would never get
    # a reminder, so Start is refused before the hospital is read.
    gate, source = await live_draft(**overrides)

    assert await gate.start_visit("d1", taipei(15, 0).isoformat()) == {
        "error": "observation_unavailable"
    }
    roster = await gate.list_clinics(
        "ntuh-main", "OPH", DAY.isoformat(), taipei(14, 0).isoformat()
    )
    assert roster == {"available": False, "reason": "no_observation", "clinics": []}
    assert source.urls == []
    assert (await gate.scheduler_status())["hospital_reader_available"] is False


@pytest.mark.asyncio
async def test_start_and_the_picker_read_the_hospital_once_live_with_its_own_token() -> (
    None
):
    gate, source = await live_draft()

    roster = await gate.list_clinics(
        "ntuh-main", "OPH", DAY.isoformat(), taipei(14, 0).isoformat()
    )
    assert roster["available"] is True
    assert source.urls


@pytest.mark.asyncio
@pytest.mark.parametrize("stopped", [False, True], ids=["running", "ended"])
async def test_resume_on_a_live_environment_carries_on_only_running_visits(
    stopped,
) -> None:
    gate, source, line, _ = await live_gate(reminder_due=True)
    assert await gate.hold_for_reconciliation()
    held = await gate.scheduled_tick(taipei(15, 2).isoformat())
    assert held["held"] is True
    assert source.urls == [] and line.requests == []
    if stopped:
        assert await gate.stop_visit("d1", taipei(15, 2).isoformat()) == "ended"

    assert await gate.resume_after_reconciliation(True)
    result = await gate.scheduled_tick(taipei(15, 3).isoformat())

    assert result["held"] is False
    assert len(line.requests) == (0 if stopped else 1)
    assert bool(source.urls) is not stopped
    visit = await VisitRepository(CloudflareD1Store(gate.env["DB"])).get_visit("d1")
    assert visit["state"] == ("ended" if stopped else "active")
