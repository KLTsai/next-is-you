"""Direct reads and writes of the database, for what no API shows."""

from __future__ import annotations

from typing import Any

from local_d1 import LocalD1


def rows(database: LocalD1, sql: str, *values: Any) -> list[dict[str, Any]]:
    return [dict(row) for row in database.connection.execute(sql, values).fetchall()]


def insert_family_member(
    database: LocalD1, recipient_id: str, line_id: str, label: str, now: str
) -> None:
    database.connection.execute(
        """INSERT INTO recipients (
            id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at
        ) VALUES (?, ?, ?, ?, ?, 1, ?)""",
        (recipient_id, line_id, label, now, now, now),
    )


def reachable_recipients(database: LocalD1) -> list[dict[str, Any]]:
    return rows(
        database,
        """SELECT id, line_subject, display_name FROM recipients
        WHERE active = 1 AND consented_at IS NOT NULL
        AND friendship_checked_at IS NOT NULL""",
    )


def recipient_rows(database: LocalD1) -> list[dict[str, Any]]:
    return rows(database, "SELECT id, line_subject FROM recipients")


def outbound_events(database: LocalD1) -> list[dict[str, Any]]:
    return rows(database, "SELECT id, recipient_id, outcome FROM outbound_events")


def visit_recipients(database: LocalD1) -> list[dict[str, Any]]:
    return rows(database, "SELECT visit_id, recipient_id FROM visit_recipients")


def set_visit_state(database: LocalD1, visit_id: str, state: str) -> None:
    database.connection.execute(
        "UPDATE visits SET state = ? WHERE id = ?", (state, visit_id)
    )


def set_last_current_number(database: LocalD1, visit_id: str, number: int) -> None:
    database.connection.execute(
        "UPDATE visits SET near_last_current_number = ? WHERE id = ?",
        (number, visit_id),
    )


def withdrawn_line_ids(database: LocalD1) -> list[str]:
    return [
        row["line_subject"]
        for row in rows(database, "SELECT line_subject FROM withdrawn_organizers")
    ]


def insert_received_reminders(
    database: LocalD1, visit_id: str, recipient_id: str, kinds: list[str], now: str
) -> None:
    for kind in kinds:
        name = f"{recipient_id}-{kind}"
        database.connection.execute(
            """INSERT INTO outbound_events (
                id, visit_id, recipient_id, event_kind, retry_key,
                payload_json, outcome, attempt_count, created_at
            ) VALUES (?, ?, ?, ?, ?, '{}', 'accepted', 1, ?)""",
            (name, visit_id, recipient_id, kind, name, now),
        )


def received_by(database: LocalD1, kind: str) -> list[str]:
    """Who LINE has accepted a reminder of this kind for."""
    return [
        row["recipient_id"]
        for row in rows(
            database,
            """SELECT recipient_id FROM outbound_events
            WHERE event_kind = ? AND outcome = 'accepted'""",
            kind,
        )
    ]


def remove_organizer_record(database: LocalD1, line_id: str) -> None:
    """The organizer's row gone, and their LINE ID in `withdrawn_organizers`."""
    database.connection.execute(
        "DELETE FROM recipients WHERE line_subject = ?", (line_id,)
    )
    database.connection.execute(
        "INSERT INTO withdrawn_organizers (line_subject) VALUES (?)", (line_id,)
    )
