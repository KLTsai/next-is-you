"""Apply every tracked migration to a fresh SQLite database and validate order."""

from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
# The reminder kinds are defined once, in the reminder decision module.
sys.path.insert(0, str(ROOT / "src"))
from next_is_you.refusal_catalog import (  # noqa: E402
    CONFIRMED_MISMATCHES,
    SOURCE_READ_REASONS,
    SOURCE_READ_STATUSES,
)
from next_is_you.domain import NUMBER_STATES  # noqa: E402
from next_is_you.reminder_decision import (  # noqa: E402
    ORGANIZER_NOTICE_KINDS,
    REMINDER_KINDS,
)
from next_is_you.visit_lifecycle import READ_NO_LONGER_SUPPORTS  # noqa: E402

MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")

# Issue #111: migrations from this number on start with a risk header. Earlier
# ones were applied before the rule existed and are never edited.
FIRST_WITH_RISK_HEADER = 8
HEADER_LABELS = ("Risk", "Data at risk", "Compatibility")
RISK_CLASSES = ("additive", "data-dependent", "incompatible", "destructive", "rebuild")
# A statement that can lose, rename or rewrite stored rows needs at least this
# class. "data-dependent", "destructive" and "rebuild" require a Staging
# rehearsal before Promote (docs/CI-CD.md).
_LOSES = ("destructive", "rebuild")
_RENAMES = ("incompatible", "destructive", "rebuild")
_REWRITES = ("data-dependent", "destructive", "rebuild")
RISKY_STATEMENTS = {
    "drop table": (re.compile(r"\bDROP\s+TABLE\b", re.IGNORECASE), _LOSES),
    "drop column": (re.compile(r"\bDROP\s+COLUMN\b", re.IGNORECASE), _LOSES),
    "rename": (
        re.compile(r"\bALTER\s+TABLE\b[^;]*\bRENAME\b", re.IGNORECASE),
        _RENAMES,
    ),
    "update": (
        re.compile(r"\bUPDATE\b(?:\s+OR\s+\w+)?[^;]*?\bSET\b", re.IGNORECASE),
        _REWRITES,
    ),
    "delete": (re.compile(r"\bDELETE\s+FROM\b", re.IGNORECASE), _REWRITES),
    "insert select": (
        re.compile(
            r"\b(?:INSERT(?:\s+OR\s+\w+)?|REPLACE)\s+INTO\b[^;]*\bSELECT\b",
            re.IGNORECASE,
        ),
        _REWRITES,
    ),
}
# String literals, quoted identifiers and comments, in one pass so that `--`
# inside a string is not read as a comment. Quoted identifiers become a plain
# name so `UPDATE "visits" SET` still reads as an update.
_LEXEMES = re.compile(
    r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`[^`]*`|\[[^\]]*\]|--[^\n]*|/\*.*?\*/",
    re.DOTALL,
)
# A trigger body runs later, row by row; it does not change stored rows when
# the migration applies.
_TRIGGER = re.compile(
    r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TRIGGER\b.*?\bBEGIN\b.*?\bEND\b",
    re.IGNORECASE | re.DOTALL,
)


def main(migrations_dir: Path = ROOT / "migrations") -> None:
    migrations = sorted(migrations_dir.glob("*.sql"))
    numbers = []
    for migration in migrations:
        match = MIGRATION_NAME.fullmatch(migration.name)
        if match is None:
            raise SystemExit(f"invalid migration filename: {migration.name}")
        numbers.append(int(match.group(1)))
    if numbers != list(range(1, len(numbers) + 1)):
        raise SystemExit(f"migration sequence is not contiguous: {numbers}")

    for number, migration in zip(numbers, migrations):
        if number >= FIRST_WITH_RISK_HEADER:
            _check_risk_header(migration.name, migration.read_text(encoding="utf-8"))

    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for migration in migrations:
        connection.executescript(migration.read_text(encoding="utf-8"))
    violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise SystemExit(f"migration foreign key check failed: {violations}")

    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    required = {
        "recipients",
        "visits",
        "visit_recipients",
        "outbound_events",
        "invitations",
        "visit_attention_reasons",
    }
    if not required <= tables:
        raise SystemExit(
            f"migration schema is missing tables: {sorted(required - tables)}"
        )
    visit_columns = {row[1] for row in connection.execute("PRAGMA table_info(visits)")}
    if not {"latest_source_read_status", "latest_source_read_reason"} <= visit_columns:
        raise SystemExit("expected migration columns are missing from visits")
    _check_source_read_vocabulary(connection)
    _check_own_status_vocabulary(connection)
    _check_cancel_causes(connection)
    _check_reminder_rules(connection)
    _check_hospital_ids_are_open(connection)
    print(f"Applied {len(migrations)} migrations; SQLite schema checks passed.")


def _check_source_read_vocabulary(connection: sqlite3.Connection) -> None:
    """The visits table's CHECKs must list exactly the backend's statuses and reasons.

    The table's definition after every migration is the latest one that
    defines the columns, so a migration that rebuilds `visits` is held to the
    one list in `refusal_catalog`.
    """
    for column, expected in (
        ("latest_source_read_status", SOURCE_READ_STATUSES),
        ("latest_source_read_reason", SOURCE_READ_REASONS),
    ):
        allowed = _check_values(connection, "visits", column)
        _require_same(
            f"visits.{column} CHECK differs from refusal_catalog", allowed, expected
        )


def _check_own_status_vocabulary(connection: sqlite3.Connection) -> None:
    """The reminder memory's own status admits exactly the states a listed number has."""
    allowed = _check_values(connection, "visits", "previous_own_status")
    _require_same(
        "visits.previous_own_status CHECK differs from NumberState",
        allowed,
        set(NUMBER_STATES),
    )


def _check_cancel_causes(connection: sqlite3.Connection) -> None:
    """A message is cancelled only for the causes of ADR 0009.

    Every end reason the visits table admits, every confirmed mismatch of
    `refusal_catalog`, and the one cause for a visit that keeps running.
    """
    expected = (
        _check_values(connection, "visits", "end_reason")
        | CONFIRMED_MISMATCHES
        | {READ_NO_LONGER_SUPPORTS}
    )
    allowed = _check_values(connection, "outbound_events", "cancel_cause")
    _require_same("outbound_events.cancel_cause CHECK differs", allowed, expected)


def _check_values(connection: sqlite3.Connection, table: str, column: str) -> set[str]:
    """The values the CHECK on `table.column` lists, empty without one."""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    match = re.search(
        rf"CHECK\s*\(\s*{column}\s+IN\s*\(([^)]*)\)", row[0] if row else ""
    )
    return set(re.findall(r"'([^']*)'", match.group(1))) if match else set()


def _require_same(problem: str, allowed: set[str], expected: set[str]) -> None:
    if allowed != expected:
        raise SystemExit(
            f"{problem}: missing {sorted(expected - allowed)}, "
            f"unknown {sorted(allowed - expected)}"
        )


def _check_risk_header(name: str, text: str) -> None:
    lines = text.splitlines()[: len(HEADER_LABELS)]
    for label, line in zip(HEADER_LABELS, lines + [""] * len(HEADER_LABELS)):
        prefix = f"-- {label}:"
        if not line.startswith(prefix) or not line[len(prefix) :].strip():
            raise SystemExit(f"{name}: missing risk header line '{prefix} ...'")
    risk = lines[0].split(":", 1)[1].strip()
    if risk not in RISK_CLASSES:
        raise SystemExit(
            f"{name}: unknown risk class '{risk}'; use one of {', '.join(RISK_CLASSES)}"
        )
    statements = _statements_that_run_now(text)
    for statement, (pattern, allowed) in RISKY_STATEMENTS.items():
        if pattern.search(statements) and risk not in allowed:
            raise SystemExit(
                f"{name}: {statement} needs risk class {' or '.join(allowed)}, not '{risk}'"
            )


def _statements_that_run_now(text: str) -> str:
    """The SQL that acts when the migration applies: no literals, comments or trigger bodies."""

    def neutral(match: re.Match[str]) -> str:
        lexeme = match.group(0)
        if lexeme.startswith(("--", "/*")):
            return " "
        if lexeme.startswith("'"):
            return "''"
        return "quoted_name"

    return _TRIGGER.sub(" ", _LEXEMES.sub(neutral, text))


def _check_reminder_rules(connection: sqlite3.Connection) -> None:
    """Confirm the reminder rules are enforced by stored constraints."""
    connection.execute(
        "INSERT INTO recipients (id, line_subject, display_name, consented_at, created_at) "
        "VALUES ('cm-r', 'cm-line', 'Check', '2026-09-27T00:00:00Z', '2026-09-27T00:00:00Z')"
    )
    connection.execute(
        "INSERT INTO visits (id, hospital, visit_date, department_code, clinic_code, "
        "clinic_session, patient_number, state, created_at) "
        "VALUES ('cm-v', 'ntuh-main', '2026-09-27', 'MED', 'MED-1', 'afternoon', 85, 'active', '2026-09-27T00:00:00Z')"
    )

    connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, retry_key, "
        "payload_json, outcome, created_at) "
        "VALUES ('cm-u-1', 'cm-v', 'cm-r', 'unavailable', 'cm-u-key-1', '{}', 'pending', '2026-09-27T00:01:00Z')"
    )
    try:
        connection.execute(
            "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, retry_key, "
            "payload_json, outcome, created_at) "
            "VALUES ('cm-u-2', 'cm-v', 'cm-r', 'unavailable', 'cm-u-key-2', '{}', 'pending', '2026-09-27T00:01:00Z')"
        )
    except sqlite3.IntegrityError:
        pass
    else:
        raise SystemExit("single unavailable warning is not enforced by the schema")

    # The cap of 8 (#164): the unavailable warning above counts, a skipped reminder
    # does not, and each kind is stored once.
    def insert_reminder(kind: str, outcome: str = "pending") -> None:
        connection.execute(
            "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, retry_key, "
            "payload_json, outcome, created_at) "
            "VALUES (?, 'cm-v', 'cm-r', ?, ?, '{}', ?, '2026-09-27T00:01:00Z')",
            (f"cm-{kind}", kind, f"cm-key-{kind}", outcome),
        )

    def refused(kind: str, outcome: str = "pending") -> bool:
        try:
            insert_reminder(kind, outcome)
        except sqlite3.IntegrityError:
            return True
        return False

    for kind in REMINDER_KINDS[:7]:
        insert_reminder(kind)
    if not refused(REMINDER_KINDS[7]):
        raise SystemExit("reminder cap of 8 is not enforced by the schema")
    if refused(REMINDER_KINDS[7], "skipped"):
        raise SystemExit("a skipped reminder counts toward the cap of 8")
    for kind in ORGANIZER_NOTICE_KINDS:
        try:
            connection.execute(
                "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
                "retry_key, payload_json, outcome, created_at, attention_reason) "
                "VALUES (?, 'cm-v', 'cm-r', ?, ?, '{}', 'pending', "
                "'2026-09-27T00:01:00Z', 'cm-reason')",
                (f"cm-{kind}", kind, f"cm-key-{kind}"),
            )
        except sqlite3.IntegrityError as error:
            raise SystemExit(
                f"organizer notice {kind} is refused at the cap of 8: {error}"
            ) from error
    connection.execute("DELETE FROM outbound_events WHERE event_kind = 'unavailable'")
    connection.execute(
        "UPDATE outbound_events SET id = 'cm-moved', retry_key = 'cm-moved' "
        "WHERE event_kind = ?",
        (REMINDER_KINDS[0],),
    )
    if not refused(REMINDER_KINDS[0]):
        raise SystemExit("one reminder per kind is not enforced by the schema")

    connection.execute("DELETE FROM recipients WHERE id = 'cm-r'")
    if connection.execute("SELECT COUNT(*) FROM outbound_events").fetchone()[0] != 0:
        raise SystemExit("withdrawing a recipient did not cascade its events")


def _check_hospital_ids_are_open(connection: sqlite3.Connection) -> None:
    """Confirm the database does not enumerate hospitals (ADR 0002)."""
    sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'visits'"
    ).fetchone()[0]
    if "hospital IN" in sql:
        raise SystemExit("visits still enumerates hospitals in a CHECK constraint")
    connection.execute(
        "INSERT INTO visits (id, hospital, visit_date, department_code, clinic_code, "
        "clinic_session, patient_number, state, created_at) "
        "VALUES ('cm-third', 'synthetic-third', '2026-09-27', 'MED', 'MED-1', "
        "'morning', 1, 'draft', '2026-09-27T00:00:00Z')"
    )
    connection.execute("DELETE FROM visits WHERE id = 'cm-third'")


if __name__ == "__main__":
    main()
