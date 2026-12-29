"""Whether to tell the organizers about a visit's problem (GLOSSARY.md).

Apart from `reminder_decision`: the two share only the outbox and the names of
its message kinds. An organizer
notice is about one needs-attention reason on one visit, goes to every organizer
whose own recipient record can be sent to, whether or not they are one of the
visit's recipients, and does not count toward the reminder cap. It is queued
once per visit, reason and organizer for the visit's whole life: a stored one,
whatever became of it, is never queued again.

A final notice follows for a reason still there shortly before the visit: at
20:00 on the eve or 60 minutes before the session's published start (see
`_final_due`). What LINE has left of the month's messages limits both
(`_allowed`).

A send interruption stops the tick before it gets here, so nothing is queued
during one, and a reason still present is found again after resume.
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from next_is_you.domain import SESSION_NAMES, ClinicScope, ClinicSession
from next_is_you.hospital_registry import clinic_name_parts, published_start_of
from next_is_you.recipient_lifecycle import may_receive
from next_is_you.refusal_catalog import (
    ACKNOWLEDGED,
    ATTENTION_RULES,
    CARD_MISSING,
    CARDS_AMBIGUOUS,
    CLINIC_TO_BE_CHOSEN,
    CONFIRMED_MISMATCHES,
    ConfirmedMismatch,
    SUBSTITUTE_DOCTOR,
    ReasonClass,
    reasons_of,
)
from next_is_you.reminder_decision import FINAL_NOTICE, FIRST_NOTICE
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

_HEADINGS = {FIRST_NOTICE: "🩺 需要處理", FINAL_NOTICE: "⏳ 還沒處理"}
# The final notice's time on the eve of the visit day, and ahead of the
# session's published start on the day.
_EVE_AT = time(20)
_BEFORE_START = timedelta(minutes=60)
# A first notice sent closer to the final time than this leaves no final notice.
_LEAST_GAP = timedelta(hours=2)
# A first notice found between these Taipei times waits for the second.
QUIET_FROM = time(22)
QUIET_UNTIL = time(7, 30)
# The reasons the visit-day reads find. What they find on the visit day is sent
# at once, quiet hours or not. A clinic to be chosen is not one (#526).
_VISIT_DAY_READ_REASONS = CONFIRMED_MISMATCHES | set(
    reasons_of(ReasonClass.UNCONFIRMED)
)
# The reasons an organizer has to act on, the only ones with a final notice. A
# card problem is found no earlier than the final notice's time on the day, so
# by `_final_due` it gets the first notice only.
_ACTION_REASONS = CONFIRMED_MISMATCHES | {
    CLINIC_TO_BE_CHOSEN,
    CARD_MISSING,
    CARDS_AMBIGUOUS,
}
# A tick's requests are bounded, each costing about ten D1 queries: notices
# alone make at most the first number, and beside reminders, which never wait,
# they bring the tick to at most the second. The rest go on a later tick.
_REQUESTS_OF_NOTICES_ALONE = 3
_REQUESTS_BESIDE_REMINDERS = 2
# With fewer of the month's messages left, a first notice stays on the page only.
_FIRST_NOTICE_NEEDS = 30
# The widest line of a notice but its URL, in full-width characters.
LINE_WIDTH = 13

# Each sent reason's page text. A cancelled clinic's carries what to do, in the
# words of the captain's format (#152, 2026-11-27).
_REASON_TEXTS: Mapping[str, str] = {
    ConfirmedMismatch.NOT_SCHEDULED: "院方門診表上，這天沒有這位醫師的此診",
    ConfirmedMismatch.CANCELLED: "院方公告此診停診，請改約其他日期。",
    ConfirmedMismatch.MOVED: "這位醫師這天改到",
    CLINIC_TO_BE_CHOSEN: "門診表已公布，請選擇醫師",
    CARD_MISSING: "今天院方名單上找不到此診，請向診間確認",
    CARDS_AMBIGUOUS: "今天有多個門診符合，系統不猜，不會發進度通知",
    SUBSTITUTE_DOCTOR: "今天由其他醫師代診，追蹤照常，請確認是否仍要前往",
}
_WEEKDAYS = "一二三四五六日"
# The visit line's session, in the words of the captain's format.
_SESSIONS = {"morning": "上午", "afternoon": "下午", "evening": "夜間"}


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


@dataclass(frozen=True, slots=True, order=True)
class _Request:
    """A stored notice to request. Sorting puts requests in their order."""

    # A final notice has a deadline, so it goes first; then a new notice goes
    # before a retry.
    behind_final: bool
    attempt_count: int
    created_at: str
    event_id: str


@dataclass(frozen=True, slots=True)
class _Candidate:
    """A notice that may be created, before what LINE has left is known."""

    visit_id: str
    code: str
    recipient_id: str
    # `payload_json` by notice kind.
    payloads: Mapping[str, str]
    # What to create with messages enough for a first notice, and short of them.
    kind_if_enough: str | None
    kind_if_short: str | None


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
                AND carried.detail IS NOT '{ACKNOWLEDGED}'
        )
        ELSE EXISTS (
            SELECT 1 FROM visit_recipients AS chosen
            WHERE chosen.visit_id = {event}.visit_id
                AND chosen.recipient_id = {event}.recipient_id
        ) END)"""


