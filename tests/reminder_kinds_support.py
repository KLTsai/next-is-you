"""Every kind of reminder, and a row the repository would never write."""

from __future__ import annotations

import uuid

from next_is_you.reminder_decision import REMINDER_KINDS

KINDS = (*REMINDER_KINDS, "unavailable")


def raw_insert(database, kind, outcome="pending", recipient="r1"):
    database.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at) "
        "VALUES (?, 'v1', ?, ?, ?, '{}', ?, '2026-09-27T00:00:00Z')",
        (str(uuid.uuid4()), recipient, kind, str(uuid.uuid4()), outcome),
    )
