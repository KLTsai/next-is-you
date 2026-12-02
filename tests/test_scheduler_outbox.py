from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any

import pytest

from local_d1 import LocalD1, LocalStore, Prepared
from next_is_you.persistence import CloudflareD1Store, Statement, VisitRepository
from next_is_you.scheduler import OutboxScheduler
from next_is_you.send_gate import SystemSendGate
from visit_states import send_in_flight, sendable_event_id, store_reminder
from send_gate_support import (
    LocalContext,
    LocalDurableStorage,
    RecordingLine,
    a_paused_service,
    accept_database_edits,
    make_gate,
    checked_in,
    seed,
    set_checked_in,
    tick,
)


class _PausedRead(Prepared):
    """A statement that holds the draft update after it has read who is eligible."""

    def bind(self, *values: Any) -> _PausedRead:
        return _PausedRead(self.database, self.sql, values)

    async def all(self) -> dict[str, Any]:
        result = await super().all()
        if self.sql.lstrip().startswith("SELECT id FROM recipients WHERE id IN"):
            self.database.eligible_read.set()
            await self.database.continue_update.wait()
        return result


class PausingD1(LocalD1):
    """The local database, pausing a draft update once it has checked its recipients."""

    def __init__(self) -> None:
        super().__init__()
        self.eligible_read = asyncio.Event()
        self.continue_update = asyncio.Event()

    def prepare(self, sql: str) -> _PausedRead:
        return _PausedRead(self, sql)


def event(database: LocalD1, visit_id: str = "v1") -> dict[str, Any]:
    row = database.connection.execute(
        "SELECT * FROM outbound_events WHERE visit_id = ?", (visit_id,)
    ).fetchone()
    assert row is not None
    return dict(row)


async def outcomes_of(
    database: LocalD1, kind: str, visit_id: str = "v1", recipient_id: str = "r1"
) -> tuple[str, ...]:
    """The outcome of each reminder of one kind of one recipient, oldest first."""
    repository = VisitRepository(CloudflareD1Store(database))
    state = await repository.reminder_state(visit_id)
    return state.stored.outcomes(recipient_id).get(kind, ())


async def reminder_count(database: LocalD1, visit_id: str = "v1") -> int:
    """Checked-in reminders stored for the visit's first recipient, skipped ones too."""
    repository = VisitRepository(CloudflareD1Store(database))
    state = await repository.reminder_state(visit_id)
    return sum(len(outcomes) for outcomes in state.stored.outcomes("r1").values())


async def prev_observed(database: LocalD1, visit_id: str = "v1") -> int | None:
    repository = VisitRepository(CloudflareD1Store(database))
    return (await repository.reminder_state(visit_id)).memory.last_observed_number


async def observe_tick(gate: SystemSendGate, ahead: int, when: str) -> dict[str, Any]:
    """One scheduled read of a clinic where the patient has `ahead` people in front."""
    await set_checked_in(gate, ahead)
    return await tick(gate, when)


@pytest.mark.asyncio
async def test_duplicate_ticks_reading_the_same_page_create_one_event() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    first = await tick(gate)
    second = await tick(gate, "2026-09-27T13:01:00Z")
    assert first["events_created"] == 1
    assert second["events_created"] == 0
    assert await outcomes_of(database, "checked_in") == ("accepted",)
    assert await prev_observed(database) == 40
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_each_reminder_is_sent_once_while_the_queue_moves_up_and_down() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)

    # 12, 11, 9 ahead: only the first read is news.
    for minute, (ahead, created) in enumerate(
        (
            (12, 1),
            (11, 0),
            (9, 0),
            (8, 1),
            (9, 0),
            (7, 0),
            (5, 1),
            (9, 0),
            (12, 0),
            (4, 0),
            (0, 0),
        )
    ):
        read = await observe_tick(gate, ahead, f"2026-09-27T13:{minute:02d}:00Z")
        assert read["events_created"] == created, (ahead, minute)

    kinds = [event["event_kind"] for event in (await gate.test_snapshot())["events"]]
    # The synthetic visit's department is not one the hospital offers, so its
    # code names the clinic.
    assert kinds == ["checked_in", "getting_close", "almost_turn"]
    assert [
        json.loads(event["payload_json"])["text"]
        for event in (await gate.test_snapshot())["events"]
    ] == [
        "台大SYN SYN-1：85 號已報到，前面約 12 人。"
        "叫號順序可能變動，系統會盡量在快輪到時通知你，但可能來不及，離開診間附近前請留意。",
        "台大SYN SYN-1：85 號前面約剩 8 人，可以開始往診間走了。",
        "台大SYN SYN-1：85 號快輪到了，請回到診間門口等候。",
    ]


@pytest.mark.asyncio
async def test_checking_in_with_4_people_ahead_sends_only_the_last_reminder() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)

    assert (await observe_tick(gate, 4, "2026-09-27T13:00:00Z"))["events_created"] == 3

    assert await outcomes_of(database, "almost_turn") == ("accepted",)
    assert await outcomes_of(database, "checked_in") == ("skipped",)
    assert await outcomes_of(database, "getting_close") == ("skipped",)
    assert len((await gate.test_snapshot())["line_requests"]) == 1
    # The skipped ones count as sent: a later read with more people ahead is quiet.
    assert (await observe_tick(gate, 12, "2026-09-27T13:01:00Z"))["events_created"] == 0
    assert (await observe_tick(gate, 7, "2026-09-27T13:02:00Z"))["events_created"] == 0


