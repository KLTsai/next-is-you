"""What one scheduled tick does with each kind of read (#166, characterization).

Evidence: fixture/mock. A fake clock and a fake hospital reader (the system
edge) on LocalD1, through the tick entry (`SystemSendGate.scheduled_tick`). The
visit is read back through `VisitRepository.get_visit` and
`VisitRepository.reminder_state`. These tests pin the flow as it was before the
judged read was passed into the reminder decision, and pass before and after it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from local_d1 import LocalD1
from next_is_you.domain import (
    NumberStatus,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.storage import Statement
from send_gate_support import accept_database_edits, make_gate, seed

START = datetime.fromisoformat("2026-09-27T13:00:00+00:00")


def minute(index: int) -> str:
    return (START + timedelta(minutes=index)).isoformat().replace("+00:00", "Z")


def checked_in_page(scope, observed_at: str) -> QueueObservation:
    """A trusted read of the visit's clinic where the patient (85) is checked in."""
    return QueueObservation(
        scope,
        observed_at,
        40,
        trustworthy_current=True,
        # 12 checked-in numbers ahead: only the first checked-in reminder is due.
        numbers=(
            *(NumberStatus(84 - index, "checked_in") for index in range(12)),
            NumberStatus(85, "checked_in"),
        ),
        called_in_session=True,
    )


def blank_page(scope, observed_at: str) -> QueueObservation:
    return QueueObservation(
        scope, observed_at, None, numbers=(), called_in_session=False
    )


class ScriptedReader:
    """Answers each scheduled read from a script, in order.

    An entry is a read result, an exception to raise, or a function of the
    scope and the read time that returns one of those.
    """

    def __init__(self, *script: Any) -> None:
        self._script = list(script)

    async def observe(self, scope, now):
        entry = self._script.pop(0)
        if callable(entry):
            entry = entry(scope, now)
        if isinstance(entry, BaseException):
            raise entry
        return entry

    async def observe_for_start(self, scope, now):
        return await self.observe(scope, now)


async def _running_visit(reader: ScriptedReader, *, second_recipient: bool = False):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, now=minute(0))
    repository = VisitRepository(CloudflareD1Store(database))
    if second_recipient:
        timestamp = START.isoformat()
        await CloudflareD1Store(database).execute(
            Statement(
                """INSERT INTO recipients (id, line_subject, display_name,
                consented_at, friendship_checked_at, active, created_at) VALUES
                ('r2', 'synthetic-r2', 'Synthetic two', ?, ?, 1, ?)""",
                (timestamp, timestamp, timestamp),
            )
        )
        await CloudflareD1Store(database).execute(
            Statement(
                "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)"
                " VALUES ('v1', 'r2', ?)",
                (timestamp,),
            )
        )
        await accept_database_edits(gate)
    gate.hospital_reader_override = reader
    return gate, repository


async def _stored(repository: VisitRepository) -> dict[str, Any]:
    visit = await repository.get_visit("v1")
    state = await repository.reminder_state("v1")
    return {
        "status": visit["latest_source_read_status"],
        "reason": visit["latest_source_read_reason"],
        "observed_at": visit["latest_observed_at"],
        "unusable_reads": state.memory.unusable_reads,
    }


async def _queued(gate) -> list[tuple[str, str]]:
    snapshot = await gate.test_snapshot()
    return [
        (event["recipient_id"], event["event_kind"]) for event in snapshot["events"]
    ]


def _failed(scope, now):
    return ReadFailed("unavailable", "no_observation")


@pytest.mark.asyncio
async def test_a_stale_read_is_stored_stale_and_still_owes_the_checked_in_reminder():
    gate, repository = await _running_visit(
        ScriptedReader(
            _failed,
            lambda scope, now: checked_in_page(scope, "2026-09-27T13:00:00Z"),
        )
    )
    await gate.scheduled_tick(minute(0))
    assert (await _stored(repository))["unusable_reads"] == 1

    result = await gate.scheduled_tick(minute(3))

    assert result["visits_evaluated"] == 1
    assert await _stored(repository) == {
        "status": "stale",
        "reason": "stale_sample",
        "observed_at": "2026-09-27T13:00:00Z",
        "unusable_reads": 0,
    }
    assert await _queued(gate) == [("r1", "checked_in")]


