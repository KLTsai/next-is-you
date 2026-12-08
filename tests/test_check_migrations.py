"""The migration check that CI runs, fed the real migrations plus a synthetic next one.

Evidence: fixture/mock. Issue #111: every migration from 0008 on carries a risk
header, and statements that can lose or change stored rows need a matching class.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_migrations", ROOT / "scripts" / "check_migrations.py"
)
check_migrations = importlib.util.module_from_spec(_spec)
sys.modules["check_migrations"] = check_migrations
_spec.loader.exec_module(check_migrations)

ADD_COLUMN = "ALTER TABLE recipients ADD COLUMN nickname TEXT;\n"
# The synthetic migration takes the next free number, so these tests keep
# working after real migrations are added.
NEXT = f"{len(list((ROOT / 'migrations').glob('*.sql'))) + 1:04d}_synthetic_next.sql"


def _migrations_with_next(tmp_path: Path, text: str) -> Path:
    directory = tmp_path / "migrations"
    shutil.copytree(ROOT / "migrations", directory)
    (directory / NEXT).write_text(text, encoding="utf-8")
    return directory


def _header(risk: str) -> str:
    return (
        f"-- Risk: {risk}\n"
        "-- Data at risk: none\n"
        "-- Compatibility: previous code runs on the new schema; new code runs on the old schema\n"
    )


def test_the_repository_migrations_pass() -> None:
    check_migrations.main(ROOT / "migrations")


def test_a_new_migration_without_a_risk_header_fails(tmp_path: Path) -> None:
    directory = _migrations_with_next(tmp_path, ADD_COLUMN)

    with pytest.raises(SystemExit, match=f"{NEXT}: missing risk header"):
        check_migrations.main(directory)


def test_an_unknown_risk_class_fails(tmp_path: Path) -> None:
    directory = _migrations_with_next(tmp_path, _header("low") + ADD_COLUMN)

    with pytest.raises(SystemExit, match=f"{NEXT}: unknown risk class 'low'"):
        check_migrations.main(directory)


RISKY_STATEMENTS = {
    "drop table": (
        "CREATE TABLE scratch (id TEXT);\nDROP TABLE scratch;\n",
        ("destructive", "rebuild"),
    ),
    "drop column": (
        "ALTER TABLE recipients ADD COLUMN scratch TEXT;\n"
        "ALTER TABLE recipients DROP COLUMN scratch;\n",
        ("destructive", "rebuild"),
    ),
    "rename": (
        "CREATE TABLE scratch (id TEXT);\nALTER TABLE scratch RENAME TO scratch_two;\n",
        ("incompatible", "destructive", "rebuild"),
    ),
    "update": (
        "UPDATE recipients SET display_name = display_name;\n",
        ("data-dependent", "destructive", "rebuild"),
    ),
    "delete": (
        "DELETE FROM invitations WHERE 0;\n",
        ("data-dependent", "destructive", "rebuild"),
    ),
    "insert select": (
        "CREATE TABLE scratch (id TEXT);\n"
        "INSERT INTO scratch (id) SELECT id FROM recipients;\n",
        ("data-dependent", "destructive", "rebuild"),
    ),
}


@pytest.mark.parametrize("statement", sorted(RISKY_STATEMENTS))
def test_a_risky_statement_under_a_lower_class_fails(
    tmp_path: Path, statement: str
) -> None:
    sql, _allowed = RISKY_STATEMENTS[statement]
    directory = _migrations_with_next(tmp_path, _header("additive") + sql)

    with pytest.raises(SystemExit, match=f"{NEXT}: {statement} needs risk class"):
        check_migrations.main(directory)


@pytest.mark.parametrize("statement", sorted(RISKY_STATEMENTS))
def test_a_risky_statement_under_a_matching_class_passes(
    tmp_path: Path, statement: str
) -> None:
    sql, allowed = RISKY_STATEMENTS[statement]
    for risk in allowed:
        directory = _migrations_with_next(tmp_path / risk, _header(risk) + sql)
        check_migrations.main(directory)


EVASIONS = {
    "update with a conflict clause": (
        "UPDATE OR IGNORE recipients SET display_name = display_name;\n"
    ),
    "update of a quoted table": 'UPDATE "recipients" SET display_name = display_name;\n',
    "update of a schema-qualified table": (
        "UPDATE main.recipients SET display_name = display_name;\n"
    ),
    "insert or replace from a select": (
        "CREATE TABLE scratch (id TEXT);\n"
        "INSERT OR REPLACE INTO scratch (id) SELECT id FROM recipients;\n"
    ),
    "replace from a select": (
        "CREATE TABLE scratch (id TEXT);\n"
        "REPLACE INTO scratch (id) SELECT id FROM recipients;\n"
    ),
    "a delete after a string holding two dashes": (
        "CREATE TABLE scratch (id TEXT);\n"
        "INSERT INTO scratch (id) VALUES ('x--y'); DELETE FROM scratch;\n"
    ),
}


@pytest.mark.parametrize("evasion", sorted(EVASIONS))
def test_a_rewrite_written_another_way_is_still_caught(
    tmp_path: Path, evasion: str
) -> None:
    directory = _migrations_with_next(tmp_path, _header("additive") + EVASIONS[evasion])

    with pytest.raises(SystemExit, match="needs risk class"):
        check_migrations.main(directory)


def test_risky_words_inside_a_string_are_not_statements(tmp_path: Path) -> None:
    sql = (
        "CREATE TABLE notes (body TEXT);\n"
        "INSERT INTO notes (body) VALUES ('DELETE FROM visits; DROP TABLE visits');\n"
    )
    directory = _migrations_with_next(tmp_path, _header("additive") + sql)

    check_migrations.main(directory)


def test_statements_inside_a_new_trigger_body_do_not_raise_the_class(
    tmp_path: Path,
) -> None:
    sql = (
        "CREATE TABLE notes (id TEXT, recipient_id TEXT);\n"
        "CREATE TRIGGER notes_tidy AFTER DELETE ON recipients\n"
        "BEGIN\n"
        "    DELETE FROM notes WHERE recipient_id = OLD.id;\n"
        "    UPDATE notes SET id = id WHERE 0;\n"
        "END;\n"
    )
    directory = _migrations_with_next(tmp_path, _header("additive") + sql)

    check_migrations.main(directory)


def test_a_cascade_clause_is_not_mistaken_for_a_delete(tmp_path: Path) -> None:
    sql = (
        "CREATE TABLE notes (\n"
        "    recipient_id TEXT NOT NULL REFERENCES recipients(id) ON DELETE CASCADE ON UPDATE CASCADE\n"
        ");\n"
        "-- A comment that says DROP TABLE or DELETE FROM is not a statement.\n"
    )
    directory = _migrations_with_next(tmp_path, _header("additive") + sql)

    check_migrations.main(directory)


def test_a_new_migration_with_a_risk_header_passes(tmp_path: Path) -> None:
    directory = _migrations_with_next(tmp_path, _header("additive") + ADD_COLUMN)

    check_migrations.main(directory)


def _migrations_with_a_check_edited(
    tmp_path: Path, old: str, new: str, name: str = "0012_attention_reasons.sql"
) -> Path:
    directory = tmp_path / "migrations"
    shutil.copytree(ROOT / "migrations", directory)
    rebuild = directory / name
    text = rebuild.read_text(encoding="utf-8")
    assert old in text
    rebuild.write_text(text.replace(old, new, 1), encoding="utf-8")
    return directory


def test_a_visits_check_missing_a_source_read_reason_fails(tmp_path: Path) -> None:
    """#256: the table's CHECK and the backend reason list are one vocabulary."""
    directory = _migrations_with_a_check_edited(
        tmp_path, "'card_not_found', 'substitute_doctor'", "'substitute_doctor'"
    )

    with pytest.raises(SystemExit, match="missing \\['card_not_found'\\]"):
        check_migrations.main(directory)