@pytest.mark.asyncio
async def test_the_current_light_alone_sends_nothing() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)

    for minute, light in enumerate((51, 82, 83, 84, 85, 86)):
        await gate.set_test_observation(light)
        result = await tick(gate, f"2026-09-27T13:{minute:02d}:00Z")
        assert result["events_created"] == 0
    assert await prev_observed(database) == 86
    assert (await gate.test_snapshot())["line_requests"] == []


@pytest.mark.asyncio
async def test_a_read_that_lists_no_numbers_sends_nothing_from_people_ahead() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    await gate.set_test_observation(84, progress={"called_in_session": True})

    assert (await tick(gate))["events_created"] == 0
    assert await reminder_count(database) == 0


@pytest.mark.asyncio
async def test_a_number_being_seen_gets_none_of_the_checked_in_reminders() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    progress = checked_in(3)
    progress["numbers"][-1][1] = "in_consultation"
    await gate.set_test_observation(85, progress=progress)

    assert (await tick(gate))["events_created"] == 0


@pytest.mark.asyncio
async def test_a_number_checked_in_before_the_clinic_calls_is_told_once_it_has() -> (
    None
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    waiting = checked_in(12)
    waiting["called_in_session"] = False
    await gate.set_test_observation(None, progress=waiting)
    assert (await tick(gate, "2026-09-27T13:00:00Z"))["events_created"] == 0

    # The clinic calls; the first read after it counts the people ahead of that read.
    assert (await observe_tick(gate, 6, "2026-09-27T13:01:00Z"))["events_created"] == 2
    assert await outcomes_of(database, "checked_in") == ("skipped",)
    assert await outcomes_of(database, "getting_close") == ("accepted",)


@pytest.mark.asyncio
async def test_no_reminder_is_sent_while_the_page_is_blank_after_a_call() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    assert (await observe_tick(gate, 12, "2026-09-27T13:00:00Z"))["events_created"] == 1

    # The light goes blank after a call, though numbers are still listed.
    blank = checked_in(5)
    await gate.set_test_observation(None, progress=blank)
    assert (await tick(gate, "2026-09-27T13:01:00Z"))["events_created"] == 0
    assert await outcomes_of(database, "almost_turn") == ()

    # Calling resumes and the rules apply again.
    assert (await observe_tick(gate, 5, "2026-09-27T13:02:00Z"))["events_created"] == 2
    assert await outcomes_of(database, "almost_turn") == ("accepted",)


@pytest.mark.asyncio
async def test_a_corrected_watch_does_not_repeat_what_was_sent() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    assert (await tick(gate))["events_created"] == 1

    assert await gate.correct_test_watch("v1", "2026-09-27", 86, "2026-09-27T13:02:00Z")
    await set_checked_in(gate, 12, patient=86)
    assert (await tick(gate, "2026-09-27T13:03:00Z"))["events_created"] == 0
    assert await outcomes_of(database, "checked_in") == ("accepted",)


@pytest.mark.asyncio
async def test_unusable_reads_do_not_change_the_previous_observed_number() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)

    assert (await observe_tick(gate, 12, "2026-09-27T13:00:00Z"))["events_created"] == 1
    assert await prev_observed(database) == 40

    # An outage: unusable reads create no reminder and do not move the previously
    # observed number (the third read raises the separate unavailable warning).
    await gate.set_test_observation(None, trustworthy=False)
    for minute in range(1, 4):
        await tick(gate, f"2026-09-27T13:0{minute}:00Z")
    assert await prev_observed(database) == 40
    assert await reminder_count(database) == 2

    # The same page read again after the outage creates no reminder.
    assert (await observe_tick(gate, 12, "2026-09-27T13:05:00Z"))["events_created"] == 0
    assert await reminder_count(database) == 2


def _insert_reminders(database: LocalD1, recipient: str, kinds: tuple[str, ...]):
    for kind in kinds:
        database.connection.execute(
            """INSERT INTO outbound_events (
                id, visit_id, recipient_id, event_kind, retry_key, payload_json,
                outcome, created_at
            ) VALUES (?, 'v1', ?, ?, ?, '{}', 'accepted', '2026-09-27T12:00:00Z')""",
            (f"{recipient}-{kind}", recipient, kind, f"{recipient}-{kind}-key"),
        )


EIGHT_REMINDERS = (
    "check_in_soon",
    "passed",
    "check_in_order",
    "left_list",
    "left_list_not_checked_in",
    "unavailable",
    "checked_in",
    "getting_close",
)


