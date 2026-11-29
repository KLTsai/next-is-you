"""Start and the scheduled read judge freshness through the read verdict (#256).

Evidence: fixture/mock. A read observed at 10:00:00 is usable at 10:02:00 and
stale at 10:02:01, at Start and at the scheduled progress read.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from local_d1 import LocalD1
from next_is_you.domain import QueueObservation, ReadFailed
from next_is_you.refusal_catalog import SOURCE_READ_STATUSES
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.storage import Statement
from send_gate_support import make_gate

OBSERVED_AT = "2026-09-27T10:00:00+00:00"


class ReadObservedAtTen:
    """A hospital whose every read says it was observed at 10:00:00."""

    async def observe(self, expected, now):
        return QueueObservation(expected, OBSERVED_AT, 70, trustworthy_current=True)

    async def observe_for_start(self, expected, now):
        return await self.observe(expected, now)


async def _draft_started_at(when: str, reader=None):
    database = LocalD1()
    gate = make_gate(database)
    store = CloudflareD1Store(database)
    created = datetime.fromisoformat("2026-09-27T09:00:00+00:00")
    await store.execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (created.isoformat(), created.isoformat(), created.isoformat()),
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=created.date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=created,
    )
    assert await repository.add_recipient("v1", "r1", created)
    gate.hospital_reader_override = reader or ReadObservedAtTen()
    return gate, repository, await gate.start_visit("v1", when)


async def _source_read(repository: VisitRepository) -> tuple[str, str]:
    visit = await repository.get_visit("v1")
    return visit["latest_source_read_status"], visit["latest_source_read_reason"]


@pytest.mark.asyncio
async def test_start_accepts_a_read_two_minutes_old():
    _, repository, result = await _draft_started_at("2026-09-27T10:02:00Z")
    assert result == {"state": "active"}
    assert await _source_read(repository) == ("usable", "none")


@pytest.mark.asyncio
async def test_start_refuses_a_read_two_minutes_and_one_second_old():
    _, repository, result = await _draft_started_at("2026-09-27T10:02:01Z")
    assert result == {"error": "observation_stale"}
    assert await _source_read(repository) == ("stale", "stale_sample")


@pytest.mark.asyncio
async def test_the_scheduled_read_keeps_a_read_two_minutes_old_usable():
    gate, repository, started = await _draft_started_at("2026-09-27T10:00:30Z")
    assert started == {"state": "active"}
    await gate.scheduled_tick("2026-09-27T10:02:00Z")
    assert await _source_read(repository) == ("usable", "none")


@pytest.mark.asyncio
async def test_the_scheduled_read_records_a_read_two_minutes_and_one_second_old_as_stale():
    gate, repository, started = await _draft_started_at("2026-09-27T10:00:30Z")
    assert started == {"state": "active"}
    await gate.scheduled_tick("2026-09-27T10:02:01Z")
    assert await _source_read(repository) == ("stale", "stale_sample")


class TrustedWithNumber:
    def __init__(self, number):
        self.number = number

    async def observe(self, expected, now):
        return QueueObservation(
            expected, now.isoformat(), self.number, trustworthy_current=True
        )

    async def observe_for_start(self, expected, now):
        return await self.observe(expected, now)


@pytest.mark.asyncio
@pytest.mark.parametrize("number", [None, 0, -4])
async def test_start_refuses_a_trusted_read_without_a_positive_number_as_invalid(
    number,
):
    """The one change #256 makes: Start used to call this untrusted."""
    _, repository, result = await _draft_started_at(
        "2026-09-27T10:00:00Z", TrustedWithNumber(number)
    )
    assert result == {"error": "observation_invalid"}
    assert await _source_read(repository) == ("invalid", "invalid_data")


class FailsWith:
    def __init__(self, status):
        self.failure = ReadFailed(status, "no_observation")

    async def observe(self, expected, now):
        return self.failure

    async def observe_for_start(self, expected, now):
        return self.failure


REFUSAL_FOR_STATUS = {
    "unavailable": "observation_unavailable",
    "stale": "observation_stale",
    "untrusted": "observation_untrusted",
    "scope_mismatch": "observation_scope_mismatch",
    "invalid": "observation_invalid",
}


def test_every_unusable_status_has_a_start_refusal():
    assert set(REFUSAL_FOR_STATUS) == SOURCE_READ_STATUSES - {"usable"}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", sorted(REFUSAL_FOR_STATUS))
async def test_start_maps_each_unusable_status_to_its_refusal(status):
    _, _, result = await _draft_started_at("2026-09-27T10:00:00Z", FailsWith(status))
    assert result == {"error": REFUSAL_FOR_STATUS[status]}
