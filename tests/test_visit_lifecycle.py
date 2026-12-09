"""The visit lifecycle module: every allowed and refused transition (#251).

Fixture/mock evidence: the lifecycle over a local database, with a fixed clock.
Each refused transition is checked against every row the product stores.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from local_d1 import LocalStore
from next_is_you import visit_lifecycle
from next_is_you.persistence import VisitRepository
from next_is_you.request_errors import REQUEST_ERROR_STATUSES
from next_is_you.storage import iso_utc
from next_is_you.visit_lifecycle import RecipientRemoval
from visit_states import (
    SEEDED_AT,
    add_draft,
    move_draft_to,
    send_in_flight,
    store_reminder,
)

STATES = ("draft", "active", "stopping", "ended")
NOW = datetime(2026, 9, 27, 1, 0, tzinfo=timezone.utc)
# 23:59 Asia/Taipei on the seeded visit day, and 48 hours after it.
CUTOFF = datetime(2026, 9, 27, 15, 59, tzinfo=timezone.utc)
DUE = datetime(2026, 9, 29, 15, 59, tzinfo=timezone.utc)
SECOND = timedelta(seconds=1)
# state, end reason, ended-at and deletion time of the two ends that exist today.
STOPPED_END = (
    "ended",
    "organizer_stopped",
    "2026-09-27T01:00:00Z",
    "2026-09-29T01:00:00Z",
)
DAY_OVER_END = ("ended", "day_over", "2026-09-27T15:59:00Z", "2026-09-29T15:59:00Z")


def others(*allowed: str) -> list[str]:
    return [state for state in STATES if state not in allowed]


async def visit_in(
    state: str,
    *,
    recipient_ids: tuple[str, ...] = ("r1",),
    end_reason: str = "organizer_stopped",
) -> tuple[LocalStore, VisitRepository]:
    store = LocalStore()
    repository = VisitRepository(store)
    await add_draft(store, recipient_ids=recipient_ids)
    await move_draft_to(repository, state, end_reason=end_reason)
    return store, repository


def stored(store: LocalStore) -> list[list[tuple]]:
    """Every row a transition could write."""
    return [
        [tuple(row) for row in store.connection.execute(f"SELECT * FROM {table}")]
        for table in ("visits", "visit_recipients", "outbound_events", "recipients")
    ]


def visit(store: LocalStore) -> dict:
    row = store.connection.execute("SELECT * FROM visits WHERE id = 'v1'").fetchone()
    return dict(row) if row is not None else {}


def ended(store: LocalStore) -> tuple[str, str | None, str | None, str | None]:
    row = visit(store)
    return row["state"], row["end_reason"], row["ended_at"], row["delete_after"]


def settle(store: LocalStore) -> None:
    """The LINE request in flight is answered."""
    store.connection.execute(
        "UPDATE outbound_events SET outcome = 'accepted' WHERE outcome = 'in_flight'"
    )


def test_the_states_are_the_ones_the_product_stores() -> None:
    assert visit_lifecycle.STATES == STATES


# Start


@pytest.mark.asyncio
async def test_start_runs_a_draft_and_freezes_its_recipients() -> None:
    store, repository = await visit_in("draft")

    assert visit_lifecycle.can_start("draft")
    assert await repository.lifecycle.start("v1", NOW)

    row = visit(store)
    assert row["state"] == "active"
    assert row["roster_frozen"] == 1
    assert row["started_at"] == "2026-09-27T01:00:00Z"
    assert row["draft_expires_at"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("state", others("draft"))
async def test_start_is_refused_outside_draft_and_writes_nothing(state: str) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert not visit_lifecycle.can_start(state)
    assert not await repository.lifecycle.start("v1", NOW)

    assert stored(store) == before


@pytest.mark.asyncio
async def test_start_is_refused_without_a_recipient_and_writes_nothing() -> None:
    store, repository = await visit_in("draft", recipient_ids=())
    before = stored(store)

    assert not await repository.lifecycle.start("v1", SEEDED_AT)

    assert stored(store) == before


# Stop


@pytest.mark.asyncio
async def test_stop_ends_a_running_visit_with_no_send_in_flight() -> None:
    store, repository = await visit_in("active")

    assert visit_lifecycle.can_stop("active")
    assert await repository.lifecycle.stop("v1", NOW) == "ended"

    assert ended(store) == STOPPED_END


@pytest.mark.asyncio
async def test_stop_with_a_send_in_flight_waits_in_stopping() -> None:
    store, repository = await visit_in("active")
    await send_in_flight(repository)

    assert await repository.lifecycle.stop("v1", NOW) == "stopping"

    assert ended(store) == ("stopping", None, None, None)


@pytest.mark.asyncio
async def test_stop_again_on_a_stopping_visit_ends_it_once_the_send_settled() -> None:
    store, repository = await visit_in("stopping")
    settle(store)

    assert visit_lifecycle.can_stop("stopping")
    assert await repository.lifecycle.stop("v1", NOW) == "ended"

    assert ended(store) == STOPPED_END


@pytest.mark.asyncio
async def test_stop_again_with_the_send_still_in_flight_writes_nothing() -> None:
    store, repository = await visit_in("stopping")
    before = stored(store)

    assert await repository.lifecycle.stop("v1", NOW) == "stopping"

    assert stored(store) == before


@pytest.mark.asyncio
async def test_a_repeated_stop_answers_ended_and_writes_nothing() -> None:
    store, repository = await visit_in("ended")
    before = stored(store)

    assert visit_lifecycle.can_stop("ended")
    assert await repository.lifecycle.stop("v1", NOW) == "ended"

    assert stored(store) == before


@pytest.mark.asyncio
async def test_stop_of_a_draft_is_refused_and_writes_nothing() -> None:
    store, repository = await visit_in("draft")
    before = stored(store)

    assert not visit_lifecycle.can_stop("draft")
    assert await repository.lifecycle.stop("v1", NOW) == "draft"

    assert stored(store) == before


@pytest.mark.asyncio
async def test_stop_of_a_day_over_visit_answers_ended_and_keeps_its_reason() -> None:
    store, repository = await visit_in("ended", end_reason="day_over")
    before = stored(store)

    assert await repository.lifecycle.stop("v1", NOW) == "ended"

    assert stored(store) == before
    assert visit(store)["end_reason"] == "day_over"


@pytest.mark.asyncio
async def test_stop_of_an_unknown_visit_answers_nothing() -> None:
    _, repository = await visit_in("active")

    assert await repository.lifecycle.stop("missing", NOW) is None


@pytest.mark.asyncio
async def test_stop_rejects_a_naive_time_and_writes_nothing() -> None:
    store, repository = await visit_in("active")
    before = stored(store)

    with pytest.raises(ValueError, match="timezone-aware"):
        await repository.lifecycle.stop("v1", datetime(2026, 9, 27, 1, 0))

    assert stored(store) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["active", "stopping"])
async def test_stop_during_a_send_closes_the_visit_to_new_sends(state: str) -> None:
    store, repository = await visit_in(state)
    if state == "active":
        await send_in_flight(repository)

    assert await repository.lifecycle.request_stop_during_send("v1")

    assert ended(store) == ("stopping", None, None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["draft", "active", "ended"])
async def test_stop_during_a_send_is_refused_without_one_and_writes_nothing(
    state: str,
) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert not await repository.lifecycle.request_stop_during_send("v1")

    assert stored(store) == before


# Finalizing a stop


@pytest.mark.asyncio
async def test_finalizing_a_stop_ends_the_visit_once_its_send_settles() -> None:
    store, repository = await visit_in("stopping")
    settle(store)

    assert await repository.lifecycle.finalize_stops(NOW) == 1

    assert ended(store) == STOPPED_END


@pytest.mark.asyncio
async def test_finalizing_a_stop_waits_for_the_send_and_writes_nothing() -> None:
    store, repository = await visit_in("stopping")
    before = stored(store)

    assert await repository.lifecycle.finalize_stops(NOW) == 0

    assert stored(store) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("state", others("stopping"))
async def test_finalizing_leaves_a_visit_that_is_not_stopping(state: str) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert await repository.lifecycle.finalize_stops(NOW) == 0

    assert stored(store) == before


# The day-over end


@pytest.mark.asyncio
async def test_the_day_over_end_starts_at_the_cutoff() -> None:
    store, repository = await visit_in("active")
    before = stored(store)
    assert await repository.lifecycle.end_day_over_visits(CUTOFF - SECOND) == 0
    assert stored(store) == before

    assert await repository.lifecycle.end_day_over_visits(CUTOFF) == 1

    assert ended(store) == DAY_OVER_END


@pytest.mark.asyncio
async def test_a_day_over_end_found_late_counts_from_the_visit_days_cutoff() -> None:
    store, repository = await visit_in("active")

    late = CUTOFF + timedelta(days=1)
    assert await repository.lifecycle.end_day_over_visits(late) == 1

    assert ended(store) == DAY_OVER_END


@pytest.mark.asyncio
@pytest.mark.parametrize("state", others("active"))
async def test_the_day_over_end_leaves_a_visit_that_is_not_active(state: str) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert await repository.lifecycle.end_day_over_visits(CUTOFF) == 0

    assert stored(store) == before


@pytest.mark.asyncio
async def test_the_day_over_end_rejects_a_naive_time_and_writes_nothing() -> None:
    store, repository = await visit_in("active")
    before = stored(store)

    with pytest.raises(ValueError, match="timezone-aware"):
        await repository.lifecycle.end_day_over_visits(datetime(2026, 9, 28, 0, 0))

    assert stored(store) == before


# An ended visit is final


@pytest.mark.parametrize("state", visit_lifecycle.STATES)
def test_only_a_draft_can_be_corrected(state: str) -> None:
    assert visit_lifecycle.can_correct(state) is (state == "draft")


# Removing a recipient


@pytest.mark.asyncio
@pytest.mark.parametrize("state", STATES)
async def test_a_recipient_can_be_removed_while_another_remains(state: str) -> None:
    _, repository = await visit_in(state, recipient_ids=("r1", "r2"))

    assert visit_lifecycle.can_remove_recipient(state)
    assert (
        await repository.lifecycle.remove_recipient("v1", "r2") is RecipientRemoval.DONE
    )

    assert await repository.selected_recipient_ids("v1") == {"r1"}


@pytest.mark.asyncio
@pytest.mark.parametrize("state", STATES)
async def test_removing_the_last_recipient_is_not_allowed_and_writes_nothing(
    state: str,
) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert (
        await repository.lifecycle.remove_recipient("v1", "r1")
        is RecipientRemoval.NOT_ALLOWED
    )

    assert stored(store) == before


@pytest.mark.asyncio
async def test_removing_someone_not_on_the_visit_is_done_and_writes_nothing() -> None:
    store, repository = await visit_in("active", recipient_ids=("r1", "r2"))
    before = stored(store)

    assert (
        await repository.lifecycle.remove_recipient("v1", "stranger")
        is RecipientRemoval.DONE
    )

    assert stored(store) == before


@pytest.mark.asyncio
async def test_removing_from_a_visit_that_is_not_there_is_not_found() -> None:
    _, repository = await visit_in("active")

    assert (
        await repository.lifecycle.remove_recipient("unknown", "r1")
        is RecipientRemoval.VISIT_NOT_FOUND
    )


@pytest.mark.asyncio
async def test_a_refused_removal_state_is_not_allowed_and_writes_nothing(
    monkeypatch,
) -> None:
    store, repository = await visit_in("active", recipient_ids=("r1", "r2"))
    before = stored(store)
    monkeypatch.setattr(visit_lifecycle, "RECIPIENT_REMOVAL_FROM", ("draft",))

    assert (
        await repository.lifecycle.remove_recipient("v1", "r2")
        is RecipientRemoval.NOT_ALLOWED
    )

    assert stored(store) == before


@pytest.mark.parametrize("outcome", RecipientRemoval)
def test_a_removal_outcome_that_is_not_done_is_a_request_error_code(
    outcome: RecipientRemoval,
) -> None:
    if outcome is not RecipientRemoval.DONE:
        assert outcome.value in REQUEST_ERROR_STATUSES


# The 48-hour deletion


@pytest.mark.asyncio
@pytest.mark.parametrize("end_reason", ["organizer_stopped", "day_over"])
async def test_an_ended_visit_is_deleted_once_its_48_hours_run_out(
    end_reason: str,
) -> None:
    store, repository = await visit_in("ended", end_reason=end_reason)
    due = datetime.fromisoformat(visit(store)["delete_after"])
    before = stored(store)
    assert await repository.lifecycle.delete_expired_visits(due - SECOND) == 0
    assert stored(store) == before

    assert await repository.lifecycle.delete_expired_visits(due) == 1

    assert await repository.get_visit("v1") is None


@pytest.mark.asyncio
async def test_an_ended_visit_with_a_send_in_flight_is_kept() -> None:
    store, repository = await visit_in("active")
    await send_in_flight(repository)
    assert await repository.lifecycle.end_day_over_visits(CUTOFF) == 1
    before = stored(store)

    assert await repository.lifecycle.delete_expired_visits(DUE) == 0
    assert stored(store) == before

    settle(store)
    assert await repository.lifecycle.delete_expired_visits(DUE) == 1
    assert stored(store)[:3] == [[], [], []]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["draft", "active", "stopping"])
async def test_the_ended_deletion_never_takes_a_visit_that_has_not_ended(
    state: str,
) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert (
        await repository.lifecycle.delete_expired_visits(DUE + timedelta(days=30)) == 0
    )

    assert stored(store) == before


@pytest.mark.asyncio
async def test_a_draft_is_deleted_once_its_deletion_time_passes() -> None:
    store, repository = await visit_in("draft")
    before = stored(store)
    assert await repository.lifecycle.delete_expired_drafts(DUE - SECOND) == 0
    assert stored(store) == before

    assert await repository.lifecycle.delete_expired_drafts(DUE) == 1

    assert await repository.get_visit("v1") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("state", others("draft"))
async def test_the_draft_deletion_never_takes_a_started_visit(state: str) -> None:
    store, repository = await visit_in(state)
    before = stored(store)

    assert (
        await repository.lifecycle.delete_expired_drafts(DUE + timedelta(days=30)) == 0
    )

    assert stored(store) == before


@pytest.mark.asyncio
async def test_a_stop_rule_without_active_leaves_a_running_visit(monkeypatch) -> None:
    store, repository = await visit_in("active")
    before = stored(store)
    monkeypatch.setattr(visit_lifecycle, "STOP_ACCEPTS", ("stopping", "ended"))

    assert await repository.lifecycle.stop("v1", NOW) == "active"

    assert stored(store) == before


@pytest.mark.asyncio
async def test_stop_during_a_send_is_refused_once_a_stopping_visits_send_settled() -> (
    None
):
    store, repository = await visit_in("stopping")
    settle(store)
    before = stored(store)

    assert not await repository.lifecycle.request_stop_during_send("v1")

    assert stored(store) == before


# Ending a visit cancels its reminders (#361)


def outcomes(store: LocalStore) -> dict[str, tuple[str, str | None]]:
    """Each reminder's outcome and cancel cause, by event kind."""
    return {
        row["event_kind"]: (row["outcome"], row["cancel_cause"])
        for row in store.connection.execute(
            "SELECT event_kind, outcome, cancel_cause FROM outbound_events"
        )
    }