@pytest.mark.asyncio
async def test_the_cap_of_8_holds_and_survives_a_restart() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    _insert_reminders(database, "r1", EIGHT_REMINDERS)
    await accept_database_edits(gate)

    assert (await observe_tick(gate, 4, "2026-09-27T13:00:00Z"))["events_created"] == 0
    assert await reminder_count(database) == 8

    # The cap is stored, not just enforced by application code: a raw 9th insert
    # is rejected by the database.
    with pytest.raises(sqlite3.IntegrityError):
        _insert_reminders(database, "r1", ("almost_turn",))

    # A restarted gate on the same database still holds it.
    restarted = make_gate(database)
    await set_checked_in(restarted, 4)
    assert (await tick(restarted, "2026-09-27T13:01:00Z"))["events_created"] == 0
    assert await reminder_count(database) == 8


@pytest.mark.asyncio
async def test_each_recipient_is_capped_independently() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    timestamp = "2026-09-27T13:00:00Z"
    database.connection.execute(
        """INSERT INTO recipients (
            id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at
        ) VALUES ('r2', 'U00000000000000000000000000000002', 'Family 2', ?, ?, 1, ?)""",
        (timestamp, timestamp, timestamp),
    )
    database.connection.execute(
        "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES ('v1', 'r2', ?)",
        (timestamp,),
    )
    # r1 is already at the cap; r2 has room.
    _insert_reminders(database, "r1", EIGHT_REMINDERS)
    # Reconcile the gate with the out-of-band seed rows.
    await accept_database_edits(gate)

    assert (await observe_tick(gate, 12, "2026-09-27T13:01:00Z"))["events_created"] == 1
    assert (
        sum(len(v) for v in (await outcomes_by_recipient(database, "r1")).values()) == 8
    )
    assert await outcomes_by_recipient(database, "r2") == {"checked_in": ("accepted",)}


async def outcomes_by_recipient(database: LocalD1, recipient_id: str):
    repository = VisitRepository(CloudflareD1Store(database))
    return (await repository.reminder_state("v1")).stored.outcomes(recipient_id)


@pytest.mark.asyncio
async def test_nothing_is_ever_superseded_when_an_earlier_reminder_is_unsent() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    await gate.set_test_line_mode("unknown")

    # The first reminder is attempted but its LINE outcome is unknown (unsent).
    assert (await observe_tick(gate, 12, "2026-09-27T13:00:00Z"))["events_created"] == 1
    assert await outcomes_of(database, "checked_in") == ("unknown",)

    # A later reminder does not supersede it: the earlier one is retried and sent.
    await gate.set_test_line_mode("accepted")
    assert (await observe_tick(gate, 8, "2026-09-27T13:01:00Z"))["events_created"] == 1
    assert await outcomes_of(database, "checked_in") == ("accepted",)
    assert await outcomes_of(database, "getting_close") == ("accepted",)
    assert not database.connection.execute(
        "SELECT 1 FROM outbound_events WHERE outcome = 'superseded'"
    ).fetchone()


@pytest.mark.asyncio
async def test_recovery_digest_detects_previous_observed_number_difference() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, patient_number=85)
    await observe_tick(gate, 12, "2026-09-27T13:00:00Z")

    repository = VisitRepository(CloudflareD1Store(database))
    baseline = await repository.scheduler_ledger_digest()
    database.connection.execute(
        "UPDATE visits SET near_prev_observed_number = 70 WHERE id = 'v1'"
    )
    assert await repository.scheduler_ledger_digest() != baseline


@pytest.mark.asyncio
async def test_unavailable_alert_is_created_once_on_third_bad_read() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await gate.set_test_observation(None, trustworthy=False)

    for minute in range(2):
        result = await tick(gate, f"2026-09-27T13:0{minute}:00Z")
        assert result["events_created"] == 0
    third = await tick(gate, "2026-09-27T13:02:00Z")
    fourth = await tick(gate, "2026-09-27T13:03:00Z")

    assert third["events_created"] == 1
    assert fourth["events_created"] == 0
    repository = VisitRepository(CloudflareD1Store(database))
    assert (await repository.reminder_state("v1")).stored.outcomes("r1") == {
        "unavailable": ("accepted",)
    }
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_unknown_retries_reuse_exact_key_and_stop_after_twenty_four_hours() -> (
    None
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(
        gate,
        visit_day="2026-09-30",
        now="2026-09-28T12:00:00Z",
    )
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("unknown")

    await tick(gate, "2026-09-28T12:00:00Z")
    await tick(gate, "2026-09-28T12:01:00Z")
    await tick(gate, "2026-09-29T12:00:00Z")

    snapshot = await gate.test_snapshot()
    assert snapshot["events"][0]["outcome"] == "unknown"
    assert snapshot["events"][0]["attempt_count"] == 2
    assert len(snapshot["line_requests"]) == 2
    assert (
        snapshot["line_requests"][0]["retry_key"]
        == snapshot["line_requests"][1]["retry_key"]
    )
    assert snapshot["line_requests"][0]["body"] == snapshot["line_requests"][1]["body"]
    assert all(request["outbox_persisted"] for request in snapshot["line_requests"])


@pytest.mark.asyncio
async def test_restarted_invocation_recovers_inflight_and_reuses_retry_key() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("crash_once")

    with pytest.raises(asyncio.CancelledError):
        await tick(gate)
    before_restart = event(database)
    assert before_restart["outcome"] == "in_flight"

    result = await tick(gate, "2026-09-27T13:01:00Z")
    after_restart = event(database)
    history = (await gate.test_snapshot())["line_requests"]
    assert result["accepted"] == 1
    assert after_restart["outcome"] == "accepted"
    assert after_restart["attempt_count"] == 2
    assert [request["retry_key"] for request in history] == [
        before_restart["retry_key"],
        before_restart["retry_key"],
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("when", "expected_requests", "expected_state"),
    [
        ("2026-09-27T15:58:59Z", 1, "active"),
        ("2026-09-27T15:59:00Z", 0, "expired"),
        ("2026-09-27T15:59:01Z", 0, "expired"),
    ],
)
async def test_taipei_cutoff_blocks_new_request_at_and_after_boundary(
    when: str, expected_requests: int, expected_state: str
) -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, now="2026-09-27T13:00:00Z")
    await set_checked_in(gate, 12)

    await tick(gate, when)

    snapshot = await gate.test_snapshot()
    assert len(snapshot["line_requests"]) == expected_requests
    assert (
        database.connection.execute(
            "SELECT state FROM visits WHERE id = 'v1'"
        ).fetchone()[0]
        == expected_state
    )


