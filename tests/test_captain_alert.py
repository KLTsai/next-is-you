"""The captain gets one LINE alert when sending is interrupted (#240, #423).

Fixture/mock evidence: a live send gate over the local database, with a
recording LINE transport and a fixture hospital page. No network.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import pytest

from local_d1 import LocalD1
from next_is_you.line_messaging import LinePushHttpResponse
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from ntuh_reader_support import PAGE, FakeSource, active_visit, taipei
from send_gate_support import Clock, LocalContext, LocalDurableStorage
from visit_states import store_reminder

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

ACCOUNT = "@111aaaaa"
# `active_visit`'s one recipient has this LINE ID, so the captain is also a
# recipient of the running visit (#257).
CAPTAIN = "U" + "0" * 32


# LINE's 429 body once the month's messages are used up.
MONTHLY_LIMIT_BODY = '{"message":"You have reached your monthly limit."}'


class Line:
    """LINE's push API: records each push and answers as the test says."""

    def __init__(self) -> None:
        self.pushes: list[dict[str, Any]] = []
        self.answer: LinePushHttpResponse | Exception = LinePushHttpResponse(200)
        self.on_push: Callable[[], None] | None = None

    async def post(
        self, url: str, *, headers: dict[str, str], body: str
    ) -> LinePushHttpResponse:
        self.pushes.append(json.loads(body))
        action, self.on_push = self.on_push, None
        if action is not None:
            action()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def texts(self) -> list[str]:
        return [push["messages"][0]["text"] for push in self.pushes]


class BotInfo:
    def __init__(self, account: str | None = ACCOUNT) -> None:
        self.account = account

    async def basic_id(self, channel_access_token: str) -> str | None:
        return self.account


async def live_gate(**overrides: str) -> tuple[SystemSendGate, LocalD1, Line]:
    """A live gate with one running visit and one reminder waiting to be sent."""
    database = LocalD1()
    env: dict[str, Any] = {
        "DB": database,
        "NIY_ENVIRONMENT": "staging",
        "NIY_LIVE": "true",
        "LINE_BOT_BASIC_ID": ACCOUNT,
        "LINE_CHANNEL_ACCESS_TOKEN": "fixture-token",
        "CAPTAIN_LINE_ID": CAPTAIN,
        "ORGANIZER_LINE_SUBJECTS": CAPTAIN,
        **overrides,
    }
    gate = SystemSendGate(LocalContext(LocalDurableStorage()), env)
    line = Line()
    gate.ntuh_fetcher = FakeSource(PAGE)
    gate.line_transport = line
    gate.line_bot_info = BotInfo()
    await active_visit(database, gate)
    repository = VisitRepository(CloudflareD1Store(database))
    assert 1 == await store_reminder(repository, "checked_in", visit_id="d1")
    return gate, database, line


async def tick(gate: SystemSendGate, minute: int = 2) -> dict[str, Any]:
    return await gate.scheduled_tick(taipei(15, minute).isoformat())


@pytest.mark.asyncio
async def test_an_interruption_alerts_the_captain_once_and_a_second_cause_does_not():
    gate, database, line = await live_gate()

    await gate.hold_for_reconciliation()

    (alert,) = line.pushes
    assert alert["to"] == CAPTAIN
    assert line.texts() == ["LINE 通知已暫停發送。\n原因：手動暫停了發送。"]
    status = await gate.scheduler_status()
    assert status["captain_alert_failure"] is None

    # A second cause while already interrupted: an outside change, then ticks.
    database.connection.execute("UPDATE visits SET near_last_current_number = 70")
    await gate.hold_for_reconciliation()
    await tick(gate)
    assert len(line.pushes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "failure"),
    [
        (LinePushHttpResponse(400), "line_refused"),
        (LinePushHttpResponse(401), "line_refused"),
        # A rate limit without the monthly-limit body is an ordinary refusal.
        (
            LinePushHttpResponse(429, body='{"message":"Too many requests"}'),
            "line_refused",
        ),
        (LinePushHttpResponse(500), "line_unconfirmed"),
        (TimeoutError("unreachable"), "line_unconfirmed"),
    ],
)
async def test_an_alert_line_refuses_or_cannot_be_reached_shows_why(answer, failure):
    gate, _, line = await live_gate()
    line.answer = answer

    await gate.hold_for_reconciliation()

    assert (await gate.scheduler_status())["captain_alert_failure"] == failure
    assert await gate.sending_interrupted() is True
    await tick(gate)
    assert len(line.pushes) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env", "failure"),
    [
        ({"CAPTAIN_LINE_ID": ""}, "captain_not_set"),
        ({"ORGANIZER_LINE_SUBJECTS": "U" + "1" * 32}, "captain_not_organizer"),
        (
            {"CAPTAIN_LINE_ID": "captain", "ORGANIZER_LINE_SUBJECTS": "captain"},
            "captain_id_invalid",
        ),
        ({"LINE_CHANNEL_ACCESS_TOKEN": ""}, "line_token_missing"),
    ],
)
async def test_an_alert_that_cannot_be_sent_shows_why(env, failure):
    gate, _, line = await live_gate(**env)

    await gate.hold_for_reconciliation()

    assert line.pushes == []
    assert (await gate.scheduler_status())["captain_alert_failure"] == failure
    assert await gate.sending_interrupted() is True