async def end_for(repository: VisitRepository, reason: str, at: datetime) -> None:
    """End the running visit v1 for `reason`, as of `at`."""
    if reason == "organizer_stopped":
        assert await repository.lifecycle.stop("v1", at) == "ended"
    else:
        assert reason == "day_over", reason
        assert await repository.lifecycle.end_day_over_visits(at) == 1


async def seed_reminders(store: LocalStore, repository: VisitRepository) -> None:
    """Four reminders of the running visit: pending, unknown, accepted, failed."""
    for kind in ("check_in_soon", "unavailable", "passed", "checked_in"):
        assert await store_reminder(repository, kind) == 1
    for kind, outcome in (
        ("unavailable", "unknown"),
        ("passed", "accepted"),
        ("checked_in", "failed"),
    ):
        store.connection.execute(
            "UPDATE outbound_events SET outcome = ? WHERE event_kind = ?",
            (outcome, kind),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["organizer_stopped", "day_over"])
async def test_ending_a_visit_cancels_its_pending_and_unknown_reminders(
    reason: str,
) -> None:
    store, repository = await visit_in("active")
    await seed_reminders(store, repository)

    await end_for(repository, reason, NOW if reason == "organizer_stopped" else CUTOFF)

    assert outcomes(store) == {
        "check_in_soon": ("cancelled", reason),
        "unavailable": ("cancelled", reason),
        "passed": ("accepted", None),
        "checked_in": ("failed", None),
    }
    assert await repository.retryable_events("v1") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["organizer_stopped", "day_over"])
