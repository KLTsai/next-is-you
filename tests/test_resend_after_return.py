"""A corrected visit sends again a kind the return to draft cancelled (#485).

Fixture/mock: the send gate over a synthetic hospital labelled "僅供測試" and the
local-test fake LINE sender, on the real migrations. The migration test is local
integration over SQLite. None of it is evidence about a real hospital or LINE.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from local_d1 import MIGRATIONS, LocalD1
from reader_alarm_support import TAIPEI
from running_visit_support import CLINIC, NOW, VISIT_DAY, Gate, a_running_visit
from send_gate_support import accept_database_edits
from synthetic_hospital import FULL_SCHEDULE_ID
from visit_states import store_reminder

from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSession, MatchQuery
from next_is_you.persistence import VisitRepository
from next_is_you.refusal_catalog import CONFIRMED_MISMATCHES, EndReason

NEW_CLINIC = "10/合成醫師甲/角膜"
ON_THE_VISIT_DAY = datetime(2026, 11, 27, 14, 0, tzinfo=TAIPEI)


def stored(database: LocalD1) -> list[dict]:
    return [
        dict(row)
        for row in database.connection.execute(
            "SELECT * FROM outbound_events ORDER BY rowid"
        )
    ]


async def request_texts(gate: Gate) -> list[str]:
    return [
        json.loads(item["body"])["messages"][0]["text"]
        for item in await gate.line_requests()
    ]


async def correct_and_start(gate: Gate, repository: VisitRepository) -> None:
    """The hospital moves the clinic; the organizer picks the new one and starts."""
    await repository.return_to_draft(
        "v1",
        MatchQuery(FULL_SCHEDULE_ID, "OPH", VISIT_DAY, ClinicSession.AFTERNOON, CLINIC),
        AttentionReason("doctor_moved"),
        NOW,
    )
    visit = await repository.get_visit("v1")
    assert visit is not None and visit["state"] == "draft"
    assert await repository.update_draft(
        visit_id="v1",
        hospital=FULL_SCHEDULE_ID,
        visit_day=VISIT_DAY,
        department_code="OPH",
        clinic_code=NEW_CLINIC,
        clinic_session="afternoon",
        patient_number=85,
        recipient_ids=("r1",),
        now=NOW,
    )
    assert await repository.lifecycle.start("v1", NOW)
    # The edits above bypass the gate; reconcile them as an operator does.
    await accept_database_edits(gate.gate)


@pytest.mark.asyncio
async def test_a_cancelled_kind_is_sent_once_for_the_corrected_clinic(monkeypatch):
    gate = Gate(monkeypatch)
    repository = await a_running_visit(gate.database)
    # Requested, outcome unknown: it was waiting for a retry when the doctor moved.
    await gate.gate.set_test_line_mode("unknown")
    await gate.tick(ON_THE_VISIT_DAY)
    await correct_and_start(gate, repository)
    (cancelled,) = stored(gate.database)
    assert (cancelled["outcome"], cancelled["cancel_cause"]) == (
        "cancelled",
        "doctor_moved",
    )
    await gate.gate.set_test_line_mode("accepted")

    for minute in (5, 8):
        await gate.tick(ON_THE_VISIT_DAY + timedelta(minutes=minute))

    first, again = await request_texts(gate)
    assert f"{CLINIC}：" in first
    assert f"{NEW_CLINIC}：" in again
    kept, resent = stored(gate.database)
    assert kept == cancelled
    assert (resent["event_kind"], resent["outcome"]) == (
        cancelled["event_kind"],
        "accepted",
    )


@pytest.mark.asyncio
async def test_a_kind_accepted_before_the_return_is_not_sent_again(monkeypatch):
    gate = Gate(monkeypatch)
    repository = await a_running_visit(gate.database)
    await gate.tick(ON_THE_VISIT_DAY)
    await correct_and_start(gate, repository)

    await gate.tick(ON_THE_VISIT_DAY + timedelta(minutes=5))

    assert len(await request_texts(gate)) == 1
    assert [row["outcome"] for row in stored(gate.database)] == ["accepted"]


def insert(
    database: sqlite3.Connection,
    kind: str,
    outcome: str,
    attempts: int = 0,
    cause: str | None = None,
    *,
    key: str,
) -> None:
    database.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at, attempt_count, cancel_cause) "
        "VALUES (?, 'v1', 'r1', ?, ?, '{}', ?, '2026-11-25T02:15:00Z', ?, ?)",
        (key, kind, key, outcome, attempts, cause),
    )


# Each holds its kind: sent in any way, or cancelled for another cause.
HELD = (
    ("accepted", 1, None),
    ("failed", 1, None),
    ("skipped", 0, None),
    ("superseded", 0, None),
    ("unknown", 1, None),
    ("cancelled", 1, "read_no_longer_supports"),
    ("cancelled", 1, EndReason.ORGANIZER_STOPPED.value),
    ("cancelled", 1, None),
)


@pytest.mark.asyncio
@pytest.mark.parametrize("cause", sorted(CONFIRMED_MISMATCHES))
async def test_only_a_mismatch_cancelled_reminder_frees_a_requested_kind(cause):
    database = LocalD1()
    repository = await a_running_visit(database)
    insert(database.connection, "getting_close", "cancelled", 2, cause, key="moved")

    state = await repository.reminder_state("v1")
    assert not state.stored.has("r1", "getting_close")
    assert state.stored.counted("r1") == 1
    assert await store_reminder(repository, "getting_close") == 1
    # Two live ones of one kind are still refused.
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert(database.connection, "getting_close", "pending", key="twice")


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome, attempts, cause", HELD)
async def test_every_other_reminder_still_holds_its_kind(outcome, attempts, cause):
    database = LocalD1()
    repository = await a_running_visit(database)
    insert(database.connection, "getting_close", outcome, attempts, cause, key="held")

    assert (await repository.reminder_state("v1")).stored.has("r1", "getting_close")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        insert(database.connection, "getting_close", "pending", key="twice")


@pytest.mark.asyncio
async def test_the_cap_still_counts_a_requested_reminder_cancelled_by_the_return():
    database = LocalD1()
    repository = await a_running_visit(database)
    insert(database.connection, "checked_in", "cancelled", 1, "doctor_moved", key="a")
    insert(database.connection, "passed", "cancelled", 0, "doctor_moved", key="b")
    kinds = (
        "checked_in",
        "check_in_soon",
        "passed",
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list",
    )

    assert [await store_reminder(repository, kind) for kind in kinds] == [1] * 7
    # The requested cancelled one and these seven are eight; the other counts not.
    assert await store_reminder(repository, "unavailable") == 0
    assert (await repository.reminder_state("v1")).stored.counted("r1") == 8


def test_the_migration_keeps_every_reminder_and_recreates_the_index():
    """Local integration: 0022 over sent, skipped and cancelled reminders."""
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    migration = next(m for m in MIGRATIONS if m.name.startswith("0022_"))
    for earlier in MIGRATIONS:
        if earlier.name < "0022_":
            connection.executescript(earlier.read_text(encoding="utf-8"))
    connection.executescript(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            created_at) VALUES ('r1', 'line-1', 'Synthetic', 'x', 'x');
        INSERT INTO visits (id, hospital, visit_date, department_code, clinic_code,
            clinic_session, patient_number, state, created_at)
            VALUES ('v1', 'ntuh-main', '2026-09-27', 'SYN', 'SYN-1', 'afternoon',
            35, 'active', 'x');"""
    )
    insert(connection, "check_in_soon", "accepted", 1, key="sent")
    insert(connection, "passed", "skipped", key="skipped")
    insert(connection, "unavailable", "cancelled", 0, "day_over", key="unrequested")
    insert(connection, "checked_in", "cancelled", 2, "doctor_moved", key="moved")
    insert(connection, "getting_close", "cancelled", 1, "day_over", key="ended")
    insert(connection, "almost_turn", "cancelled", 1, key="no-cause")

    def rows():
        return connection.execute(
            "SELECT * FROM outbound_events ORDER BY id"
        ).fetchall()

    before = rows()
    connection.executescript(migration.read_text(encoding="utf-8"))

    assert rows() == before
    for kind in ("unavailable", "checked_in"):
        insert(connection, kind, "pending", key=f"again-{kind}")
    for kind in ("check_in_soon", "passed", "getting_close", "almost_turn"):
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            insert(connection, kind, "pending", key=f"again-{kind}")
