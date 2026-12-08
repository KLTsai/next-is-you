"""The reasons a visit carries while it needs the organizer's attention."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AttentionReason:
    """One reason, with what its text names beyond the visit itself."""

    code: str
    detail: Mapping[str, str] | None = None