async def test_ending_a_visit_records_when_each_reminder_was_cancelled(
    reason: str,
) -> None:
    # The day-over step runs after the cutoff it dates the end with: the cancel
    # time is when the step ran.
    at = NOW if reason == "organizer_stopped" else CUTOFF + timedelta(minutes=5)
    store, repository = await visit_in("active")
    await seed_reminders(store, repository)

    await end_for(repository, reason, at)

    times = {
        row["event_kind"]: row["cancelled_at"]
        for row in store.connection.execute(
            "SELECT event_kind, cancelled_at FROM outbound_events"
        )
    }
    assert times == {
        "check_in_soon": iso_utc(at),
        "unavailable": iso_utc(at),
        "passed": None,
        "checked_in": None,
    }


@pytest.mark.asyncio
async def test_a_stop_waiting_for_a_send_cancels_nothing_until_the_visit_ends() -> None:
    store, repository = await visit_in("stopping")
    store.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind, "
        "retry_key, payload_json, outcome, created_at) VALUES "
        "('e2', 'v1', 'r1', 'check_in_soon', 'k2', '{}', 'pending', '2026-09-27T00:00:00Z')"
    )
    before = outcomes(store)

    assert await repository.lifecycle.finalize_stops(NOW) == 0
    assert outcomes(store) == before

    settle(store)
    assert await repository.lifecycle.finalize_stops(NOW) == 1
    assert outcomes(store)["check_in_soon"] == ("cancelled", "organizer_stopped")


