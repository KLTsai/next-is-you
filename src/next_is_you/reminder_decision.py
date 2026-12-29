"""Which reminders a read owes each recipient, and what the visit remembers.

One module owns the rule: the reminder kinds, their thresholds and texts, when a stored
reminder keeps its kind from being sent again, the reminder cap, the
unavailable message's trigger and which queued reminders a read cancels or rewords. It
is pure.
The caller loads the visit's `ReminderState` from storage, passes the read in, and
commits the returned `ReminderDecision` in one atomic write
(`VisitRepository.commit_reminders`). Whether a kind was already sent, or skipped,
is read from the stored reminders, so a tick cut off before its commit neither
repeats nor loses a reminder on the next run.

Notices to an organizer are not reminders: they do not count toward the cap.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Callable, Iterable, Sequence

from next_is_you.domain import ClinicScope, NumberState, QueueObservation
from next_is_you.read_verdict import JudgedRead, reads_current_number
from next_is_you.refusal_catalog import (
    CONFIRMED_MISMATCHES,
    EndReason,
    SourceReadReason,
)
from next_is_you.storage import iso_utc

UNAVAILABLE = "unavailable"
# The final messages of a number that left the list (#136 g and h).
LEFT_LIST, LEFT_LIST_NOT_CHECKED_IN = "left_list", "left_list_not_checked_in"
# The message of a doctor who moved rooms on the visit day (#545). It is stored in
# the step that returns the visit to draft, not decided here; a later read of a
# restarted visit cancels it unsent like any reminder its page does not support.
MOVED_TODAY = "moved_today"


def room_number(room: str) -> str:
    """A room without its 診 suffix: the schedule writes `03`, the card `03 診`."""
    return room.removesuffix("診").strip()


def moved_text(room: str) -> str:
    """What a recipient is told of a doctor moved to `room` today."""
    return f"今天醫師改到 {room_number(room)} 診 看診，進度通知先暫停，請自行留意現場叫號。"


# The reminder kinds of #136, in its letter order (a) to (h). Each is stored at most
# once per recipient and visit, unless it stops holding its kind
# (`StoredReminder.holds_its_kind`). `passed` also covers "being seen while not
# checked in" and "may have been called" (#487).
REMINDER_KINDS = (
    "check_in_soon",
    "passed",
    "checked_in",
    "getting_close",
    "almost_turn",
    "check_in_order",
    LEFT_LIST,
    LEFT_LIST_NOT_CHECKED_IN,
)
# Organizer notices are stored beside the reminders but are not reminders: they
# never count toward the cap (#152 writes them).
FIRST_NOTICE = "first_notice"
FINAL_NOTICE = "final_notice"
ORGANIZER_NOTICE_KINDS = (FIRST_NOTICE, FINAL_NOTICE, "recovery_notice")
# Reminders of these kinds and the unavailable message together, per recipient and
# visit. It counts reminders, never LINE retries, and not the skipped ones or the
# cancelled ones never requested from LINE. The database enforces it too.
REMINDER_CAP = 8
UNAVAILABLE_FAILURE_THRESHOLD = 3
# Reads in a row without a listed patient number before it has left the list, which
# ends the visit (#169).
LEFT_LIST_READS = 2
# The checked-in reminders (#136 c, d, e), least to most urgent. A read owes the
# kinds whose condition holds and that are not stored yet; only the most urgent is
# sent and the others are stored as skipped.
CHECKED_IN, GETTING_CLOSE, ALMOST_TURN = "checked_in", "getting_close", "almost_turn"
CHECKED_IN_KINDS = (CHECKED_IN, GETTING_CLOSE, ALMOST_TURN)
GETTING_CLOSE_AHEAD = 8
ALMOST_TURN_AHEAD = 5
# The reminders of a number that is not checked in (#136 a and b). (a) is sent when the
# highest called is 1 to 10 below the patient number, (b) when it is past it.
CHECK_IN_SOON, PASSED = "check_in_soon", "passed"
CHECK_IN_SOON_WITHIN = 10
# The message of a number being seen while it is not checked in. It is stored as
# `passed`, so each recipient gets at most one of it and (b).
BEING_SEEN = "being_seen"
# The message of a number that is not checked in, labelled 已叫最大號 but not proven
# called: a call may have fallen between two reads (#487). Stored as `passed` too.
MAY_HAVE_BEEN_CALLED = "may_have_been_called"
_STORED_KIND = {BEING_SEEN: PASSED, MAY_HAVE_BEEN_CALLED: PASSED}


def _stored_kind(message: str) -> str:
    """The kind a message is stored as."""
    return _STORED_KIND.get(message, message)


NOT_CHECKED_IN_STATES = ("not_checked_in", "first_visit")
BEING_SEEN_STATE = "in_consultation"
# The reminder of a check-in-order clinic that is not checked in (#136 f). Such a
# clinic has no highest called, so (a) and (b) never apply to it.
CHECK_IN_ORDER = "check_in_order"
# The kinds a page that lists no numbers can still contradict: it shows the clinic
# is readable again, and the memory says whether the number has checked in.
_JUDGED_WITHOUT_NUMBERS = frozenset((UNAVAILABLE, CHECK_IN_ORDER, MOVED_TODAY))
# Findings that warn on the first read, without waiting for a run of failures.
_WARN_AT_ONCE = frozenset(
    (SourceReadReason.CARD_NOT_FOUND, SourceReadReason.AMBIGUOUS_MATCH)
)


def reminder_text(
    kind: str,
    *,
    clinic: str,
    patient_number: int,
    ahead: int | None = None,
    highest_called: int | None = None,
    check_in_position: int | None = None,
) -> str:
    """The message of a reminder of a visit that has a number; the one place that words them.

    `kind` is a checked-in reminder, (a), (b), (f), (g), (h), `BEING_SEEN`,
    `MAY_HAVE_BEEN_CALLED` or `UNAVAILABLE`, which says nothing of why (#400 words
    the reasons). Every other message starts with the clinic and the patient number.
    已叫最大號 is named only when the read reports one; (a) always names it, so it
    needs one. The checked-in kinds name `ahead`, so they need it. In a
    check-in-order clinic `check_in_position` (the clinic's current 報到順序, never
    the patient's own place) is named where 已叫最大號 would be.
    """
    if kind == CHECK_IN_ORDER:
        return f"{clinic}：此診依報到順序看診，請盡早到診間報到。"
    if kind in CHECKED_IN_KINDS and ahead is None:
        raise ValueError(f"{kind} needs the people ahead")
    if kind == CHECK_IN_SOON and highest_called is None:
        raise ValueError(f"{kind} needs the highest called")
    head = f"{clinic}：{patient_number} 號"
    if kind == UNAVAILABLE:
        return f"{head}，目前無法取得診間候診進度，請留意現場叫號。"
    if kind == LEFT_LIST:
        return f"{head}已經不在候診名單上，可能已提前叫號或看完，請到診間確認。"
    if kind == LEFT_LIST_NOT_CHECKED_IN:
        return f"{head}已經不在候診名單上，可能掛號有異動，請向櫃台確認。"
    called = f"已叫最大號 {highest_called}，" if highest_called is not None else ""
    if kind in CHECKED_IN_KINDS and check_in_position is not None:
        called = f"診間目前看到報到順序 {check_in_position}，"
    if kind == CHECK_IN_SOON:
        return f"{head}快叫到了（已叫最大號 {highest_called}），請先到診間插卡報到。"
    if kind == PASSED:
        return (
            f"{head}已經叫過了，但還沒報到。請盡快到診間插卡報到，報到後會再安排看診。"
        )
    if kind == MAY_HAVE_BEEN_CALLED:
        return f"{head}可能已經叫過，或正要叫到，但還沒報到。請盡快到診間插卡報到。"
    if kind == BEING_SEEN:
        return (
            f"{clinic}：診間正在叫 {patient_number} 號，系統剛才看到還沒報到。"
            "如果還沒插卡，請盡快到診間報到。"
        )
    if kind == CHECKED_IN:
        return (
            f"{head}已報到，{called}前面約 {ahead} 人。"
            "叫號順序可能變動，系統會盡量在快輪到時通知你，但可能來不及，"
            "離開診間附近前請留意。"
        )
    if kind == GETTING_CLOSE:
        return f"{head}前面約剩 {ahead} 人，{called}可以開始往診間走了。"
    if kind == ALMOST_TURN:
        return f"{head}快輪到了，{called}請回到診間門口等候。"
    raise ValueError(f"no text for {kind!r}")


@dataclass(frozen=True, slots=True)
class ReminderMemory:
    """What the rules remember about a running visit between reads."""

    # Reads in a row that gave no usable number.
    unusable_reads: int = 0
    # The patient's own status on the latest read whose page listed numbers: None
    # before any, and when that read did not list the patient's number.
    own_status: NumberState | None = None
    # A read of this visit has shown the number checked in or being seen. Once
    # true it stays true, and (f) is never owed again (#454).
    checked_in_shown: bool = False
    # A page of this visit has named the patient number. Once true it stays true,
    # and the number is never reported as never seen.
    number_seen: bool = False
    # A page of this visit has shown the clinic calling in its session. Once true
    # it stays true, so a failed read, which carries no page, still knows it.
    clinic_called: bool = False
    # Reads in a row that listed this session's numbers without the patient
    # number, after one that listed it. None until a read lists it.
    listed_absent_reads: int | None = None


@dataclass(frozen=True, slots=True)
class StoredReminder:
    recipient_id: str
    kind: str
    outcome: str
    # LINE requests made for it. 0: it was never requested, so it cannot have
    # arrived.
    attempt_count: int
    event_id: str
    cancel_cause: str | None = None

    @property
    def never_requested_and_cancelled(self) -> bool:
        """Cancelled before any request: it cannot have arrived (#294)."""
        return self.outcome == "cancelled" and self.attempt_count == 0

    @property
    def holds_its_kind(self) -> bool:
        """Whether another reminder of this kind would repeat this one.

        One a confirmed mismatch cancelled named a clinic the hospital says is
        wrong, so the corrected clinic's reminder is a different message (#485).
        """
        return not (
            self.never_requested_and_cancelled
            or (
                self.outcome == "cancelled"
                and self.cancel_cause in CONFIRMED_MISMATCHES
            )
        )

    @property
    def unsent(self) -> bool:
        """Waiting for its first request, or for a retry."""
        return self.outcome in ("pending", "unknown")


@dataclass(frozen=True, slots=True)
class StoredReminders:
    """The reminders already stored for one visit, whatever became of them.

    A cancelled one counts toward the cap only if it was requested from LINE,
    since only then may it have arrived (#294). It also holds its kind then,
    unless a confirmed mismatch cancelled it (#485).
    """

    rows: tuple[StoredReminder, ...]

    def has(self, recipient_id: str, kind: str) -> bool:
        return any(
            row.kind == kind and row.holds_its_kind for row in self._of(recipient_id)
        )

    def outcomes(self, recipient_id: str) -> dict[str, tuple[str, ...]]:
        """Each stored kind of one recipient, with the outcome of each reminder."""
        grouped: dict[str, tuple[str, ...]] = {}
        for row in self._of(recipient_id):
            grouped[row.kind] = (*grouped.get(row.kind, ()), row.outcome)
        return grouped

    def counted(self, recipient_id: str) -> int:
        """Reminders that count toward the cap of 8."""
        return sum(
            1
            for row in self._of(recipient_id)
            if row.kind not in ORGANIZER_NOTICE_KINDS
            and row.outcome != "skipped"
            and not row.never_requested_and_cancelled
        )

    def unsent(self, recipient_id: str) -> tuple[StoredReminder, ...]:
        """The recipient's reminders, not organizer notices, still to be sent."""
        return tuple(
            row
            for row in self._of(recipient_id)
            if row.unsent and row.kind not in ORGANIZER_NOTICE_KINDS
        )

    def cancelling(self, event_ids: Iterable[str]) -> StoredReminders:
        """As stored once the reminders `event_ids` are cancelled."""
        cancelled = frozenset(event_ids)
        return StoredReminders(
            tuple(
                replace(row, outcome="cancelled") if row.event_id in cancelled else row
                for row in self.rows
            )
        )

    def _of(self, recipient_id: str) -> tuple[StoredReminder, ...]:
        return tuple(row for row in self.rows if row.recipient_id == recipient_id)


@dataclass(frozen=True, slots=True)
class ReminderState:
    """Everything the decision reads about one visit from storage."""

    memory: ReminderMemory
    stored: StoredReminders
    # When the page of the latest stored read was fetched, as stored (`iso_utc`,
    # whole seconds), None before any.
    observed_at: str | None = None


@dataclass(frozen=True, slots=True)
class Reminder:
    recipient_id: str
    kind: str
    text: str
    # Due together with a more urgent one: holds its kind, never sent, not counted.
    skipped: bool = False


@dataclass(frozen=True, slots=True)
class ReminderDecision:
    reminders: tuple[Reminder, ...]
    memory: ReminderMemory
    # The highest called this session's page showed, or None when the read showed
    # none. Storing it never clears an earlier one (`commit_reminders`).
    highest_called: int | None = None
    # Recipients whose reminder the cap of 8 stopped.
    cap_blocked: tuple[str, ...] = ()
    # The visit ends in the write that stores this, for this reason.
    ends_visit: EndReason | None = None
    # The ids of unsent reminders the read no longer supports (#294).
    cancelled: tuple[str, ...] = ()
    # `(id, text)` of each unsent reminder never requested that the read leaves
    # queued, worded from its page.
    reworded: tuple[tuple[str, str], ...] = ()


CHECKED_IN_STATES = ("checked_in", BEING_SEEN_STATE)


def next_memory_after(
    previous: ReminderMemory,
    page: QueueObservation | None,
    patient_number: int,
    unusable_reads: int = 0,
) -> ReminderMemory:
    """What the visit remembers after a read that carried `page`, or none."""
    own = own_status_after(page, patient_number, previous.own_status)
    return ReminderMemory(
        unusable_reads,
        own,
        previous.checked_in_shown or own in CHECKED_IN_STATES,
        previous.number_seen or _names_number(page, patient_number),
        previous.clinic_called or (page is not None and page.called_in_session is True),
        previous.listed_absent_reads,
    )


def _listed_absent_reads(
    previous: int | None, page: QueueObservation, patient_number: int
) -> int | None:
    """The run of reads without the patient number after `page`.

    `page` is one of this session. A page that lists no numbers proves neither
    way. A number the page still shows as current or expected has not left.
    """
    if page.numbers is None:
        return previous
    if any(item.number == patient_number for item in page.numbers):
        return 0
    if previous is None:
        return None
    if patient_number == page.current_number or any(
        call.number == patient_number for call in page.expected
    ):
        return 0
    return previous + 1


def _names_number(page: QueueObservation | None, patient_number: int) -> bool:
    """Whether the page shows the number: listed, expected, being or highest called."""
    if page is None:
        return False
    if patient_number in (page.current_number, session_highest_called(page)):
        return True
    return any(
        item.number == patient_number
        for item in (*(page.numbers or ()), *page.expected)
    )


def _never_seen(
    page: QueueObservation, patient_number: int, memory: ReminderMemory
) -> bool:
    """Whether the highest called has passed a number that never appeared.

    Only a page that lists numbers and proves a highest called in this session is
    evidence: without either, the number is never reported.
    """
    highest = session_highest_called(page)
    return (
        bool(page.numbers)
        and not page.check_in_order
        and highest is not None
        and highest > patient_number
        and not memory.number_seen
    )


def session_highest_called(observation: QueueObservation | None) -> int | None:
    """The highest called to show the organizer, or None when this read has none.

    Only a page the clinic has called on in this session counts: a highest called
    left over from the frozen state is not this session's.
    """
    if observation is None or observation.called_in_session is not True:
        return None
    return observation.highest_called_number


def after_page_understood(
    progress: QueueObservation | None, memory: ReminderMemory
) -> ReminderDecision:
    """A page was read and understood but names no number: nothing is owed.

    It ends a run of unusable reads. `progress` is the page's facts, whose highest
    called is kept for the organizer. `memory` is what the visit then remembers.
    """
    return ReminderDecision((), memory, session_highest_called(progress))


def after_start_read(
    observation: QueueObservation, patient_number: int
) -> ReminderDecision:
    """A visit starts on a usable read: nothing is owed and the unusable run ends."""
    return ReminderDecision(
        (),
        replace(
            next_memory_after(ReminderMemory(), observation, patient_number),
            listed_absent_reads=_listed_absent_reads(None, observation, patient_number),
        ),
        session_highest_called(observation),
    )


def own_status_after(
    page: QueueObservation | None,
    patient_number: int,
    previous: NumberState | None,
) -> NumberState | None:
    """The patient's own status the memory holds after `page`.

    A page that lists numbers sets it, to None when it does not list the patient's
    number. A page that lists none (a list card) and no page at all leave `previous`.
    """
    if page is None or page.numbers is None:
        return previous
    for item in page.numbers:
        if item.number == patient_number:
            return item.state
    return None


def decide_reminders(
    *,
    expected_scope: ClinicScope,
    clinic: str,
    patient_number: int,
    read: JudgedRead,
    recipients: Sequence[str],
    state: ReminderState,
    after_published_start: bool,
) -> ReminderDecision | None:
    """Decide what one scheduled read means for the reminders of `recipients`.

    A read that understood a page of the visit's clinic cancels each recipient's
    unsent reminder the page no longer supports (`cancelled`), whatever
    `judge_read` calls it and however old the page is. A page that lists no
    numbers cancels only the unavailable message and (f). A failed or refused
    read, or one with no page of this clinic, cancels nothing; neither does the
    read that ends the visit, whose end cancels the others. Organizer notices are
    not touched here.

    A queued reminder also gives way once the recipient holds, or is queued, a
    more urgent one the page supports. One never requested that stays queued
    takes the page's facts (`reworded`); one requested keeps its text, which its
    retry key belongs to.

    `read` is the judged read. A skipped read describes where the clinic is in its
    own day and never a failed read: it ends a run of unusable reads when it
    carried a page, and decides nothing (None) when it carried none. It owes only a
    check-in-order clinic's reminders and, on a page blank after its calls, the
    may-have-been-called message or the unavailable message for a number never
    seen. Any other read is judged by
    whether its page names a number to compare.

    `recipients` must already exclude recipients removed or withdrawn. `clinic`
    is how the messages name the clinic.

    A checked-in patient is owed (c) on the first usable read, (d) once 8 or
    fewer people are ahead and (e) once 5 or fewer are, or the number is listed
    in 預計叫號. People ahead are the listed numbers below the patient's whose
    status is 已報到 or 看診中. A patient not checked in (未報到 or 初診) is owed
    (a) once the session's highest called is 1 to 10 below the number and (b)
    once it is past it, in a number-order clinic only. A number being seen is
    owed the being-seen message, stored as (b), only when the memory shows the
    previous read had it not checked in. A patient not checked in whose number
    the page labels 已叫最大號 in this session, while the light is another number
    or blank and 預計叫號 does not list it, is owed the may-have-been-called
    message, stored as (b): a call may have fallen between two reads. The label
    proves nothing else. Each kind is sent once per recipient, unless the stored
    one no longer holds its kind (`StoredReminder.holds_its_kind`): when several
    are due in one read only the most urgent is sent and the others are stored as
    skipped. The current light alone owes nothing, a read that
    lists no numbers owes nothing (it is never 0 ahead), a number the page does
    not list owes no reminder, and neither does a checked-in number being seen.

    Every read whose page lists numbers, usable or not and skipped ones too, sets
    the patient's own status in the returned memory. A status of checked in or
    being seen is also remembered for the rest of the visit.

    The unavailable message is owed once, by the same rule, to each recipient, and
    only once `after_published_start` or once the clinic has been seen calling. Then
    it is owed on an unusable read that is at least the third in a row, or that found
    no card or several; and when the highest called has passed a number that no
    read of the visit ever named. A later usable read sends nothing about it.
    Reminders and the unavailable message together stop at ``REMINDER_CAP``
    per recipient.

    A listed number that ``LEFT_LIST_READS`` fetches in a row no longer list ends
    the visit (`ends_visit`). Only reads of this session count, the usable ones
    and the skipped ones whose page shows the clinic calling, never an unobserved
    situation: a page frozen from an earlier session lists other patients. A
    recipient told (e) is told nothing more; any other is owed (g), or (h) when
    no read showed the number checked in.

    A read on which the reader decided the clinic is quiet, or one that says it
    already did, ends the visit with `clinic_quiet`: it owes nothing, and the end
    cancels what is queued. A number that left the list on the same read wins,
    because it still owes the family a message.
    """
    page = _page_of(read, expected_scope)
    supported = (
        _supported(page, patient_number, state.memory)
        if page is not None and _understood(read, page, expected_scope)
        else None
    )
    unsent = [
        row for recipient_id in recipients for row in state.stored.unsent(recipient_id)
    ]
    if supported is not None and page is not None and page.numbers is None:
        # A page that lists no numbers, such as a list card read while the detail
        # page fails, says nothing of the patient: it answers only the messages
        # that do not depend on the list.
        unsent = [row for row in unsent if row.kind in _JUDGED_WITHOUT_NUMBERS]
    # The page's own word first, so the cap below sees the places it frees.
    contradicted = (
        []
        if supported is None
        else [row.event_id for row in unsent if row.kind not in supported.kinds]
    )
    stored = state.stored.cancelling(contradicted)
    decision = _owed(
        expected_scope=expected_scope,
        clinic=clinic,
        patient_number=patient_number,
        read=read,
        recipients=recipients,
        state=replace(state, stored=stored),
        after_published_start=after_published_start,
    )
    if decision is not None and decision.ends_visit:
        return decision
    if read.skip_reason == "clinic_quiet" or (page is not None and page.clinic_quiet):
        return ReminderDecision(
            reminders=(),
            memory=state.memory if decision is None else decision.memory,
            highest_called=None if decision is None else decision.highest_called,
            ends_visit=EndReason.CLINIC_QUIET,
        )
    if page is None or supported is None or decision is None:
        return decision
    superseded = [
        row.event_id
        for row in unsent
        if row.event_id not in contradicted
        and _outdone(row, supported.kinds, stored, decision.reminders)
    ]
    cancelled = (*contradicted, *superseded)
    return replace(
        decision,
        cancelled=cancelled,
        reworded=tuple(
            (row.event_id, supported.text(row.kind, clinic, patient_number))
            for row in unsent
            if row.attempt_count == 0 and row.event_id not in cancelled
        ),
    )


def _outdone(
    row: StoredReminder,
    supported: Sequence[str],
    stored: StoredReminders,
    queued: Sequence[Reminder],
) -> bool:
    """Whether the recipient holds, or is now queued, a more urgent supported one.

    `supported` runs from least to most urgent and holds `row.kind`.
    """
    more_urgent = [
        kind for kind in supported[supported.index(row.kind) + 1 :] if kind != row.kind
    ]
    return any(
        stored.has(row.recipient_id, kind)
        or any(
            item.recipient_id == row.recipient_id and item.kind == kind
            for item in queued
        )
        for kind in more_urgent
    )


@dataclass(frozen=True, slots=True)
class _Supported:
    """What an understood page supports, and the facts its messages name."""

    page: QueueObservation
    # The messages whose condition holds on the page, least to most urgent.
    messages: tuple[str, ...]
    ahead: int | None
    check_in_position: int | None = None

    @property
    def kinds(self) -> tuple[str, ...]:
        """The stored kinds of `messages`, in the same order."""
        return tuple(_stored_kind(message) for message in self.messages)

    def text(self, kind: str, clinic: str, patient_number: int) -> str:
        """The page's message of the stored `kind`, the most urgent one of it."""
        message = next(
            message
            for message in reversed(self.messages)
            if _stored_kind(message) == kind
        )
        return reminder_text(
            message,
            clinic=clinic,
            patient_number=patient_number,
            ahead=self.ahead,
            # (a) names the proven highest called, the others the page's own.
            highest_called=(
                session_highest_called(self.page)
                if message == CHECK_IN_SOON
                else None
                if self.page.check_in_order
                else self.page.highest_called_number
            ),
            check_in_position=self.check_in_position,
        )


def _page_of(read: JudgedRead, expected_scope: ClinicScope) -> QueueObservation | None:
    """The page of the visit's clinic the read carried, if any.

    A page of another clinic says nothing of this patient's status.
    """
    if read.page is None or read.page.scope != expected_scope:
        return None
    return read.page


def _understood(
    read: JudgedRead, page: QueueObservation, expected_scope: ClinicScope
) -> bool:
    """Whether the read understood `page`, so it can send or cancel by it."""
    if read.skip_reason is None:
        return reads_current_number(page, expected_scope)
    return read.skip_reason != "unobserved_situation"


def _supported(
    page: QueueObservation, patient_number: int, memory: ReminderMemory
) -> _Supported:
    """What `page` still supports.

    It asks what holds on the page, not what this read would send: a page blank
    after its calls sends little and still shows who waits.
    """
    remembered = next_memory_after(memory, page, patient_number)
    if page.check_in_order:
        return _check_in_order_due(page, patient_number, remembered)
    if _never_seen(page, patient_number, remembered):
        return _Supported(page, (UNAVAILABLE,), None)
    ahead = _people_ahead(page, patient_number)
    due = _due(
        page,
        patient_number,
        ahead,
        memory.own_status,
        session_highest_called(page),
    )
    # The being-seen message is owed on the first such read only, and holds as
    # long as the number is still being seen.
    if (
        own_status_after(page, patient_number, None) == BEING_SEEN_STATE
        and memory.own_status == BEING_SEEN_STATE
    ):
        due.append(BEING_SEEN)
    return _Supported(page, tuple(due), ahead)


def _owed(
    *,
    expected_scope: ClinicScope,
    clinic: str,
    patient_number: int,
    read: JudgedRead,
    recipients: Sequence[str],
    state: ReminderState,
    after_published_start: bool,
) -> ReminderDecision | None:
    """What `decide_reminders` owes, `state` having the cancelled ones cancelled."""
    own_page = _page_of(read, expected_scope)
    next_memory = next_memory_after(state.memory, own_page, patient_number)
    # A fetch the reader hands out again is the same read, not a second one.
    if (
        own_page is not None
        and _is_of_this_session(read, own_page, expected_scope)
        and iso_utc(datetime.fromisoformat(own_page.observed_at)) != state.observed_at
    ):
        absent = _listed_absent_reads(
            state.memory.listed_absent_reads, own_page, patient_number
        )
        next_memory = replace(next_memory, listed_absent_reads=absent)
        if absent is not None and absent >= LEFT_LIST_READS:
            return _left_list(
                patient_number=patient_number,
                clinic=clinic,
                recipients=recipients,
                stored=state.stored,
                understood=after_page_understood(own_page, next_memory),
            )
    if read.skip_reason is not None:
        if read.page is None:
            return None
        understood = after_page_understood(read.page, next_memory)
        # A clinic that called its last number between two reads goes blank.
        if (
            own_page is not None
            and read.skip_reason == "blank_after_call"
            and _may_have_been_called(own_page, patient_number)
        ):
            return _send_most_urgent(
                (MAY_HAVE_BEEN_CALLED,),
                recipients=recipients,
                stored=state.stored,
                next_memory=understood.memory,
                highest_shown=understood.highest_called,
                text=lambda message: reminder_text(
                    message, clinic=clinic, patient_number=patient_number
                ),
            )
        # A page gone blank after its calls still proves what was called.
        if (
            own_page is not None
            and read.skip_reason == "blank_after_call"
            and _never_seen(own_page, patient_number, next_memory)
        ):
            return _send_unavailable(
                patient_number=patient_number,
                clinic=clinic,
                recipients=recipients,
                stored=state.stored,
                next_memory=understood.memory,
                highest_shown=understood.highest_called,
            )
        if own_page is None or not own_page.check_in_order:
            return understood
        return _check_in_order_reminders(
            own_page,
            patient_number=patient_number,
            clinic=clinic,
            recipients=recipients,
            state=state,
            understood=understood,
        )
    if patient_number < 1:
        raise ValueError("patient_number must be positive")
    memory = state.memory
    if memory.unusable_reads < 0:
        raise ValueError("unusable_reads cannot be negative")
    stored = state.stored

    observation = read.page
    usable = reads_current_number(observation, expected_scope)
    if not usable:
        failures = memory.unusable_reads + 1
        next_memory = replace(next_memory, unusable_reads=failures)
        gate_open = after_published_start or next_memory.clinic_called
        warn = (
            failures >= UNAVAILABLE_FAILURE_THRESHOLD
            or read.verdict.reason in _WARN_AT_ONCE
        )
        if not (gate_open and warn):
            return ReminderDecision((), next_memory)
        return _send_unavailable(
            patient_number=patient_number,
            clinic=clinic,
            recipients=recipients,
            stored=stored,
            next_memory=next_memory,
            highest_shown=None,
        )

    assert observation is not None
    highest_shown = session_highest_called(observation)
    ahead = _people_ahead(observation, patient_number)
    if _never_seen(observation, patient_number, next_memory):
        due = [UNAVAILABLE]
    else:
        due = _due(
            observation, patient_number, ahead, state.memory.own_status, highest_shown
        )
    return _send_most_urgent(
        due,
        recipients=recipients,
        stored=stored,
        next_memory=next_memory,
        highest_shown=highest_shown,
        text=lambda message: reminder_text(
            message,
            clinic=clinic,
            patient_number=patient_number,
            ahead=ahead,
            highest_called=(
                highest_shown
                if message == CHECK_IN_SOON
                else observation.highest_called_number
            ),
        ),
    )


def _is_of_this_session(
    read: JudgedRead, page: QueueObservation, expected_scope: ClinicScope
) -> bool:
    """Whether the numbers on `page` are this session's, so their absence counts."""
    if read.skip_reason is None:
        return reads_current_number(page, expected_scope)
    return read.skip_reason != "unobserved_situation" and page.called_in_session is True


def _left_list(
    *,
    patient_number: int,
    clinic: str,
    recipients: Sequence[str],
    stored: StoredReminders,
    understood: ReminderDecision,
) -> ReminderDecision:
    """End the visit, telling (g) or (h) to each recipient who was not told (e).

    Only an (e) LINE accepted counts as told: any other may never have arrived.
    """
    memory = understood.memory
    kind = LEFT_LIST if memory.checked_in_shown else LEFT_LIST_NOT_CHECKED_IN
    decision = _send_most_urgent(
        (kind,),
        recipients=tuple(
            recipient
            for recipient in recipients
            if "accepted" not in stored.outcomes(recipient).get(ALMOST_TURN, ())
        ),
        stored=stored,
        next_memory=memory,
        highest_shown=understood.highest_called,
        text=lambda message: reminder_text(
            message, clinic=clinic, patient_number=patient_number
        ),
    )
    return replace(decision, ends_visit=EndReason.NUMBER_LEFT_LIST)


def _send_unavailable(
    *,
    patient_number: int,
    clinic: str,
    recipients: Sequence[str],
    stored: StoredReminders,
    next_memory: ReminderMemory,
    highest_shown: int | None,
) -> ReminderDecision:
    """The unavailable message, to each recipient not yet told, within the cap."""
    return _send_most_urgent(
        (UNAVAILABLE,),
        recipients=recipients,
        stored=stored,
        next_memory=next_memory,
        highest_shown=highest_shown,
        text=lambda kind: reminder_text(
            kind, clinic=clinic, patient_number=patient_number
        ),
    )


def _send_most_urgent(
    due: Sequence[str],
    *,
    recipients: Sequence[str],
    stored: StoredReminders,
    next_memory: ReminderMemory,
    highest_shown: int | None,
    text: Callable[[str], str],
) -> ReminderDecision:
    """Send each recipient the most urgent of `due`, unless told it, within the cap.

    `due` runs from least to most urgent. The others the recipient is owed are
    stored as skipped, so they are never sent later. A recipient already told the
    most urgent is sent none: a less urgent one, such as one cancelled for it,
    would come too late (#294).
    """
    if not due:
        return ReminderDecision((), next_memory, highest_shown)
    owed: list[Reminder] = []
    blocked: list[str] = []
    for recipient_id in recipients:
        pending = [
            message
            for message in due
            if not stored.has(recipient_id, _stored_kind(message))
        ]
        if not pending or pending[-1] != due[-1]:
            continue
        if stored.counted(recipient_id) >= REMINDER_CAP:
            blocked.append(recipient_id)
            continue
        urgent = pending[-1]
        owed.extend(
            Reminder(
                recipient_id,
                _stored_kind(message),
                text(message),
                skipped=message != urgent,
            )
            for message in pending
        )
    return ReminderDecision(tuple(owed), next_memory, highest_shown, tuple(blocked))


def _check_in_order_reminders(
    page: QueueObservation,
    *,
    patient_number: int,
    clinic: str,
    recipients: Sequence[str],
    state: ReminderState,
    understood: ReminderDecision,
) -> ReminderDecision:
    """What a check-in-order clinic's skipped read owes (#167).

    Before check-in the patient is owed (f) once, from the session's published
    start: the page need not show a call. Once any read of the visit has shown the
    number checked in or being seen, (f) is never owed (#454). After check-in (c),
    (d) and (e) follow the people ahead, 報到N minus the clinic's current 報到順序,
    once the position has moved in this session (`called_in_session`), which is
    never so when the reader cannot tell. A 敬老號 read shows no 報到順序, so the
    last known one, which the reader keeps in clinic memory, stands. A number
    being seen is owed none of them, and nothing is owed to a page read before the
    published start. The decision keeps the memory `understood` already worked out.
    """
    due = _check_in_order_due(page, patient_number, understood.memory)
    if not due.messages:
        return understood
    return _send_most_urgent(
        due.messages,
        recipients=recipients,
        stored=state.stored,
        next_memory=understood.memory,
        highest_shown=understood.highest_called,
        text=lambda message: reminder_text(
            message,
            clinic=clinic,
            patient_number=patient_number,
            ahead=due.ahead,
            check_in_position=due.check_in_position,
        ),
    )


def _check_in_order_due(
    page: QueueObservation, patient_number: int, memory: ReminderMemory
) -> _Supported:
    """The messages a check-in-order page makes due, and the figures they name.

    `memory` is what the visit remembers after this page.
    """
    nothing = _Supported(page, (), None)
    if page.before_published_start:
        return nothing
    if own_status_after(page, patient_number, None) not in CHECKED_IN_STATES:
        if memory.checked_in_shown:
            return nothing
        return _Supported(page, (CHECK_IN_ORDER,), None)
    if page.called_in_session is not True:
        return nothing
    position = (
        page.check_in_position
        if page.check_in_position is not None
        else page.last_check_in_position
    )
    ahead = _check_in_order_ahead(page, patient_number, position)
    due = [] if ahead is None else _checked_in_due(page, patient_number, ahead)
    return _Supported(page, tuple(due), ahead, position)


def _check_in_order_ahead(
    page: QueueObservation, patient_number: int, position: int | None
) -> int | None:
    """People ahead of a checked-in patient: their 報到N minus the clinic's 報到順序."""
    if position is None or page.numbers is None:
        return None
    for item in page.numbers:
        if (
            item.number == patient_number
            and item.state == "checked_in"
            and item.check_in_position is not None
        ):
            return max(item.check_in_position - position, 0)
    return None


def _due(
    observation: QueueObservation,
    patient_number: int,
    ahead: int | None,
    previous_own: NumberState | None,
    highest_called: int | None,
) -> list[str]:
    """The messages a usable read makes due, from least to most urgent.

    `ahead` is the people ahead of a checked-in patient, None for any other. Nothing
    is due for a read that lists no numbers, for a check-in-order clinic, or for a
    patient the page does not list. `highest_called` is the session's proven one: a
    page frozen from an earlier session proves none.
    """
    if observation.numbers is None or observation.check_in_order:
        return []
    own = own_status_after(observation, patient_number, None)
    if ahead is not None:
        return _checked_in_due(observation, patient_number, ahead)
    if own in NOT_CHECKED_IN_STATES:
        due = []
        if highest_called is not None:
            if 0 < patient_number - highest_called <= CHECK_IN_SOON_WITHIN:
                due.append(CHECK_IN_SOON)
            if highest_called > patient_number:
                due.append(PASSED)
        if _may_have_been_called(observation, patient_number):
            due.append(MAY_HAVE_BEEN_CALLED)
        return due
    if own == BEING_SEEN_STATE and previous_own in NOT_CHECKED_IN_STATES:
        return [BEING_SEEN]
    return []


def _may_have_been_called(page: QueueObservation, patient_number: int) -> bool:
    """Whether the number may have been called without any read seeing it (#487).

    All of it holds on one page of this session: the number is not checked in, the
    page labels it 已叫最大號, the light is another number or blank, and 預計叫號
    does not list it.
    """
    return (
        not page.check_in_order
        and page.called_in_session is True
        and page.labelled_highest_called == patient_number
        and page.current_number != patient_number
        and own_status_after(page, patient_number, None) in NOT_CHECKED_IN_STATES
        and all(call.number != patient_number for call in page.expected)
    )


def _checked_in_due(
    observation: QueueObservation, patient_number: int, ahead: int
) -> list[str]:
    """The checked-in reminders (c), (d) and (e) a checked-in patient is owed."""
    due = [CHECKED_IN]
    if ahead <= GETTING_CLOSE_AHEAD:
        due.append(GETTING_CLOSE)
    if ahead <= ALMOST_TURN_AHEAD or any(
        call.number == patient_number for call in observation.expected
    ):
        due.append(ALMOST_TURN)
    return due


def _people_ahead(observation: QueueObservation, patient_number: int) -> int | None:
    """People ahead of a checked-in patient, or None when nothing is owed.

    None for a read that lists no numbers, a check-in-order clinic (#167), and a
    patient who is not 已報到, such as one being seen.
    """
    if observation.numbers is None or observation.check_in_order:
        return None
    own = [item for item in observation.numbers if item.number == patient_number]
    if not own or own[0].state != "checked_in":
        return None
    return sum(
        1
        for item in observation.numbers
        if item.number < patient_number and item.state in CHECKED_IN_STATES
    )
