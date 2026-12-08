"""Migration 0012: attention reasons, organizer notices, duplicate keys, no `near` (#393).

Local integration: the real migration files run against an in-memory SQLite copy
that already holds the 0012 rehearsal seed at the schema after 0011.
"""

import sqlite3
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = sorted((ROOT / "migrations").glob("*.sql"))
BEFORE = [m for m in MIGRATIONS if m.name < "0012_"]
SEED = ROOT / "scripts" / "migration-rehearsal" / "0012_seed.sql"
END_REASONS = (
    "organizer_stopped",
    "day_over",
    "number_left_list",
    "clinic_quiet",
    "recipients_removed",
)
MISMATCH_CODES = ("clinic_not_scheduled", "clinic_cancelled", "doctor_moved")
NOTICE_KINDS = ("first_notice", "final_notice", "recovery_notice")


def _apply_rebuild(connection):
    rebuild = next(m for m in MIGRATIONS if m.name.startswith("0012_"))
    connection.executescript(rebuild.read_text(encoding="utf-8"))


@pytest.fixture
def seeded():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.row_factory = sqlite3.Row
    for migration in BEFORE:
        connection.executescript(migration.read_text(encoding="utf-8"))
    connection.executescript(SEED.read_text(encoding="utf-8"))
    return connection


def _rows(connection, table):
    return [
        dict(row)
        for row in connection.execute(f"SELECT * FROM {table} ORDER BY 1, 2").fetchall()
    ]


def test_every_row_is_kept_except_the_near_reminders(seeded):
    before = {
        table: _rows(seeded, table)
        for table in ("recipients", "visits", "visit_recipients", "outbound_events")
    }
    kept = [e for e in before["outbound_events"] if e["event_kind"] != "near"]
    assert kept and len(kept) < len(before["outbound_events"])

    _apply_rebuild(seeded)

    assert _rows(seeded, "recipients") == before["recipients"]
    assert _rows(seeded, "visit_recipients") == before["visit_recipients"]
    expected_visits = []
    for visit in before["visits"]:
        visit = dict(visit)
        del visit["near_prev_observed_number"]
        expected_visits.append({**visit, "version": 1})
    assert _rows(seeded, "visits") == expected_visits
    assert _rows(seeded, "outbound_events") == [
        {**event, "cancelled_at": None, "attention_reason": None} for event in kept
    ]
    assert _rows(seeded, "visit_attention_reasons") == []
    assert seeded.execute("PRAGMA foreign_key_check").fetchall() == []


def test_a_row_cancelled_before_the_migration_keeps_no_cancel_time(seeded):
    _apply_rebuild(seeded)

    cancelled = [
        row for row in _rows(seeded, "outbound_events") if row["outcome"] == "cancelled"
    ]
    assert cancelled
    assert {row["cancelled_at"] for row in cancelled} == {None}


@pytest.fixture
def database():
    """The schema after every migration, with two recipients."""
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for migration in MIGRATIONS:
        connection.executescript(migration.read_text(encoding="utf-8"))
    for recipient in ("r1", "r2"):
        connection.execute(
            "INSERT INTO recipients (id, line_subject, display_name, consented_at, "
            "created_at) VALUES (?, ?, 'Family', '2026-11-01T00:00:00Z', "
            "'2026-11-01T00:00:00Z')",
            (recipient, f"line-{recipient}"),
        )
    return connection


def add_visit(database, state="draft", **columns):
    row = {
        "id": str(uuid.uuid4()),
        "hospital": "ntuh-main",
        "visit_date": "2027-06-01",
        "department_code": "MED",
        "clinic_code": "MED-1",
        "clinic_session": "morning",
        "patient_number": 7,
        "state": state,
        "end_reason": "organizer_stopped" if state == "ended" else None,
        "created_at": "2026-11-01T00:00:00Z",
        **columns,
    }
    database.execute(
        f"INSERT INTO visits ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
        tuple(row.values()),
    )
    return row["id"]


def add_event(
    database, visit_id, kind, recipient="r1", reason=None, outcome="pending"
) -> str:
    event_id = str(uuid.uuid4())
    database.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at, attention_reason) "
        "VALUES (?, ?, ?, ?, ?, '{}', ?, '2026-11-01T00:00:00Z', ?)",
        (event_id, visit_id, recipient, kind, str(uuid.uuid4()), outcome, reason),
    )
    return event_id


def refused(action) -> bool:
    try:
        action()
    except sqlite3.IntegrityError:
        return True
    return False


# Organizer notices


def test_first_and_final_notices_for_two_reasons_on_one_visit_and_recipient(database):
    visit = add_visit(database)
    for reason in ("clinic_cancelled", "doctor_moved"):
        for kind in NOTICE_KINDS:
            add_event(database, visit, kind, reason=reason)


def test_a_second_notice_of_one_kind_for_one_reason_is_refused(database):
    visit = add_visit(database)
    add_event(database, visit, "first_notice", reason="clinic_cancelled")

    assert refused(
        lambda: add_event(database, visit, "first_notice", reason="clinic_cancelled")
    )
    add_event(database, visit, "first_notice", "r2", reason="clinic_cancelled")


def test_an_attention_reason_is_on_notices_and_on_nothing_else(database):
    visit = add_visit(database)
    for kind in ("unavailable", "passed"):
        assert refused(
            lambda: add_event(database, visit, kind, reason="clinic_cancelled")
        )
    for kind in NOTICE_KINDS:
        assert refused(lambda: add_event(database, visit, kind))


