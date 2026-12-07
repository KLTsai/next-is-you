"""Visits in a given state, reached the way the product reaches them.

A visit changes only through the repository and the visit lifecycle, so a test
never holds a visit the product could not have produced. Only the synthetic
recipient accounts are inserted directly.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Sequence

from next_is_you.persistence import SqlStore, Statement, VisitRepository
from next_is_you.reminder_decision import Reminder, ReminderDecision
from next_is_you.visit_lifecycle import visit_cutoff

VISIT_DAY = date(2026, 9, 27)
SEEDED_AT = datetime(2026, 9, 27, 0, 0, tzinfo=timezone.utc)


async def add_recipient_account(store: SqlStore, recipient_id: str) -> None:
    """A synthetic recipient who has accepted and can be chosen for a visit."""
    seeded = SEEDED_AT.isoformat()
    await store.execute(
        Statement(
            """INSERT OR IGNORE INTO recipients (id, line_subject, display_name,
            consented_at, friendship_checked_at, active, created_at)
            VALUES (?, ?, 'Synthetic recipient', ?, ?, 1, ?)""",
            (recipient_id, f"line-{recipient_id}", seeded, seeded, seeded),
        )
    )


async def add_draft(
    store: SqlStore,
    visit_id: str = "v1",
    *,
    recipient_ids: Sequence[str] = ("r1",),
    visit_day: date = VISIT_DAY,
    patient_number: int = 85,
    now: datetime = SEEDED_AT,
) -> None:
    """A draft of `recipient_ids`, created through the repository over `store`."""
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=visit_day,
        department_code="SYN",
        clinic_code="SYN-1",
        clinic_session="afternoon",
        patient_number=patient_number,
        now=now,
    )
    for recipient_id in recipient_ids:
        await add_recipient_account(store, recipient_id)
        assert await repository.add_recipient(visit_id, recipient_id, now)


async def store_reminder(
    repository: VisitRepository,
    kind: str,
    *,
    visit_id: str = "v1",
    recipient_id: str = "r1",
    skipped: bool = False,
    now: datetime = SEEDED_AT,
) -> int:
    """Commit one reminder of `kind` the way a tick does. Returns how many stuck."""
    state = await repository.reminder_state(visit_id)
    return await repository.commit_reminders(
        visit_id,
        ReminderDecision(
            (Reminder(recipient_id, kind, "synthetic", skipped=skipped),),
            state.memory,
        ),
        observed_at=now,
        now=now,
    )


async def sendable_event_id(
    repository: VisitRepository,
    kind: str,
    *,
    visit_id: str = "v1",
    recipient_id: str = "r1",
) -> str:
    """The id of the reminder of `kind` that is waiting to be sent."""
    (event,) = [
        event
        for event in await repository.retryable_events(visit_id)
        if event["event_kind"] == kind and event["recipient_id"] == recipient_id
    ]
    return str(event["id"])


async def send_in_flight(
    repository: VisitRepository,
    visit_id: str = "v1",
    *,
    recipient_id: str = "r1",
    now: datetime = SEEDED_AT,
) -> str:
    """A reminder of a running visit whose LINE request has not settled."""
    assert 1 == await store_reminder(
        repository,
        "unavailable",
        visit_id=visit_id,
        recipient_id=recipient_id,
        now=now,
    )
    event_id = await sendable_event_id(
        repository, "unavailable", visit_id=visit_id, recipient_id=recipient_id
    )
    assert await repository.begin_event_attempt(event_id, now) == 1
    return event_id


async def move_draft_to(
    repository: VisitRepository,
    state: str,
    visit_id: str = "v1",
    *,
    recipient_id: str = "r1",
    visit_day: date = VISIT_DAY,
    now: datetime = SEEDED_AT,
    end_reason: str = "organizer_stopped",
) -> None:
    """Take a draft to `state`. `stopping` leaves one send in flight.

    `ended` is reached for `end_reason`, the organizer's Stop or `day_over`. The
    day-over end ends every active visit whose day is over by `visit_day`'s
    cutoff, so reach it before another visit of that day is started.
    """
    lifecycle = repository.lifecycle
    if state == "draft":
        return
    assert await lifecycle.start(visit_id, now)
    if state == "stopping":
        await send_in_flight(repository, visit_id, recipient_id=recipient_id, now=now)
        assert await lifecycle.stop(visit_id, now) == "stopping"
    elif state == "ended" and end_reason == "organizer_stopped":
        assert await lifecycle.stop(visit_id, now) == "ended"
    elif state == "ended":
        assert end_reason == "day_over", end_reason
        assert await lifecycle.end_day_over_visits(visit_cutoff(visit_day)) == 1
    else:
        assert state == "active", state
