"""Which reminders a read owes each recipient, and what the visit remembers.

One module owns the rule: the reminder kinds, their thresholds and texts, sending each
kind at most once, the reminder cap and the unavailable message's trigger. It is pure.
The caller loads the visit's `ReminderState` from storage, passes the read in, and
commits the returned `ReminderDecision` in one atomic write
(`VisitRepository.commit_reminders`). Whether a kind was already sent, or skipped,
is read from the stored reminders, so a tick cut off before its commit neither
repeats nor loses a reminder on the next run.

Notices to an organizer are not reminders: they do not count toward the cap.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

from next_is_you.domain import ClinicScope, QueueObservation
from next_is_you.read_verdict import JudgedRead, reads_current_number

UNAVAILABLE = "unavailable"
# The reminder kinds of #136, in its letter order (a) to (h). Each is stored at most
# once per recipient and visit; `passed` also covers "being seen while not checked in".
REMINDER_KINDS = (
    "check_in_soon",
    "passed",
    "checked_in",
    "getting_close",
    "almost_turn",
    "check_in_order",
    "left_list",
    "left_list_not_checked_in",
)
# Organizer notices are stored beside the reminders but are not reminders: they
# never count toward the cap (#152 writes them).
ORGANIZER_NOTICE_KINDS = ("first_notice", "final_notice", "recovery_notice")
# Reminders of these kinds and the unavailable message together, per recipient and
# visit. It counts reminders, never LINE retries, and not the skipped ones. The
# database enforces it too.
REMINDER_CAP = 8
UNAVAILABLE_FAILURE_THRESHOLD = 3
# The checked-in reminders (#136 c, d, e), least to most urgent. A read owes the
# kinds whose condition holds and that are not stored yet; only the most urgent is
# sent and the others are stored as skipped.
CHECKED_IN, GETTING_CLOSE, ALMOST_TURN = "checked_in", "getting_close", "almost_turn"
CHECKED_IN_KINDS = (CHECKED_IN, GETTING_CLOSE, ALMOST_TURN)
GETTING_CLOSE_AHEAD = 8
ALMOST_TURN_AHEAD = 5
UNAVAILABLE_TEXT = "目前無法取得診間候診進度，請留意現場叫號。"


def reminder_text(
    kind: str,
    *,
    clinic: str,
    patient_number: int,
    ahead: int,
    highest_called: int | None,
) -> str:
    """The message of a checked-in reminder; the one place that words them.

    Every message starts with the clinic and the patient number. 已叫最大號 is
    named only when the read reports one.
    """
    head = f"{clinic}：{patient_number} 號"
    called = f"已叫最大號 {highest_called}，" if highest_called is not None else ""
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
    raise ValueError(f"no checked-in text for {kind!r}")


@dataclass(frozen=True, slots=True)
class ReminderMemory:
    """What the rules remember about a running visit between reads."""

    # Reads in a row that gave no usable number.
    unusable_reads: int = 0


@dataclass(frozen=True, slots=True)
class StoredReminders:
    """The reminders already stored for one visit, whatever became of them."""

    _outcomes: Mapping[str, Mapping[str, tuple[str, ...]]]

    @classmethod
    def from_rows(cls, rows: Iterable[tuple[str, str, str]]) -> StoredReminders:
        """Build from `(recipient id, kind, outcome)` triples."""
        grouped: dict[str, dict[str, list[str]]] = {}
        for recipient_id, kind, outcome in rows:
            grouped.setdefault(recipient_id, {}).setdefault(kind, []).append(outcome)
        return cls(
            {
                recipient: {kind: tuple(outcomes) for kind, outcomes in kinds.items()}
                for recipient, kinds in grouped.items()
            }
        )

    def has(self, recipient_id: str, kind: str) -> bool:
        return kind in self._outcomes.get(recipient_id, {})

    def outcomes(self, recipient_id: str) -> dict[str, tuple[str, ...]]:
        """Each stored kind of one recipient, with the outcome of each reminder."""
        return dict(self._outcomes.get(recipient_id, {}))

    def counted(self, recipient_id: str) -> int:
        """Reminders that count toward the cap of 8."""
        return sum(
            1
            for kind, outcomes in self._outcomes.get(recipient_id, {}).items()
            if kind not in ORGANIZER_NOTICE_KINDS
            for outcome in outcomes
            if outcome != "skipped"
        )


@dataclass(frozen=True, slots=True)
class ReminderState:
    """Everything the decision reads about one visit from storage."""

    memory: ReminderMemory
    stored: StoredReminders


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


def session_highest_called(observation: QueueObservation | None) -> int | None:
    """The highest called to show the organizer, or None when this read has none.

    Only a page the clinic has called on in this session counts: a highest called
    left over from the frozen state is not this session's.
    """
    if observation is None or observation.called_in_session is not True:
        return None
    return observation.highest_called_number


def after_page_understood(progress: QueueObservation | None) -> ReminderDecision:
    """A page was read and understood but names no number: nothing is owed.

    It ends a run of unusable reads. `progress` is the page's facts, whose highest
    called is kept for the organizer.
    """
    return ReminderDecision((), ReminderMemory(0), session_highest_called(progress))


def after_start_read(observation: QueueObservation) -> ReminderDecision:
    """A visit starts on a usable read: nothing is owed and the unusable run ends."""
    return ReminderDecision((), ReminderMemory(0), session_highest_called(observation))


def decide_reminders(
    *,
    expected_scope: ClinicScope,
    clinic: str,
    patient_number: int,
    read: JudgedRead,
    recipients: Sequence[str],
    state: ReminderState,
) -> ReminderDecision | None:
    """Decide the reminders one scheduled read owes each of `recipients`.

    `read` is the judged read. A skipped read describes where the clinic is in its
    own day and never a failed read: it owes nothing, ends a run of unusable reads
    when it carried a page, and decides nothing (None) when it carried none. Any
    other read is judged by whether its page names a number to compare.

    `recipients` must already exclude recipients removed or withdrawn. `clinic`
    is how the messages name the clinic.

    A checked-in patient is owed (c) on the first usable read, (d) once 8 or
    fewer people are ahead and (e) once 5 or fewer are, or the number is listed
    in 預計叫號. People ahead are the listed numbers below the patient's whose
    status is 已報到 or 看診中. Each kind is sent once per recipient: when
    several are due in one read only the most urgent is sent and the others are
    stored as skipped. The current light alone owes nothing, a read that lists
    no numbers owes nothing (it is never 0 ahead), and neither does a patient
    who is not checked in, including one being seen.

    The unavailable message is owed once, to each recipient, on the third unusable
    read in a row. Reminders for the same recipient stop at ``REMINDER_CAP``.
    """
    if read.skip_reason is not None:
        return None if read.page is None else after_page_understood(read.page)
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
        next_memory = ReminderMemory(failures)
        if failures != UNAVAILABLE_FAILURE_THRESHOLD:
            return ReminderDecision((), next_memory)
        owed: list[Reminder] = []
        blocked: list[str] = []
        for recipient_id in recipients:
            if stored.has(recipient_id, UNAVAILABLE):
                continue
            if stored.counted(recipient_id) >= REMINDER_CAP:
                blocked.append(recipient_id)
                continue
            owed.append(Reminder(recipient_id, UNAVAILABLE, UNAVAILABLE_TEXT))
        return ReminderDecision(tuple(owed), next_memory, None, tuple(blocked))

    assert observation is not None
    next_memory = ReminderMemory(0)
    highest_shown = session_highest_called(observation)
    ahead = _people_ahead(observation, patient_number)
    if ahead is None:
        return ReminderDecision((), next_memory, highest_shown)
    due = [CHECKED_IN]
    if ahead <= GETTING_CLOSE_AHEAD:
        due.append(GETTING_CLOSE)
    if ahead <= ALMOST_TURN_AHEAD or any(
        call.number == patient_number for call in observation.expected
    ):
        due.append(ALMOST_TURN)
    owed = []
    blocked = []
    highest_called = observation.highest_called_number
    for recipient_id in recipients:
        # `due` runs from least to most urgent, so the last pending kind is sent.
        pending = [kind for kind in due if not stored.has(recipient_id, kind)]
        if not pending:
            continue
        if stored.counted(recipient_id) >= REMINDER_CAP:
            blocked.append(recipient_id)
            continue
        urgent = pending[-1]
        owed.extend(
            Reminder(
                recipient_id,
                kind,
                reminder_text(
                    kind,
                    clinic=clinic,
                    patient_number=patient_number,
                    ahead=ahead,
                    highest_called=highest_called,
                ),
                skipped=kind != urgent,
            )
            for kind in pending
        )
    return ReminderDecision(tuple(owed), next_memory, highest_shown, tuple(blocked))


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
        if item.number < patient_number
        and item.state in ("checked_in", "in_consultation")
    )