def test_notices_do_not_count_toward_the_cap_of_8(database):
    visit = add_visit(database, "active")
    for reason in ("a", "b", "c"):
        for kind in NOTICE_KINDS:
            add_event(database, visit, kind, reason=reason)
    reminders = (
        "unavailable",
        "check_in_soon",
        "passed",
        "checked_in",
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list",
    )
    for kind in reminders:
        add_event(database, visit, kind)
    assert refused(lambda: add_event(database, visit, "left_list_not_checked_in"))
    # At the cap a notice is still stored.
    add_event(database, visit, "first_notice", reason="d")


def test_a_notice_is_never_skipped(database):
    visit = add_visit(database)
    for kind in NOTICE_KINDS:
        assert refused(
            lambda: add_event(
                database,
                visit,
                kind,
                reason="clinic_cancelled",
                outcome="skipped",
            )
        )


def test_the_near_kind_is_gone(database):
    visit = add_visit(database, "active")
    assert refused(lambda: add_event(database, visit, "near"))


# Duplicate keys


@pytest.mark.parametrize("first", ["draft", "active", "stopping"])
@pytest.mark.parametrize("second", ["draft", "active", "stopping"])
def test_a_second_draft_or_running_visit_with_the_same_key_is_refused(
    database, first, second
):
    add_visit(database, first)
    # The department is not part of the key of a chosen clinic.
    assert refused(lambda: add_visit(database, second, department_code="SURG"))


@pytest.mark.parametrize(
    "different",
    [
        {"hospital": "shin-kong"},
        {"visit_date": "2027-06-02"},
        {"clinic_session": "afternoon"},
        {"clinic_code": "MED-2"},
        {"patient_number": 8},
    ],
    ids=lambda columns: next(iter(columns)),
)
def test_a_visit_differing_in_one_key_part_is_admitted(database, different):
    add_visit(database)
    add_visit(database, **different)


def test_an_ended_visit_never_counts_as_a_duplicate(database):
    add_visit(database, "ended")
    add_visit(database, "ended")
    add_visit(database)


def test_two_clinics_to_be_chosen_with_the_same_key_are_refused(database):
    add_visit(database, clinic_code=None)
    assert refused(lambda: add_visit(database, clinic_code=None))
    add_visit(database, clinic_code=None, department_code="SURG")
    # A chosen clinic beside one still to be chosen is not a duplicate.
    add_visit(database)


def test_only_a_draft_may_have_its_clinic_still_to_be_chosen(database):
    for state in ("active", "stopping", "ended"):
        assert refused(lambda: add_visit(database, state, clinic_code=None))


# Cancelled messages


@pytest.mark.parametrize(
    "cause", (*END_REASONS, *MISMATCH_CODES, "read_no_longer_supports")
)
def test_a_cancelled_message_records_its_cause_and_time(database, cause):
    event = add_event(database, add_visit(database, "active"), "passed")
    database.execute(
        "UPDATE outbound_events SET outcome = 'cancelled', cancel_cause = ?, "
        "cancelled_at = '2026-11-01T01:00:00Z' WHERE id = ?",
        (cause, event),
    )


@pytest.mark.parametrize("cause", ["superseded", "card_not_found", "stopped"])
def test_a_cause_outside_the_list_is_refused(database, cause):
    event = add_event(database, add_visit(database, "active"), "passed")
    assert refused(
        lambda: database.execute(
            "UPDATE outbound_events SET cancel_cause = ? WHERE id = ?", (cause, event)
        )
    )


# Attention reasons


def test_a_visit_carries_several_reasons_and_each_once(database):
    visit = add_visit(database)
    insert = (
        "INSERT INTO visit_attention_reasons (visit_id, reason, detail, found_at) "
        "VALUES (?, ?, ?, '2026-11-01T00:00:00Z')"
    )
    database.execute(insert, (visit, "doctor_moved", "room 9, afternoon"))
    database.execute(insert, (visit, "a_later_reason", None))
    assert refused(lambda: database.execute(insert, (visit, "doctor_moved", None)))

    database.execute("DELETE FROM visits WHERE id = ?", (visit,))

    count = database.execute("SELECT COUNT(*) FROM visit_attention_reasons")
    assert count.fetchone() == (0,)


@pytest.mark.parametrize(
    "table, index",
    [
        ("outbound_events", "outbound_events_by_visit"),
        ("visits", "visits_by_state"),
    ],
)
def test_the_lookup_indexes_exist(database, table, index):
    assert index in {
        row[1] for row in database.execute(f"PRAGMA index_list({table})").fetchall()
    }


# The visit-day doctor-moved message (#154)


def test_the_moved_message_is_stored_beside_an_unavailable_message_once(database):
    visit = add_visit(database)
    add_event(database, visit, "unavailable", outcome="cancelled")
    add_event(database, visit, "moved_today")

    assert refused(lambda: add_event(database, visit, "moved_today"))
    assert refused(
        lambda: add_event(database, visit, "moved_today", "r2", outcome="skipped")
    )


def test_the_moved_message_counts_toward_the_cap_of_8(database):
    visit = add_visit(database)
    add_event(database, visit, "moved_today")
    for kind in (
        "unavailable",
        "check_in_soon",
        "passed",
        "checked_in",
        "getting_close",
        "almost_turn",
        "check_in_order",
    ):
        add_event(database, visit, kind)

    assert refused(lambda: add_event(database, visit, "left_list"))
