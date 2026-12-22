"""Issue #135: a visit finds its card on the visit day, or its organizer is told.

Fixture/mock evidence: Start and the scheduled tick run through the send gate, the
real registry and a fake hospital transport. The cards use the shape NTUH showed
on 2026-11-20 (`03 診`, `普通門診`) and the clinic code a schedule-picked visit
stores (`03/醫師/角膜`, the room without 診 and the schedule's 診別).
"""

from __future__ import annotations


import pytest

from ntuh_reads import card, listing, of_doctor, plus, with_rows
from ntuh_reader_support import (
    DAY,
    FakeSource,
    PAGE,
    SCHEDULE_FIXTURE,
    counts,
    gate_with_visit,
    page_with,
    seed_ntuh_at,
    taipei,
)
from visit_day_support import (
    SwitchableSource,
    VISIT_DAY,
    at,
    started_three_days_ahead,
    tick_every_minute,
)

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

SCHEDULE_FORM = "11/合成醫師丙/角膜"


@pytest.mark.asyncio
async def test_a_schedule_picked_draft_started_on_the_visit_day_is_accepted() -> None:
    # No `11診` seeding shortcut: the stored code is what the schedule parser makes.
    source = FakeSource(PAGE)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)

    assert await gate.start_visit("v", taipei(14, 0).isoformat()) == {"state": "active"}
    assert counts(database, "v")[:2] == ("usable", "none")


@pytest.mark.asyncio
async def test_a_same_day_start_before_the_first_number_is_accepted() -> None:
    source = FakeSource(page_with(""))
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)

    assert await gate.start_visit("v", taipei(9, 0).isoformat()) == {"state": "active"}
    assert counts(database, "v")[:2] == ("unavailable", "no_observation")


@pytest.mark.asyncio
async def test_the_visit_runs_once_numbers_appear_after_an_early_start() -> None:
    # Patient 28; the clinic has not called at Start, then shows 025.
    source = SwitchableSource(page_with(""), links=False)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)
    assert await gate.start_visit("v", taipei(9, 0).isoformat()) == {"state": "active"}

    # The card shows nothing and has no page to read, so it is read every 5 minutes.
    for minute in (30, 32):
        waiting = await gate.scheduled_tick(taipei(12, minute).isoformat())
        assert waiting["events_created"] == 0
    source.page = PAGE
    called = await gate.scheduled_tick(taipei(12, 35).isoformat())
    # The card lists no numbers, so it owes no one a reminder.
    assert called["events_created"] == 0
    assert counts(database, "v")[:2] == ("usable", "none")


