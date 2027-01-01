"""D1 persistence operations for the logical visit lifecycle."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime
from typing import Any, Collection, Mapping, Sequence

from next_is_you import visit_lifecycle
from next_is_you.attention_reason_writes import (
    Guard,
    acknowledge_statements,
    bump_version_if_carrying,
    clear_everywhere,
    delete_attention_reasons,
    may_not_have_delivered,
    raise_statements,
    still_running,
    still_the_draft_of,
    visit_exists,
)
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import MatchQuery
from next_is_you.organizer_notice import OrganizerNotices, still_addressed
from next_is_you.recipient_lifecycle import RecipientLifecycle, may_receive
from next_is_you.refusal_catalog import (
    ACKNOWLEDGED,
    ConfirmedMismatch,
    EndReason,
    ATTENTION_REASON_PRIORITY,
    ATTENTION_RULES,
    LINE_MONTHLY_LIMIT,
    ClearedBy,
    ReasonClass,
    reasons_cleared_by,
    reasons_of,
    SOURCE_READ_REASONS,
    SOURCE_READ_STATUSES,
)
from next_is_you.reminder_decision import (
    MOVED_TODAY,
    REMINDER_CAP,
    ReminderDecision,
    ReminderMemory,
    ReminderState,
    StoredReminder,
    StoredReminders,
    moved_text,
)
from next_is_you.storage import (
    OUTSIDE_SEND_RECORD,
    SEND_RESULT,
    TAIPEI,
    SqlStore,
    Statement,
    iso_utc,
    outbox_payload,
)

# What counts toward the cap: every reminder but the skipped and the cancelled
# that were never requested from LINE (#294), and no organizer notice.
_REMINDER_COUNT = f"""SELECT COUNT(*) FROM outbound_events
                    WHERE visit_id = ? AND recipient_id = ?
                        AND event_kind NOT IN ({visit_lifecycle.NOTICE_KINDS})
                        AND outcome != 'skipped'
                        AND NOT (outcome = 'cancelled' AND attempt_count = 0)"""

# A LINE request whose outcome stays unknown is made this often, one a tick,
# then the message has failed (#137).
MAX_LINE_ATTEMPTS = 5
# `error_code` of the two failures that raise an attention reason.
RETRIES_EXHAUSTED = "retries_exhausted"
MONTHLY_LIMIT_REACHED = "monthly_limit"


class CloudflareD1Store:
    """Small adapter around the Python Worker's D1 binding."""

    def __init__(self, binding: Any) -> None:
        self._binding = binding

    def _prepare(self, statement: Statement) -> Any:
        prepared = self._binding.prepare(statement.sql)
        return prepared.bind(*statement.values) if statement.values else prepared

    async def execute(self, statement: Statement) -> int:
        result = await self._prepare(statement).run()
        return int(_property(_property(result, "meta"), "changes", 0))

    async def fetch_all(self, statement: Statement) -> list[Mapping[str, Any]]:
        result = await self._prepare(statement).all()
        rows = _property(result, "results", [])
        if hasattr(rows, "to_py"):
            rows = rows.to_py()
        return list(rows)

    async def batch(self, statements: Sequence[Statement]) -> list[int]:
        return [
            int(_property(_property(item, "meta"), "changes", 0))
            for item in await self._send_batch(statements)
        ]

    async def fetch_batch(
        self, statements: Sequence[Statement]
    ) -> list[list[Mapping[str, Any]]]:
        """The rows of several reads, in order, read in one transaction.

        D1 counts a batch as one query toward the per-invocation limit (50 on
        the Free plan).
        """
        answers = []
        for item in await self._send_batch(statements):
            rows = _property(item, "results", [])
            if hasattr(rows, "to_py"):
                rows = rows.to_py()
            answers.append(list(rows))
        return answers

    async def _send_batch(self, statements: Sequence[Statement]) -> list[Any]:
        results = await self._binding.batch(
            [self._prepare(item) for item in statements]
        )
        if hasattr(results, "to_py"):
            results = results.to_py()
        return list(results)


def _property(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default)


class DuplicateVisit(Exception):
    """A draft or running visit already follows that appointment (#151).

    The database's unique indexes refuse the write; `visit_id` names the visit
    that holds the key.
    """

    def __init__(self, visit_id: str) -> None:
        super().__init__(visit_id)
        self.visit_id = visit_id


# The states of the visits the daily recheck covers.
_RECHECKED_STATES = (visit_lifecycle.DRAFT, visit_lifecycle.ACTIVE)