@pytest.mark.asyncio
async def test_another_visits_reminders_are_not_cancelled() -> None:
    store, repository = await visit_in("active", recipient_ids=("r1",))
    await add_draft(store, visit_id="v2", recipient_ids=("r1",), patient_number=86)
    assert await repository.lifecycle.start("v2", NOW)
    assert await store_reminder(repository, "check_in_soon", visit_id="v2") == 1

    assert await repository.lifecycle.stop("v1", NOW) == "ended"

    assert outcomes(store) == {"check_in_soon": ("pending", None)}


# The 48-hour deletion counts from ended-at, never from the reason (#361)

TAIPEI = timezone(timedelta(hours=8))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "ended_at", "still_stored", "gone"),
    [
        (
            "organizer_stopped",
            datetime(2026, 11, 25, 14, 0, tzinfo=TAIPEI),
            datetime(2026, 11, 27, 13, 59, tzinfo=TAIPEI),
            datetime(2026, 11, 27, 14, 0, tzinfo=TAIPEI),
        ),
        (
            "day_over",
            datetime(2026, 11, 25, 23, 59, tzinfo=TAIPEI),
            datetime(2026, 11, 27, 23, 58, tzinfo=TAIPEI),
            datetime(2026, 11, 27, 23, 59, tzinfo=TAIPEI),
        ),
    ],
)
async def test_a_visit_is_deleted_48_hours_after_it_ended_for_every_reason(
    reason: str, ended_at: datetime, still_stored: datetime, gone: datetime
) -> None:
    store = LocalStore()
    repository = VisitRepository(store)
    visit_day = ended_at.date()
    await add_draft(store, visit_day=visit_day)
    await move_draft_to(
        repository, "active", visit_day=visit_day, now=ended_at - timedelta(hours=1)
    )
    await end_for(repository, reason, ended_at)

    assert await repository.lifecycle.delete_expired_visits(still_stored) == 0
    assert visit(store)["state"] == "ended"
    assert await repository.lifecycle.delete_expired_visits(gone) == 1
    assert visit(store) == {}
