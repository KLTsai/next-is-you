"""The SQL that raises and clears visit attention reasons.

`VisitRepository` runs these, on their own or batched with the send result that
calls for them. Every change to what a visit carries moves its version (#151).
None of it is in the send record (ADR 0007).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from next_is_you import visit_lifecycle
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSlot, MatchQuery
from next_is_you.refusal_catalog import (
    ACKNOWLEDGED,
    ATTENTION_REASONS,
    ATTENTION_RULES,
    EXCLUSIVE_CLASSES,
    LINE_MAY_NOT_HAVE_DELIVERED,
    ClearedBy,
    reasons_cleared_by,
    reasons_of,
)
from next_is_you.storage import OUTSIDE_SEND_RECORD, Statement, iso_utc

# Who an organizer notice was for, in the reason's detail: the role, not a name.
ORGANIZER_ROLE = "organizer"


def bump_version_if_carrying(visit_id: str, codes: Sequence[str]) -> Statement:
    """Move the version of a visit that is about to lose one of `codes` (#151)."""
    placeholders = ",".join("?" for _ in codes)
    return Statement(
        f"""UPDATE visits SET version = version + 1
        WHERE id = ? AND EXISTS (
            SELECT 1 FROM visit_attention_reasons
            WHERE visit_id = ? AND reason IN ({placeholders})
        )""",
        (visit_id, visit_id, *codes),
        OUTSIDE_SEND_RECORD,
    )


def delete_attention_reasons(visit_id: str, codes: Sequence[str]) -> Statement:
    placeholders = ",".join("?" for _ in codes)
    return Statement(
        f"""DELETE FROM visit_attention_reasons
        WHERE visit_id = ? AND reason IN ({placeholders})""",
        (visit_id, *codes),
        OUTSIDE_SEND_RECORD,
    )


def _stored_detail(reason: AttentionReason) -> str | None:
    if reason.detail is None:
        return None
    return json.dumps(dict(reason.detail), sort_keys=True, separators=(",", ":"))


def acknowledge_statements(
    visit_id: str, reason: AttentionReason
) -> tuple[Statement, Statement]:
    """Remove `reason` from one visit, only while its detail is still the same.

    A remembered reason keeps its row, marked, so it is not raised again.
    """
    picked = "visit_id = ? AND reason = ? AND detail IS ?"
    values = (visit_id, reason.code, _stored_detail(reason))
    removal = (
        Statement(
            f"UPDATE visit_attention_reasons SET detail = ? WHERE {picked}",
            (ACKNOWLEDGED, *values),
            OUTSIDE_SEND_RECORD,
        )
        if ATTENTION_RULES[reason.code].remembered
        else Statement(
            f"DELETE FROM visit_attention_reasons WHERE {picked}",
            values,
            OUTSIDE_SEND_RECORD,
        )
    )
    return (
        Statement(
            f"""UPDATE visits SET version = version + 1
            WHERE id IN (SELECT visit_id FROM visit_attention_reasons WHERE {picked})""",
            values,
            OUTSIDE_SEND_RECORD,
        ),
        removal,
    )


@dataclass(frozen=True, slots=True)
class Guard:
    """What must still be true for an attention reason to be written.

    `sql` is a condition on the database, so the check and the write are one
    statement.
    """

    sql: str
    values: tuple[str | int | None, ...]


def still_the_draft_of(visit_id: str, clinic: MatchQuery | ClinicSlot) -> Guard:
    """The visit is still a draft for `clinic`, what the answer was about."""
    return Guard(
        """EXISTS (
            SELECT 1 FROM visits WHERE id = ? AND state = 'draft'
            AND hospital IS ? AND visit_date IS ? AND department_code IS ?
            AND clinic_code IS ? AND clinic_session IS ?
        )""",
        (
            visit_id,
            clinic.hospital,
            clinic.visit_date.isoformat(),
            clinic.department_code,
            clinic.clinic_code if isinstance(clinic, MatchQuery) else None,
            clinic.session.value,
        ),
    )


def still_running(visit_id: str) -> Guard:
    """For what a read of a running visit found."""
    return Guard(
        "EXISTS (SELECT 1 FROM visits WHERE id = ? AND state = 'active')", (visit_id,)
    )


def visit_exists(visit_id: str) -> Guard:
    """For a reason found on a running or ended visit."""
    return Guard("EXISTS (SELECT 1 FROM visits WHERE id = ?)", (visit_id,))


def raise_statements(
    visit_id: str, reason: AttentionReason, guard: Guard, now: datetime
) -> tuple[Statement, ...]:
    """The writes of `VisitRepository.raise_attention_reason`, to batch."""
    if reason.code not in ATTENTION_REASONS:
        raise ValueError("invalid attention reason")
    detail = _stored_detail(reason)
    remembered = ATTENTION_RULES[reason.code].remembered
    # A remembered reason's row, acknowledged or not, is left as it is.
    stored = "" if remembered else " AND detail IS ?"
    changed = Statement(
        f"""UPDATE visits SET version = version + 1
        WHERE id = ? AND {guard.sql} AND NOT EXISTS (
            SELECT 1 FROM visit_attention_reasons
            WHERE visit_id = ? AND reason = ?{stored}
        )""",
        (
            visit_id,
            *guard.values,
            visit_id,
            reason.code,
            *(() if remembered else (detail,)),
        ),
        OUTSIDE_SEND_RECORD,
    )
    on_conflict = (
        "NOTHING"
        if remembered
        else """UPDATE SET
            detail = excluded.detail, found_at = excluded.found_at
        WHERE visit_attention_reasons.detail IS NOT excluded.detail"""
    )
    upsert = Statement(
        f"""INSERT INTO visit_attention_reasons (visit_id, reason, detail, found_at)
        SELECT ?, ?, ?, ? WHERE {guard.sql}
        ON CONFLICT (visit_id, reason) DO {on_conflict}""",
        (visit_id, reason.code, detail, iso_utc(now), *guard.values),
        OUTSIDE_SEND_RECORD,
    )
    # The version moves first, while the reason it compares with is still stored.
    reason_class = ATTENTION_RULES[reason.code].reason_class
    others = (
        tuple(code for code in reasons_of(reason_class) if code != reason.code)
        if reason_class in EXCLUSIVE_CLASSES
        else ()
    )
    if not others:
        return changed, upsert
    delete_others = delete_attention_reasons(visit_id, others)
    guarded_delete = Statement(
        f"{delete_others.sql} AND {guard.sql}",
        (*delete_others.values, *guard.values),
        OUTSIDE_SEND_RECORD,
    )
    return changed, guarded_delete, upsert


def may_not_have_delivered(
    condition: str, values: tuple[str | int, ...], now: datetime
) -> tuple[Statement, Statement]:
    """Raise reason 13 for the messages `condition` picks, adding who each was for.

    `condition` reads the message as `e` and its visit as `v`. A visit that may
    no longer send the message gets no reason: ending it would have cleared it.
    """
    who = f"""CASE WHEN e.event_kind IN ({visit_lifecycle.NOTICE_KINDS})
        THEN '{ORGANIZER_ROLE}' ELSE e.recipient_id END"""
    picked = f"""FROM outbound_events AS e
        JOIN visits AS v ON v.id = e.visit_id
        WHERE {condition} AND {visit_lifecycle.may_still_send("e", "v")}
            AND NOT EXISTS (
                SELECT 1 FROM visit_attention_reasons AS a,
                    json_each(a.detail, '$.recipient_ids') AS told
                WHERE a.visit_id = e.visit_id AND a.reason = ?
                    AND told.value = {who}
            )"""
    code = LINE_MAY_NOT_HAVE_DELIVERED
    return (
        Statement(
            f"""UPDATE visits SET version = version + 1
            WHERE id IN (SELECT e.visit_id {picked})""",
            (*values, code),
            OUTSIDE_SEND_RECORD,
        ),
        Statement(
            f"""INSERT INTO visit_attention_reasons (visit_id, reason, detail, found_at)
            SELECT e.visit_id, ?, json_object('recipient_ids', json_array({who})), ?
            {picked}
            ON CONFLICT (visit_id, reason) DO UPDATE SET detail = json_insert(
                visit_attention_reasons.detail, '$.recipient_ids[#]',
                json_extract(excluded.detail, '$.recipient_ids[0]')
            )""",
            (code, iso_utc(now), *values, code),
            OUTSIDE_SEND_RECORD,
        ),
    )


def clear_everywhere(
    event: ClearedBy, condition: str, values: tuple[str | int, ...]
) -> tuple[Statement, Statement]:
    """Remove every visit's reasons that `event` clears, while `condition` holds."""
    codes = reasons_cleared_by(event)
    placeholders = ",".join("?" for _ in codes)
    picked = f"reason IN ({placeholders}) AND {condition}"
    return (
        Statement(
            f"""UPDATE visits SET version = version + 1
            WHERE id IN (SELECT visit_id FROM visit_attention_reasons WHERE {picked})""",
            (*codes, *values),
            OUTSIDE_SEND_RECORD,
        ),
        Statement(
            f"DELETE FROM visit_attention_reasons WHERE {picked}",
            (*codes, *values),
            OUTSIDE_SEND_RECORD,
        ),
    )