@pytest.mark.asyncio
async def test_stop_transitions_to_stopping_during_active_request_and_blocks_later_sends() -> (
    None
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("wait")

    sending = asyncio.create_task(tick(gate))
    await gate.wait_test_request_started()
    stopping = asyncio.create_task(gate.stop_visit("v1", "2026-09-27T13:01:00Z"))
    await asyncio.sleep(0)
    assert await asyncio.wait_for(stopping, timeout=1) == "stopping"
    duplicate_stop = asyncio.create_task(gate.stop_visit("v1", "2026-09-27T13:01:01Z"))
    await asyncio.sleep(0)
    assert await asyncio.wait_for(duplicate_stop, timeout=1) == "stopping"
    assert (
        database.connection.execute(
            "SELECT state FROM visits WHERE id = 'v1'"
        ).fetchone()[0]
        == "stopping"
    )
    await gate.release_test_request()

    result = await sending
    assert result["held"] is False
    assert (
        database.connection.execute(
            "SELECT state FROM visits WHERE id = 'v1'"
        ).fetchone()[0]
        == "stopped"
    )
    assert (await tick(gate, "2026-09-27T13:02:00Z"))["held"] is False
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_withdrawal_waits_for_active_request_then_erases_identity_and_events() -> (
    None
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("wait")

    sending = asyncio.create_task(tick(gate))
    await gate.wait_test_request_started()
    withdrawing = asyncio.create_task(
        gate.withdraw_recipient("r1", "2026-09-27T13:01:00Z")
    )
    await asyncio.sleep(0)
    assert not withdrawing.done()
    await gate.release_test_request()

    await sending
    assert await withdrawing
    assert (
        database.connection.execute("SELECT COUNT(*) FROM recipients").fetchone()[0]
        == 0
    )
    assert (
        database.connection.execute("SELECT COUNT(*) FROM outbound_events").fetchone()[
            0
        ]
        == 0
    )
    await tick(gate, "2026-09-27T13:02:00Z")
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_visit_recipient_removal_cannot_remove_the_last_recipient() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    await gate.set_test_line_mode("wait")

    sending = asyncio.create_task(tick(gate))
    await gate.wait_test_request_started()
    removing = asyncio.create_task(
        gate.remove_visit_recipient("v1", "r1", "2026-09-27T13:01:00Z")
    )
    await asyncio.sleep(0)
    assert not removing.done()
    await gate.release_test_request()

    await sending
    assert not await removing
    assert (
        database.connection.execute("SELECT COUNT(*) FROM outbound_events").fetchone()[
            0
        ]
        == 1
    )
    assert await VisitRepository(CloudflareD1Store(database)).selected_recipient_ids(
        "v1"
    ) == {"r1"}
    await tick(gate, "2026-09-27T13:02:00Z")
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_removing_a_recipient_keeps_another_selected_recipient() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    timestamp = "2026-09-27T13:00:00Z"
    database.connection.execute(
        """INSERT INTO recipients (
            id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at
        ) VALUES ('r2', 'U00000000000000000000000000000002', 'Family 2', ?, ?, 1, ?)""",
        (timestamp, timestamp, timestamp),
    )
    database.connection.execute(
        "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at) VALUES ('v1', 'r2', ?)",
        (timestamp,),
    )

    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.remove_recipient("v1", "r1")
    assert await repository.selected_recipient_ids("v1") == {"r2"}


@pytest.mark.asyncio
async def test_visit_recipient_removal_cannot_block_the_only_recipient() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    removing = asyncio.create_task(
        gate.remove_visit_recipient("v1", "r1", "2026-09-27T13:00:00Z")
    )
    sending = asyncio.create_task(tick(gate, "2026-09-27T13:01:00Z"))

    assert not await removing
    await sending

    snapshot = await gate.test_snapshot()
    assert len(snapshot["line_requests"]) == 1
    assert len(snapshot["events"]) == 1
    assert await VisitRepository(CloudflareD1Store(database)).selected_recipient_ids(
        "v1"
    ) == {"r1"}


@pytest.mark.asyncio
async def test_removal_waits_for_draft_update_and_wins_roster_ordering() -> None:
    database = PausingD1()
    gate = make_gate(database)
    store = LocalStore(database)
    repository = VisitRepository(store)
    timestamp = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    await repository.create_draft(
        visit_id="draft-v1",
        hospital="ntuh-main",
        visit_day=datetime.fromisoformat("2026-09-27").date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=timestamp,
    )
    for recipient_id, name in (("r1", "Family A"), ("r2", "Family B")):
        await store.execute(
            Statement(
                """INSERT INTO recipients (id, line_subject, display_name, consented_at,
                friendship_checked_at, active, created_at) VALUES
                (?, ?, ?, ?, ?, 1, ?)""",
                (
                    recipient_id,
                    f"line-{recipient_id}",
                    name,
                    timestamp.isoformat(),
                    timestamp.isoformat(),
                    timestamp.isoformat(),
                ),
            )
        )
        assert await repository.add_recipient("draft-v1", recipient_id, timestamp)
    eligible_read = database.eligible_read
    continue_update = database.continue_update
    updating = asyncio.create_task(
        gate.update_draft(
            "draft-v1",
            hospital="ntuh-main",
            visit_day=datetime.fromisoformat("2026-09-27").date(),
            department_code="MED",
            clinic_code="MED-A",
            clinic_session="morning",
            patient_number=86,
            recipient_ids=("r1", "r2"),
            now=timestamp,
        )
    )
    await eligible_read.wait()
    removing = asyncio.create_task(
        gate.remove_visit_recipient("draft-v1", "r1", timestamp.isoformat())
    )
    await asyncio.sleep(0)
    assert not removing.done()
    continue_update.set()

    assert await updating
    assert await removing
    assert await repository.selected_recipient_ids("draft-v1") == {"r2"}


@pytest.mark.asyncio
async def test_close_wins_ordering_and_no_request_begins_after_close() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    assert await gate.stop_visit("v1", "2026-09-27T13:00:00Z") == "stopped"
    await tick(gate, "2026-09-27T13:01:00Z")
    snapshot = await gate.test_snapshot()
    assert snapshot["line_requests"] == []
    assert snapshot["events"] == []


@pytest.mark.asyncio
async def test_withdrawal_wins_ordering_and_no_request_begins_after_close() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    assert await gate.withdraw_recipient("r1", "2026-09-27T13:00:00Z")
    await tick(gate, "2026-09-27T13:01:00Z")
    snapshot = await gate.test_snapshot()
    assert snapshot["line_requests"] == []
    assert snapshot["events"] == []


@pytest.mark.asyncio
async def test_recovery_hold_survives_d1_restore_and_gate_restart_until_explicit_resume() -> (
    None
):
    database = LocalD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)
    await seed(gate)
    await set_checked_in(gate, 12)
    await tick(gate)
    sent_event = event(database)
    assert await gate.hold_for_reconciliation()
    assert await gate.restore_test_state()

    restarted_gate = make_gate(database, LocalDurableStorage(storage.values))
    assert (await tick(restarted_gate))["held"] is True
    assert (await restarted_gate.test_snapshot())["line_requests"]
    assert not await restarted_gate.resume_after_reconciliation(False)

    database.connection.execute(
        """INSERT INTO outbound_events (
            id, visit_id, recipient_id, event_kind, retry_key, payload_json,
            outcome, created_at, request_started_at, settled_at,
            first_request_at, attempt_count
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        tuple(
            sent_event[name]
            for name in (
                "id",
                "visit_id",
                "recipient_id",
                "event_kind",
                "retry_key",
                "payload_json",
                "outcome",
                "created_at",
                "request_started_at",
                "settled_at",
                "first_request_at",
                "attempt_count",
            )
        ),
    )
    assert await restarted_gate.resume_after_reconciliation(True)
    await tick(restarted_gate, "2026-09-27T13:01:00Z")
    assert len((await restarted_gate.test_snapshot())["line_requests"]) == 1
    assert event(database)["outcome"] == "accepted"


@pytest.mark.asyncio
async def test_draft_deletes_exactly_forty_eight_hours_after_taipei_cutoff() -> None:
    database = LocalD1()
    gate = make_gate(database)
    store = database
    await VisitRepository(CloudflareD1Store(database)).create_draft(
        visit_id="draft",
        hospital="ntuh-main",
        visit_day=date(2026, 9, 27),
        department_code="SYN",
        clinic_code="SYN-1",
        clinic_session="afternoon",
        patient_number=90,
        now=datetime.fromisoformat("2026-09-27T13:00:00+00:00"),
    )

    await tick(gate, "2026-09-29T15:58:59Z")
    assert (
        store.connection.execute(
            "SELECT COUNT(*) FROM visits WHERE id = 'draft'"
        ).fetchone()[0]
        == 1
    )
    await tick(gate, "2026-09-29T15:59:00Z")
    assert (
        store.connection.execute(
            "SELECT COUNT(*) FROM visits WHERE id = 'draft'"
        ).fetchone()[0]
        == 0
    )


async def create_pending_event(
    repository: VisitRepository, now: datetime, *, visit_id: str = "v1"
) -> str:
    assert 1 == await store_reminder(
        repository, "checked_in", visit_id=visit_id, now=now
    )
    return await sendable_event_id(repository, "checked_in", visit_id=visit_id)


@pytest.mark.asyncio
async def test_cutoff_rechecked_after_durable_pre_request_work() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, visit_day="2026-09-27", now="2026-09-27T13:00:00Z")
    repository = VisitRepository(CloudflareD1Store(database))
    initial_time = datetime.fromisoformat("2026-09-27T15:58:59+00:00")
    event_id = await create_pending_event(repository, initial_time)
    clock = [initial_time]
    line = RecordingLine("accepted")
    scheduler = OutboxScheduler(
        repository, None, line, lambda: clock[0], a_paused_service()
    )

    async def cross_cutoff(_event_id: str) -> None:
        clock[0] = datetime.fromisoformat("2026-09-27T15:59:00+00:00")

    result = await scheduler.send_event(event_id, before_request=cross_cutoff)
    saved = event(database)
    assert result.started is False
    assert line.requests == []
    assert saved["outcome"] == "pending"
    assert saved["attempt_count"] == 0
    assert saved["first_request_at"] is None
    assert (
        database.connection.execute(
            "SELECT state FROM visits WHERE id = 'v1'"
        ).fetchone()[0]
        == "expired"
    )


@pytest.mark.asyncio
async def test_retry_window_rechecked_after_durable_pre_request_work() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, visit_day="2026-09-30", now="2026-09-28T12:00:00Z")
    repository = VisitRepository(CloudflareD1Store(database))
    initial_time = datetime.fromisoformat("2026-09-28T12:00:00+00:00")
    event_id = await create_pending_event(repository, initial_time)
    clock = [initial_time]
    line = RecordingLine("unknown")
    scheduler = OutboxScheduler(
        repository, None, line, lambda: clock[0], a_paused_service()
    )

    await scheduler.send_event(event_id)
    first = event(database)

    clock[0] = datetime.fromisoformat("2026-09-29T11:59:59+00:00")

    async def cross_retry_window(_event_id: str) -> None:
        clock[0] = datetime.fromisoformat("2026-09-29T12:00:00+00:00")

    result = await scheduler.send_event(event_id, before_request=cross_retry_window)
    saved = event(database)
    assert result.outcome == "unknown"
    assert result.started is False
    assert len(line.requests) == 1
    assert saved["outcome"] == "unknown"
    assert saved["retry_key"] == first["retry_key"]
    assert saved["attempt_count"] == 1
    assert saved["first_request_at"] == first["first_request_at"]


@pytest.mark.asyncio
async def test_start_gate_requires_fresh_exact_trusted_observation_and_freezes_roster() -> (
    None
):
    from next_is_you.domain import (
        ClinicScope,
        QueueObservation,
    )

    database = LocalD1()
    gate = make_gate(database)
    timestamp = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (timestamp.isoformat(), timestamp.isoformat(), timestamp.isoformat()),
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id="draft-start",
        hospital="ntuh-main",
        visit_day=datetime(2026, 9, 27).date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=timestamp,
    )
    assert await repository.add_recipient("draft-start", "r1", timestamp)
    await gate.set_test_observation(70, trustworthy=True)

    assert await gate.start_visit("draft-start", timestamp.isoformat()) == {
        "state": "active"
    }
    visit = await repository.get_visit("draft-start")
    assert visit["state"] == "active" and visit["roster_frozen"] == 1
    # Only one visit runs at a time (#172): free the slot for the next Start.
    assert await gate.stop_visit("draft-start", timestamp.isoformat()) == "stopped"

    class MismatchedReader:
        async def observe(self, expected, now):
            wrong = ClinicScope(
                expected.hospital,
                expected.visit_date,
                expected.department_code,
                "OTHER",
                expected.session,
                expected.doctor_code,
                expected.room_code,
            )
            return QueueObservation(
                wrong, now.isoformat(), 70, trustworthy_current=True
            )

        async def observe_for_start(self, expected, now):
            return await self.observe(expected, now)

    gate.hospital_reader_override = MismatchedReader()
    await repository.create_draft(
        visit_id="draft-mismatch",
        hospital="ntuh-main",
        visit_day=datetime(2026, 9, 27).date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=86,
        now=timestamp,
    )
    assert await repository.add_recipient("draft-mismatch", "r1", timestamp)
    assert await gate.start_visit("draft-mismatch", timestamp.isoformat()) == {
        "error": "observation_scope_mismatch"
    }
    assert (await repository.get_visit("draft-mismatch"))["state"] == "draft"

    class StaleReader:
        async def observe(self, expected, now):
            return QueueObservation(
                expected,
                (now - timedelta(minutes=3)).isoformat(),
                70,
                trustworthy_current=True,
            )

        async def observe_for_start(self, expected, now):
            return await self.observe(expected, now)

    gate.hospital_reader_override = StaleReader()
    await repository.create_draft(
        visit_id="draft-stale",
        hospital="ntuh-main",
        visit_day=datetime(2026, 9, 27).date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=87,
        now=timestamp,
    )
    assert await repository.add_recipient("draft-stale", "r1", timestamp)
    assert await gate.start_visit("draft-stale", timestamp.isoformat()) == {
        "error": "observation_stale"
    }
    assert (await repository.get_visit("draft-stale"))["state"] == "draft"


@pytest.mark.asyncio
async def test_start_fails_closed_without_explicit_local_test_observation_source() -> (
    None
):
    database = LocalD1()
    store = CloudflareD1Store(database)
    timestamp = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    await store.execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (timestamp.isoformat(), timestamp.isoformat(), timestamp.isoformat()),
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id="production-draft",
        hospital="ntuh-main",
        visit_day=datetime(2026, 9, 27).date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=timestamp,
    )
    assert await repository.add_recipient("production-draft", "r1", timestamp)
    gate = SystemSendGate(LocalContext(LocalDurableStorage()), {"DB": database})

    result = await gate.start_visit("production-draft", timestamp.isoformat())

    assert result == {"error": "observation_unavailable"}
    visit = await repository.get_visit("production-draft")
    assert visit["state"] == "draft"
    assert (visit["latest_source_read_status"], visit["latest_source_read_reason"]) == (
        "unavailable",
        "no_observation",
    )


@pytest.mark.asyncio
async def test_organizer_correction_keeps_logical_id_and_alert_cap() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, visit_day="2026-09-29", now="2026-09-28T12:00:00Z")
    await set_checked_in(gate, 12)
    await tick(gate, "2026-09-28T12:00:00Z")
    assert await reminder_count(database) == 1
    assert await gate.stop_visit("v1", "2026-09-28T12:01:00Z") == "stopped"

    assert await gate.correct_stopped_visit(
        "v1",
        hospital="ntuh-main",
        visit_day=datetime(2026, 9, 29).date(),
        department_code="SYN",
        clinic_code="SYN-2",
        clinic_session="afternoon",
        patient_number=86,
        recipient_ids=("r1",),
    )
    assert await gate.start_visit("v1", "2026-09-28T12:02:00Z") == {"state": "active"}
    await tick(gate, "2026-09-28T12:03:00Z")
    assert (
        database.connection.execute(
            "SELECT COUNT(*) FROM visits WHERE id = 'v1'"
        ).fetchone()[0]
        == 1
    )
    assert await reminder_count(database) == 1


@pytest.mark.asyncio
async def test_a_ledger_mismatch_is_reported_as_a_send_interruption() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await observe_tick(gate, 12, "2026-09-27T13:00:00Z")
    assert await gate.sending_interrupted() is False

    # Something outside the system's control changed what it has sent.
    database.connection.execute(
        "UPDATE visits SET near_prev_observed_number = 70 WHERE id = 'v1'"
    )
    held = await tick(gate, "2026-09-27T13:01:00Z")

    assert held["held"] is True
    assert await gate.sending_interrupted() is True


def epoch_ms(when: str) -> int:
    return int(datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp() * 1000)


@pytest.mark.asyncio
async def test_alarm_with_an_active_visit_schedules_the_next_alarm_a_minute_later() -> (
    None
):
    database = LocalD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)
    await seed(gate)
    await set_checked_in(gate, 12)

    result = await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:01:00Z")
    assert result["events_created"] == 1


@pytest.mark.asyncio
async def test_alarm_without_a_running_visit_schedules_lifecycle_chores_five_minutes_later() -> (
    None
):
    database = LocalD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)

    await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:05:00Z")


@pytest.mark.asyncio
async def test_alarm_with_a_stopping_visit_keeps_the_one_minute_cadence() -> None:
    database = LocalD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)
    await seed(gate)
    repository = VisitRepository(CloudflareD1Store(database))
    now = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    await send_in_flight(repository, now=now)
    assert await repository.lifecycle.stop("v1", now) == "stopping"
    # Reconcile so these writes outside the gate are not read as a mismatch.
    await gate.hold_for_reconciliation()
    await gate.resume_after_reconciliation(True)

    await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:01:00Z")


class FailingLifecycleD1(LocalD1):
    """Fails the tick partway, after the alarm has been scheduled."""

    def prepare(self, sql: str) -> Prepared:
        if sql.startswith("DELETE FROM visits"):
            raise RuntimeError("tick cut short")
        return super().prepare(sql)


@pytest.mark.asyncio
async def test_a_tick_cut_short_still_leaves_the_next_alarm_in_place() -> None:
    database = FailingLifecycleD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)
    await seed(gate)

    with pytest.raises(RuntimeError, match="tick cut short"):
        await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:01:00Z")


@pytest.mark.asyncio
async def test_an_alarm_delivered_twice_sends_nothing_twice() -> None:
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)

    first = await gate.alarm_tick("2026-09-27T13:00:00Z")
    second = await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert first["requests_started"] == 1
    assert second["requests_started"] == 0
    assert await reminder_count(database) == 1
    assert len((await gate.test_snapshot())["line_requests"]) == 1


@pytest.mark.asyncio
async def test_watchdog_restores_a_missing_alarm_to_fire_now() -> None:
    storage = LocalDurableStorage()
    gate = make_gate(LocalD1(), storage)

    await gate.ensure_alarm("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:00:00Z")


@pytest.mark.asyncio
async def test_watchdog_leaves_an_existing_alarm_alone() -> None:
    storage = LocalDurableStorage()
    storage.alarm = epoch_ms("2026-09-27T13:04:00Z")
    gate = make_gate(LocalD1(), storage)

    await gate.ensure_alarm("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:04:00Z")


async def start_draft(gate: SystemSendGate, database: LocalD1, visit_day: str) -> dict:
    timestamp = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT OR IGNORE INTO recipients (id, line_subject, display_name,
            consented_at, friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (timestamp.isoformat(), timestamp.isoformat(), timestamp.isoformat()),
        )
    )
    repository = VisitRepository(store)
    visit_id = "draft-" + visit_day
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=datetime.fromisoformat(visit_day).date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=timestamp,
    )
    assert await repository.add_recipient(visit_id, "r1", timestamp)
    await gate.set_test_observation(70, trustworthy=True)
    return await gate.start_visit(visit_id, timestamp.isoformat())


@pytest.mark.asyncio
async def test_starting_a_visit_brings_the_next_alarm_within_a_minute() -> None:
    database = LocalD1()
    storage = LocalDurableStorage()
    storage.alarm = epoch_ms("2026-09-27T13:04:00Z")
    gate = make_gate(database, storage)

    assert await start_draft(gate, database, "2026-09-27") == {"state": "active"}

    assert storage.alarm == epoch_ms("2026-09-27T13:01:00Z")


@pytest.mark.asyncio
async def test_a_refused_start_leaves_the_alarm_alone() -> None:
    database = LocalD1()
    storage = LocalDurableStorage()
    storage.alarm = epoch_ms("2026-09-27T13:04:00Z")
    gate = make_gate(database, storage)

    assert await start_draft(gate, database, "2026-09-26") == {
        "error": "visit_date_past"
    }

    assert storage.alarm == epoch_ms("2026-09-27T13:04:00Z")


async def finished_visit_with_history(database: LocalD1) -> SystemSendGate:
    gate = make_gate(database)
    await seed(gate, visit_id="done", recipient_id="r1")
    await set_checked_in(gate, 12)
    await tick(gate, "2026-09-27T13:00:00Z")
    assert await reminder_count(database, "done") == 1
    assert await gate.stop_visit("done", "2026-09-27T13:01:00Z") == "stopped"
    return gate


@pytest.mark.asyncio
async def test_a_change_to_a_finished_visits_history_still_holds_sending() -> None:
    database = LocalD1()
    gate = await finished_visit_with_history(database)

    # A correction reopens a finished visit with this history as its dedupe, so
    # a restore that rewinds it must still be caught.
    database.connection.execute("DELETE FROM outbound_events WHERE visit_id = 'done'")
    result = await tick(gate, "2026-09-27T13:02:00Z")

    assert result["held"] is True
    assert await gate.sending_interrupted() is True


@pytest.mark.asyncio
async def test_a_finished_visit_restored_to_active_still_holds_sending() -> None:
    database = LocalD1()
    gate = await finished_visit_with_history(database)

    # A D1 restore brings the visit back: it could send again, so it is caught.
    database.connection.execute("UPDATE visits SET state = 'active' WHERE id = 'done'")
    result = await tick(gate, "2026-09-27T13:02:00Z")

    assert result["held"] is True
    assert await gate.sending_interrupted() is True


class FailingRunningVisitCheckD1(LocalD1):
    def prepare(self, sql: str) -> Prepared:
        if "state IN ('active', 'stopping') LIMIT 1" in sql:
            raise RuntimeError("check failed")
        return super().prepare(sql)


@pytest.mark.asyncio
async def test_a_failed_running_visit_check_still_leaves_the_slow_alarm() -> None:
    database = FailingRunningVisitCheckD1()
    storage = LocalDurableStorage()
    gate = make_gate(database, storage)

    with pytest.raises(RuntimeError, match="check failed"):
        await gate.alarm_tick("2026-09-27T13:00:00Z")

    assert storage.alarm == epoch_ms("2026-09-27T13:05:00Z")


@pytest.mark.asyncio
async def test_a_skipped_read_stores_this_sessions_highest_called_and_never_clears_it() -> (
    None
):
    from next_is_you.domain import QueueObservation, ReadSkipped

    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    page: dict[str, Any] = {}

    class Reader:
        async def observe(self, expected, now):
            facts = QueueObservation(
                expected,
                now.isoformat(),
                None,
                numbers=(),
                **page,
            )
            return ReadSkipped("blank_after_call", progress=facts)

        async def observe_for_start(self, expected, now):
            return await self.observe(expected, now)

    gate.hospital_reader_override = Reader()

    def stored() -> int | None:
        row = database.connection.execute(
            "SELECT near_last_current_number FROM visits WHERE id = 'v1'"
        ).fetchone()
        return row[0]

    # A highest called left over from the frozen state is not this session's.
    page.update(highest_called_number=30, called_in_session=False)
    await tick(gate, "2026-09-27T13:00:00Z")
    assert stored() is None
    page.update(highest_called_number=27, called_in_session=True)
    await tick(gate, "2026-09-27T13:01:00Z")
    assert stored() == 27
    page.update(highest_called_number=None)
    await tick(gate, "2026-09-27T13:02:00Z")
    assert stored() == 27
