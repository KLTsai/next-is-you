"""A family message is sent only while the latest read still supports it (#294).

Fixture/mock: the send gate's ticks over the scripted reader and LINE, on the
real migrations.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import pytest

from local_d1 import MIGRATIONS, LocalD1
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.scheduler import OutboxScheduler
from next_is_you.send_gate import SystemSendGate
from send_gate_support import (
    RecordingLine,
    a_paused_service,
    accept_database_edits,
    make_gate,
    seed,
    tick,
)
from visit_states import store_reminder

PATIENT = 35
CALLED_SOON = "快叫到了"
ALREADY_CALLED = "已經叫過了"


def at(minute: int) -> str:
    return f"2026-09-27T13:{minute:02d}:00Z"


async def a_visit() -> tuple[LocalD1, SystemSendGate, VisitRepository]:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=PATIENT)
    return database, gate, VisitRepository(CloudflareD1Store(database))


async def show(
    gate: SystemSendGate, highest: int, *, own: str = "not_checked_in"
) -> None:
    """Script a number-order page: the highest called and the patient's status."""
    assert await gate.set_test_observation(
        highest,
        progress={
            "called_in_session": True,
            "highest_called_number": highest,
            "numbers": [[PATIENT, own, None]],
        },
    )


async def queue_without_sending(
    gate: SystemSendGate, repository: VisitRepository, minute: int
) -> None:
    """A tick cut short after its commit: the message is stored and not requested."""
    now = datetime.fromisoformat(at(minute).replace("Z", "+00:00"))
    scheduler = OutboxScheduler(
        repository,
        gate.hospital_reader(),
        RecordingLine("accepted"),
        lambda: now,
        a_paused_service(),
    )
    await scheduler.prepare_tick(now)


async def events(gate: SystemSendGate) -> list[dict]:
    """The send record as the gate's snapshot shows it, oldest first."""
    return (await gate.test_snapshot())["events"]


async def requested_texts(gate: SystemSendGate) -> list[str]:
    return [
        json.loads(item["body"])["messages"][0]["text"]
        for item in (await gate.test_snapshot())["line_requests"]
    ]


@pytest.mark.asyncio
async def test_after_an_interruption_only_the_passed_message_is_sent():
    database, gate, repository = await a_visit()
    await show(gate, 27)
    await queue_without_sending(gate, repository, 0)
    # The send interruption, and the captain's resume.
    await accept_database_edits(gate)

    await show(gate, 38)
    await tick(gate, at(30))

    (text,) = await requested_texts(gate)
    assert ALREADY_CALLED in text
    assert [(row["event_kind"], row["outcome"]) for row in await events(gate)] == [
        ("check_in_soon", "cancelled"),
        ("passed", "accepted"),
    ]


UNAVAILABLE_TEXT = "目前無法取得診間候診進度"


async def lose_the_page(gate: SystemSendGate) -> None:
    assert await gate.set_test_observation(None, False)


async def queue_unavailable(
    gate: SystemSendGate, repository: VisitRepository, first_minute: int
) -> None:
    """Three unusable reads in a row owe the unavailable message (#168)."""
    await lose_the_page(gate)
    for minute in range(first_minute, first_minute + 3):
        await queue_without_sending(gate, repository, minute)
    await accept_database_edits(gate)


@pytest.mark.asyncio
async def test_a_queued_unavailable_message_is_not_sent_once_the_page_is_back():
    database, gate, repository = await a_visit()
    await queue_unavailable(gate, repository, 0)

    await show(gate, 2)
    await tick(gate, at(3))

    assert await requested_texts(gate) == []
    assert [(row["event_kind"], row["outcome"]) for row in await events(gate)] == [
        ("unavailable", "cancelled")
    ]


@pytest.mark.asyncio
async def test_an_unavailable_message_cancelled_before_any_request_is_sent_later():
    database, gate, repository = await a_visit()
    await queue_unavailable(gate, repository, 0)
    await show(gate, 2)
    await tick(gate, at(3))

    await lose_the_page(gate)
    for minute in range(10, 15):
        await tick(gate, at(minute))

    (text,) = await requested_texts(gate)
    assert UNAVAILABLE_TEXT in text
    assert [row["outcome"] for row in await events(gate)] == ["cancelled", "accepted"]


@pytest.mark.asyncio
async def test_an_unavailable_message_cancelled_after_a_request_is_not_sent_again():
    database, gate, _ = await a_visit()
    await gate.set_test_line_mode("unknown")
    await lose_the_page(gate)
    for minute in range(3):
        await tick(gate, at(minute))
    await show(gate, 2)
    await tick(gate, at(3))
    await gate.set_test_line_mode("accepted")

    await lose_the_page(gate)
    for minute in range(10, 15):
        await tick(gate, at(minute))

    assert len(await requested_texts(gate)) == 1
    assert [row["outcome"] for row in await events(gate)] == ["cancelled"]


@pytest.mark.asyncio
@pytest.mark.parametrize("requested", [0, 1])
async def test_only_a_requested_cancelled_message_counts_toward_the_cap(requested):
    database, _, repository = await a_visit()
    database.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at, attempt_count) VALUES "
        "('gone', 'v1', 'r1', 'unavailable', 'k-gone', '{}', 'cancelled', ?, ?)",
        (at(0), requested),
    )
    kinds = (
        "check_in_soon",
        "passed",
        "checked_in",
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list_not_checked_in",
    )
    stored = [await store_reminder(repository, kind) for kind in kinds]
    # The eighth: the cancelled one took a place only if it was requested.
    eighth = await store_reminder(repository, "left_list")

    assert stored == [1] * 7
    assert eighth == 1 - requested
    state = await repository.reminder_state("v1")
    assert state.stored.counted("r1") == 8
    assert state.stored.has("r1", "unavailable") is bool(requested)


