"""Start on a visit that is already active answers started (#367).

Fixture/mock evidence: the real send gate and registry over a local database
and a fake hospital transport. No network.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from next_is_you.persistence import CloudflareD1Store, VisitRepository
from ntuh_reader_support import (
    FakeSource,
    SCHEDULE_FIRST_VISIT,
    SCHEDULE_FIXTURE,
    gate_with_visit,
    preflight_now,
    seed_ntuh_at,
)

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")


@pytest.mark.asyncio
async def test_a_second_start_answers_started_and_changes_nothing():
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(
        database,
        gate,
        "visit",
        SCHEDULE_FIRST_VISIT,
        clinic_code="03/合成醫師甲/角膜",
        session="morning",
        patient=6,
    )
    first = preflight_now()
    assert await gate.start_visit("visit", first.isoformat()) == {"state": "active"}

    repository = VisitRepository(CloudflareD1Store(database))

    async def observed():
        return (
            await repository.get_visit("visit"),
            await repository.organizer_visits(),
            await gate.test_snapshot(),
        )

    before = await observed()
    requests = list(source.requests)
    alarm = await gate.ctx.storage.getAlarm()

    # Past the reader's 60 s memo, so another schedule read would show.
    later = first + timedelta(minutes=5)
    result = await gate.start_visit("visit", later.isoformat())

    assert result == {"state": "active"}
    assert requests, "the first Start read the clinic schedule"
    assert source.requests == requests
    after = await observed()
    assert after == before
    assert after[2]["events"] == []
    assert after[2]["line_requests"] == []
    assert await gate.ctx.storage.getAlarm() == alarm
