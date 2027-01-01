"""The visit lifecycle: a visit's states and its transitions between them.

Every state a visit can be in, and every set of states an action accepts, is
defined here. A caller asks one of the `can_...` questions or takes a transition;
it names no state set of its own. Each transition is guarded SQL built from these
rules, so the database refuses a visit in the wrong state in the same statement
that would change it.

The transitions do not order themselves against sends: whoever changes a started
visit does it inside the send gate's guarded write on the send record (ADR 0007).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, Mapping, Sequence

from next_is_you.recipient_lifecycle import may_receive
from next_is_you.refusal_catalog import ClearedBy, EndReason, reasons_cleared_by
from next_is_you.reminder_decision import (
    LEFT_LIST,
    LEFT_LIST_NOT_CHECKED_IN,
    MOVED_TODAY,
    ORGANIZER_NOTICE_KINDS,
)
from next_is_you.storage import TAIPEI, SqlStore, Statement, iso_utc

DRAFT = "draft"
ACTIVE = "active"
STOPPING = "stopping"
ENDED = "ended"
STATES = (DRAFT, ACTIVE, STOPPING, ENDED)

# Why a visit ended (ADR 0009).
ORGANIZER_STOPPED = EndReason.ORGANIZER_STOPPED.value
DAY_OVER = EndReason.DAY_OVER.value
NUMBER_LEFT_LIST = EndReason.NUMBER_LEFT_LIST.value
CLINIC_QUIET = EndReason.CLINIC_QUIET.value
RECIPIENTS_REMOVED = EndReason.RECIPIENTS_REMOVED.value

# The final messages of an ended visit, (g) and (h): the end does not cancel them,
# and they are retried until their last try (#137) or the visit day's cutoff (#169).
FINAL_MESSAGE_KINDS = (LEFT_LIST, LEFT_LIST_NOT_CHECKED_IN)
_FINAL_KINDS = "(" + ", ".join(f"'{kind}'" for kind in FINAL_MESSAGE_KINDS) + ")"

# SQL: the organizer notice kinds, for an `event_kind IN`.
NOTICE_KINDS = ", ".join(f"'{kind}'" for kind in ORGANIZER_NOTICE_KINDS)

# The one cancel cause that is neither an end reason nor a confirmed mismatch: a
# running visit's unsent message that the latest usable read no longer supports
# (ADR 0009). #294 writes it; the schema admits it already.
READ_NO_LONGER_SUPPORTS = "read_no_longer_supports"

# A running visit holds the one running slot and keeps the tick coming.
RUNNING_STATES = (ACTIVE, STOPPING)
# A visit that is not over: no two may follow one appointment (#151).
OPEN_STATES = (DRAFT, *RUNNING_STATES)

# The states each action is accepted in.
START_FROM = (DRAFT,)
# A Stop on an ended visit changes nothing and is answered with its state.
STOP_ACCEPTS = (ACTIVE, STOPPING, ENDED)
# A draft too: saving its correction takes off whoever is no longer chosen.
RECIPIENT_REMOVAL_FROM = (DRAFT, ACTIVE)
# A card offers less than the backend accepts: a repeated Stop is answered but
# not offered, and a draft's recipients are chosen by correcting it.
STOP_OFFERED_IN = (ACTIVE,)
REMOVAL_OFFERED_IN = (ACTIVE,)


class VisitAction(StrEnum):
    """An organizer action on a visit as a whole, named to the organizer page."""

    EDIT = "edit"
    START = "start"
    STOP = "stop"


# How long a visit's data is kept after it ends, or a draft after its day ends.
RETENTION = timedelta(hours=48)


class RecipientRemoval(StrEnum):
    """What taking a recipient off a visit came to.

    A recipient who is not on the visit is `DONE`: the person is off it, which is
    all the organizer asked for. The route decides what each outcome answers.
    """

    DONE = "done"
    VISIT_NOT_FOUND = "visit_not_found"
    # The visit has ended, or this is a draft's last recipient.
    NOT_ALLOWED = "not_allowed"
    # A running visit would be left with nobody who may receive.
    LAST_REACHABLE = "last_reachable_recipient"
    STOPPING = "visit_stopping"


@dataclass(frozen=True, slots=True)
class _Ending:
    """One way a visit ends: from which state, why, and whether it waits."""

    from_state: str
    reason: str
    waits_for_sends: bool


_FINALIZED_STOP = _Ending(STOPPING, ORGANIZER_STOPPED, waits_for_sends=True)
_DAY_OVER = _Ending(ACTIVE, DAY_OVER, waits_for_sends=False)
_NUMBER_LEFT_LIST = _Ending(ACTIVE, NUMBER_LEFT_LIST, waits_for_sends=False)
_CLINIC_QUIET = _Ending(ACTIVE, CLINIC_QUIET, waits_for_sends=False)
_RECIPIENTS_REMOVED = _Ending(ACTIVE, RECIPIENTS_REMOVED, waits_for_sends=False)

# What a visit remembers of its clinic's progress, each with the value a new
# draft holds. A return to draft forgets all of it, so nothing the old clinic
# showed decides a reminder for the corrected one (#483). A new column of
# `visits` is listed here when it holds such a memory.
_FORGOTTEN_CLINIC_PROGRESS = """consecutive_unusable_reads = 0,
    previous_own_status = NULL, checked_in_shown = 0, number_seen = 0,
    clinic_called = 0, listed_absent_reads = NULL,
    near_last_current_number = NULL, latest_observed_at = NULL,
    longest_no_change_minutes = NULL,
    latest_source_read_status = 'unavailable',
    latest_source_read_reason = 'no_observation'"""

_NO_SEND_IN_FLIGHT = """NOT EXISTS (
    SELECT 1 FROM outbound_events
    WHERE visit_id = visits.id AND outcome = 'in_flight'
)"""


def may_still_send(event: str, visit: str) -> str:
    """SQL: whether the visit's state lets the message `event` still be sent.

    A running visit's messages, the final message of an ended one, and a draft's
    organizer notices and visit-day moved message.
    """
    return (
        f"({visit}.state = '{ACTIVE}' OR ({visit}.state = '{ENDED}'"
        f" AND {event}.event_kind IN {_FINAL_KINDS})"
        f" OR ({visit}.state = '{DRAFT}'"
        f" AND {event}.event_kind IN ({NOTICE_KINDS}, '{MOVED_TODAY}')))"
    )


# SQL: a final message still owed, by any visit.
OWED_FINAL_MESSAGE = f"""SELECT ended_visit.id FROM outbound_events AS owed
    JOIN visits AS ended_visit ON ended_visit.id = owed.visit_id
    WHERE ended_visit.state = '{ENDED}' AND owed.event_kind IN {_FINAL_KINDS}
    AND owed.outcome IN ('pending', 'in_flight', 'unknown')"""


# SQL: a moved message a draft still owes. Its text says "today", so
# `end_day_over_visits` cancels it once the day it was stored is over.
OWED_MOVED_MESSAGE = f"""SELECT moved.id FROM outbound_events AS moved
    JOIN visits AS moved_visit ON moved_visit.id = moved.visit_id
    WHERE moved_visit.state = '{DRAFT}' AND moved.event_kind = '{MOVED_TODAY}'
    AND moved.outcome IN ('pending', 'in_flight', 'unknown')"""


def can_start(state: str) -> bool:
    return state in START_FROM


def start_already_done(state: str) -> bool:
    """Whether a Start has nothing left to do, so it is answered as started.

    A repeated Start (another tab, a retry after a lost answer) is not a failure.
    A stopping or ended visit is not started: Start refuses it.
    """
    return state == ACTIVE


def can_stop(state: str) -> bool:
    return state in STOP_ACCEPTS


def _stoppable(states: tuple[str, ...]) -> tuple[str, ...]:
    """Those of `states` a Stop is accepted in."""
    return tuple(state for state in states if can_stop(state))


def can_remove_recipient(state: str) -> bool:
    return state in RECIPIENT_REMOVAL_FROM


def can_correct(state: str) -> bool:
    """Whether the organizer can load a visit's details to correct them.

    Only a draft: an ended visit is final and is never reopened (ADR 0009).
    """
    return state == DRAFT


def offered_actions(state: str) -> list[VisitAction]:
    """The actions the visit's card offers."""
    offered = (
        (VisitAction.EDIT, can_correct(state)),
        (VisitAction.START, can_start(state)),
        (VisitAction.STOP, state in STOP_OFFERED_IN and can_stop(state)),
    )
    return [action for action, is_offered in offered if is_offered]