@pytest.mark.asyncio
async def test_a_cancelled_retry_is_not_retried_counts_and_raises_no_reason():
    """With #137: the retry limit and its reason stay out of a cancellation."""
    database, gate, repository = await a_visit()
    await gate.set_test_line_mode("unknown")
    await show(gate, 27)
    # Four requests, one short of the fifth and last.
    for minute in range(4):
        await tick(gate, at(minute))

    await gate.set_test_line_mode("accepted")
    await show(gate, 38)
    await tick(gate, at(10))
    await tick(gate, at(11))

    texts = await requested_texts(gate)
    assert [CALLED_SOON in text for text in texts] == [True] * 4 + [False]
    assert [
        (row["event_kind"], row["outcome"], row["attempt_count"])
        for row in await events(gate)
    ] == [("check_in_soon", "cancelled", 4), ("passed", "accepted", 1)]
    state = await repository.reminder_state("v1")
    assert state.stored.counted("r1") == 2
    assert await repository.attention_reasons() == {}


@pytest.mark.asyncio
async def test_a_cancellation_is_recorded_with_its_cause_and_time_and_not_shown():
    """Local integration: the columns of migration 0012."""
    database, gate, repository = await a_visit()
    await show(gate, 27)
    await queue_without_sending(gate, repository, 0)
    await accept_database_edits(gate)

    await show(gate, 27, own="checked_in")
    await tick(gate, at(5))

    # No public interface shows the cancel time.
    cancelled = database.connection.execute(
        "SELECT outcome, cancel_cause, cancelled_at FROM outbound_events "
        "WHERE event_kind = 'check_in_soon'"
    ).fetchone()
    assert (
        cancelled["outcome"],
        cancelled["cancel_cause"],
        cancelled["cancelled_at"],
    ) == ("cancelled", "read_no_longer_supports", at(5))
    # The card counts the message sent, and nothing of the cancelled one.
    (card,) = await repository.organizer_visits()
    assert (
        card["notification_count"],
        card["accepted_count"],
        card["issue_count"],
    ) == (1, 1, 0)


@pytest.mark.asyncio
async def test_a_cancellation_or_new_figures_do_not_interrupt_sending():
    database, gate, repository = await a_visit()
    await gate.set_test_line_mode("unknown")
    await show(gate, 27)
    await tick(gate, at(0))
    await queue_unavailable(gate, repository, 1)

    await gate.set_test_line_mode("accepted")
    await show(gate, 38)
    results = [await tick(gate, at(minute)) for minute in (5, 6)]

    assert [result["held"] for result in results] == [False, False]
    assert await gate.sending_interrupted() is False
    assert [row["outcome"] for row in await events(gate)] == [
        "cancelled",
        "cancelled",
        "accepted",
    ]


@pytest.mark.asyncio
async def test_a_queued_message_goes_out_with_the_latest_figures():
    database, gate, repository = await a_visit()

    async def waiting(ahead: int) -> None:
        numbers = [[n, "checked_in", None] for n in range(PATIENT - ahead, PATIENT)]
        assert await gate.set_test_observation(
            20,
            progress={
                "called_in_session": True,
                "numbers": [*numbers, [PATIENT, "checked_in", None]],
            },
        )

    await waiting(12)
    await queue_without_sending(gate, repository, 0)
    await accept_database_edits(gate)
    await waiting(10)
    await tick(gate, at(5))

    (text,) = await requested_texts(gate)
    assert "前面約 10 人" in text
    assert await gate.sending_interrupted() is False


def test_the_migration_keeps_every_reminder_and_frees_only_unrequested_ones():
    """Local integration: 0019 over sent, skipped and cancelled reminders."""
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    migration = next(m for m in MIGRATIONS if m.name.startswith("0019_"))
    for earlier in MIGRATIONS:
        if earlier.name < "0019_":
            connection.executescript(earlier.read_text(encoding="utf-8"))
    connection.executescript(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            created_at) VALUES ('r1', 'line-1', 'Synthetic', 'x', 'x');
        INSERT INTO visits (id, hospital, visit_date, department_code, clinic_code,
            clinic_session, patient_number, state, created_at)
            VALUES ('v1', 'ntuh-main', '2026-09-27', 'SYN', 'SYN-1', 'afternoon',
            35, 'active', 'x');"""
    )

    def insert(kind: str, outcome: str, attempts: int, key: str) -> None:
        connection.execute(
            "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
            "retry_key, payload_json, outcome, created_at, attempt_count) "
            "VALUES (?, 'v1', 'r1', ?, ?, '{}', ?, 'x', ?)",
            (key, kind, key, outcome, attempts),
        )

    insert("check_in_soon", "accepted", 1, "sent")
    insert("passed", "skipped", 0, "skipped")
    insert("unavailable", "cancelled", 0, "never-requested")
    insert("checked_in", "cancelled", 2, "requested")

    def rows():
        return connection.execute(
            "SELECT * FROM outbound_events ORDER BY id"
        ).fetchall()

    before = rows()
    connection.executescript(migration.read_text(encoding="utf-8"))

    assert rows() == before
    for kind in ("check_in_soon", "passed", "checked_in"):
        with pytest.raises(sqlite3.IntegrityError):
            insert(kind, "pending", 0, f"again-{kind}")
    insert("unavailable", "pending", 0, "again-unavailable")
    # Sent, requested and the new one count: five more reach the cap of 8.
    for kind in (
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list",
        "left_list_not_checked_in",
    ):
        insert(kind, "pending", 0, kind)
    with pytest.raises(sqlite3.IntegrityError, match="cap of 8"):
        insert("moved_today", "pending", 0, "ninth")
