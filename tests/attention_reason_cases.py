"""One browser journey case for every attention reason (#394).

`test_attention_reason_journeys.py` runs the daily recheck once per case, and
`test_refusal_catalog.py` fails when this list and the backend catalog differ,
so a new attention reason needs a case here. A case states what the hospital's
reader answers and what the organizer must then read on the draft card.

This module does not import the browser tooling, so the catalog test runs
without it.
"""

from __future__ import annotations

from dataclasses import dataclass

from next_is_you.domain import ClinicMatch, ClinicSession, MatchKind, MovedTo


@dataclass(frozen=True, kw_only=True)
class AttentionReasonCase:
    code: str
    # What the daily recheck is answered with.
    answer: ClinicMatch
    text: str
    next_step: str


ATTENTION_REASON_CASES: tuple[AttentionReasonCase, ...] = (
    AttentionReasonCase(
        code="clinic_not_scheduled",
        answer=ClinicMatch(MatchKind.NOT_SCHEDULED),
        text="院方門診表上，這天沒有這位醫師的此診",
        next_step="請核對掛號資料，再重新選擇門診。",
    ),
    AttentionReasonCase(
        code="clinic_cancelled",
        answer=ClinicMatch(MatchKind.CANCELLED),
        text="院方公告此診停診",
        next_step="請改掛其他日期的門診。",
    ),
    AttentionReasonCase(
        code="doctor_moved",
        answer=ClinicMatch(
            MatchKind.MOVED, moved_to=MovedTo("09", ClinicSession.AFTERNOON)
        ),
        text="這位醫師這天改到午診 09 診",
        next_step="請核對掛號資料，再重新選擇門診。",
    ),
)
