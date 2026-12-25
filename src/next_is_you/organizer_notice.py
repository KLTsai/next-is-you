"""Whether to tell the organizers about a visit's problem (GLOSSARY.md).

Apart from `reminder_decision`: the two share only the outbox. An organizer
notice is about one needs-attention reason on one visit, goes to every organizer
whose own recipient record can be sent to, whether or not they are one of the
visit's recipients, and does not count toward the reminder cap. It is queued
once per visit, reason and organizer for the visit's whole life: a stored one,
whatever became of it, is never queued again.

A send interruption stops the tick before it gets here, so nothing is queued
during one, and a reason still present is found again after resume.
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from next_is_you.hospital_registry import clinic_name_parts
from next_is_you.recipient_lifecycle import may_receive
from next_is_you.refusal_catalog import (
    ATTENTION_RULES,
    CLINIC_TO_BE_CHOSEN,
    CONFIRMED_MISMATCHES,
    ConfirmedMismatch,
    ReasonClass,
)
from next_is_you.storage import (
    LINE_RETRY_WINDOW,
    TAIPEI,
    SqlStore,
    Statement,
    iso_utc,
    outbox_payload,
)
from next_is_you.visit_lifecycle import (
    ACTIVE,
    DRAFT,
    NOTICE_KINDS,
    READ_NO_LONGER_SUPPORTS,
    visit_cutoff,
)

FIRST_NOTICE = "first_notice"
# A first notice found between these Taipei times waits for the second.
QUIET_FROM = time(22)
QUIET_UNTIL = time(7, 30)
# The reasons the visit-day reads find. What they find on the visit day is sent
# at once, quiet hours or not. A clinic to be chosen is not one (#526).
_VISIT_DAY_READ_REASONS = CONFIRMED_MISMATCHES
# A tick's requests are bounded, each costing about ten D1 queries: notices
# alone make at most the first number, and beside reminders, which never wait,
# they bring the tick to at most the second. The rest go on a later tick.
_REQUESTS_OF_NOTICES_ALONE = 3
_REQUESTS_BESIDE_REMINDERS = 2
# The widest line of a notice but its URL, in full-width characters.
LINE_WIDTH = 13

# Each sent reason's page text. A cancelled clinic's carries what to do, in the
# words of the captain's format (#152, 2026-11-27).
_REASON_TEXTS: Mapping[str, str] = {
    ConfirmedMismatch.NOT_SCHEDULED: "院方門診表上，這天沒有這位醫師的此診",
    ConfirmedMismatch.CANCELLED: "院方公告此診停診，請改約其他日期。",
    ConfirmedMismatch.MOVED: "這位醫師這天改到",
    CLINIC_TO_BE_CHOSEN: "門診表已公布，請選擇醫師",
}
_WEEKDAYS = "一二三四五六日"
_SESSIONS = {"morning": "上午", "afternoon": "下午", "evening": "夜間"}
# As the organizer's page names the session a doctor moved to.
_PAGE_SESSIONS = {"morning": "早診", "afternoon": "午診", "evening": "晚診"}


@dataclass(frozen=True, slots=True)
class NoticeSettings:
    """What this environment's configuration says about organizer notices."""

    # The LINE IDs on the organizer list.
    organizers: frozenset[str] = frozenset()
    # The organizer page, or None when the environment has no valid address.
    setup_url: str | None = None


@dataclass(frozen=True, slots=True)
class QueuedNotices:
    created: int
    # The notices to request now, the retries included.
    event_ids: tuple[str, ...]


def still_addressed(event: str, recipient: str) -> str:
    """SQL: whether the message `event` is still meant for `recipient`.

    A notice is meant for an organizer while the visit carries its reason,
    anything else for a recipient of the visit.
    """
    return f"""(CASE WHEN {event}.event_kind IN ({NOTICE_KINDS})
        THEN {recipient}.is_organizer = 1 AND EXISTS (
            SELECT 1 FROM visit_attention_reasons AS carried
            WHERE carried.visit_id = {event}.visit_id
                AND carried.reason = {event}.attention_reason
        )
        ELSE EXISTS (
            SELECT 1 FROM visit_recipients AS chosen
            WHERE chosen.visit_id = {event}.visit_id
                AND chosen.recipient_id = {event}.recipient_id
        ) END)"""


