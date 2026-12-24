"""The visit ends when its patient number leaves the list for 2 reads (#169).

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
GONE_NOT_CHECKED_IN = "85 號已經不在候診名單上，可能掛號有異動，請向櫃台確認。"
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


async def texts(gate, kind: str) -> list[str]:
    snapshot = await gate.test_snapshot()
    return [
        event["payload_json"]
        for event in snapshot["events"]
        if event["event_kind"] == kind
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
RUNNING = ("active", None)


@pytest.mark.parametrize(
    "own, kind, sentence",
    [
        ("checked_in", "left_list", GONE_CHECKED_IN),
        ("not_checked_in", "left_list_not_checked_in", GONE_NOT_CHECKED_IN),
        ("first_visit", "left_list_not_checked_in", GONE_NOT_CHECKED_IN),
    ],
)
async def test_two_reads_without_the_number_send_one_message_and_end_the_visit(
    own: NumberState, kind: str, sentence: str
) -> None:
    gate, repository = await running_visit(
        ScriptedReader(read(own), read(None), read(None))
    )

    await ticks(gate, 2)
    assert await ending(repository) == RUNNING
    await ticks(gate, 1, first=3)

    assert await ending(repository) == ENDED
    assert [m for m in await messages(gate) if m[1] == kind] == [
        ("r1", kind, "accepted")
    ]
    assert sentence in (await texts(gate, kind))[0]


async def test_a_checked_in_number_already_told_almost_turn_ends_silently() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in", ahead=2), read(None), read(None))
    )

    await ticks(gate, 3)

    assert await ending(repository) == ENDED
    assert await messages(gate) == [("r1", "almost_turn", "accepted")]


async def test_one_absent_read_does_not_end_the_visit() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), read(None), read("checked_in"), read(None))
    )

    await ticks(gate, 4)

    assert await ending(repository) == RUNNING


@pytest.mark.parametrize(
    "between",
    [
        read(None, listed=False),
        read(None, called=False, skip="clinic_not_started"),
        read(None, skip="unobserved_situation"),
    ],
    ids=["lists no numbers", "clinic not started", "unobserved situation"],
)
async def test_a_read_that_proves_nothing_never_counts_as_absent(between) -> None:
    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), between, between, between)
    )

    await ticks(gate, 4)

    assert await ending(repository) == RUNNING


async def test_a_number_never_listed_is_not_reported_as_gone() -> None:
    gate, repository = await running_visit(
        ScriptedReader(read(None), read(None), read(None))
    )

    await ticks(gate, 3)

    assert await ending(repository) == RUNNING
    assert await messages(gate) == []


@pytest.mark.parametrize("skip", ["check_in_order", "blank_after_call"])
async def test_a_skipped_read_of_this_session_can_end_the_visit(skip: str) -> None:
    gate, repository = await running_visit(
        ScriptedReader(
            read("checked_in", skip=skip), read(None, skip=skip), read(None, skip=skip)
        )
    )

    await ticks(gate, 3)

    assert await ending(repository) == ENDED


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


async def test_one_fetch_handed_out_twice_is_one_read() -> None:
    def same_fetch(scope, now):
        fetched = START + timedelta(minutes=2, microseconds=123456)
        return read(None)(scope, fetched)

    gate, repository = await running_visit(
        ScriptedReader(read("checked_in"), same_fetch, same_fetch)
    )

    await ticks(gate, 3)

    assert await ending(repository) == RUNNING