@pytest.mark.asyncio
async def test_a_sender_that_raises_leaves_the_interruption_and_an_unconfirmed_alert():
    gate, _, line = await live_gate()

    class Broken:
        async def basic_id(self, channel_access_token: str) -> str | None:
            raise RuntimeError("cut short")

    gate.line_bot_info = Broken()

    await gate.hold_for_reconciliation()

    gate.line_bot_info = BotInfo()
    assert (await gate.scheduler_status())["captain_alert_failure"] == (
        "line_unconfirmed"
    )
    assert await gate.sending_interrupted() is True
    assert line.pushes == []


@pytest.mark.asyncio
async def test_a_monthly_limit_429_is_attempted_once_and_shown():
    gate, _, line = await live_gate()
    line.answer = LinePushHttpResponse(429, body=MONTHLY_LIMIT_BODY)

    await gate.hold_for_reconciliation()
    for minute in (2, 3, 4):
        await tick(gate, minute)

    assert len(line.pushes) == 1
    status = await gate.scheduler_status()
    assert status["captain_alert_failure"] == "monthly_limit_reached"


@pytest.mark.asyncio
async def test_during_an_interruption_only_the_alert_goes_out_not_the_captains_reminder():
    gate, _, line = await live_gate()

    await gate.hold_for_reconciliation()
    for minute in (2, 3, 4):
        assert (await tick(gate, minute))["held"] is True

    # The queued reminder is the captain's own (#257), and it stays unsent.
    assert [push["to"] for push in line.pushes] == [CAPTAIN]
    assert line.texts() == ["LINE 通知已暫停發送。\n原因：手動暫停了發送。"]


@pytest.mark.asyncio
async def test_before_live_the_alert_reaches_the_captain_and_nothing_else_is_sent():
    gate, _, line = await live_gate(NIY_LIVE="false")

    # Nothing goes out without an interruption, the queued reminder included.
    for minute in (2, 3):
        assert (await tick(gate, minute))["held"] is True
    assert line.pushes == []

    await gate.hold_for_reconciliation()
    for minute in (4, 5, 6):
        await tick(gate, minute)

    # The queued reminder is the captain's own as a recipient (#257).
    assert [push["to"] for push in line.pushes] == [CAPTAIN]
    assert line.texts() == ["LINE 通知已暫停發送。\n原因：手動暫停了發送。"]
    status = await gate.scheduler_status()
    assert status["captain_alert_failure"] is None
    assert status["live"] is False
    assert status["line_unavailable_reason"] == "not_live"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env", "account", "failure"),
    [
        ({"LINE_CHANNEL_ACCESS_TOKEN": ""}, ACCOUNT, "line_token_missing"),
        ({"LINE_BOT_BASIC_ID": ""}, ACCOUNT, "line_account_not_committed"),
        ({}, "@222bbbbb", "line_token_other_account"),
        ({}, None, "line_account_unverified"),
    ],
)
async def test_before_live_an_alert_needs_the_environments_own_account(
    env, account, failure
):
    gate, _, line = await live_gate(NIY_LIVE="false", **env)
    gate.line_bot_info = BotInfo(account)

    await gate.hold_for_reconciliation()
    await tick(gate)

    assert line.pushes == []
    assert (await gate.scheduler_status())["captain_alert_failure"] == failure


