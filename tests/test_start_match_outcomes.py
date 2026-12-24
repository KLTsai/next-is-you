"""Start through the send gate, real registry, fake hospital transport.

Fixture/mock evidence: one test per way a hospital's reader can answer "does this
draft match the clinic schedule", asserting what the organizer observes (the Start
result), the stored source-read status, and that no outbound event was created.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSession, MatchQuery
from ntuh_reads import ScheduleRead, schedule
from ntuh_reader_support import (
    FakeSource,
    PREFLIGHT_SIM_SOURCE_DATE,
    SCHEDULE_FIRST_VISIT,
    SCHEDULE_FIXTURE,
    counts,
    gate_with_visit,
    preflight_now,
    seed_ntuh_at,
)

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

# outcome -> (draft clinic code, days after the simulated today or None for the
# first fixture day, schedule read, expected Start result, stored read)
OUTCOMES = {
    "matched": (
        "03/合成醫師甲/角膜",
        None,
        True,
        {"state": "active"},
        ("unavailable", "no_observation"),
    ),
    "not_scheduled": (
        "99/陌生醫師/角膜",
        None,
        True,
        {"error": "doctor_not_scheduled"},
        ("unavailable", "no_observation"),
    ),
    # The doctor's one clinic that day is in room 03, not 99 (#392).
    "moved": (
        "99/合成醫師甲/角膜",
        None,
        True,
        {
            "error": "clinic_combo_mismatch",
            "doctor": "合成醫師甲",
            "room": "03",
            "session": "morning",
        },
        ("unavailable", "no_observation"),
    ),
    "cancelled": (
        "07/合成醫師丙/教學門診",
        None,
        True,
        {"error": "clinic_cancelled_at_start"},
        ("unavailable", "no_observation"),
    ),
    "not_yet_published": (
        "03/合成醫師甲/角膜",
        20,
        True,
        {
            "error": "visit_date_out_of_schedule_window",
            "schedule_end": "2026-11-23",
            "release_time": "2026-11-15T00:00:00+08:00",
        },
        # Ticket #101: the refused draft is kept unchanged, so the status stays
        # what a fresh draft carries.
        ("unavailable", "no_observation"),
    ),
    "unavailable": (
        "03/合成醫師甲/角膜",
        None,
        False,
        {"error": "schedule_unavailable"},
        ("unavailable", "schema_drift"),
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", list(OUTCOMES))
async def test_start_reports_each_clinic_match_outcome(outcome: str) -> None:
    code, days_ahead, has_schedule, expected, stored = OUTCOMES[outcome]
    # Without a schedule, the schedule page did not read as one.
    read = SCHEDULE_FIXTURE if has_schedule else schedule(status="schema_drift")
    source = FakeSource(schedule=read)
    database, gate = await gate_with_visit(source)
    visit_day = (
        SCHEDULE_FIRST_VISIT
        if days_ahead is None
        else PREFLIGHT_SIM_SOURCE_DATE + timedelta(days=days_ahead)
    )
    await seed_ntuh_at(
        database, gate, "v", visit_day, clinic_code=code, session="morning"
    )

    result = await gate.start_visit("v", preflight_now().isoformat())

    assert result == expected
    if outcome == "not_yet_published":
        # The reader refuses the day without contacting the hospital.
        assert source.urls == []
    assert counts(database, "v")[:2] == stored
    events = database.connection.execute("SELECT COUNT(*) FROM outbound_events")
    assert events.fetchone()[0] == 0


def _every_clinic_cancelled(read: ScheduleRead) -> ScheduleRead:
    """The schedule with every clinic marked as a typhoon cancellation."""
    return schedule(*(replace(row, status="颱風停診") for row in read.rows))


@pytest.mark.asyncio
async def test_start_says_cancelled_when_the_hospital_cancelled_every_clinic() -> None:
    """A fully cancelled day is "cancelled" (#149), not "schedule unavailable",
    so the organizer is not told to retry (fixture/mock)."""
    source = FakeSource(schedule=_every_clinic_cancelled(SCHEDULE_FIXTURE))
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(
        database,
        gate,
        "v",
        SCHEDULE_FIRST_VISIT,
        clinic_code="03/合成醫師甲/角膜",
        session="morning",
    )

    result = await gate.start_visit("v", preflight_now().isoformat())

    assert result == {"error": "clinic_cancelled_at_start"}
    # Start leaves the stored source-read status as it was (#394).
    assert counts(database, "v")[:2] == ("unavailable", "no_observation")
    events = database.connection.execute("SELECT COUNT(*) FROM outbound_events")
    assert events.fetchone()[0] == 0


@pytest.mark.asyncio
async def test_start_refuses_an_unparseable_clinic_code_without_asking_the_hospital() -> (
    None
):
    """#98 behavior change: a malformed code is refused before any read, and the
    draft keeps its code (fixture/mock). Wording and early detection: #110."""
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(
        database,
        gate,
        "v",
        SCHEDULE_FIRST_VISIT,
        clinic_code="not a clinic code",
        session="morning",
    )

    result = await gate.start_visit("v", preflight_now().isoformat())

    assert result == {"error": "observation_invalid"}
    assert source.urls == []
    stored = database.connection.execute(
        "SELECT clinic_code, state FROM visits WHERE id = 'v'"
    ).fetchone()
    assert tuple(stored) == ("not a clinic code", "draft")
    events = database.connection.execute("SELECT COUNT(*) FROM outbound_events")
    assert events.fetchone()[0] == 0


CANCELLED = AttentionReason("clinic_cancelled")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "refusal", "expected"),
    [
        # The schedule lists the clinic, so the day-before cancellation no
        # longer holds, even though Start then finds no one to notify.
        ("03/合成醫師甲/角膜", "ineligible_recipients", {}),
        # The clinic is still not on the schedule, so the reason stays.
        ("99/陌生醫師/角膜", "doctor_not_scheduled", {"v": (CANCELLED,)}),
    ],
)
async def test_only_a_matched_start_clears_a_confirmed_mismatch(
    code: str, refusal: str, expected: dict
) -> None:
    """#394: the page shows only what is still wrong (captain, 2026-12-08).
    Fixture/mock evidence."""
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    database, gate = await gate_with_visit(source)
    repository = await seed_ntuh_at(
        database, gate, "v", SCHEDULE_FIRST_VISIT, clinic_code=code, session="morning"
    )
    saved = MatchQuery(
        hospital="ntuh-main",
        department_code="OPH",
        visit_date=SCHEDULE_FIRST_VISIT,
        session=ClinicSession.MORNING,
        clinic_code=code,
    )
    await repository.raise_attention_reason(
        "v", CANCELLED, guard=still_the_draft_of("v", saved), now=preflight_now()
    )
    assert await gate.withdraw_recipient("r1", preflight_now().isoformat())

    result = await gate.start_visit("v", preflight_now().isoformat())

    assert result == {"error": refusal}
    assert await repository.attention_reasons() == expected


@pytest.mark.asyncio
async def test_start_refuses_a_clinic_to_be_chosen_without_asking_the_hospital() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "draft", SCHEDULE_FIRST_VISIT, clinic_code=None)

    result = await gate.start_visit("draft", preflight_now().isoformat())

    assert result == {"error": "clinic_not_chosen"}
    assert source.requests == []
    assert counts(database, "draft")[2] == 0