def notice_text(
    reason: str,
    detail: Mapping[str, Any] | None,
    visit: Mapping[str, Any],
    setup_url: str | None,
) -> str:
    """A first notice, in the captain's format. It names no recipient."""
    day = date.fromisoformat(str(visit["visit_date"]))
    place, room = clinic_name_parts(
        str(visit["hospital"]),
        str(visit["department_code"]),
        None if visit["clinic_code"] is None else str(visit["clinic_code"]),
    )
    session = _SESSIONS[str(visit["clinic_session"])]
    lines = [
        f"🩺 需要處理｜{day.month}/{day.day}（{_WEEKDAYS[day.weekday()]}）",
        *_wrapped(
            (
                place,
                session if room is None else f"{session} {room}",
                f"{visit['patient_number']} 號",
            ),
            "・",
        ),
        *_reason_lines(reason, detail),
    ]
    if setup_url is not None:
        lines.append(setup_url)
    return "\n".join(lines)


def _reason_lines(reason: str, detail: Mapping[str, Any] | None) -> list[str]:
    """The reason's page text, broken at full-width commas."""
    text = _REASON_TEXTS[reason]
    if reason == ConfirmedMismatch.MOVED:
        assert detail is not None  # raised only with the place it names
        room = str(detail["room"]).removesuffix("診").strip()
        return _wrapped(
            (text, f"{_PAGE_SESSIONS[str(detail['session'])]} {room} 診"), ""
        )
    *clauses, last = text.split("，")
    return [*(f"{clause}，" for clause in clauses), last]


def _wrapped(parts: Sequence[str], joiner: str) -> list[str]:
    """`parts` joined into as few lines of `LINE_WIDTH` as keep each part whole."""
    lines = [parts[0]]
    for part in parts[1:]:
        joined = f"{lines[-1]}{joiner}{part}"
        if line_width(joined) <= LINE_WIDTH:
            lines[-1] = joined
        else:
            lines.append(part)
    return lines


def line_width(line: str) -> float:
    """A line's width in full-width characters, a half-width one counting half."""
    return sum(
        1 if unicodedata.east_asian_width(char) in "WF" else 0.5 for char in line
    )


def _quiet(now: datetime) -> bool:
    local = now.astimezone(TAIPEI).time()
    return local >= QUIET_FROM or local < QUIET_UNTIL


def _held(reason: Mapping[str, Any], now: datetime) -> bool:
    """Whether quiet hours keep a notice about `reason` waiting at `now`."""
    if not _quiet(now):
        return False
    if str(reason["reason"]) not in _VISIT_DAY_READ_REASONS:
        return True
    found = datetime.fromisoformat(str(reason["found_at"]))
    visit_day = str(reason["visit_date"])
    return not (
        found.astimezone(TAIPEI).date().isoformat()
        == now.astimezone(TAIPEI).date().isoformat()
        == visit_day
    )