def offers_recipient_removal(state: str, others_may_receive: bool) -> bool:
    """Whether the card offers 移除 on one recipient of a visit: only while
    someone else on it may still receive."""
    return (
        state in REMOVAL_OFFERED_IN
        and can_remove_recipient(state)
        and others_may_receive
    )


def sql_states(states: tuple[str, ...]) -> str:
    """The list for an SQL `state IN`. Takes only this module's state names."""
    return "(" + ", ".join(f"'{state}'" for state in states) + ")"


def visit_cutoff(visit_day: date) -> datetime:
    """The product cutoff is 23:59 Asia/Taipei on the visit day."""
    return datetime.combine(visit_day, time(23, 59), TAIPEI)


def draft_expiry(visit_day: date) -> datetime:
    return visit_cutoff(visit_day) + RETENTION


def terminal_expiry(ended_at: datetime) -> datetime:
    if ended_at.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return ended_at + RETENTION


class VisitLifecycle:
    """Durable transitions of a visit's state."""

    def __init__(self, store: SqlStore) -> None:
        self._store = store

    async def start(self, visit_id: str, now: datetime) -> bool:
        """Start or resume a corrected series while atomically freezing its roster."""
        changes = await self._store.execute(
            Statement(
                f"""UPDATE visits
                SET state = '{ACTIVE}', roster_frozen = 1,
                    started_at = COALESCE(started_at, ?), ended_at = NULL,
                    delete_after = NULL, draft_expires_at = NULL,
                    visit_day_checked = 0, last_started_at = ?
                WHERE id = ? AND state IN {sql_states(START_FROM)}
                AND EXISTS (
                    SELECT 1 FROM visit_recipients AS vr
                    JOIN recipients AS r ON r.id = vr.recipient_id
                    WHERE vr.visit_id = visits.id AND {may_receive("r")}
                )
                AND NOT EXISTS (
                    SELECT 1 FROM visit_recipients AS vr
                    JOIN recipients AS r ON r.id = vr.recipient_id
                    WHERE vr.visit_id = visits.id AND NOT ({may_receive("r")})
                )""",
                (iso_utc(now), iso_utc(now), visit_id),
            )
        )
        return changes == 1

    async def stop(self, visit_id: str, now: datetime) -> str | None:
        """Close the visit to new work, then end it once in-flight sends settle.

        Answers the visit's state afterwards, or None for an unknown visit. This
        does not replace the send gate's ordering of Stop against LINE requests.
        """
        iso_utc(now)  # Validate before changing the visit state.
        await self._store.execute(
            Statement(
                f"""UPDATE visits SET state = '{STOPPING}'
                WHERE id = ? AND state IN {sql_states(_stoppable((ACTIVE,)))}""",
                (visit_id,),
            )
        )
        await self._finish(_FINALIZED_STOP, visit_id, now)
        rows = await self._store.fetch_all(
            Statement("SELECT state FROM visits WHERE id = ?", (visit_id,))
        )
        return str(rows[0]["state"]) if rows else None

    async def request_stop_during_send(self, visit_id: str) -> bool:
        """Close a visit to new sends while one of its LINE requests is pending."""
        changes = await self._store.execute(
            Statement(
                f"""UPDATE visits SET state = '{STOPPING}'
                WHERE id = ? AND state IN {sql_states(_stoppable(RUNNING_STATES))}
                AND EXISTS (
                    SELECT 1 FROM outbound_events
                    WHERE visit_id = visits.id AND outcome = 'in_flight'
                )""",
                (visit_id,),
            )
        )
        return changes == 1

    async def finalize_stops(self, now: datetime) -> int:
        """End every stopping visit whose sends have settled."""
        rows = await self._store.fetch_all(
            Statement(f"SELECT id FROM visits WHERE state = '{STOPPING}'")
        )
        finalized = 0
        for row in rows:
            finalized += await self._finish(_FINALIZED_STOP, str(row["id"]), now)
        return finalized

    def number_left_list(self, visit_id: str, now: datetime) -> tuple[Statement, ...]:
        """The end step of a number that left the list (#169).

        Returned, not run: it commits in one batch with the final message.
        """
        return self._end(_NUMBER_LEFT_LIST, visit_id, now, cancelled_at=now)

    def clinic_quiet(self, visit_id: str, now: datetime) -> tuple[Statement, ...]:
        """The end step of a clinic whose page stopped changing (#138).

        Returned, not run: it commits in one batch with the read's memory.
        """
        return self._end(_CLINIC_QUIET, visit_id, now, cancelled_at=now)

    def return_to_draft(
        self, visit_id: str, visit_day: date, cause: str, now: datetime
    ) -> tuple[Statement, ...]:
        """A running visit the hospital says cannot happen becomes a draft again.

        It goes from `active` straight to `draft`: it has not ended and records no
        end reason (ADR 0009). It keeps its recipients and patient number, gets
        its draft expiry back, is no longer frozen so a correction can be saved,
        forgets the old clinic's progress and moves its version (#151). Its
        `pending` and `unknown` reminders are cancelled for `cause`, the
        confirmed-mismatch code. Its organizer notices are left to
        `organizer_notice`, which cancels those whose reason is gone. A visit
        that is not active, or whose day is over, is left alone.

        Returned, not run: it commits in one batch with the attention reason.
        """
        cancelled_at = iso_utc(now)
        if now >= visit_cutoff(visit_day):
            return ()
        still_running = f"id = ? AND state = '{ACTIVE}' AND visit_date = ?"
        running = (visit_id, visit_day.isoformat())
        # First, while the visit is still the running one.
        cancel = Statement(
            f"""UPDATE outbound_events
            SET outcome = 'cancelled', cancel_cause = ?, cancelled_at = ?
            WHERE visit_id = ? AND outcome IN ('pending', 'unknown')
            AND event_kind NOT IN ({NOTICE_KINDS})
            AND EXISTS (SELECT 1 FROM visits WHERE {still_running})""",
            (cause, cancelled_at, visit_id, *running),
        )
        draft = Statement(
            f"""UPDATE visits
            SET state = '{DRAFT}', roster_frozen = 0, draft_expires_at = ?,
                {_FORGOTTEN_CLINIC_PROGRESS}, version = version + 1
            WHERE {still_running}""",
            (iso_utc(draft_expiry(visit_day)), *running),
        )
        return cancel, draft

    async def end_day_over_visits(self, now: datetime) -> int:
        """End every active visit whose day is over, as of that day's cutoff.

        It also gives up an ended visit's final message still owed by then, and a
        moved message stored on a day that is over (#545).
        """
        if now.tzinfo is None:
            raise ValueError("timestamps must be timezone-aware")
        local_now = now.astimezone(TAIPEI)
        today = local_now.date()
        today_is_over = local_now >= visit_cutoff(today)
        date_clause = "visit_date <= ?" if today_is_over else "visit_date < ?"
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT id, visit_date FROM visits
                WHERE state = '{_DAY_OVER.from_state}' AND {date_clause}""",
                (today.isoformat(),),
            )
        )
        over = "<=" if today_is_over else "<"
        await self._store.execute(
            Statement(
                f"""UPDATE outbound_events
                SET outcome = 'cancelled', cancel_cause = '{DAY_OVER}',
                    cancelled_at = ?
                WHERE outcome IN ('pending', 'unknown')
                AND ((event_kind IN {_FINAL_KINDS}
                    AND visit_id IN (
                        SELECT id FROM visits
                        WHERE state = '{ENDED}' AND {date_clause}
                    ))
                    OR (event_kind = '{MOVED_TODAY}'
                        AND date(created_at, '+8 hours') {over} ?))""",
                (iso_utc(now), today.isoformat(), today.isoformat()),
            )
        )
        if not rows:
            return 0
        steps = [
            self._end(
                _DAY_OVER,
                str(row["id"]),
                visit_cutoff(date.fromisoformat(str(row["visit_date"]))),
                cancelled_at=now,
            )
            for row in rows
        ]
        # Each step's first statement ends its visit; only those count.
        width = len(steps[0])
        changes = await self._store.batch([stmt for step in steps for stmt in step])
        return sum(changes[::width])

    async def visits_ending_without(self, recipient_id: str) -> list[Mapping[str, Any]]:
        """The running visits that nobody could hear from without this person.

        A stopping visit ends on its own and a draft tells nobody yet, so neither
        counts. `others` is how many other recipients the visit has.
        """
        return await self._store.fetch_all(
            Statement(
                f"""SELECT v.id, v.hospital, v.visit_date, v.department_code,
                    v.clinic_code,
                    (SELECT COUNT(*) FROM visit_recipients
                        WHERE visit_id = v.id AND recipient_id != ?) AS others
                FROM visits AS v
                JOIN visit_recipients AS vr
                    ON vr.visit_id = v.id AND vr.recipient_id = ?
                WHERE v.state = '{ACTIVE}' AND NOT EXISTS (
                    SELECT 1 FROM visit_recipients AS other
                    JOIN recipients AS r ON r.id = other.recipient_id
                    WHERE other.visit_id = v.id AND other.recipient_id != ?
                    AND {may_receive("r")}
                )
                ORDER BY v.visit_date, v.id""",
                (recipient_id, recipient_id, recipient_id),
            )
        )

    def end_for_removed_recipients(
        self, visit_ids: Sequence[str], now: datetime
    ) -> tuple[Statement, ...]:
        """The end steps for these running visits, for the removal's own batch."""
        return tuple(
            statement
            for visit_id in visit_ids
            for statement in self._end(_RECIPIENTS_REMOVED, visit_id, now, now)
        )

    async def remove_recipient(
        self, visit_id: str, recipient_id: str
    ) -> RecipientRemoval:
        """Take a recipient off a visit.

        A running visit keeps at least one who may receive, and a draft keeps at
        least one recipient.
        """
        changes = await self._store.execute(
            Statement(
                f"""DELETE FROM visit_recipients
                WHERE visit_id = ? AND recipient_id = ?
                AND EXISTS (
                    SELECT 1 FROM visits AS v
                    JOIN visit_recipients AS other ON other.visit_id = v.id
                    JOIN recipients AS r ON r.id = other.recipient_id
                    WHERE v.id = ? AND v.state IN {sql_states(RECIPIENT_REMOVAL_FROM)}
                        AND other.recipient_id != ?
                        AND (v.state = '{DRAFT}' OR ({may_receive("r")}))
                )""",
                (visit_id, recipient_id, visit_id, recipient_id),
            )
        )
        if changes == 1:
            return RecipientRemoval.DONE
        # Nothing was deleted: the visit or the person is not there, or the
        # visit refuses it.
        found = await self.recipient_on_visit(visit_id, recipient_id)
        if found is None:
            return RecipientRemoval.VISIT_NOT_FOUND
        state, on_visit = found
        if not on_visit:
            return RecipientRemoval.DONE
        if state == STOPPING:
            return RecipientRemoval.STOPPING
        if state == ACTIVE:
            return RecipientRemoval.LAST_REACHABLE
        return RecipientRemoval.NOT_ALLOWED

    async def recipient_on_visit(
        self, visit_id: str, recipient_id: str
    ) -> tuple[str, bool] | None:
        """The visit's state and whether the person is on it; None if it is gone."""
        rows = await self._store.fetch_all(
            Statement(
                """SELECT state, EXISTS (
                    SELECT 1 FROM visit_recipients
                    WHERE visit_id = visits.id AND recipient_id = ?
                ) AS on_visit
                FROM visits WHERE id = ?""",
                (recipient_id, visit_id),
            )
        )
        if not rows:
            return None
        return str(rows[0]["state"]), bool(rows[0]["on_visit"])

    async def delete_expired_drafts(self, now: datetime) -> int:
        """Drafts past their expiry, with their messages."""
        return await self._store.execute(
            Statement(
                f"""DELETE FROM visits
                WHERE state = '{DRAFT}' AND draft_expires_at <= ?""",
                (iso_utc(now),),
            )
        )

    async def delete_expired_visits(self, now: datetime) -> int:
        """Ended visits whose 48 hours have run out and that owe no final message."""
        return await self._store.execute(
            Statement(
                f"""DELETE FROM visits
                WHERE state = '{ENDED}' AND delete_after <= ?
                AND {_NO_SEND_IN_FLIGHT}
                AND id NOT IN ({OWED_FINAL_MESSAGE})""",
                (iso_utc(now),),
            )
        )

    async def _finish(self, ending: _Ending, visit_id: str, ended_at: datetime) -> int:
        """Run one visit's end step. Answers 1 if it ended the visit, else 0."""
        end_changes, *_ = await self._store.batch(
            self._end(ending, visit_id, ended_at, cancelled_at=ended_at)
        )
        return end_changes

    def _end(
        self,
        ending: _Ending,
        visit_id: str,
        ended_at: datetime,
        cancelled_at: datetime,
    ) -> tuple[Statement, ...]:
        """The end step: the only statements that end a visit, run as one batch.

        The first sets the state, the end reason, the ended clock and the 48-hour
        deletion time. The second cancels every reminder of the visit that is
        still `pending` or `unknown`, with the end reason as its cause and the time
        it was cancelled, so nothing reaches the family after the visit ended but
        its final message, which this step leaves alone. The attention reasons
        an end clears go too, and move the version. A
        day-over visit is dated with its cutoff, which is earlier than that time.
        A visit that holds a longest no-change stretch leaves it in
        `no_change_records`, with nothing that names the visit or a person, and
        gives up its own copy so it is recorded once (#509).
        It cancels only once the visit is `ended`, so a stop still waiting for a
        send cancels nothing. What every end must also do belongs here.
        """
        waiting = f" AND {_NO_SEND_IN_FLIGHT}" if ending.waits_for_sends else ""
        end = Statement(
            f"""UPDATE visits
            SET state = '{ENDED}', end_reason = '{ending.reason}', ended_at = ?,
                delete_after = ?
            WHERE id = ? AND state = '{ending.from_state}'{waiting}""",
            (iso_utc(ended_at), iso_utc(terminal_expiry(ended_at)), visit_id),
        )
        cancel = Statement(
            f"""UPDATE outbound_events
            SET outcome = 'cancelled',
                cancel_cause = (SELECT end_reason FROM visits WHERE id = ?),
                cancelled_at = ?
            WHERE visit_id = ? AND outcome IN ('pending', 'unknown')
            AND event_kind NOT IN {_FINAL_KINDS}
            AND EXISTS (
                SELECT 1 FROM visits WHERE id = ? AND state = '{ENDED}'
            )""",
            (visit_id, iso_utc(cancelled_at), visit_id, visit_id),
        )
        codes = reasons_cleared_by(ClearedBy.VISIT_END)
        placeholders = ",".join("?" for _ in codes)
        # Only the step that ended it: an ended visit's later reasons stay.
        ended_here = f"""EXISTS (
            SELECT 1 FROM visits WHERE id = ? AND state = '{ENDED}' AND ended_at = ?
        )"""
        this_end = (visit_id, iso_utc(ended_at))
        moved = Statement(
            f"""UPDATE visits SET version = version + 1
            WHERE id = ? AND {ended_here} AND EXISTS (
                SELECT 1 FROM visit_attention_reasons
                WHERE visit_id = ? AND reason IN ({placeholders})
            )""",
            (visit_id, *this_end, visit_id, *codes),
        )
        clear = Statement(
            f"""DELETE FROM visit_attention_reasons
            WHERE visit_id = ? AND reason IN ({placeholders}) AND {ended_here}""",
            (visit_id, *codes, *this_end),
        )
        record_no_change = Statement(
            f"""INSERT INTO no_change_records (
                visit_date, department_code, clinic_session, longest_minutes,
                end_reason
            )
            SELECT visit_date, department_code, clinic_session,
                longest_no_change_minutes, end_reason
            FROM visits WHERE id = ? AND state = '{ENDED}'
            AND longest_no_change_minutes IS NOT NULL""",
            (visit_id,),
        )
        clear_recorded = Statement(
            f"""UPDATE visits SET longest_no_change_minutes = NULL
            WHERE id = ? AND state = '{ENDED}'""",
            (visit_id,),
        )
        return end, cancel, moved, clear, record_no_change, clear_recorded