def test_a_visits_check_with_an_unknown_source_read_reason_fails(
    tmp_path: Path,
) -> None:
    directory = _migrations_with_a_check_edited(
        tmp_path, "'clinic_not_started'))", "'clinic_not_started', 'new_reason'))"
    )

    with pytest.raises(SystemExit, match="unknown \\['new_reason'\\]"):
        check_migrations.main(directory)


def test_a_cancel_cause_check_missing_a_confirmed_mismatch_fails(
    tmp_path: Path,
) -> None:
    """#393: the causes a return to draft records are the backend's codes."""
    directory = _migrations_with_a_check_edited(
        tmp_path, "'clinic_cancelled', 'doctor_moved',", "'clinic_cancelled',"
    )

    with pytest.raises(SystemExit, match="missing \\['doctor_moved'\\]"):
        check_migrations.main(directory)


def test_an_own_status_check_missing_a_number_state_fails(tmp_path: Path) -> None:
    """#166: the reminder memory's own status is the states a listed number has."""
    directory = _migrations_with_a_check_edited(
        tmp_path,
        "'first_visit', 'checked_in'",
        "'checked_in'",
        "0013_previous_own_status.sql",
    )

    with pytest.raises(SystemExit, match="missing \\['first_visit'\\]"):
        check_migrations.main(directory)


def test_an_own_status_check_with_an_unknown_state_fails(tmp_path: Path) -> None:
    directory = _migrations_with_a_check_edited(
        tmp_path,
        "'in_consultation')",
        "'in_consultation', 'left')",
        "0013_previous_own_status.sql",
    )

    with pytest.raises(SystemExit, match="unknown \\['left'\\]"):
        check_migrations.main(directory)