class OrganizerNotices:
    def __init__(self, store: SqlStore) -> None:
        self._store = store

    async def queue(
        self,
        now: datetime,
        settings: NoticeSettings,
        *,
        monthly_limit: bool,
        other_requests: int = 0,
    ) -> QueuedNotices:
        """Store what is due, cancel what no longer holds, say what to request.

        A queued notice whose reason the visit no longer carries, because a read
        cleared it or the organizer corrected the setup, is cancelled (#294).
        While LINE's monthly limit is used up no notice is created.
        `other_requests` is how many reminders this tick requests.
        """
        reasons, organizers, stored = await self._store.fetch_batch(
            (
                Statement(
                    """SELECT a.visit_id, a.reason, a.detail, a.found_at, v.state,
                        v.hospital, v.visit_date, v.department_code, v.clinic_code,
                        v.clinic_session, v.patient_number
                    FROM visit_attention_reasons AS a
                    JOIN visits AS v ON v.id = a.visit_id
                    ORDER BY a.found_at, a.visit_id, a.reason"""
                ),
                Statement(
                    f"""SELECT id, line_subject FROM recipients
                    WHERE is_organizer = 1 AND {may_receive()} ORDER BY id"""
                ),
                Statement(
                    f"""SELECT id, visit_id, recipient_id, event_kind,
                        attention_reason, outcome, attempt_count, payload_json,
                        created_at, first_request_at
                    FROM outbound_events WHERE event_kind IN ({NOTICE_KINDS})"""
                ),
            )
        )
        organizer_ids = [
            str(row["id"])
            for row in organizers
            if str(row["line_subject"]) in settings.organizers
        ]
        unsent = [row for row in stored if row["outcome"] in ("pending", "unknown")]
        carried = {(str(row["visit_id"]), str(row["reason"])) for row in reasons}
        cancelled_at = iso_utc(now)
        statements = [
            Statement(
                f"""UPDATE outbound_events SET outcome = 'cancelled',
                    cancel_cause = '{READ_NO_LONGER_SUPPORTS}', cancelled_at = ?
                WHERE id = ? AND outcome IN ('pending', 'unknown')""",
                (cancelled_at, row["id"]),
            )
            for row in unsent
            if (str(row["visit_id"]), str(row["attention_reason"])) not in carried
        ]
        known = {
            (
                str(row["visit_id"]),
                str(row["attention_reason"]),
                str(row["recipient_id"]),
            )
            for row in stored
            if row["event_kind"] == FIRST_NOTICE
        }
        # (tries so far, when queued, id), so a new notice goes before a retry.
        due: list[tuple[int, str, str]] = []
        created = 0
        for reason in reasons:
            visit_id, code = str(reason["visit_id"]), str(reason["reason"])
            if not _may_be_told(reason, now):
                continue
            detail = reason["detail"]
            payload = outbox_payload(
                notice_text(
                    code,
                    None if detail is None else json.loads(str(detail)),
                    reason,
                    settings.setup_url,
                )
            )
            held = _held(reason, now)
            for row in unsent:
                if (str(row["visit_id"]), str(row["attention_reason"])) != (
                    visit_id,
                    code,
                ) or str(row["recipient_id"]) not in organizer_ids:
                    continue
                # A request already made may have arrived: it is retried as it
                # was, whatever the hour.
                if row["attempt_count"] == 0:
                    if held:
                        continue
                    if row["payload_json"] != payload:
                        statements.append(
                            Statement(
                                """UPDATE outbound_events SET payload_json = ?
                                WHERE id = ? AND outcome = 'pending'
                                    AND attempt_count = 0""",
                                (payload, row["id"]),
                            )
                        )
                first = row["first_request_at"]
                if first is None or now < (
                    datetime.fromisoformat(str(first)) + LINE_RETRY_WINDOW
                ):
                    due.append(
                        (int(row["attempt_count"]), row["created_at"], str(row["id"]))
                    )
            if held or monthly_limit:
                continue
            for recipient_id in organizer_ids:
                if (visit_id, code, recipient_id) in known:
                    continue
                event_id = str(uuid.uuid4())
                statements.append(
                    Statement(
                        f"""INSERT INTO outbound_events (
                            id, visit_id, recipient_id, event_kind,
                            attention_reason, retry_key, payload_json, outcome,
                            created_at
                        ) VALUES (?, ?, ?, '{FIRST_NOTICE}', ?, ?, ?, 'pending', ?)
                        ON CONFLICT DO NOTHING""",
                        (
                            event_id,
                            visit_id,
                            recipient_id,
                            code,
                            str(uuid.uuid4()),
                            payload,
                            iso_utc(now),
                        ),
                    )
                )
                due.append((0, iso_utc(now), event_id))
                created += 1
        if statements:
            await self._store.batch(statements)
        room = (
            max(0, _REQUESTS_BESIDE_REMINDERS - other_requests)
            if other_requests
            else _REQUESTS_OF_NOTICES_ALONE
        )
        return QueuedNotices(created, tuple(item[2] for item in sorted(due)[:room]))

    async def was_accepted(self, visit_id: str, reason: str) -> bool:
        """Whether LINE accepted any organizer's notice for this visit and reason.

        Accepted is not read: it says the organizers were told, no more.
        """
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT 1 FROM outbound_events
                WHERE visit_id = ? AND attention_reason = ?
                    AND event_kind IN ({NOTICE_KINDS}) AND outcome = 'accepted'
                LIMIT 1""",
                (visit_id, reason),
            )
        )
        return bool(rows)


def _may_be_told(reason: Mapping[str, Any], now: datetime) -> bool:
    """Whether this reason is one a notice is about, on a visit that still is."""
    rule = ATTENTION_RULES.get(str(reason["reason"]))
    return (
        rule is not None
        and rule.reason_class is not ReasonClass.DELIVERY_PROBLEM
        and reason["state"] in (DRAFT, ACTIVE)
        and now < visit_cutoff(date.fromisoformat(str(reason["visit_date"])))
    )
