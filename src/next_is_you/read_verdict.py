"""Whether one read is usable for following the clinic, and if not, why.

One read result (an observation, a skipped read, a failed read or nothing),
the visit's clinic scope and the time give a verdict: usable or not, with the
status and reason the visit stores. The verdict says how one read went, never
whether a visit needs attention.

Start, the scheduled progress read and the reminder decision ask this module.
It owns the freshness rule, the scope and trust checks, the current-number
check and the mapping of reads that are not failures.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from next_is_you.domain import (
    ClinicScope,
    MovedTo,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
)
from next_is_you.refusal_catalog import SourceReadReason, SourceReadStatus

# A read observed longer ago than this, or in the future, is stale. The sample
# parsers and the reader's cache-reuse window import it from here.
FRESH_MAX_AGE = timedelta(minutes=2)


@dataclass(frozen=True, slots=True)
class ReadVerdict:
    """`status` and `reason` are None for a skipped read that records nothing."""

    usable: bool
    status: SourceReadStatus | None
    reason: SourceReadReason | None


@dataclass(frozen=True, slots=True)
class JudgedRead:
    """One read result with its verdict and the page it carried, if any.

    `page` is the page's facts: the observation itself whatever its verdict (a
    stale read keeps its page), a skipped read's progress (which may be None),
    and None for a failed or refused read or no read. `skip_reason` is the
    skipped read's own reason, None for any other read.
    """

    verdict: ReadVerdict
    page: QueueObservation | None
    skip_reason: str | None = None
    # The list was read and the visit's card is not among its cards.
    card_absent: bool = False
    # A failed read whose list still showed the visit's one card.
    card_found: bool = False
    substitute_doctor: bool = False
    # Where the visit's doctor moved, when the list makes it certain.
    moved_to: MovedTo | None = None


def reads_current_number(
    observation: QueueObservation | None, expected: ClinicScope
) -> bool:
    """Whether the observation's current number can be compared, at any age.

    The scope must be the expected one and the source's current number trusted
    and a positive whole number.
    """
    return (
        observation is not None
        and observation.scope == expected
        and observation.trustworthy_current
        and _is_number(observation.current_number)
    )


def judge_read(
    read: QueueObservation | ReadSkipped | ReadFailed | SourceRefused | None,
    expected: ClinicScope,
    now: datetime,
) -> ReadVerdict:
    """Judge one read result of the clinic `expected` at the time `now`."""
    if read is None:
        return _unusable(SourceReadStatus.UNAVAILABLE, SourceReadReason.NO_OBSERVATION)
    if isinstance(read, ReadFailed):
        return _unusable(read.status, read.reason)
    if isinstance(read, SourceRefused):
        return _unusable(SourceReadStatus.UNAVAILABLE, SourceReadReason.ACCESS_DENIED)
    if isinstance(read, ReadSkipped):
        return _skipped(read)
    return _observation(read, expected, now)


def judged_read(
    read: QueueObservation | ReadSkipped | ReadFailed | SourceRefused | None,
    expected: ClinicScope,
    now: datetime,
) -> JudgedRead:
    """Judge one read result and keep the page it carried."""
    verdict = judge_read(read, expected, now)
    if isinstance(read, QueueObservation):
        return JudgedRead(verdict, read)
    if isinstance(read, ReadSkipped):
        return JudgedRead(
            verdict,
            read.progress,
            read.reason,
            read.card_absent,
            moved_to=read.moved_to,
        )
    if isinstance(read, ReadFailed):
        return JudgedRead(
            verdict,
            None,
            card_absent=read.card_absent,
            card_found=read.card_found,
            substitute_doctor=read.substitute_doctor,
            moved_to=read.moved_to,
        )
    return JudgedRead(verdict, None)


def _observation(
    observation: QueueObservation, expected: ClinicScope, now: datetime
) -> ReadVerdict:
    try:
        observed_at = _aware(observation.observed_at)
    except (AttributeError, TypeError, ValueError):
        return _unusable(SourceReadStatus.INVALID, SourceReadReason.INVALID_DATA)
    if observed_at > now or now - observed_at > FRESH_MAX_AGE:
        return _unusable(SourceReadStatus.STALE, SourceReadReason.STALE_SAMPLE)
    if observation.scope != expected:
        return _unusable(
            SourceReadStatus.SCOPE_MISMATCH, SourceReadReason.SCOPE_MISMATCH
        )
    if not observation.trustworthy_current:
        return _unusable(SourceReadStatus.UNTRUSTED, SourceReadReason.UNTRUSTED_SOURCE)
    if not _is_number(observation.current_number):
        return _unusable(SourceReadStatus.INVALID, SourceReadReason.INVALID_DATA)
    # The visit keeps running; the reason tells the organizer who is seeing
    # patients so they can decide.
    reason = (
        SourceReadReason.SUBSTITUTE_DOCTOR
        if observation.substitute_doctor
        else SourceReadReason.NONE
    )
    return ReadVerdict(True, SourceReadStatus.USABLE, reason)


def _skipped(skipped: ReadSkipped) -> ReadVerdict:
    """A reader outcome that is not a failure: the clinic's own day, or not due.

    `card_not_listed` is a card the hospital has not listed before the
    session's published start. `clinic_not_started`, `check_in_order` and
    `unobserved_situation` have no number yet; `blank_after_call` and
    `clinic_quiet` have none left. Any other reason (`not_due`) records
    nothing and leaves the stored status untouched.
    """
    unavailable = SourceReadStatus.UNAVAILABLE
    if skipped.reason == "card_not_listed":
        return _unusable(unavailable, SourceReadReason.CARD_NOT_FOUND)
    if skipped.reason in (
        "clinic_not_started",
        "check_in_order",
        "unobserved_situation",
    ):
        if skipped.substitute_doctor:
            return _unusable(unavailable, SourceReadReason.SUBSTITUTE_DOCTOR)
        if skipped.reason == "clinic_not_started" and _blank_page(skipped.progress):
            return _unusable(unavailable, SourceReadReason.CLINIC_NOT_STARTED)
        return _unusable(unavailable, SourceReadReason.NO_OBSERVATION)
    if skipped.reason in ("blank_after_call", "clinic_quiet"):
        return _unusable(unavailable, SourceReadReason.EMPTY_RESULT)
    return ReadVerdict(False, None, None)


def _blank_page(progress: QueueObservation | None) -> bool:
    """Whether a progress page was read and shows neither a light nor a highest called.

    A list card carries no `numbers`, and a check-in-order clinic's light is not
    a called number, so neither proves that the clinic has not started.
    """
    return (
        progress is not None
        and progress.numbers is not None
        and not progress.check_in_order
        and progress.current_number is None
        and progress.highest_called_number is None
    )


def _unusable(
    status: SourceReadStatus | str, reason: SourceReadReason | str
) -> ReadVerdict:
    return ReadVerdict(False, SourceReadStatus(status), SourceReadReason(reason))


def _is_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _aware(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("observation times must be timezone-aware")
    return parsed
