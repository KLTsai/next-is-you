"""One rehearsal across migrations 0011 and 0012 with one seed (#411).

Local integration: the real migration, seed and snapshot files run against an
in-memory SQLite copy with foreign keys on, as on D1.
"""

import importlib.util
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "migrations").glob("*.sql"))
REHEARSAL = ROOT / "scripts" / "migration-rehearsal"
# The check #410 runs on the seeded data: 0012 fails on any duplicate key.
DUPLICATE_KEYS = """
    SELECT hospital, visit_date, clinic_session, clinic_code, patient_number, COUNT(*) AS n
    FROM visits WHERE state IN ('draft', 'active', 'stopping')
    GROUP BY hospital, visit_date, clinic_session, clinic_code, patient_number
    HAVING COUNT(*) > 1
"""

_spec = importlib.util.spec_from_file_location(
    "rehearsal_compare_across", REHEARSAL / "compare.py"
)
rehearsal_compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rehearsal_compare)
ENDED = rehearsal_compare.ENDED_MIGRATION
ATTENTION = rehearsal_compare.ATTENTION_MIGRATION


def _apply(connection, migration):
    connection.executescript(migration.read_text(encoding="utf-8"))
    connection.execute("INSERT INTO d1_migrations (name) VALUES (?)", (migration.name,))
    connection.commit()


@pytest.fixture
def seeded():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.row_factory = sqlite3.Row
    connection.execute(
        "CREATE TABLE d1_migrations (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "name TEXT UNIQUE, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL)"
    )
    for migration in MIGRATIONS:
        if migration.name < ENDED:
            _apply(connection, migration)
    connection.executescript((REHEARSAL / "0011_seed.sql").read_text(encoding="utf-8"))
    return connection


def _snapshot(connection):
    """snapshot.sql's result sets, shaped as `d1 execute --json` returns them."""
    sql = "\n".join(
        line
        for line in (REHEARSAL / "snapshot.sql").read_text(encoding="utf-8").split("\n")
        if not line.startswith("--")
    )
    return [
        {"results": [dict(row) for row in connection.execute(statement)]}
        for statement in sql.split(";")
        if statement.strip()
    ]


def _rehearse(connection):
    before = _snapshot(connection)
    for name in (ENDED, ATTENTION):
        _apply(connection, ROOT / "migrations" / name)
    return before, _snapshot(connection)


def test_the_comparison_passes_across_both_migrations(seeded):
    before, after = _rehearse(seeded)

    assert rehearsal_compare.compare(before, after, ENDED, ATTENTION) == []
    assert seeded.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("only", [ENDED, ATTENTION])
def test_naming_only_one_of_the_two_fails_on_the_rows_too(seeded, only):
    before, after = _rehearse(seeded)

    problems = rehearsal_compare.compare(before, after, only)

    assert any(p.startswith("d1_migrations") for p in problems)
    assert any(p.startswith("visits:") for p in problems)
    assert any(p.startswith("outbound_events:") for p in problems)


def _one(connection, query):
    return connection.execute(query).fetchone()[0]


def test_the_seed_holds_the_edges_0012_is_risky_on(seeded):
    assert seeded.execute(DUPLICATE_KEYS).fetchall() == []
    for running, ended in (("draft", "stopped"), ("active", "expired")):
        assert _one(
            seeded,
            "SELECT COUNT(*) FROM visits a JOIN visits b USING "
            "(hospital, visit_date, clinic_session, clinic_code, patient_number) "
            f"WHERE a.state = '{running}' AND b.state = '{ended}'",
        ), (running, ended)
    # At the cap of 8, one more skipped, and `near` rows beside them.
    assert _one(
        seeded,
        "SELECT COUNT(*) FROM (SELECT 1 FROM outbound_events "
        "GROUP BY visit_id, recipient_id "
        "HAVING SUM(event_kind != 'near' AND outcome != 'skipped') = 8 "
        "AND SUM(outcome = 'skipped') = 1 AND SUM(event_kind = 'near') > 0)",
    )
    assert _one(
        seeded,
        "SELECT COUNT(*) FROM visits WHERE doctor_code IS NOT NULL "
        "AND room_code IS NOT NULL AND near_last_current_number IS NOT NULL "
        "AND latest_observed_at IS NOT NULL AND near_prev_observed_number IS NOT NULL "
        "AND preflight_last_checked_date IS NOT NULL AND roster_frozen != 0 "
        "AND consecutive_unusable_reads != 0",
    )
    assert _one(
        seeded,
        "SELECT COUNT(*) FROM visits "
        "WHERE latest_source_read_reason = 'clinic_not_started'",
    )
    # Scheduled cleanup deletes expired drafts even during a send interruption.
    assert not _one(
        seeded,
        "SELECT COUNT(*) FROM visits WHERE state = 'draft' "
        "AND (draft_expires_at IS NULL OR draft_expires_at < '2027-01-01')",
    )
