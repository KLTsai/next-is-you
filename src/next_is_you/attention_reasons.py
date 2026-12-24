"""The reasons a visit carries while it needs the organizer's attention."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from next_is_you.domain import ClinicMatch, MatchKind
from next_is_you.refusal_catalog import ConfirmedMismatch


@dataclass(frozen=True, slots=True)
class AttentionReason:
    """One reason, with what its text names beyond the visit itself."""

    code: str
    detail: Mapping[str, Any] | None = None


def confirmed_mismatch(match: ClinicMatch) -> AttentionReason | None:
    """The reason when the hospital's pages say the clinic cannot happen as set up.

    A doctor is said to have moved only with the room and session the reader
    names, never a guessed one. An answer that could not be had is no mismatch.
    """
    if match.kind is MatchKind.CANCELLED:
        return AttentionReason(ConfirmedMismatch.CANCELLED)
    if match.kind is MatchKind.MOVED and match.moved_to is not None:
        return AttentionReason(
            ConfirmedMismatch.MOVED,
            {"room": match.moved_to.room, "session": match.moved_to.session.value},
        )
    if match.kind in (
        MatchKind.NOT_SCHEDULED,
        MatchKind.SESSION_NOT_OFFERED,
        MatchKind.MOVED,
    ):
        return AttentionReason(ConfirmedMismatch.NOT_SCHEDULED)
    return None