class VisitRepository:
    """Owns the stored visits, not the external send-serialization gate.

    A visit's state changes only through `lifecycle`.
    """

    def __init__(self, store: SqlStore) -> None:
        self._store = store
        self.lifecycle = visit_lifecycle.VisitLifecycle(store)
        self.recipients = RecipientLifecycle(store)
        self.organizer_notices = OrganizerNotices(store)

    async def get_visit(self, visit_id: str) -> Mapping[str, Any] | None:
        rows = await self._store.fetch_all(
            Statement("SELECT * FROM visits WHERE id = ?", (visit_id,))
        )
        return rows[0] if rows else None

    async def eligible_recipients(self) -> list[Mapping[str, Any]]:
        return await self._store.fetch_all(
            Statement(
                f"""SELECT id, display_name, is_organizer, line_subject
                FROM recipients
                WHERE {may_receive()}
                ORDER BY display_name, id"""
            )
        )

    async def selected_recipient_ids(self, visit_id: str) -> set[str]:
        rows = await self._store.fetch_all(
            Statement(
                "SELECT recipient_id FROM visit_recipients WHERE visit_id = ?",
                (visit_id,),
            )
        )
        return {str(row["recipient_id"]) for row in rows}

    async def event_is_in_flight_for_visit(self, event_id: str, visit_id: str) -> bool:
        rows = await self._store.fetch_all(
            Statement(
                """SELECT 1 FROM outbound_events
                WHERE id = ? AND visit_id = ? AND outcome = 'in_flight'""",
                (event_id, visit_id),
            )
        )
        return bool(rows)

    async def organizer_visits(self) -> list[Mapping[str, Any]]:
        # A reminder a read cancelled before any request never reaches the card,
        # which shows nothing of a cancellation (#294). The cap leaves out every
        # never-requested cancelled one, but the card's total still includes
        # those a visit's end or a confirmed mismatch cancelled, as before; hence
        # the extra condition on `cancel_cause` here.
        return await self._store.fetch_all(
            Statement(
                f"""SELECT v.id, v.hospital, v.visit_date, v.department_code, v.clinic_code,
                v.clinic_session, v.patient_number, v.state, v.version, v.end_reason, v.delete_after, v.near_last_current_number, v.latest_observed_at,
                v.latest_source_read_status, v.latest_source_read_reason,
                vr.recipient_id, r.display_name, r.is_organizer,
                ({may_receive("r")}) AS may_receive,
                SUM(CASE WHEN e.outcome NOT IN ('superseded', 'skipped')
                    AND NOT (e.outcome = 'cancelled' AND e.attempt_count = 0
                        AND e.cancel_cause IS '{visit_lifecycle.READ_NO_LONGER_SUPPORTS}')
                    THEN 1 ELSE 0 END) AS notification_count,
                SUM(CASE WHEN e.outcome = 'accepted' THEN 1 ELSE 0 END) AS accepted_count,
                SUM(CASE WHEN e.outcome IN ('failed', 'unknown') THEN 1 ELSE 0 END) AS issue_count
                FROM visits AS v
                LEFT JOIN visit_recipients AS vr ON vr.visit_id = v.id
                LEFT JOIN recipients AS r ON r.id = vr.recipient_id
                LEFT JOIN outbound_events AS e ON e.visit_id = v.id AND e.recipient_id = vr.recipient_id
                    AND e.event_kind NOT IN ({visit_lifecycle.NOTICE_KINDS})
                GROUP BY v.id, vr.recipient_id ORDER BY v.created_at DESC, v.id"""
            )
        )

    async def set_source_read(self, visit_id: str, status: str, reason: str) -> bool:
        if status not in SOURCE_READ_STATUSES or reason not in SOURCE_READ_REASONS:
            raise ValueError("invalid source-read metadata")
        return (
            await self._store.execute(
                Statement(
                    "UPDATE visits SET latest_source_read_status = ?, latest_source_read_reason = ? WHERE id = ?",
                    (status, reason, visit_id),
                    OUTSIDE_SEND_RECORD,
                )
            )
            == 1
        )

    async def raise_attention_reason(
        self,
        visit_id: str,
        reason: AttentionReason,
        *,
        guard: Guard,
        now: datetime,
    ) -> None:
        """Mark the visit with one reason, while `guard` holds.

        So an answer about a clinic the organizer has since changed is dropped.
        A reason of an exclusive class replaces any other of its class; reasons
        of other classes stay. The same code with the same detail keeps its row
        and when it was found.
        """
        await self._store.batch(raise_statements(visit_id, reason, guard, now))

    async def return_to_draft(
        self,
        visit_id: str,
        clinic: MatchQuery,
        reason: AttentionReason,
        now: datetime,
    ) -> tuple[list[str], list[str]]:
        """Return a running visit for `clinic` to draft, marked with `reason`.

        The state, the cancelled reminders and the reason are one batch, so a
        crash cannot leave one without the others. A doctor who moved rooms on
        the visit day also leaves each recipient one message, stored in the same
        batch after the cancellation, which therefore does not cancel it (#545).
        Returns the ids of the messages stored, to be sent at once, and the
        recipients the cap of 8 left without one.
        """
        transition = self.lifecycle.return_to_draft(
            visit_id, clinic.visit_date, reason.code, now
        )
        if not transition:
            return [], []
        unconfirmed = reasons_of(ReasonClass.UNCONFIRMED)
        cancel, draft = transition
        messages = await self._moved_messages(visit_id, clinic, reason, now)
        await self._store.batch(
            (
                # A draft is not read, so it keeps nothing a read found.
                bump_version_if_carrying(visit_id, unconfirmed),
                delete_attention_reasons(visit_id, unconfirmed),
                cancel,
                # While the visit is still the running one.
                *messages,
                draft,
                *raise_statements(
                    visit_id, reason, still_the_draft_of(visit_id, clinic), now
                ),
            )
        )
        if not messages:
            return [], []
        inserted = {str(message.values[0]) for message in messages}
        addressed = {str(message.values[2]) for message in messages}
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT vr.recipient_id, e.id FROM visits AS v
                JOIN visit_recipients AS vr ON vr.visit_id = v.id
                LEFT JOIN outbound_events AS e ON e.visit_id = v.id
                    AND e.recipient_id = vr.recipient_id
                    AND e.event_kind = '{MOVED_TODAY}'
                WHERE v.id = ? AND v.state = '{visit_lifecycle.DRAFT}'
                ORDER BY vr.recipient_id""",
                (visit_id,),
            )
        )
        return (
            [str(row["id"]) for row in rows if str(row["id"]) in inserted],
            [
                str(row["recipient_id"])
                for row in rows
                if row["id"] is None and str(row["recipient_id"]) in addressed
            ],
        )

    async def _moved_messages(
        self,
        visit_id: str,
        clinic: MatchQuery,
        reason: AttentionReason,
        now: datetime,
    ) -> list[Statement]:
        """The visit-day moved message, one row for each recipient it may reach.

        Only for the visit's own day and session: the text says "today" and
        names a room, which says too little of a move to another session.
        """
        if (
            reason.code != ConfirmedMismatch.MOVED
            or reason.detail is None
            or reason.detail["session"] != clinic.session.value
            or clinic.visit_date != now.astimezone(TAIPEI).date()
        ):
            return []
        payload = outbox_payload(moved_text(str(reason.detail["room"])))
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT r.id FROM visit_recipients AS vr
                JOIN recipients AS r ON r.id = vr.recipient_id
                WHERE vr.visit_id = ? AND {may_receive("r")}
                ORDER BY r.id""",
                (visit_id,),
            )
        )
        return [
            Statement(
                f"""INSERT INTO outbound_events (
                    id, visit_id, recipient_id, event_kind, retry_key,
                    payload_json, outcome, created_at
                ) SELECT ?, ?, ?, '{MOVED_TODAY}', ?, ?, 'pending', ?
                WHERE EXISTS (
                    SELECT 1 FROM visits
                    WHERE id = ? AND state = 'active' AND visit_date = ?
                ) AND ({_REMINDER_COUNT}) < ?
                ON CONFLICT DO NOTHING""",
                (
                    str(uuid.uuid4()),
                    visit_id,
                    row["id"],
                    str(uuid.uuid4()),
                    payload,
                    iso_utc(now),
                    visit_id,
                    clinic.visit_date.isoformat(),
                    visit_id,
                    row["id"],
                    REMINDER_CAP,
                ),
            )
            for row in rows
        ]

    async def record_card_finding(
        self,
        visit_id: str,
        *,
        raised: str | None,
        cleared: Collection[str],
        now: datetime,
    ) -> None:
        """What one visit-day read found of a running visit's card, in one batch."""
        statements: list[Statement] = []
        if cleared:
            codes = tuple(sorted(cleared))
            statements += (
                bump_version_if_carrying(visit_id, codes),
                delete_attention_reasons(visit_id, codes),
            )
        if raised is not None:
            statements += raise_statements(
                visit_id, AttentionReason(raised), still_running(visit_id), now
            )
        if statements:
            await self._store.batch(tuple(statements))

    async def clear_attention_reasons(
        self, visit_id: str, classes: Collection[ReasonClass]
    ) -> None:
        """Remove the visit's reasons of `classes`."""
        codes = reasons_of(*classes)
        await self._store.batch(
            (
                bump_version_if_carrying(visit_id, codes),
                delete_attention_reasons(visit_id, codes),
            )
        )

    async def acknowledge_attention_reason(
        self, visit_id: str, reason: AttentionReason
    ) -> None:
        """The organizer's 知道了: remove one informational reason from one visit.

        Nothing is removed once the stored reason no longer reads as `reason`.
        """
        if not ATTENTION_RULES[reason.code].acknowledgeable:
            raise ValueError("this attention reason cannot be acknowledged")
        await self._store.batch(acknowledge_statements(visit_id, reason))

    async def clear_attention_reasons_of_past_months(self, now: datetime) -> None:
        """Remove the reasons a new Taipei month clears, LINE's allowance being new."""
        month_start = now.astimezone(TAIPEI).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        await self._store.batch(
            clear_everywhere(
                ClearedBy.MONTH_END, "found_at < ?", (iso_utc(month_start),)
            )
        )

    async def attention_reasons(self) -> dict[str, tuple[AttentionReason, ...]]:
        """Every visit's reasons by visit id, each visit's in display order.

        One query with no bound parameter, so D1's limit of 100 never applies.
        """
        rows = await self._store.fetch_all(
            Statement(
                """SELECT visit_id, reason, detail, found_at
                FROM visit_attention_reasons WHERE detail IS NOT ?""",
                (ACKNOWLEDGED,),
            )
        )
        rank = {code: index for index, code in enumerate(ATTENTION_REASON_PRIORITY)}
        reasons: dict[str, list[AttentionReason]] = {}
        for row in sorted(
            rows,
            key=lambda row: (
                rank.get(str(row["reason"]), len(rank)),
                str(row["found_at"]),
                str(row["reason"]),
            ),
        ):
            detail = row["detail"]
            reasons.setdefault(str(row["visit_id"]), []).append(
                AttentionReason(
                    str(row["reason"]),
                    None if detail is None else json.loads(str(detail)),
                )
            )
        return {visit_id: tuple(found) for visit_id, found in reasons.items()}

    async def create_organizer_draft(
        self,
        *,
        visit_id: str,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str | None,
        clinic_session: str,
        patient_number: int,
        recipient_ids: Sequence[str],
        now: datetime,
    ) -> bool:
        try:
            await self.create_draft(
                visit_id=visit_id,
                hospital=hospital,
                visit_day=visit_day,
                department_code=department_code,
                clinic_code=clinic_code,
                clinic_session=clinic_session,
                patient_number=patient_number,
                now=now,
            )
        except Exception:
            await self._refuse_duplicate(
                visit_id,
                hospital=hospital,
                visit_day=visit_day,
                department_code=department_code,
                clinic_code=clinic_code,
                clinic_session=clinic_session,
                patient_number=patient_number,
            )
            raise
        for recipient_id in dict.fromkeys(recipient_ids):
            if not await self.add_recipient(visit_id, recipient_id, now):
                await self.delete_draft(visit_id)
                return False
        if not recipient_ids:
            await self.delete_draft(visit_id)
            return False
        return True

    async def update_draft(
        self,
        *,
        visit_id: str,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str | None,
        clinic_session: str,
        patient_number: int,
        recipient_ids: Sequence[str],
        now: datetime,
    ) -> bool:
        visit = await self.get_visit(visit_id)
        if (
            visit is None
            or visit["state"] != visit_lifecycle.DRAFT
            or visit["roster_frozen"]
        ):
            return False
        if not recipient_ids:
            return False
        wanted = list(dict.fromkeys(recipient_ids))
        placeholders = ",".join("?" for _ in wanted)
        eligible = await self._store.fetch_all(
            Statement(
                f"""SELECT id FROM recipients WHERE id IN ({placeholders}) AND {may_receive()}""",
                tuple(wanted),
                "validate_draft_recipients",
            )
        )
        if {str(row["id"]) for row in eligible} != set(wanted):
            return False
        if not await self.correct_clinic(
            visit_id=visit_id,
            hospital=hospital,
            visit_day=visit_day,
            department_code=department_code,
            clinic_code=clinic_code,
            clinic_session=clinic_session,
            patient_number=patient_number,
            doctor_code=None,
            room_code=None,
        ):
            return False
        current_ids = await self.selected_recipient_ids(visit_id)
        # Add before removing: a visit refuses to lose its last recipient.
        for rid in wanted:
            if rid not in current_ids and not await self.add_recipient(
                visit_id, rid, now
            ):
                return False
        for rid in current_ids - set(wanted):
            if (
                await self.lifecycle.remove_recipient(visit_id, rid)
                is not visit_lifecycle.RecipientRemoval.DONE
            ):
                return False
        return True

    async def scheduler_ledger_digest(
        self,
        *,
        exclude_event_id: str | None = None,
        allow_stopping_visit_id: str | None = None,
    ) -> str:
        """Fingerprint D1 state that can affect future sends or sent-event dedupe.

        Ended visits stay in it, though they are final and
        sends nothing more (ADR 0009, #359): a change to one outside the gate is
        still the sign of a restore or an edit that sending should stop for.
        Retention already bounds it, because a finished visit and its events are
        deleted 48 hours after it ends (#170).

        The gate computes it several times for each send, so its three reads go
        as one batch, which D1 counts as one query.
        """
        visit_statement = Statement(
            f"""SELECT id, hospital, visit_date, department_code, clinic_code,
                clinic_session, doctor_code, room_code, patient_number, state,
                roster_frozen, consecutive_unusable_reads, previous_own_status,
                checked_in_shown, number_seen, clinic_called, listed_absent_reads,
                near_last_current_number, latest_observed_at, started_at,
                end_reason, ended_at, delete_after
            FROM visits WHERE state != '{visit_lifecycle.DRAFT}' ORDER BY id"""
        )
        recipient_statement = Statement(
            f"""SELECT vr.visit_id, r.id, r.line_subject, r.consented_at,
                r.friendship_checked_at, r.active
            FROM visit_recipients AS vr
            JOIN visits AS v ON v.id = vr.visit_id
            JOIN recipients AS r ON r.id = vr.recipient_id
            WHERE v.state != '{visit_lifecycle.DRAFT}'
            ORDER BY vr.visit_id, r.id"""
        )
        event_sql = """SELECT id, visit_id, recipient_id, event_kind, retry_key,
                    payload_json, outcome, created_at, request_started_at, settled_at,
                    error_code, first_request_at, attempt_count, attention_reason
                FROM outbound_events"""
        event_statement = (
            Statement(f"{event_sql} WHERE id != ? ORDER BY id", (exclude_event_id,))
            if exclude_event_id is not None
            else Statement(f"{event_sql} ORDER BY id")
        )
        visit_rows, recipient_rows, event_rows = await self._store.fetch_batch(
            (visit_statement, recipient_statement, event_statement)
        )
        visit_payload = []
        for row in visit_rows:
            item = dict(row)
            if (
                item["id"] == allow_stopping_visit_id
                and item["state"] == visit_lifecycle.STOPPING
            ):
                item["state"] = visit_lifecycle.ACTIVE
            visit_payload.append(item)
        payload = [
            visit_payload,
            [dict(row) for row in recipient_rows],
            [dict(row) for row in event_rows],
        ]
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), default=str
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    async def has_running_visit(self) -> bool:
        """Whether ticks must keep coming each minute.

        While any visit is running, or an ended one still owes its final message.
        """
        running = visit_lifecycle.sql_states(visit_lifecycle.RUNNING_STATES)
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT 1 WHERE EXISTS (
                    SELECT 1 FROM visits WHERE state IN {running}
                ) OR EXISTS ({visit_lifecycle.OWED_FINAL_MESSAGE})
                OR EXISTS ({visit_lifecycle.OWED_MOVED_MESSAGE})"""
            )
        )
        return bool(rows)

    async def has_other_running_visit(self, visit_id: str) -> bool:
        """Whether a visit other than this one is running, on any date."""
        running = visit_lifecycle.sql_states(visit_lifecycle.RUNNING_STATES)
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT 1 FROM visits WHERE id != ?
                AND state IN {running} LIMIT 1""",
                (visit_id,),
            )
        )
        return bool(rows)

    async def active_schedule_rows(self) -> list[Mapping[str, Any]]:
        """Return active visit and eligible recipient pairs for one serialized tick."""
        # `stored_reasons` counts the acknowledged ones too: a read writes only
        # what differs from them.
        return await self._store.fetch_all(
            Statement(
                f"""SELECT v.*, r.id AS recipient_id, r.line_subject,
                    (SELECT group_concat(reason) FROM visit_attention_reasons
                        WHERE visit_id = v.id) AS stored_reasons
                FROM visits AS v
                JOIN visit_recipients AS vr ON vr.visit_id = v.id
                JOIN recipients AS r ON r.id = vr.recipient_id
                WHERE v.state = 'active' AND {may_receive("r")}
                ORDER BY v.id, r.id"""
            )
        )

    async def reminder_state(self, visit_id: str) -> ReminderState:
        """What the reminder decision reads about one visit, in one batch."""
        memory_rows, reminder_rows = await self._store.fetch_batch(
            (
                Statement(
                    """SELECT consecutive_unusable_reads, previous_own_status,
                        checked_in_shown, number_seen, clinic_called,
                        listed_absent_reads, latest_observed_at
                    FROM visits WHERE id = ?""",
                    (visit_id,),
                ),
                Statement(
                    """SELECT recipient_id, event_kind, outcome, attempt_count, id,
                        cancel_cause
                    FROM outbound_events WHERE visit_id = ?
                    ORDER BY created_at, rowid""",
                    (visit_id,),
                ),
            )
        )
        if not memory_rows:
            raise LookupError(visit_id)
        return ReminderState(
            ReminderMemory(
                int(memory_rows[0]["consecutive_unusable_reads"]),
                memory_rows[0]["previous_own_status"],
                bool(memory_rows[0]["checked_in_shown"]),
                bool(memory_rows[0]["number_seen"]),
                bool(memory_rows[0]["clinic_called"]),
                memory_rows[0]["listed_absent_reads"],
            ),
            StoredReminders(
                tuple(
                    StoredReminder(
                        str(row["recipient_id"]),
                        str(row["event_kind"]),
                        str(row["outcome"]),
                        int(row["attempt_count"]),
                        str(row["id"]),
                        row["cancel_cause"],
                    )
                    for row in reminder_rows
                )
            ),
            memory_rows[0]["latest_observed_at"],
        )

    async def owed_events(self) -> list[str]:
        """The ids of the messages still owed by a visit that is not running.

        Ended visits' final messages (#169) and drafts' moved messages (#545). A
        draft started again sends its moved message with its reminders.
        """
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT e.id FROM outbound_events AS e
                JOIN visits AS v ON v.id = e.visit_id
                WHERE (v.state = '{visit_lifecycle.ENDED}'
                        OR (v.state = '{visit_lifecycle.DRAFT}'
                            AND e.event_kind = '{MOVED_TODAY}'))
                    AND e.outcome IN ('pending', 'unknown')
                    AND {visit_lifecycle.may_still_send("e", "v")}
                ORDER BY e.created_at, e.id"""
            )
        )
        return [str(row["id"]) for row in rows]

    async def retryable_events(self, visit_id: str) -> list[Mapping[str, Any]]:
        """The reminders still owed; `organizer_notices.queue` lists the organizer notices."""
        return await self._store.fetch_all(
            Statement(
                f"""SELECT e.*, r.line_subject
                FROM outbound_events AS e
                JOIN recipients AS r ON r.id = e.recipient_id
                JOIN visit_recipients AS vr
                    ON vr.visit_id = e.visit_id AND vr.recipient_id = e.recipient_id
                JOIN visits AS v ON v.id = e.visit_id
                WHERE e.visit_id = ? AND e.outcome IN ('pending', 'unknown')
                    AND e.event_kind NOT IN ({visit_lifecycle.NOTICE_KINDS})
                    AND {visit_lifecycle.may_still_send("e", "v")}
                    AND {may_receive("r")}
                ORDER BY e.created_at, e.id""",
                (visit_id,),
            )
        )

    async def retryable_event(self, event_id: str) -> Mapping[str, Any] | None:
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT e.*, r.line_subject, v.visit_date, v.state AS visit_state
                FROM outbound_events AS e
                JOIN recipients AS r ON r.id = e.recipient_id
                JOIN visits AS v ON v.id = e.visit_id
                WHERE e.id = ? AND e.outcome IN ('pending', 'unknown')
                    AND {still_addressed("e", "r")}
                    AND {visit_lifecycle.may_still_send("e", "v")}
                    AND {may_receive("r")}""",
                (event_id,),
            )
        )
        return rows[0] if rows else None

    async def commit_reminders(
        self,
        visit_id: str,
        decision: ReminderDecision,
        *,
        observed_at: datetime,
        now: datetime,
        longest_no_change_minutes: int | None = None,
    ) -> int:
        """Store one reminder decision in one atomic batch, and say how many stuck.

        The cancelled and reworded reminders (#294), the new and skipped ones, the
        cap check and the reminder memory go together, so a crash can neither
        advance the memory without its reminder (which would lose one) nor leave a
        reminder without the memory (which would repeat it). A decision that ends
        the visit ends it in the same batch, so the final message and the end go
        together too. A reminder this refuses (a removed recipient, the cap of 8,
        a kind already stored) is an answer, not an error: it is not stored and
        the rest of the decision still is. Nothing writes `superseded` any more;
        the value stays in the `outcome` CHECK and `notification_count` until
        #247's migration settles it.
        The highest called the read showed (`decision.highest_called`) is stored with it;
        a read with none leaves the stored one. Its column keeps the legacy name
        `near_last_current_number` (#391).
        `longest_no_change_minutes` only grows; None leaves it. The visit's end
        keeps it (#509).
        Returns the number of reminders stored.
        """
        created_at = iso_utc(now)
        # First, so a reminder never requested frees its place for the new ones.
        statements = [
            Statement(
                f"""UPDATE outbound_events SET outcome = 'cancelled',
                    cancel_cause = '{visit_lifecycle.READ_NO_LONGER_SUPPORTS}',
                    cancelled_at = ?
                WHERE id = ? AND visit_id = ? AND outcome IN ('pending', 'unknown')""",
                (created_at, event_id, visit_id),
            )
            for event_id in decision.cancelled
        ]
        statements.extend(
            Statement(
                # Unchanged, it counts as no write, so the send record is left be.
                """UPDATE outbound_events SET payload_json = ?
                WHERE id = ? AND visit_id = ? AND outcome = 'pending'
                    AND attempt_count = 0 AND payload_json != ?""",
                (outbox_payload(text), event_id, visit_id, outbox_payload(text)),
            )
            for event_id, text in decision.reworded
        )
        event_ids: list[str] = []
        for reminder in decision.reminders:
            event_id = str(uuid.uuid4())
            event_ids.append(event_id)
            statements.append(
                Statement(
                    f"""INSERT INTO outbound_events (
                        id, visit_id, recipient_id, event_kind, retry_key,
                        payload_json, outcome, created_at
                    ) SELECT ?, ?, ?, ?, ?, ?, ?, ?
                    WHERE EXISTS (
                        SELECT 1 FROM visits AS v
                        JOIN visit_recipients AS vr ON vr.visit_id = v.id
                        JOIN recipients AS r ON r.id = vr.recipient_id
                        WHERE v.id = ? AND v.state = 'active'
                            AND r.id = ? AND {may_receive("r")}
                    ) AND (? OR ({_REMINDER_COUNT}) < ?)
                    ON CONFLICT DO NOTHING""",
                    (
                        event_id,
                        visit_id,
                        reminder.recipient_id,
                        reminder.kind,
                        str(uuid.uuid4()),
                        outbox_payload(reminder.text),
                        "skipped" if reminder.skipped else "pending",
                        created_at,
                        visit_id,
                        reminder.recipient_id,
                        1 if reminder.skipped else 0,
                        visit_id,
                        reminder.recipient_id,
                        REMINDER_CAP,
                    ),
                )
            )
        statements.append(
            Statement(
                """UPDATE visits SET consecutive_unusable_reads = ?,
                    previous_own_status = ?,
                    checked_in_shown = ?,
                    number_seen = ?,
                    clinic_called = ?,
                    listed_absent_reads = ?,
                    near_last_current_number = COALESCE(?, near_last_current_number),
                    latest_observed_at = ?,
                    longest_no_change_minutes = COALESCE(
                        MAX(COALESCE(longest_no_change_minutes, 0), ?),
                        longest_no_change_minutes
                    )
                WHERE id = ? AND state = 'active'""",
                (
                    decision.memory.unusable_reads,
                    decision.memory.own_status,
                    int(decision.memory.checked_in_shown),
                    int(decision.memory.number_seen),
                    int(decision.memory.clinic_called),
                    decision.memory.listed_absent_reads,
                    decision.highest_called,
                    iso_utc(observed_at),
                    longest_no_change_minutes,
                    visit_id,
                ),
            )
        )
        if decision.ends_visit:
            # Last: the writes above are for a visit still active.
            # A reason with no end step here is a KeyError, never another's end.
            end_steps = {
                EndReason.CLINIC_QUIET: self.lifecycle.clinic_quiet,
                EndReason.NUMBER_LEFT_LIST: self.lifecycle.number_left_list,
            }
            statements.extend(end_steps[decision.ends_visit](visit_id, now))
        await self._store.batch(statements)
        if not event_ids:
            return 0
        # Count the reminders that actually persisted from their own ids, rather
        # than from batch change counts, whose result shape varies across the D1
        # binding and local test doubles.
        placeholders = ",".join("?" for _ in event_ids)
        persisted = await self._store.fetch_all(
            Statement(
                f"SELECT id FROM outbound_events WHERE id IN ({placeholders})",
                tuple(event_ids),
            )
        )
        return len(persisted)

    async def recover_in_flight_events(self, now: datetime) -> int:
        """After an invocation restart, fence old senders as unknown before reopening.

        A message cut short on its last try has failed instead, and raises its
        reason like any other that ran out of tries.
        """
        changes = await self._store.batch(
            (
                Statement(
                    f"""UPDATE outbound_events SET settled_at = ?,
                        outcome = CASE WHEN attempt_count >= ?
                            THEN 'failed' ELSE 'unknown' END,
                        error_code = CASE WHEN attempt_count >= ?
                            THEN '{RETRIES_EXHAUSTED}' ELSE 'invocation_restarted' END
                    WHERE outcome = 'in_flight'""",
                    (iso_utc(now), MAX_LINE_ATTEMPTS, MAX_LINE_ATTEMPTS),
                ),
                *may_not_have_delivered(
                    "e.outcome = 'failed' AND e.error_code = ? AND e.settled_at = ?",
                    (RETRIES_EXHAUSTED, iso_utc(now)),
                    now,
                ),
            )
        )
        return changes[0]

    async def begin_event_attempt(self, event_id: str, now: datetime) -> int | None:
        changes = await self._store.execute(
            Statement(
                f"""UPDATE outbound_events SET outcome = 'in_flight',
                    request_started_at = ?, first_request_at = COALESCE(first_request_at, ?),
                    attempt_count = attempt_count + 1, settled_at = NULL, error_code = NULL
                WHERE id = ? AND outcome IN ('pending', 'unknown')
                    AND attempt_count < ?
                    AND EXISTS (
                        SELECT 1 FROM visits AS v
                        JOIN recipients AS r ON r.id = outbound_events.recipient_id
                        WHERE v.id = outbound_events.visit_id
                            AND {visit_lifecycle.may_still_send("outbound_events", "v")}
                            AND {still_addressed("outbound_events", "r")}
                            AND {may_receive("r")}
                    )""",
                (iso_utc(now), iso_utc(now), event_id, MAX_LINE_ATTEMPTS),
            )
        )
        if changes != 1:
            return None
        rows = await self._store.fetch_all(
            Statement(
                "SELECT attempt_count FROM outbound_events WHERE id = ?", (event_id,)
            )
        )
        return int(rows[0]["attempt_count"]) if rows else None

    async def settle_event_attempt(
        self,
        event_id: str,
        attempt_count: int,
        outcome: str,
        now: datetime,
        error_code: str | None = None,
        *,
        newly_accepted: bool,
    ) -> bool:
        """Record one request's outcome, with what it means for attention reasons.

        One batch, so a result is never stored without its reason. A message LINE
        had already accepted on an earlier try is `accepted` but not
        `newly_accepted`: it says nothing of the month's allowance now.
        """
        if outcome not in {"accepted", "failed", "unknown"}:
            raise ValueError("invalid settled outcome")
        result = Statement(
            """UPDATE outbound_events SET outcome = ?, settled_at = ?, error_code = ?
            WHERE id = ? AND attempt_count = ? AND outcome = 'in_flight'""",
            (outcome, iso_utc(now), error_code, event_id, attempt_count),
            SEND_RESULT,
        )
        # The reason writes below apply only if the result above was stored.
        stored = """EXISTS (
            SELECT 1 FROM outbound_events
            WHERE id = ? AND attempt_count = ? AND outcome = ? AND settled_at = ?
        )"""
        values = (event_id, attempt_count, outcome, iso_utc(now))
        follow: tuple[Statement, ...] = ()
        if newly_accepted:
            follow = clear_everywhere(ClearedBy.SEND_ACCEPTED, stored, values)
        elif error_code == RETRIES_EXHAUSTED:
            follow = may_not_have_delivered(
                "e.id = ? AND e.outcome = 'failed' AND e.error_code = ?",
                (event_id, RETRIES_EXHAUSTED),
                now,
            )
        elif error_code == MONTHLY_LIMIT_REACHED:
            rows = await self._store.fetch_all(
                Statement(
                    "SELECT visit_id FROM outbound_events WHERE id = ?", (event_id,)
                )
            )
            if rows:
                visit_id = str(rows[0]["visit_id"])
                exists = visit_exists(visit_id)
                follow = raise_statements(
                    visit_id,
                    AttentionReason(LINE_MONTHLY_LIMIT),
                    Guard(f"{exists.sql} AND {stored}", (*exists.values, *values)),
                    now,
                )
        if not follow:
            return await self._store.execute(result) == 1
        changes = await self._store.batch((result, *follow))
        return changes[0] == 1

    async def abort_event_attempt(
        self,
        event_id: str,
        attempt_count: int,
        *,
        previous_outcome: str,
        previous_request_started_at: str | None,
        previous_first_request_at: str | None,
        previous_settled_at: str | None,
        previous_error_code: str | None,
    ) -> bool:
        """Roll back a prepared send when its final pre-request checks fail."""
        if previous_outcome not in {"pending", "unknown"}:
            raise ValueError("invalid previous outbox outcome")
        return (
            await self._store.execute(
                Statement(
                    """UPDATE outbound_events SET outcome = ?, request_started_at = ?,
                        first_request_at = ?, settled_at = ?, error_code = ?,
                        attempt_count = attempt_count - 1
                    WHERE id = ? AND attempt_count = ? AND outcome = 'in_flight'""",
                    (
                        previous_outcome,
                        previous_request_started_at,
                        previous_first_request_at,
                        previous_settled_at,
                        previous_error_code,
                        event_id,
                        attempt_count,
                    ),
                )
            )
            == 1
        )

    async def erase_removed_recipient_events(
        self, visit_id: str, recipient_id: str
    ) -> bool:
        rows = await self._store.fetch_all(
            Statement(
                "SELECT 1 FROM outbound_events WHERE visit_id = ? AND recipient_id = ? AND outcome = 'in_flight'",
                (visit_id, recipient_id),
            )
        )
        if rows:
            return False
        await self._store.execute(
            Statement(
                # An organizer's notices are theirs on the visit or off it.
                f"""DELETE FROM outbound_events WHERE visit_id = ? AND recipient_id = ?
                AND event_kind NOT IN ({visit_lifecycle.NOTICE_KINDS})""",
                (visit_id, recipient_id),
            )
        )
        return True

    async def delete_draft(self, visit_id: str) -> bool:
        return (
            await self._store.execute(
                Statement(
                    "DELETE FROM visits WHERE id = ? AND state = 'draft'", (visit_id,)
                )
            )
            == 1
        )

    async def create_draft(
        self,
        *,
        visit_id: str,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str | None,
        clinic_session: str,
        patient_number: int,
        now: datetime,
        doctor_code: str | None = None,
        room_code: str | None = None,
    ) -> None:
        await self._store.execute(
            Statement(
                """INSERT INTO visits (
                    id, hospital, visit_date, department_code, clinic_code,
                    clinic_session, doctor_code, room_code, patient_number,
                    state, roster_frozen, created_at, draft_expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', 0, ?, ?)""",
                (
                    visit_id,
                    hospital,
                    visit_day.isoformat(),
                    department_code,
                    clinic_code,
                    clinic_session,
                    doctor_code,
                    room_code,
                    patient_number,
                    iso_utc(now),
                    iso_utc(visit_lifecycle.draft_expiry(visit_day)),
                ),
            )
        )

    async def add_recipient(
        self,
        visit_id: str,
        recipient_id: str,
        now: datetime,
        *,
        friendship_checked_at: datetime | None = None,
    ) -> bool:
        friendship_clause = (
            "AND r.friendship_checked_at = ?"
            if friendship_checked_at is not None
            else ""
        )
        values: tuple[Any, ...] = (
            (
                visit_id,
                iso_utc(now),
                visit_id,
                recipient_id,
                iso_utc(friendship_checked_at),
            )
            if friendship_checked_at is not None
            else (visit_id, iso_utc(now), visit_id, recipient_id)
        )
        changes = await self._store.execute(
            Statement(
                f"""INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)
                SELECT ?, r.id, ? FROM recipients AS r
                JOIN visits AS v ON v.id = ?
                WHERE r.id = ? AND {may_receive("r")}
                    {friendship_clause}
                    AND v.state = 'draft' AND v.roster_frozen = 0""",
                values,
            )
        )
        return changes == 1

    async def update_clinic_code(self, visit_id: str, clinic_code: str) -> bool:
        """Rewrite a draft's clinic_code when pre-flight resolves to a new value.

        Used by the Start-time resolve step when a schedule-sourced draft's
        visit_date reaches today: store the matched card's canonical clinic
        code for the visit projection. Visit-day matching itself uses room and
        doctor, so scheduled reads do not depend on this update.
        """
        try:
            changes = await self._store.execute(
                Statement(
                    """UPDATE visits SET clinic_code = ?, version = version + 1
                    WHERE id = ? AND state = 'draft'""",
                    (clinic_code, visit_id),
                )
            )
        except Exception:
            visit = await self.get_visit(visit_id)
            assert visit is not None
            await self._refuse_duplicate(
                visit_id,
                hospital=str(visit["hospital"]),
                visit_day=date.fromisoformat(str(visit["visit_date"])),
                department_code=str(visit["department_code"]),
                clinic_code=clinic_code,
                clinic_session=str(visit["clinic_session"]),
                patient_number=int(visit["patient_number"]),
            )
            raise
        return changes == 1

    async def correct_clinic(
        self,
        *,
        visit_id: str,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str | None,
        clinic_session: str,
        patient_number: int,
        doctor_code: str | None,
        room_code: str | None,
    ) -> bool:
        """Change a draft's setup in one write with the reasons it makes stale.

        The reasons speak of one clinic: they go when the hospital, date,
        department, clinic or session changes, and stay when only the patient
        number does (captain, 2026-12-08).
        """
        clinic = (
            hospital,
            visit_day.isoformat(),
            department_code,
            clinic_code,
            clinic_session,
        )
        stale = reasons_cleared_by(ClearedBy.SETUP_CHANGE)
        placeholders = ",".join("?" for _ in stale)
        statements = (
            # First, while the row still holds the clinic the reasons are about.
            Statement(
                f"""DELETE FROM visit_attention_reasons
                    WHERE visit_id = ? AND reason IN ({placeholders})
                    AND EXISTS (
                        SELECT 1 FROM visits WHERE id = ? AND state = 'draft'
                        AND NOT (hospital IS ? AND visit_date IS ?
                            AND department_code IS ? AND clinic_code IS ?
                            AND clinic_session IS ?)
                    )""",
                (visit_id, *stale, visit_id, *clinic),
            ),
            Statement(
                """UPDATE visits SET hospital = ?, visit_date = ?, department_code = ?,
                        clinic_code = ?, clinic_session = ?, patient_number = ?,
                        doctor_code = ?, room_code = ?, draft_expires_at = ?,
                        version = version + 1
                    WHERE id = ? AND state = 'draft'""",
                (
                    *clinic,
                    patient_number,
                    doctor_code,
                    room_code,
                    iso_utc(visit_lifecycle.draft_expiry(visit_day)),
                    visit_id,
                ),
            ),
        )
        try:
            _, corrected = await self._store.batch(statements)
        except Exception:
            await self._refuse_duplicate(
                visit_id,
                hospital=hospital,
                visit_day=visit_day,
                department_code=department_code,
                clinic_code=clinic_code,
                clinic_session=clinic_session,
                patient_number=patient_number,
            )
            raise
        return corrected == 1

    async def _refuse_duplicate(
        self,
        visit_id: str,
        *,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str | None,
        clinic_session: str,
        patient_number: int,
    ) -> None:
        """Raise `DuplicateVisit` when another open visit holds this key.

        Called after a write failed, so the database's own indexes decide and no
        check can race them. The two branches mirror those two indexes: a chosen
        clinic compares by its code, one to be chosen by its department.
        """
        if clinic_code is None:
            column, value = "clinic_code IS NULL AND department_code", department_code
        else:
            column, value = "clinic_code", clinic_code
        open_states = visit_lifecycle.sql_states(visit_lifecycle.OPEN_STATES)
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT id FROM visits WHERE id != ? AND state IN {open_states}
                AND hospital = ? AND visit_date = ? AND clinic_session = ?
                AND patient_number = ? AND {column} = ?""",
                (
                    visit_id,
                    hospital,
                    visit_day.isoformat(),
                    clinic_session,
                    patient_number,
                    value,
                ),
            )
        )
        if rows:
            raise DuplicateVisit(str(rows[0]["id"]))

    async def visits_due_for_recheck(self, today: date) -> list[Mapping[str, Any]]:
        """Drafts and running visits the daily recheck still has to check.

        Those dated after today and not checked today, and a draft whose clinic
        is to be chosen on its visit day too (#150): that day's list of cards is
        what it can be picked from. A running visit dated today is listed until
        its visit-day check answers (#484), whatever was marked earlier.

        No day count bounds the query: each hospital's reader answers whether
        a day is published yet.
        """
        today_iso = today.isoformat()
        rechecked = visit_lifecycle.sql_states(_RECHECKED_STATES)
        return await self._store.fetch_all(
            Statement(
                f"""SELECT id, hospital, visit_date, department_code, clinic_code,
                    clinic_session, doctor_code, room_code, state, last_started_at
                FROM visits
                WHERE state IN {rechecked}
                    AND (((visit_date > ?
                            OR (visit_date = ? AND clinic_code IS NULL))
                        AND (preflight_last_checked_date IS NULL
                            OR preflight_last_checked_date != ?))
                        OR (state = '{visit_lifecycle.ACTIVE}' AND visit_date = ?
                            AND visit_day_checked = 0))
                ORDER BY hospital, department_code, visit_date, id""",
                (today_iso, today_iso, today_iso, today_iso),
            )
        )

    async def mark_visit_day_checked(self, visit_id: str) -> None:
        """Record that a running visit's visit-day check answered (#484)."""
        await self._store.execute(
            Statement(
                f"""UPDATE visits SET visit_day_checked = 1
                WHERE id = ? AND state = '{visit_lifecycle.ACTIVE}'""",
                (visit_id,),
                OUTSIDE_SEND_RECORD,
            )
        )

    async def mark_preflight_checked(self, visit_id: str, today: date) -> bool:
        """Record that the daily recheck checked this visit for today Taipei."""
        rechecked = visit_lifecycle.sql_states(_RECHECKED_STATES)
        return (
            await self._store.execute(
                Statement(
                    f"""UPDATE visits SET preflight_last_checked_date = ?
                    WHERE id = ? AND state IN {rechecked}""",
                    (today.isoformat(), visit_id),
                    OUTSIDE_SEND_RECORD,
                )
            )
            == 1
        )
