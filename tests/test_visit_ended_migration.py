"""Migration 0011 merges `stopped` and `expired` into `ended` with an end reason (#360).

Local integration: the real migration files run against an in-memory SQLite copy
that already holds the 0011 rehearsal seed at the schema after 0010.
"""

import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "migrations").glob("*.sql"))
BEFORE = [m for m in MIGRATIONS if m.name < "0011_"]
REBUILD = next(m for m in MIGRATIONS if m.name.startswith("0011_"))
SEED = ROOT / "scripts" / "migration-rehearsal" / "0011_seed.sql"
TABLES = ("recipients", "visit_recipients")
END_REASONS = (
    "organizer_stopped",
    "day_over",
    "number_left_list",
    "clinic_quiet",
    "recipients_removed",
)


@pytest.fixture
def connection():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.row_factory = sqlite3.Row
    for migration in BEFORE:
        connection.executescript(migration.read_text(encoding="utf-8"))
    connection.executescript(SEED.read_text(encoding="utf-8"))
    return connection


def _visits(connection):
    return {row["id"]: dict(row) for row in connection.execute("SELECT * FROM visits")}


def test_every_stopped_and_expired_row_becomes_ended_with_its_reason(connection):
    before = _visits(connection)
    assert {before[v]["state"] for v in before} >= {"stopped", "expired"}

    connection.executescript(REBUILD.read_text(encoding="utf-8"))

    after = _visits(connection)
    assert after.keys() == before.keys()
    for visit_id, old in before.items():
        new = after[visit_id]
        assert new["ended_at"] == old["stopped_at"], visit_id
        assert new["delete_after"] == old["delete_after"], visit_id
        expected = {"stopped": "organizer_stopped", "expired": "day_over"}.get(
            old["state"]
        )
        assert new["end_reason"] == expected, visit_id
        assert new["state"] == ("ended" if expected else old["state"]), visit_id
        untouched = set(old) - {"state", "stopped_at"}
        assert {k: new[k] for k in untouched} == {k: old[k] for k in untouched}


def test_the_other_tables_keep_every_row_and_gain_an_empty_cancel_cause(connection):
    before = {
        table: [
            tuple(r) for r in connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2")
        ]
        for table in (*TABLES, "outbound_events")
    }
    assert before["outbound_events"]

    connection.executescript(REBUILD.read_text(encoding="utf-8"))

    for table in TABLES:
        rows = [
            tuple(r) for r in connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2")
        ]
        assert rows == before[table]
    events = connection.execute(
        "SELECT * FROM outbound_events ORDER BY 1, 2"
    ).fetchall()
    assert [tuple(e)[:-1] for e in events] == before["outbound_events"]
    assert {e["cancel_cause"] for e in events} == {None}
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_new_schema_admits_cancelled_with_a_cause_and_only_the_five_reasons(
    connection,
):
    connection.executescript(REBUILD.read_text(encoding="utf-8"))
    event = "rehearsal-11-e-near-pending"
    for reason in END_REASONS:
        connection.execute(
            "UPDATE outbound_events SET outcome = 'cancelled', cancel_cause = ? WHERE id = ?",
            (reason, event),
        )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE outbound_events SET cancel_cause = 'stopped' WHERE id = ?", (event,)
        )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE visits SET state = 'ended', end_reason = 'expired' WHERE id = 'rehearsal-11-v-active'"
        )


def test_a_visit_has_an_end_reason_exactly_when_it_is_ended(connection):
    connection.executescript(REBUILD.read_text(encoding="utf-8"))

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE visits SET state = 'ended' WHERE id = 'rehearsal-11-v-active'"
        )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "UPDATE visits SET end_reason = 'day_over' WHERE id = 'rehearsal-11-v-active'"
        )
    for retired in ("stopped", "expired"):
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE visits SET state = ? WHERE id = 'rehearsal-11-v-active'",
                (retired,),
            )


def test_a_superseded_outcome_survives_for_old_rows(connection):
    connection.executescript(REBUILD.read_text(encoding="utf-8"))

    assert (
        connection.execute(
            "SELECT COUNT(*) FROM outbound_events WHERE outcome = 'superseded'"
        ).fetchone()[0]
        > 0
    )