@pytest.mark.asyncio
async def test_a_visit_started_three_days_ahead_is_read_from_the_card_on_its_day() -> (
    None
):
    source = SwitchableSource(
        listing(card("03 診", "合成醫師甲", "普通門診", "012")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    tick = await gate.scheduled_tick(at(VISIT_DAY, 9, 0).isoformat())

    assert tick["events_created"] == 0
    assert counts(database, "v")[:2] == ("usable", "none")


@pytest.mark.asyncio
async def test_a_doctor_absent_on_the_day_needs_attention_with_the_reason() -> None:
    source = SwitchableSource(
        listing(card("05 診", "合成醫師己", "普通門診", "012")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    tick = await gate.scheduled_tick(at(VISIT_DAY, 8, 0).isoformat())

    assert tick["events_created"] == 0
    assert counts(database, "v")[:2] == ("unavailable", "card_not_found")


@pytest.mark.asyncio
async def test_an_unlisted_card_sends_nothing_before_the_session_start() -> None:
    # A card that is not listed when the reads begin at 08:00 is not a failed read
    # until the published start. The family must not get a LINE message before it.
    source = SwitchableSource(
        listing(card("05 診", "合成醫師己", "普通門診", "")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    created = await tick_every_minute(gate, at(VISIT_DAY, 0, 0), at(VISIT_DAY, 8, 59))

    assert created == 0
    assert counts(database, "v") == ("unavailable", "card_not_found", 0)
    snapshot = await gate.test_snapshot()
    assert snapshot["events"] == []


@pytest.mark.asyncio
async def test_an_unlisted_card_counts_as_unusable_once_the_session_has_started() -> (
    None
):
    # Past the published morning start (09:00), a card that is still missing is
    # an unusable read, and three of them reach the family's unavailable message.
    source = SwitchableSource(
        listing(card("05 診", "合成醫師己", "普通門診", "")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    await tick_every_minute(gate, at(VISIT_DAY, 8, 50), at(VISIT_DAY, 9, 20))

    assert counts(database, "v")[:2] == ("unavailable", "card_not_found")
    snapshot = await gate.test_snapshot()
    assert [event["event_kind"] for event in snapshot["events"]] == ["unavailable"]


@pytest.mark.asyncio
async def test_a_substitute_card_runs_the_visit_and_marks_it() -> None:
    source = SwitchableSource(
        listing(card("03 診", "住院醫師(代)", "普通門診", "012")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    tick = await gate.scheduled_tick(at(VISIT_DAY, 9, 0).isoformat())

    assert tick["events_created"] == 0
    assert counts(database, "v")[:2] == ("usable", "substitute_doctor")


@pytest.mark.asyncio
async def test_a_substitute_card_before_the_first_number_is_marked_not_silent() -> None:
    source = SwitchableSource(
        listing(card("03 診", "住院醫師(代)", "普通門診", "")),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    tick = await gate.scheduled_tick(at(VISIT_DAY, 8, 0).isoformat())

    assert tick["events_created"] == 0
    assert counts(database, "v")[:2] == ("unavailable", "substitute_doctor")


@pytest.mark.asyncio
async def test_two_cards_that_could_match_warn_from_the_published_start() -> None:
    source = SwitchableSource(
        listing(
            card("03 診", "合成醫師甲", "普通門診", "012"),
            card("03 診", "合成醫師甲", "醫師約診", "013"),
        ),
        schedule=SCHEDULE_FIXTURE,
    )
    database, gate = await started_three_days_ahead(source)

    early = await gate.scheduled_tick(at(VISIT_DAY, 8, 0).isoformat())
    assert early["events_created"] == 0
    assert counts(database, "v")[:2] == ("invalid", "ambiguous_match")

    started = await gate.scheduled_tick(at(VISIT_DAY, 9, 0).isoformat())
    later = await gate.scheduled_tick(at(VISIT_DAY, 9, 10).isoformat())

    assert (started["events_created"], later["events_created"]) == (1, 0)
    assert [
        event["event_kind"] for event in (await gate.test_snapshot())["events"]
    ] == ["unavailable"]


@pytest.mark.asyncio
async def test_a_same_day_start_with_two_matching_cards_is_refused_without_a_guess() -> (
    None
):
    source = FakeSource(plus(PAGE, card("11 診", "合成醫師丙", "普通門診", "031")))
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)

    result = await gate.start_visit("v", taipei(14, 0).isoformat())

    assert result == {"error": "clinic_ambiguous"}
    assert counts(database, "v")[:2] == ("invalid", "ambiguous_match")
    snapshot = await gate.test_snapshot()
    assert snapshot["events"] == []


@pytest.mark.asyncio
async def test_same_day_start_maps_roster_change_ambiguity_to_typed_refusal() -> None:
    source = FakeSource(
        PAGE, plus(PAGE, card("11 診", "合成醫師丙", "普通門診", "031"))
    )
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)

    result = await gate.start_visit("v", taipei(14, 0).isoformat())

    assert result == {"error": "clinic_ambiguous"}
    assert counts(database, "v")[:2] == ("invalid", "ambiguous_match")


@pytest.mark.asyncio
async def test_a_same_day_start_on_a_substitute_card_is_accepted_and_marked() -> None:
    source = FakeSource(with_rows(PAGE, of_doctor("合成醫師丙"), doctor="住院醫師(代)"))
    database, gate = await gate_with_visit(source)
    repository = await seed_ntuh_at(database, gate, "v", DAY, clinic_code=SCHEDULE_FORM)

    assert await gate.start_visit("v", taipei(14, 0).isoformat()) == {"state": "active"}

    assert counts(database, "v")[:2] == ("usable", "substitute_doctor")
    # The booked doctor stays on the visit; only the day's card differs.
    assert (await repository.get_visit("v"))["clinic_code"] == SCHEDULE_FORM
