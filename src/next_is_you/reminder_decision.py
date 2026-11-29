"""Which reminders a read owes each recipient, and what the visit remembers.

One module owns the rule: the reminder kinds, their thresholds, sending each kind
at most once, the reminder cap and the unavailable message's trigger. It is pure.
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
from next_is_you.read_verdict import reads_current_number

NEAR = "near"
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
# Reminders of these kinds and the unavailable message together, per recipient and
# visit. It counts reminders, never LINE retries, and not the skipped ones. The
# database enforces it too.
REMINDER_CAP = 8
# The legacy near reminder has its own cap, until #165 removes the rule.
NEAR_DISTANCE = 3
NEAR_REMINDER_CAP = 20
UNAVAILABLE_FAILURE_THRESHOLD = 3
TEXTS = {
    NEAR: "候診進度已接近您的號碼，請留意現場叫號。",
    UNAVAILABLE: "目前無法取得診間候診進度，請留意現場叫號。",
}


@dataclass(frozen=True, slots=True)
class ReminderMemory:
    """What the rules remember about a running visit between reads."""

    # The last usable scheduled read; None before any has happened.
    last_observed_number: int | None = None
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

    def near_count(self, recipient_id: str) -> int:
        """Near reminders created, whatever their outcome, superseded ones too."""
        return len(self._outcomes.get(recipient_id, {}).get(NEAR, ()))

    def counted(self, recipient_id: str) -> int:
        """Reminders that count toward the cap of 8."""
        return sum(
            1
            for kind, outcomes in self._outcomes.get(recipient_id, {}).items()
            if kind != NEAR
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
    # The number a usable read showed, or None when it showed none.
    current_number: int | None = None
    # Recipients whose reminder the cap of 8 stopped.
    cap_blocked: tuple[str, ...] = ()


def after_page_understood(memory: ReminderMemory) -> ReminderDecision:
    """A page was read and understood but names no number: nothing is owed.

    It ends a run of unusable reads and leaves the last observed number as it was.
    """
    return ReminderDecision((), ReminderMemory(memory.last_observed_number, 0))


def after_start_read(memory: ReminderMemory, current_number: int) -> ReminderDecision:
    """A visit starts on a usable read: nothing is owed and the unusable run ends.

    It is not a scheduled read, so the last observed number stays as it was.
    """
    return ReminderDecision(
        (), ReminderMemory(memory.last_observed_number, 0), current_number
    )


def decide_reminders(
    *,
    expected_scope: ClinicScope,
    patient_number: int,
    observation: QueueObservation | None,
    recipients: Sequence[str],
    state: ReminderState,
) -> ReminderDecision:
    """Decide the reminders one scheduled read owes each of `recipients`.

    `recipients` must already exclude recipients removed or withdrawn.

    A near reminder is owed to a recipient when the read is usable, the current
    number is inside the near window (1..``NEAR_DISTANCE`` numbers before the
    patient number) and it differs from the last usable scheduled read. Entering
    the window, moving forward or backward inside it, and re-entering after
    leaving all qualify, because only equality to the prior read suppresses a
    reminder. A recipient at ``NEAR_REMINDER_CAP`` gets no further one.

    The unavailable message is owed once, to each recipient, on the third unusable
    read in a row. Reminders for the same recipient stop at ``REMINDER_CAP``.
    """
    if patient_number < 1:
        raise ValueError("patient_number must be positive")
    memory = state.memory
    if memory.unusable_reads < 0:
        raise ValueError("unusable_reads cannot be negative")
    stored = state.stored

    usable = reads_current_number(observation, expected_scope)
    if not usable:
        failures = memory.unusable_reads + 1
        next_memory = ReminderMemory(memory.last_observed_number, failures)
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
            owed.append(Reminder(recipient_id, UNAVAILABLE, TEXTS[UNAVAILABLE]))
        return ReminderDecision(tuple(owed), next_memory, None, tuple(blocked))

    assert observation is not None
    current_number = observation.current_number
    assert current_number is not None
    next_memory = ReminderMemory(current_number, 0)
    in_window = 1 <= patient_number - current_number <= NEAR_DISTANCE
    moved = current_number != memory.last_observed_number
    if not (in_window and moved):
        return ReminderDecision((), next_memory, current_number)
    return ReminderDecision(
        tuple(
            Reminder(recipient_id, NEAR, TEXTS[NEAR])
            for recipient_id in recipients
            if stored.near_count(recipient_id) < NEAR_REMINDER_CAP
        ),
        next_memory,
        current_number,
    )
