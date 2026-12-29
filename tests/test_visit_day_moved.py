"""Issue #545: a doctor who moved rooms on the visit day.

Fixture/mock evidence: the scheduled tick runs through the send gate, the real
registry, the NTUH reader and a fake hospital transport and LINE, over the
committed list captures (ADR 0006). A doctor is shown as moved by booking the
visit in a room the capture does not list. No request leaves the test process,
and none of it is evidence about the real hospital or LINE.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from ntuh_captures_support import cards
from ntuh_reader_support import gate_with_visit, seed_ntuh_at
from ntuh_reads import ListRead, listing
from send_gate_support import accept_database_edits
from visit_day_support import CARD_DAY, Day, SwitchableSource, at

from next_is_you.attention_reasons import AttentionReason

# This module serves NTUH reader values (#205).
pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("serve_reader_values")]

MORNING_LIST = "list_oph_am_2026-11-25_1015.html"
# Its one `總醫師` card is in room 09.
AFTERNOON_LIST = "list_oph_pm_before_open_2026-11-25_1245.html"

# Listed once in the morning, in room 02; the visit is booked in room 99.
CARD = cards(MORNING_LIST)[0]
BOOKED_ELSEWHERE = f"99/{CARD.doctor}/角膜"
MOVED = AttentionReason("doctor_moved", {"room": "02 診", "session": "morning"})
CARD_MISSING = AttentionReason("clinic_card_missing")
MESSAGE = "今天醫師改到 02 診 看診，進度通知先暫停，請自行留意現場叫號。"


def captured(name: str = MORNING_LIST) -> ListRead:
    return listing(*cards(name))


async def family_messages(day: Day) -> list[str]:
    return [text for _, text in await day.requests() if "進度通知先暫停" in text]


async def moved_events(day: Day) -> list[dict]:
    return [
        event
        for event in (await day.gate.test_snapshot())["events"]
        if event["event_kind"] == "moved_today"
    ]


async def test_a_moved_doctor_returns_the_visit_to_draft_and_tells_each_recipient() -> (
    None
):
    day = await Day.running(captured(), BOOKED_ELSEWHERE)

    await day.tick(8, 0)

    assert await day.state() == "draft"
    assert await day.reasons() == (MOVED,)
    assert await family_messages(day) == [MESSAGE]
    (organizer_notice,) = await day.notices()
    assert "02 診" in organizer_notice


async def test_later_ticks_and_a_restarted_object_send_no_second_message() -> None:
    day = await Day.running(captured(), BOOKED_ELSEWHERE)

    await day.tick(8, 0)
    await day.tick(8, 1)
    day.restart_object()
    await day.tick(8, 2)

    assert await family_messages(day) == [MESSAGE]
    assert [e["outcome"] for e in await moved_events(day)] == ["accepted"]


async def test_an_unknown_outcome_is_retried_with_the_same_key_and_counts() -> None:
    day = await Day.running(captured(), BOOKED_ELSEWHERE)
    await day.gate.set_test_line_mode("unknown")
    await day.tick(8, 0)
    (first,) = await moved_events(day)
    assert first["outcome"] == "unknown"
    assert await day.visits.has_running_visit()

    await day.gate.set_test_line_mode("accepted")
    await day.tick(8, 1)

    (second,) = await moved_events(day)
    assert (second["outcome"], second["attempt_count"]) == ("accepted", 2)
    assert second["retry_key"] == first["retry_key"]
    assert (await day.visits.reminder_state("v")).stored.counted("r1") == 1
    assert not await day.visits.has_running_visit()


async def test_a_message_still_unknown_the_next_day_is_dropped() -> None:
    day = await Day.running(captured(), BOOKED_ELSEWHERE)
    await day.gate.set_test_line_mode("unknown")
    await day.tick(8, 0)

    await day.gate.set_test_line_mode("accepted")
    await day.gate.scheduled_tick(at(CARD_DAY + timedelta(days=1), 8).isoformat())

    (event,) = await moved_events(day)
    assert (event["outcome"], event["attempt_count"]) == ("cancelled", 1)
    assert not await day.visits.has_running_visit()


async def test_the_other_pending_reminders_are_cancelled_with_the_reason() -> None:
    day = await Day.running(listing(*cards(MORNING_LIST)[1:]), BOOKED_ELSEWHERE)
    await day.gate.set_test_line_mode("unknown")
    # Past the published start a missing card queues the unavailable message.
    await day.tick(9, 0)
    day.source.page = captured()

    await day.gate.set_test_line_mode("accepted")
    await day.tick(9, 30)

    family = {
        e["event_kind"]: (e["outcome"], e["cancel_cause"])
        for e in (await day.gate.test_snapshot())["events"]
        if not e["event_kind"].endswith("_notice")
    }
    assert family == {
        "unavailable": ("cancelled", "doctor_moved"),
        "moved_today": ("accepted", None),
    }


async def test_a_corrected_visit_cancels_the_message_still_unsent() -> None:
    day = await Day.running(captured(), BOOKED_ELSEWHERE)
    await day.gate.set_test_line_mode("unknown")
    await day.tick(8, 0)
    # The clinic is calling in the room the organizer corrects the draft to.
    day.source.page = listing(replace(CARD, current="5"), *cards(MORNING_LIST)[1:])
    await day.correct(f"{CARD.room}/{CARD.doctor}/角膜")
    assert await day.visits.lifecycle.start("v", at(CARD_DAY, 8, 0))
    await accept_database_edits(day.gate)

    await day.gate.set_test_line_mode("accepted")
    await day.tick(8, 30)

    (event,) = await moved_events(day)
    assert (event["outcome"], event["cancel_cause"]) == (
        "cancelled",
        "read_no_longer_supports",
    )


@pytest.mark.parametrize(
    "page, clinic_code, session",
    (
        # The same doctor on two cards of the session.
        (
            listing(*cards(MORNING_LIST), replace(CARD, room="03 診")),
            BOOKED_ELSEWHERE,
            "morning",
        ),
        # The only card with the name is a substitute's.
        (
            listing(
                replace(CARD, doctor=f"{CARD.doctor}(代)"), *cards(MORNING_LIST)[1:]
            ),
            f"99/{CARD.doctor}(代)/角膜",
            "morning",
        ),
        # A role title, on exactly one card of the session.
        (captured(AFTERNOON_LIST), "99/總醫師/普通門診", "afternoon"),
    ),
    ids=("two cards", "a substitute card", "a role title"),
)
async def test_anything_less_certain_stays_card_not_found(
    page: ListRead, clinic_code: str, session: str
) -> None:
    day = await Day.running(page, clinic_code, session)

    await day.tick(12 if session == "afternoon" else 8, 30)

    assert await day.state() == "active"
    assert await day.reasons() == (CARD_MISSING,)
    assert await moved_events(day) == []


async def test_a_card_still_in_its_room_is_no_move() -> None:
    day = await Day.running(
        listing(*cards(MORNING_LIST), replace(CARD, room="03 診")),
        f"{CARD.room}/{CARD.doctor}/角膜",
    )

    await day.tick(8, 30)

    assert await day.state() == "active"
    assert await moved_events(day) == []


async def start_on_the_day(clinic_code: str, page: ListRead) -> dict:
    database, gate = await gate_with_visit(SwitchableSource(page))
    await seed_ntuh_at(
        database,
        gate,
        "v",
        CARD_DAY,
        clinic_code=clinic_code,
        session="morning",
        patient=250,
    )
    return await gate.start_visit("v", at(CARD_DAY, 8, 0).isoformat())


async def test_start_on_the_visit_day_names_the_new_room() -> None:
    assert await start_on_the_day(BOOKED_ELSEWHERE, captured()) == {
        "error": "clinic_combo_mismatch",
        "doctor": CARD.doctor,
        "room": "02 診",
        "session": "morning",
    }


@pytest.mark.parametrize(
    "clinic_code, page",
    (
        ("99/合成醫師甲/角膜", captured()),
        (
            BOOKED_ELSEWHERE,
            listing(*cards(MORNING_LIST), replace(CARD, room="03 診")),
        ),
    ),
    ids=("not listed", "two cards"),
)
async def test_start_on_the_visit_day_says_not_scheduled_otherwise(
    clinic_code: str, page: ListRead
) -> None:
    assert await start_on_the_day(clinic_code, page) == {
        "error": "doctor_not_scheduled"
    }