OUTSIDE_CHANGE = "UPDATE visits SET near_last_current_number = 70"


async def manual_hold(gate: SystemSendGate, database: LocalD1, line: Line) -> None:
    await gate.hold_for_reconciliation()


async def record_changed(gate: SystemSendGate, database: LocalD1, line: Line) -> None:
    # The first tick sends the reminder and stores the digest.
    await tick(gate, 2)
    database.connection.execute(OUTSIDE_CHANGE)
    await tick(gate, 3)


async def changed_during_send(
    gate: SystemSendGate, database: LocalD1, line: Line
) -> None:
    line.on_push = lambda: database.connection.execute(OUTSIDE_CHANGE)
    await tick(gate, 2)


async def result_unrecorded(
    gate: SystemSendGate, database: LocalD1, line: Line
) -> None:
    line.on_push = lambda: database.connection.execute(
        "UPDATE outbound_events SET outcome = 'failed'"
    )
    await tick(gate, 2)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cause", "reason", "text"),
    [
        (manual_hold, "manual_hold", "手動暫停了發送。"),
        (record_changed, "d1_ledger_mismatch", "發送紀錄有變動，系統無法確認原因。"),
        (
            changed_during_send,
            "d1_ledger_changed_during_send",
            "發送途中，發送紀錄有變動，系統無法確認原因。",
        ),
        (
            result_unrecorded,
            "outbox_settlement_missing",
            "有一則 LINE 通知發送後，結果沒有記錄下來。",
        ),
    ],
)
async def test_each_gate_cause_records_and_alerts_its_own_reason(
    cause, reason, text, monkeypatch
):
    clock = Clock(taipei(15, 3))
    clock.freeze_gate(monkeypatch)
    gate, database, line = await live_gate()

    await cause(gate, database, line)

    status = await gate.scheduler_status()
    assert status["interruption_reason"] == reason
    assert status["interruption_reason_text"] == text
    assert status["interruption_started_at"] == clock.now.isoformat()
    assert line.pushes[-1]["to"] == CAPTAIN
    assert line.texts()[-1] == f"LINE 通知已暫停發送。\n原因：{text}"
    assert sum("暫停發送" in sent for sent in line.texts()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", ["", "a_reason_from_later"])
async def test_an_unknown_or_empty_reason_reads_as_none_recorded(stored):
    gate, _, _ = await live_gate()
    await gate.ctx.storage.put("recovery_hold", True)
    await gate.ctx.storage.put("recovery_hold_reason", stored)

    status = await gate.scheduler_status()

    assert status["interruption_reason_text"] == "沒有記錄到原因。"
    assert status["captain_alert_failure"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("callback", "link"),
    [
        (
            "https://staging.family.example/auth/line/callback",
            "https://staging.family.example/?panel=paused-service",
        ),
        (
            "https://family.example:8443/auth/line/callback",
            "https://family.example:8443/?panel=paused-service",
        ),
    ],
)
async def test_the_alert_links_the_environments_own_organizer_page(callback, link):
    gate, _, line = await live_gate(LINE_LOGIN_REDIRECT_URI=callback)

    await gate.hold_for_reconciliation()

    assert line.texts() == [f"LINE 通知已暫停發送。\n原因：手動暫停了發送。\n{link}"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "callback",
    [
        "",
        "http://family.example/auth/line/callback",
        "https://user@family.example/auth/line/callback",
        "https://family.example/elsewhere",
        "https://family.example/auth/line/callback?next=//other.example",
        "https://family.example:bad/auth/line/callback",
    ],
)
async def test_an_alert_without_a_valid_callback_goes_out_without_a_link(callback):
    gate, _, line = await live_gate(LINE_LOGIN_REDIRECT_URI=callback)

    await gate.hold_for_reconciliation()

    assert line.texts() == ["LINE 通知已暫停發送。\n原因：手動暫停了發送。"]
    assert (await gate.scheduler_status())["captain_alert_failure"] is None
