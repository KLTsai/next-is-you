"""Migration 0009 and the repository's new reminder kinds and cap of 8 (#164).

Fixture/mock: the real migrations on in-memory SQLite, and the send gate's tick.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from local_d1 import MIGRATIONS, LocalD1
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.reminder_decision import (
    REMINDER_CAP,
    REMINDER_KINDS,
    Reminder,
    ReminderDecision,
    ReminderMemory,
)
from next_is_you.scheduler import OutboxScheduler
from send_gate_support import (
    RecordingLine,
    a_paused_service,
    accept_database_edits,
    make_gate,
    seed,
    set_checked_in,
    tick,
)
from visit_states import sendable_event_id, store_reminder

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
KINDS = (*REMINDER_KINDS, "unavailable")
REBUILD = next(m for m in MIGRATIONS if m.name.startswith("0009_"))


async def visit_for(*recipients: str) -> tuple[LocalD1, object, VisitRepository]:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    for recipient in recipients:
        database.connection.execute(
            "INSERT INTO recipients (id, line_subject, display_name, consented_at, "
            "friendship_checked_at, active, created_at) VALUES (?, ?, 'x', "
            "'2026-09-27T00:00:00Z', '2026-09-27T00:00:00Z', 1, '2026-09-27T00:00:00Z')",
            (recipient, f"line-{recipient}"),
        )
        database.connection.execute(
            "INSERT INTO visit_recipients VALUES ('v1', ?, '2026-09-27T00:00:00Z')",
            (recipient,),
        )
    return database, gate, VisitRepository(CloudflareD1Store(database))


async def create(repository, kind, recipient="r1", *, skipped=False) -> int:
    """Commit one reminder as a tick would. Returns how many were stored."""
    return await store_reminder(
        repository, kind, recipient_id=recipient, skipped=skipped, now=NOW
    )


async def outcomes(repository, recipient="r1") -> dict[str, tuple[str, ...]]:
    return (await repository.reminder_state("v1")).stored.outcomes(recipient)


def raw_insert(database, kind, outcome="pending", recipient="r1"):
    database.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at) "
        "VALUES (?, 'v1', ?, ?, ?, '{}', ?, '2026-09-27T00:00:00Z')",
        (str(uuid.uuid4()), recipient, kind, str(uuid.uuid4()), outcome),
    )


@pytest.mark.asyncio
async def test_the_ninth_reminder_is_refused_for_that_recipient_only():
    _, _, repository = await visit_for("r2")
    assert len(KINDS) == REMINDER_CAP + 1
    for kind in KINDS[:-1]:
        assert await create(repository, kind) == 1
    assert await create(repository, KINDS[-1]) == 0
    assert await create(repository, KINDS[-1], "r2") == 1
    assert set(await outcomes(repository)) == set(KINDS[:-1])


@pytest.mark.asyncio
async def test_a_second_reminder_of_one_kind_is_refused():
    database, _, repository = await visit_for()
    for kind in KINDS:
        if kind == KINDS[-1]:
            database.connection.execute(
                "DELETE FROM outbound_events WHERE event_kind = ?", (KINDS[0],)
            )
        assert await create(repository, kind) == 1
        # At the cap too, a repeat is a repeat and stores nothing.
        assert await create(repository, kind) == 0
        assert len((await outcomes(repository))[kind]) == 1
    for kind in KINDS[1:]:
        with pytest.raises(sqlite3.IntegrityError):
            raw_insert(database, kind, "skipped" if kind != "unavailable" else "failed")


@pytest.mark.asyncio
async def test_skipped_reminders_hold_their_kind_and_never_count_or_send():
    _, _, repository = await visit_for()
    for kind in KINDS[:3]:
        assert await create(repository, kind, skipped=True) == 1
        assert await create(repository, kind) == 0
    for kind in KINDS[3:]:
        assert await create(repository, kind) == 1
    stored = await outcomes(repository)
    assert len(KINDS) == 9 and len(stored) == 9
    assert {kind for kind in KINDS[:3] if stored[kind] == ("skipped",)} == set(
        KINDS[:3]
    )
    sendable = {row["event_kind"] for row in await repository.retryable_events("v1")}
    assert sendable == set(KINDS[3:])
    (visit,) = [v for v in await repository.organizer_visits() if v["id"] == "v1"]
    # The organizer's count of reminders does not include the skipped ones.
    assert visit["notification_count"] == len(KINDS[3:])


@pytest.mark.asyncio
async def test_at_the_cap_a_skipped_reminder_is_still_stored():
    _, _, repository = await visit_for()
    for kind in KINDS[1:]:
        assert await create(repository, kind) == 1
    assert await create(repository, KINDS[0]) == 0
    assert await create(repository, KINDS[0], skipped=True) == 1
    assert (await outcomes(repository))[KINDS[0]] == ("skipped",)


@pytest.mark.asyncio
async def test_a_skipped_reminder_stays_skipped_and_no_other_outcome_becomes_it():
    database, _, repository = await visit_for()
    await create(repository, "checked_in", skipped=True)
    await create(repository, "passed")
    for kind, outcome in (("checked_in", "pending"), ("passed", "skipped")):
        with pytest.raises(sqlite3.IntegrityError):
            database.connection.execute(
                "UPDATE outbound_events SET outcome = ? WHERE event_kind = ?",
                (outcome, kind),
            )
    with pytest.raises(sqlite3.IntegrityError):
        raw_insert(database, "unavailable", "skipped")


@pytest.mark.asyncio
async def test_the_schema_refuses_the_ninth_and_an_unknown_kind():
    database, _, repository = await visit_for()
    for kind in KINDS[:-1]:
        raw_insert(database, kind)
    with pytest.raises(sqlite3.IntegrityError, match="cap of 8"):
        raw_insert(database, KINDS[-1])
    database, _, repository = await visit_for()
    with pytest.raises(sqlite3.IntegrityError):
        await create(repository, "not_a_kind")


@pytest.mark.asyncio
async def test_organizer_notices_leave_the_whole_cap_to_reminders():
    database, _, repository = await visit_for()
    for reason in ("clinic_cancelled", "doctor_moved"):
        for kind in ("first_notice", "final_notice"):
            database.connection.execute(
                "INSERT INTO outbound_events (id, visit_id, recipient_id, "
                "event_kind, retry_key, payload_json, outcome, created_at, "
                "attention_reason) VALUES (?, 'v1', 'r1', ?, ?, '{}', 'accepted', "
                "'2026-09-27T00:00:00Z', ?)",
                (str(uuid.uuid4()), kind, str(uuid.uuid4()), reason),
            )
    for kind in KINDS[:REMINDER_CAP]:
        assert await create(repository, kind) == 1
    assert await create(repository, KINDS[REMINDER_CAP]) == 0


@pytest.mark.asyncio
async def test_a_retry_under_the_same_key_never_counts_again():
    _, _, repository = await visit_for()
    for kind in KINDS[:7]:
        await create(repository, kind)
    event_id = await sendable_event_id(repository, KINDS[6])
    line = RecordingLine("unknown")
    scheduler = OutboxScheduler(repository, None, line, lambda: NOW, a_paused_service())

    async def nothing(_event_id: str) -> None:
        return None

    for _ in range(4):
        await scheduler.send_event(event_id, before_request=nothing)
    assert len(line.requests) == 4
    assert len({retry_key for _, _, retry_key in line.requests}) == 1
    # One place left, taken by a new reminder; then the cap.
    assert await create(repository, KINDS[7]) == 1
    assert await create(repository, KINDS[8]) == 0


@pytest.mark.asyncio
async def test_a_removed_recipient_gets_no_reminder():
    database, _, repository = await visit_for()
    database.connection.execute("UPDATE recipients SET active = 0 WHERE id = 'r1'")
    assert await create(repository, "passed") == 0


@pytest.mark.asyncio
async def test_a_decision_commits_its_reminders_and_memory_together():
    _, _, repository = await visit_for()
    state = await repository.reminder_state("v1")
    stored = await repository.commit_reminders(
        "v1",
        ReminderDecision(
            (Reminder("r1", "passed", "synthetic"),),
            ReminderMemory(1),
            83,
        ),
        observed_at=NOW,
        now=NOW,
    )
    after = await repository.reminder_state("v1")
    assert state.memory == ReminderMemory(0)
    assert stored == 1
    assert after.memory == ReminderMemory(1)
    assert after.stored.outcomes("r1") == {"passed": ("pending",)}


class CutOffD1(LocalD1):
    """The local database, losing the connection as a reminder write is sent."""

    def __init__(self) -> None:
        super().__init__()
        self.cut_off = False

    async def batch(self, statements):
        if self.cut_off and any(
            "INTO outbound_events" in item.sql for item in statements
        ):
            self.cut_off = False
            raise ConnectionError("connection lost")
        return await super().batch(statements)


@pytest.mark.asyncio
async def test_a_tick_cut_off_before_its_commit_stores_each_reminder_once():
    database = CutOffD1()
    gate = make_gate(database)
    await seed(gate)
    repository = VisitRepository(CloudflareD1Store(database))
    await set_checked_in(gate, 12)
    scheduler = OutboxScheduler(
        repository,
        gate.hospital_reader(),
        RecordingLine("accepted"),
        lambda: NOW,
        a_paused_service(),
    )

    database.cut_off = True
    with pytest.raises(ConnectionError):
        await scheduler.prepare_tick(NOW)
    # Nothing was stored.
    state = await repository.reminder_state("v1")
    assert state.stored.outcomes("r1") == {}
    assert state.memory == ReminderMemory(0)

    first = await scheduler.prepare_tick(NOW)
    second = await scheduler.prepare_tick(NOW)
    assert [first.events_created, second.events_created] == [1, 0]
    assert (
        len((await repository.reminder_state("v1")).stored.outcomes("r1")["checked_in"])
        == 1
    )


@pytest.mark.asyncio
async def test_a_capped_unavailable_message_does_not_fail_the_tick_for_others():
    database, gate, repository = await visit_for("r2")
    for kind in REMINDER_KINDS:
        assert await create(repository, kind) == 1
    database.connection.execute("UPDATE outbound_events SET outcome = 'accepted'")
    await accept_database_edits(gate)
    await gate.set_test_observation(None, False)
    results = [await tick(gate, f"2026-09-27T13:0{minute}:00Z") for minute in range(3)]
    assert set(await outcomes(repository, "r2")) == {"unavailable"}
    assert "unavailable" not in await outcomes(repository)
    assert [result["events_created"] for result in results] == [0, 0, 1]
    assert [result["requests_started"] for result in results] == [0, 0, 1]


@pytest.mark.asyncio
async def test_the_tick_plan_names_the_recipient_the_cap_blocked():
    _, gate, repository = await visit_for("r2")
    for kind in REMINDER_KINDS:
        await create(repository, kind)
    await gate.set_test_observation(None, False)
    scheduler = OutboxScheduler(
        repository,
        gate.hospital_reader(),
        RecordingLine("accepted"),
        lambda: NOW,
        a_paused_service(),
    )
    plans = [await scheduler.prepare_tick(NOW) for _ in range(3)]
    assert [plan.cap_reached for plan in plans] == [(), (), (("v1", "r1"),)]


def test_the_rehearsal_seed_survives_the_rebuild_and_every_row_is_unchanged():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for migration in MIGRATIONS:
        if migration.name < "0009_":
            connection.executescript(migration.read_text(encoding="utf-8"))
    seed_file = ROOT / "scripts" / "migration-rehearsal" / "0009_seed.sql"
    connection.executescript(seed_file.read_text(encoding="utf-8"))

    def rows():
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
            for table in ("recipients", "visits", "visit_recipients", "outbound_events")
        }

    shapes = set(connection.execute("SELECT event_kind, outcome FROM outbound_events"))
    assert shapes == {
        (kind, outcome)
        for kind in ("near", "unavailable")
        for outcome in (
            "pending",
            "in_flight",
            "accepted",
            "failed",
            "unknown",
            "superseded",
        )
    }
    before = rows()
    connection.executescript(REBUILD.read_text(encoding="utf-8"))
    assert rows() == before
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    # Withdrawing a recipient still takes their events with them.
    connection.execute("DELETE FROM recipients")
    assert connection.execute("SELECT COUNT(*) FROM outbound_events").fetchone() == (0,)


def test_migration_0010_keeps_every_seeded_row_and_visit_reason():
    # Local integration (#330): the rebuild of visits keeps both child tables.
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    migrations = sorted((ROOT / "migrations").glob("*.sql"))
    for migration in migrations:
        if migration.name < "0010_":
            connection.executescript(migration.read_text(encoding="utf-8"))
    seed = ROOT / "scripts" / "migration-rehearsal" / "0010_seed.sql"
    connection.executescript(seed.read_text(encoding="utf-8"))

    def rows():
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
            for table in ("recipients", "visits", "visit_recipients", "outbound_events")
        }

    before = rows()
    assert before["visit_recipients"] and before["outbound_events"]
    connection.executescript(
        next(m for m in migrations if m.name.startswith("0010_")).read_text(
            encoding="utf-8"
        )
    )
    assert rows() == before
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("shown", ["checked_in", "in_consultation"])
async def test_a_number_once_shown_checked_in_is_never_told_to_check_in(shown):
    """#454: check-in order, the number seen and then gone from the list."""
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    repository = VisitRepository(CloudflareD1Store(database))

    async def read(minute: int, numbers: list) -> dict:
        assert await gate.set_test_observation(
            19,
            progress={
                "check_in_order": True,
                "check_in_position": 20,
                "called_in_session": True,
                "numbers": numbers,
            },
        )
        return await tick(gate, f"2026-09-27T13:{minute:02d}:00Z")

    await read(0, [[85, shown, 20]])
    if shown == "checked_in":
        await read(2, [[85, "in_consultation", 20]])
    told = await outcomes(repository)
    # The page leaves the number out, shows it not checked in again, and leaves
    # it out once more.
    absent = [[7, "checked_in", 30]]
    later = [absent, absent, [[85, "not_checked_in", None]], absent]
    results = [await read(4 + 2 * index, page) for index, page in enumerate(later)]

    # The second read without the number ends the visit (#169): silently after
    # (e), with (g) when (e) was never sent.
    gone = 0 if "almost_turn" in told else 1
    assert [result["requests_started"] for result in results] == [0, gone, 0, 0]
    assert "check_in_order" not in await outcomes(repository)
