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
