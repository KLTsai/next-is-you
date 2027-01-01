"""The messages and data of a visit its number leaving the list has ended (#169).

Evidence: fixture/mock. The hospital reader is scripted and the clock is each
tick's own time; the visit and its messages live in LocalD1.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from next_is_you.domain import (
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadSkipped,
    ReadFailed,
)
from send_gate_support import accept_database_edits, epoch_ms
from tick_read_support import START, ScriptedReader, minute, running_visit

pytestmark = pytest.mark.asyncio

PATIENT = 85
GONE_CHECKED_IN = "85 號已經不在候診名單上，可能已提前叫號或看完，請到診間確認。"
# 23:59 Taipei on the seeded visit day.
CUTOFF = datetime.fromisoformat("2026-09-27T15:59:00+00:00")


def read(
    own: NumberState | None,
    *,
    ahead: int = 12,
    listed: bool = True,
    called: bool = True,
    skip: str | None = None,
):
    """One read: the patient's own status, or `own` None for a list without it."""

    def answer(scope, now):
        numbers = None
        if listed:
            numbers = tuple(
                NumberStatus(PATIENT - 1 - index, "checked_in")
                for index in range(ahead)
            )
            if own is not None:
                numbers += (NumberStatus(PATIENT, own),)
        page = QueueObservation(
            scope=scope,
            observed_at=now.isoformat(),
            current_number=60,
            trustworthy_current=skip is None,
            called_in_session=called,
            numbers=numbers,
        )
        return page if skip is None else ReadSkipped(skip, progress=page)

    return answer


async def ticks(gate, count: int, first: int = 1) -> None:
    for index in range(first, first + count):
        await gate.alarm_tick(minute(index))


async def messages(gate) -> list[tuple[str, str, str]]:
    """Every message but those skipped for a more urgent one."""
    snapshot = await gate.test_snapshot()
    return [
        (event["recipient_id"], event["event_kind"], event["outcome"])
        for event in snapshot["events"]
        if event["outcome"] != "skipped"
    ]


async def cancel_cause(gate, kind: str) -> str | None:
    snapshot = await gate.test_snapshot()
    [event] = [e for e in snapshot["events"] if e["event_kind"] == kind]
    return event["cancel_cause"]


async def ending(repository) -> tuple[str, str | None]:
    visit = await repository.get_visit("v1")
    assert visit is not None
    return visit["state"], visit["end_reason"]


ENDED = ("ended", "number_left_list")


async def test_the_visit_and_its_data_are_deleted_48_hours_after_it_ended() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), read(None), read(None))
    )
    await ticks(gate, 3)
    ended_at = START + timedelta(minutes=3)

    await gate.alarm_tick((ended_at + timedelta(hours=48, seconds=-1)).isoformat())
    assert await repository.get_visit("v1") is not None
    await gate.alarm_tick((ended_at + timedelta(hours=48)).isoformat())

    assert await repository.get_visit("v1") is None
    assert await messages(gate) == []


async def test_ending_cancels_every_other_unsettled_reminder_with_the_end_reason() -> (
    None
):
    def failed(scope, now):
        return ReadFailed("unavailable", "timeout")

    gate, repository = await running_visit(
        ScriptedReader(
            read("checked_in", ahead=2),
            read(None),
            failed,
            failed,
            failed,
            read(None),
        )
    )
    await gate.set_test_line_mode("unknown")

    await ticks(gate, 6)
    await gate.set_test_line_mode("accepted")
    await ticks(gate, 1, first=7)

    assert await ending(repository) == ENDED
    # (e) may never have arrived, so (g) is owed; (e) itself is never sent again.
    assert await messages(gate) == [
        ("r1", "almost_turn", "cancelled"),
        ("r1", "unavailable", "cancelled"),
        ("r1", "left_list", "accepted"),
    ]
    # The first page without the number no longer supports (e) (#294); the
    # unavailable message, queued after it, is still unsettled at the end.
    assert await cancel_cause(gate, "almost_turn") == "read_no_longer_supports"
    assert await cancel_cause(gate, "unavailable") == "number_left_list"


async def test_the_final_message_is_retried_with_its_key_after_the_visit_ended() -> (
    None
):
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), read(None), read(None))
    )
    await ticks(gate, 2)
    await gate.set_test_line_mode("unknown")
    await ticks(gate, 1, first=3)
    assert await ending(repository) == ENDED
    assert gate.ctx.storage.alarm == epoch_ms(minute(4))

    await ticks(gate, 1, first=4)
    await gate.set_test_line_mode("accepted")
    await ticks(gate, 2, first=5)

    snapshot = await gate.test_snapshot()
    final = [e for e in snapshot["events"] if e["event_kind"] == "left_list"]
    assert [(e["outcome"], e["attempt_count"]) for e in final] == [("accepted", 3)]
    keys = [
        request["retry_key"]
        for request in snapshot["line_requests"]
        if GONE_CHECKED_IN in request["body"]
    ]
    assert keys == [final[0]["retry_key"]] * 3


async def test_an_owed_final_message_is_given_up_at_the_cutoff() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), read(None), read(None))
    )
    await ticks(gate, 2)
    await gate.set_test_line_mode("unknown")
    await ticks(gate, 1, first=3)
    await gate.set_test_line_mode("accepted")

    await gate.alarm_tick(CUTOFF.isoformat())

    assert [m for m in await messages(gate) if m[1] == "left_list"] == [
        ("r1", "left_list", "cancelled")
    ]
    assert await cancel_cause(gate, "left_list") == "day_over"


async def test_the_visit_is_not_deleted_while_its_final_message_is_unsettled() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), read(None), read(None))
    )
    await ticks(gate, 2)
    await gate.set_test_line_mode("unknown")
    await ticks(gate, 1, first=3)
    database = gate.env["DB"]
    database.connection.execute("UPDATE visits SET delete_after = '2000-01-01'")
    await accept_database_edits(gate)

    assert await repository.lifecycle.delete_expired_visits(START) == 0
    assert await repository.get_visit("v1") is not None
