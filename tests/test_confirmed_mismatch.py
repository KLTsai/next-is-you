"""Which reader answers are a confirmed mismatch, one row per case (#394).

Fixture/mock evidence: a pure function, no network.
"""

from __future__ import annotations

import pytest

from next_is_you.attention_reasons import AttentionReason, confirmed_mismatch
from next_is_you.domain import ClinicMatch, ClinicSession, MatchKind, MovedTo

NOT_SCHEDULED = AttentionReason("clinic_not_scheduled")

CASES = {
    "not scheduled": (ClinicMatch(MatchKind.NOT_SCHEDULED), NOT_SCHEDULED),
    "session not offered": (ClinicMatch(MatchKind.SESSION_NOT_OFFERED), NOT_SCHEDULED),
    "cancelled": (
        ClinicMatch(MatchKind.CANCELLED),
        AttentionReason("clinic_cancelled"),
    ),
    "moved": (
        ClinicMatch(MatchKind.MOVED, moved_to=MovedTo("09", ClinicSession.AFTERNOON)),
        AttentionReason("doctor_moved", {"room": "09", "session": "afternoon"}),
    ),
    "moved with no room named": (ClinicMatch(MatchKind.MOVED), NOT_SCHEDULED),
    "matched": (ClinicMatch(MatchKind.MATCHED, "03/甲/角膜"), None),
    "not yet published": (ClinicMatch(MatchKind.NOT_YET_PUBLISHED), None),
    "unreadable": (ClinicMatch(MatchKind.UNAVAILABLE, reason="timeout"), None),
    "another hospital's visit": (
        ClinicMatch(MatchKind.UNAVAILABLE, reason="scope_mismatch"),
        None,
    ),
    "a date that is past": (
        ClinicMatch(MatchKind.UNAVAILABLE, reason="visit_date_past"),
        None,
    ),
    "no clinic schedule": (ClinicMatch(MatchKind.NOT_APPLICABLE), None),
}


@pytest.mark.parametrize("match, expected", CASES.values(), ids=CASES.keys())
def test_confirmed_mismatch(match, expected) -> None:
    assert confirmed_mismatch(match) == expected


def test_the_table_covers_every_kind_of_answer() -> None:
    assert {match.kind for match, _ in CASES.values()} == set(MatchKind)