def notice_text(
    code: str,
    detail: Mapping[str, Any] | None,
    visit: Mapping[str, Any],
    setup_url: str | None,
    kind: str = FIRST_NOTICE,
) -> str:
    """A first or final notice, in the captain's format. It names no recipient."""
    day = date.fromisoformat(str(visit["visit_date"]))
    place, room = clinic_name_parts(
        str(visit["hospital"]),
        str(visit["department_code"]),
        None if visit["clinic_code"] is None else str(visit["clinic_code"]),
    )
    session = _SESSIONS[str(visit["clinic_session"])]
    lines = [
        f"{_HEADINGS[kind]}｜{day.month}/{day.day}（{_WEEKDAYS[day.weekday()]}）",
        *_wrapped(
            (
                place,
                session if room is None else f"{session} {room}",
                f"{visit['patient_number']} 號",
            ),
            "・",
        ),
        *_reason_lines(code, detail),
    ]
    if setup_url is not None:
        lines.append(setup_url)
    return "\n".join(lines)


def _reason_lines(code: str, detail: Mapping[str, Any] | None) -> list[str]:
    """The reason's page text, broken at full-width commas."""
    text = _REASON_TEXTS[code]
    if code == ConfirmedMismatch.MOVED:
        assert detail is not None  # raised only with the place it names
        moved_to = str(detail["room"]).removesuffix("診").strip()
        return _wrapped(
            (
                text,
                f"{SESSION_NAMES[ClinicSession(str(detail['session']))]} {moved_to} 診",
            ),
            "",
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


def _held(marked: Mapping[str, Any], now: datetime) -> bool:
    """Whether quiet hours keep a notice about this reason waiting at `now`."""
    if not _quiet(now):
        return False
    if str(marked["reason"]) not in _VISIT_DAY_READ_REASONS:
        return True
    found = datetime.fromisoformat(str(marked["found_at"]))
    visit_day = str(marked["visit_date"])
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
        remaining_messages: Callable[[], Awaitable[float | None]],
        other_requests: int = 0,
    ) -> QueuedNotices:
        """Store what is due, cancel what no longer holds, say what to request.

        A queued notice whose reason the visit no longer carries, because a read
        cleared it or the organizer corrected the setup, is cancelled (#294).
        While LINE's monthly limit is used up no notice is created. What is left
        of the month's messages is read only when a notice may be created, and
        once: see `_allowed`.
        `other_requests` is how many reminders this tick requests.
        """
        marked_visits, organizers, stored = await self._read()
        organizer_ids = [
            str(row["id"])
            for row in organizers
            if str(row["line_subject"]) in settings.organizers
        ]
        unsent = [row for row in stored if row["outcome"] in ("pending", "unknown")]
        statements = _cancellations(marked_visits, unsent, now)
        known = {
            (
                str(row["visit_id"]),
                str(row["attention_reason"]),
                str(row["recipient_id"]),
                str(row["event_kind"]),
            ): row
            for row in stored
        }
        requests: list[_Request] = []
        candidates: list[_Candidate] = []
        for marked in marked_visits:
            if not _may_be_told(marked, now):
                continue
            payloads = _payloads(marked, settings.setup_url)
            rewrites, retries = _retries(marked, unsent, organizer_ids, payloads, now)
            statements.extend(rewrites)
            requests.extend(retries)
            if not monthly_limit:
                candidates.extend(
                    _candidates(marked, organizer_ids, known, payloads, now)
                )
        created: list[_Request] = []
        if candidates:
            inserts, created = _creations(candidates, await remaining_messages(), now)
            statements.extend(inserts)
            requests.extend(created)
        if statements:
            await self._store.batch(statements)
        in_order = sorted(requests)[: _request_limit(other_requests)]
        return QueuedNotices(
            len(created), tuple(request.event_id for request in in_order)
        )

    async def _read(self) -> list[list[Mapping[str, Any]]]:
        """Each reason on its visit, the reachable organizers, the stored notices."""
        return await self._store.fetch_batch(
            (
                Statement(
                    """SELECT a.visit_id, a.reason, a.detail, a.found_at, v.state,
                        v.hospital, v.visit_date, v.department_code, v.clinic_code,
                        v.clinic_session, v.patient_number
                    FROM visit_attention_reasons AS a
                    JOIN visits AS v ON v.id = a.visit_id
                    WHERE a.detail IS NOT ?
                    ORDER BY a.found_at, a.visit_id, a.reason""",
                    (ACKNOWLEDGED,),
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

    async def was_accepted(self, visit_id: str, code: str) -> bool:
        """Whether LINE accepted any organizer's notice for this visit and reason.

        Accepted is not read: it says the organizers were told, no more.
        """
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT 1 FROM outbound_events
                WHERE visit_id = ? AND attention_reason = ?
                    AND event_kind IN ({NOTICE_KINDS}) AND outcome = 'accepted'
                LIMIT 1""",
                (visit_id, code),
            )
        )
        return bool(rows)


def _cancellations(
    marked_visits: Sequence[Mapping[str, Any]],
    unsent: Sequence[Mapping[str, Any]],
    now: datetime,
) -> list[Statement]:
    """Cancel the unsent notices whose reason their visit no longer carries."""
    carried = {(str(row["visit_id"]), str(row["reason"])) for row in marked_visits}
    return [
        Statement(
            f"""UPDATE outbound_events SET outcome = 'cancelled',
                cancel_cause = '{READ_NO_LONGER_SUPPORTS}', cancelled_at = ?
            WHERE id = ? AND outcome IN ('pending', 'unknown')""",
            (iso_utc(now), row["id"]),
        )
        for row in unsent
        if (str(row["visit_id"]), str(row["attention_reason"])) not in carried
    ]


def _payloads(marked: Mapping[str, Any], setup_url: str | None) -> dict[str, str]:
    """The `payload_json` of each notice about this reason, by notice kind."""
    detail = marked["detail"]
    return {
        kind: outbox_payload(
            notice_text(
                str(marked["reason"]),
                None if detail is None else json.loads(str(detail)),
                marked,
                setup_url,
                kind,
            )
        )
        for kind in _HEADINGS
    }


def _retries(
    marked: Mapping[str, Any],
    unsent: Sequence[Mapping[str, Any]],
    organizer_ids: Sequence[str],
    payloads: Mapping[str, str],
    now: datetime,
) -> tuple[list[Statement], list[_Request]]:
    """The stored notices about this reason to request again, or for the first
    time, and the rewrites of those never requested.
    """
    rewrites: list[Statement] = []
    requests: list[_Request] = []
    held = _held(marked, now)
    about = (str(marked["visit_id"]), str(marked["reason"]))
    for row in unsent:
        if (str(row["visit_id"]), str(row["attention_reason"])) != about or str(
            row["recipient_id"]
        ) not in organizer_ids:
            continue
        kind = str(row["event_kind"])
        # A request already made may have arrived: it is retried as it was,
        # whatever the hour.
        if row["attempt_count"] == 0:
            # Quiet hours hold a first notice only. A final notice never
            # requested is left unsent once the session has started.
            if held if kind == FIRST_NOTICE else _started(marked, now):
                continue
            if row["payload_json"] != payloads[kind]:
                rewrites.append(
                    Statement(
                        """UPDATE outbound_events SET payload_json = ?
                        WHERE id = ? AND outcome = 'pending'
                            AND attempt_count = 0""",
                        (payloads[kind], row["id"]),
                    )
                )
        first = row["first_request_at"]
        if first is None or now < (
            datetime.fromisoformat(str(first)) + LINE_RETRY_WINDOW
        ):
            requests.append(
                _Request(
                    kind != FINAL_NOTICE,
                    int(row["attempt_count"]),
                    str(row["created_at"]),
                    str(row["id"]),
                )
            )
    return rewrites, requests


def _candidates(
    marked: Mapping[str, Any],
    organizer_ids: Sequence[str],
    known: Mapping[tuple[str, str, str, str], Mapping[str, Any]],
    payloads: Mapping[str, str],
    now: datetime,
) -> list[_Candidate]:
    """The notices about this reason that may be created now."""
    visit_id, code = str(marked["visit_id"]), str(marked["reason"])
    held = _held(marked, now)
    candidates: list[_Candidate] = []
    for recipient_id in organizer_ids:
        key = (visit_id, code, recipient_id)
        if (*key, FINAL_NOTICE) in known:
            continue
        first = known.get((*key, FIRST_NOTICE))
        went_out = None if first is None else _went_out(first, now)
        told = _told_from(marked) if went_out is None else went_out
        final = (
            FINAL_NOTICE
            if _final_due(marked, told, went_out is not None, now)
            else None
        )
        if first is None:
            # Short of messages, the page has told the reason and only the final
            # notice goes. It goes too when quiet hours hold the first one: they
            # do not move a final notice.
            kind_if_enough = final if held else FIRST_NOTICE
        else:
            kind_if_enough = final
        if kind_if_enough or final:
            candidates.append(
                _Candidate(*key, payloads, kind_if_enough, kind_if_short=final)
            )
    return candidates


def _creations(
    candidates: Sequence[_Candidate], remaining: float | None, now: datetime
) -> tuple[list[Statement], list[_Request]]:
    """Store the candidates that LINE's remaining messages allow."""
    inserts: list[Statement] = []
    requests: list[_Request] = []
    for candidate in candidates:
        kind = _allowed(candidate, remaining)
        if kind is None:
            continue
        event_id = str(uuid.uuid4())
        inserts.append(
            Statement(
                """INSERT INTO outbound_events (
                    id, visit_id, recipient_id, event_kind,
                    attention_reason, retry_key, payload_json, outcome,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                ON CONFLICT DO NOTHING""",
                (
                    event_id,
                    candidate.visit_id,
                    candidate.recipient_id,
                    kind,
                    candidate.code,
                    str(uuid.uuid4()),
                    candidate.payloads[kind],
                    iso_utc(now),
                ),
            )
        )
        requests.append(_Request(kind != FINAL_NOTICE, 0, iso_utc(now), event_id))
    return inserts, requests


def _request_limit(other_requests: int) -> int:
    """How many notices a tick requests beside `other_requests` reminders."""
    if not other_requests:
        return _REQUESTS_OF_NOTICES_ALONE
    return max(0, _REQUESTS_BESIDE_REMINDERS - other_requests)


def _session_start(marked: Mapping[str, Any]) -> datetime | None:
    """The visit's published start, None for a hospital that publishes none."""
    clinic_code = marked["clinic_code"]
    return published_start_of(
        ClinicScope(
            str(marked["hospital"]),
            date.fromisoformat(str(marked["visit_date"])),
            str(marked["department_code"]),
            "" if clinic_code is None else str(clinic_code),
            ClinicSession(str(marked["clinic_session"])),
        )
    )


def _started(marked: Mapping[str, Any], now: datetime) -> bool:
    start = _session_start(marked)
    return start is not None and now >= start


def _went_out(first: Mapping[str, Any], now: datetime) -> datetime | None:
    """When a stored first notice went out; None if it never did and never will.

    One still waiting goes out no earlier than now.
    """
    if first["first_request_at"] is not None:
        return datetime.fromisoformat(str(first["first_request_at"]))
    return now if first["outcome"] == "pending" else None


def _told_from(marked: Mapping[str, Any]) -> datetime:
    """When a reason no first notice went out for could first have been told."""
    found = datetime.fromisoformat(str(marked["found_at"]))
    if not _held(marked, found):
        return found
    local = found.astimezone(TAIPEI)
    day = local.date()
    if local.time() >= QUIET_FROM:
        day += timedelta(days=1)
    return datetime.combine(day, QUIET_UNTIL, tzinfo=TAIPEI)


def _final_due(
    marked: Mapping[str, Any], told: datetime, sent: bool, now: datetime
) -> bool:
    """Whether the final notice is due for a reason first told at `told`.

    Its time is the first of the eve's and the day's still ahead then. A first
    notice `sent` too close to it leaves no final notice: the later time does
    not stand in. After the session has started there is nothing left to act on.
    """
    start = _session_start(marked)
    if str(marked["reason"]) not in _ACTION_REASONS or start is None or now >= start:
        return False
    day = date.fromisoformat(str(marked["visit_date"]))
    eve = datetime.combine(day - timedelta(days=1), _EVE_AT, tzinfo=TAIPEI)
    for final_at in (eve, start - _BEFORE_START):
        if told < final_at:
            return now >= final_at and (not sent or final_at - told >= _LEAST_GAP)
    return False


def _allowed(candidate: _Candidate, remaining: float | None) -> str | None:
    """The kind LINE's remaining messages allow, `remaining` None if unread."""
    if remaining is not None and remaining <= 0:
        return None
    if remaining is None or remaining < _FIRST_NOTICE_NEEDS:
        return candidate.kind_if_short
    return candidate.kind_if_enough


def _may_be_told(marked: Mapping[str, Any], now: datetime) -> bool:
    """Whether this reason is one a notice is about, on a visit that still is."""
    rule = ATTENTION_RULES.get(str(marked["reason"]))
    return (
        rule is not None
        and rule.reason_class is not ReasonClass.DELIVERY_PROBLEM
        and marked["state"] in (DRAFT, ACTIVE)
        and now < visit_cutoff(date.fromisoformat(str(marked["visit_date"])))
    )