@pytest.mark.asyncio
async def test_a_stale_read_ends_a_run_of_failed_reads():
    gate, repository = await _running_visit(
        ScriptedReader(
            _failed,
            _failed,
            lambda scope, now: checked_in_page(scope, "2026-09-27T13:00:00Z"),
            _failed,
        )
    )
    await gate.scheduled_tick(minute(0))
    await gate.scheduled_tick(minute(1))
    await gate.scheduled_tick(minute(3))
    assert (await _stored(repository))["unusable_reads"] == 0
    await gate.scheduled_tick(minute(4))

    assert (await _stored(repository))["unusable_reads"] == 1
    assert await _queued(gate) == [("r1", "checked_in")]


@pytest.mark.asyncio
async def test_a_clinic_not_started_skip_is_stored_and_ends_a_run_of_failed_reads():
    gate, repository = await _running_visit(
        ScriptedReader(
            _failed,
            lambda scope, now: ReadSkipped(
                "clinic_not_started", progress=blank_page(scope, now.isoformat())
            ),
        )
    )
    await gate.scheduled_tick(minute(0))
    assert (await _stored(repository))["unusable_reads"] == 1

    result = await gate.scheduled_tick(minute(1))

    assert result["visits_evaluated"] == 0
    assert await _stored(repository) == {
        "status": "unavailable",
        "reason": "clinic_not_started",
        "observed_at": "2026-09-27T13:01:00Z",
        "unusable_reads": 0,
    }
    assert await _queued(gate) == []


@pytest.mark.asyncio
async def test_a_not_due_skip_without_a_page_changes_nothing():
    gate, repository = await _running_visit(
        ScriptedReader(_failed, ReadSkipped("not_due"))
    )
    await gate.scheduled_tick(minute(0))
    before = await _stored(repository)
    assert before == {
        "status": "unavailable",
        "reason": "no_observation",
        "observed_at": "2026-09-27T13:00:00Z",
        "unusable_reads": 1,
    }

    result = await gate.scheduled_tick(minute(1))

    assert result["visits_evaluated"] == 0
    assert await _stored(repository) == before
    assert await _queued(gate) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("read", "status", "reason"),
    [
        (ReadFailed("stale", "stale_sample"), "stale", "stale_sample"),
        (ReadFailed("untrusted", "untrusted_source"), "untrusted", "untrusted_source"),
        (SourceRefused(), "unavailable", "access_denied"),
        (TimeoutError(), "unavailable", "timeout"),
        (RuntimeError("reader broke"), "invalid", "invalid_data"),
    ],
)
async def test_a_read_without_a_page_stores_its_status_and_raises_the_failed_run(
    read, status, reason
):
    gate, repository = await _running_visit(ScriptedReader(read))

    result = await gate.scheduled_tick(minute(0))

    assert result["visits_evaluated"] == 1
    assert await _stored(repository) == {
        "status": status,
        "reason": reason,
        "observed_at": "2026-09-27T13:00:00Z",
        "unusable_reads": 1,
    }
    assert await _queued(gate) == []


@pytest.mark.asyncio
async def test_three_failed_reads_in_a_row_queue_one_unavailable_message_per_recipient():
    gate, repository = await _running_visit(
        ScriptedReader(_failed, _failed, _failed, _failed), second_recipient=True
    )
    for index in range(2):
        await gate.scheduled_tick(minute(index))
    assert await _queued(gate) == []

    await gate.scheduled_tick(minute(2))
    assert sorted(await _queued(gate)) == [
        ("r1", "unavailable"),
        ("r2", "unavailable"),
    ]

    await gate.scheduled_tick(minute(3))
    assert len(await _queued(gate)) == 2
    assert (await _stored(repository))["unusable_reads"] == 4
