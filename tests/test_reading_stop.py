"""The paused service module owns the reading stop, and every read entry asks it (#260)."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from next_is_you.domain import ClinicSession
from next_is_you.ntuh_reader import STATE_KEY, FetchedPage
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    ReadingStop,
    ReadingStopReason,
    ReadSource,
)
from ntuh_detail_support import running_visit, tick_at
from ntuh_reader_support import (
    DAY,
    PAGE,
    SCHEDULE_FIRST_VISIT,
    SCHEDULE_FIXTURE,
    FakeSource,
    TwoPageSource,
    counts,
    gate_with_visit,
    schedule_sim_now,
    seed_ntuh_at,
    taipei,
)
from ntuh_reads import progress
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import LocalDurableStorage, accept_database_edits

pytestmark = pytest.mark.usefixtures("serve_reader_values")

LOCAL = {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"}
AFTERNOON = ReadSource("ntuh-main", "OPH", ClinicSession.AFTERNOON)
TOMORROW = DAY + timedelta(days=1)
PROGRESS_ENTRIES = (ReadEntry.SCHEDULED_PROGRESS, ReadEntry.START_PROGRESS)
SCHEDULE_ENTRIES = (
    ReadEntry.CLINIC_PICKER,
    ReadEntry.SESSION_CHECK,
    ReadEntry.START_SCHEDULE,
    ReadEntry.DAILY_RECHECK,
)


def service() -> tuple[PausedService, LocalDurableStorage]:
    storage = LocalDurableStorage()
    return PausedService(storage, LOCAL), storage


# The module's own transitions


@pytest.mark.asyncio
async def test_a_fresh_environment_has_no_reading_stop():
    paused, storage = service()
    for entry in ReadEntry:
        assert await paused.reading_stop(entry, AFTERNOON, DAY) is None
    assert storage.values == {}


@pytest.mark.asyncio
async def test_entering_a_reading_stop_records_todays_reason():
    paused, _ = service()
    assert await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    stop = await paused.reading_stop(ReadEntry.SCHEDULED_PROGRESS, AFTERNOON, DAY)
    assert stop == ReadingStop("access_denied")


@pytest.mark.asyncio
async def test_a_stop_covers_its_own_session_and_day_only():
    paused, _ = service()
    await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    morning = ReadSource("ntuh-main", "OPH", ClinicSession.MORNING)
    other_department = ReadSource("ntuh-main", "ENT", ClinicSession.AFTERNOON)
    entry = ReadEntry.SCHEDULED_PROGRESS
    assert await paused.reading_stop(entry, morning, DAY) is None
    assert await paused.reading_stop(entry, other_department, DAY) is None
    assert await paused.reading_stop(entry, AFTERNOON, TOMORROW) is None


@pytest.mark.asyncio
async def test_entering_a_stop_already_in_force_is_refused_and_writes_nothing():
    paused, storage = service()
    assert await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    before = dict(storage.values)
    assert not await paused.stop_reading(
        AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED
    )
    assert storage.values == before


@pytest.mark.asyncio
async def test_a_stop_ends_with_its_taipei_day():
    paused, _ = service()
    await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    assert not await paused.end_reading_stops_before(DAY)
    assert await paused.end_reading_stops_before(TOMORROW)
    entry = ReadEntry.SCHEDULED_PROGRESS
    assert await paused.reading_stop(entry, AFTERNOON, DAY) is None
    assert await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)


@pytest.mark.asyncio
async def test_leaving_when_no_stop_is_in_force_writes_nothing():
    paused, storage = service()
    assert not await paused.end_reading_stops_before(DAY)
    assert storage.values == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", PROGRESS_ENTRIES)
async def test_a_stop_holds_back_the_progress_reads(entry):
    paused, _ = service()
    await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    assert await paused.reading_stop(entry, AFTERNOON, DAY) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", SCHEDULE_ENTRIES)
async def test_a_stop_leaves_the_schedule_reads_alone_today(entry):
    paused, _ = service()
    await paused.stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    assert await paused.reading_stop(entry, AFTERNOON, DAY) is None


# Each read entry through the send gate, with a stop entered through the module


def paused_of(gate) -> PausedService:
    return PausedService(gate.ctx.storage, gate.env)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refusal", [FetchedPage(403, ""), FetchedPage(401, ""), FetchedPage(302, "")]
)
async def test_a_refused_capture_stops_the_scheduled_read_for_the_day(refusal):
    source = TwoPageSource(refusal, progress())
    database, gate = await running_visit(source)
    await tick_at(gate, 15, 0)
    assert counts(database, "v")[:2] == ("unavailable", "access_denied")
    stop = await paused_of(gate).reading_stop(
        ReadEntry.SCHEDULED_PROGRESS, AFTERNOON, DAY
    )
    assert stop == ReadingStop("access_denied")
    requested = len(source.requests)
    for minute in (1, 3, 10, 30):
        await tick_at(gate, 15, minute)
    assert len(source.requests) == requested
    assert counts(database, "v")[:2] == ("unavailable", "access_denied")


@pytest.mark.asyncio
async def test_a_stop_entered_through_the_module_holds_the_scheduled_read():
    source = TwoPageSource(PAGE, progress())
    database, gate = await running_visit(source)
    await paused_of(gate).stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    await tick_at(gate, 15, 0)
    assert source.requests == []
    assert counts(database, "v")[:2] == ("unavailable", "access_denied")


@pytest.mark.asyncio
async def test_the_next_taipei_day_the_scheduled_read_requests_again():
    source = TwoPageSource(PAGE, progress())
    database, gate = await running_visit(source)
    await paused_of(gate).stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    await tick_at(gate, 15, 0)
    assert source.requests == []
    await seed_ntuh_at(database, gate, "next", TOMORROW)
    await gate.scheduled_tick((taipei(0, 5) + timedelta(days=1)).isoformat())
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start("next", taipei(0, 6) + timedelta(days=1))
    await accept_database_edits(gate)
    await gate.scheduled_tick((taipei(15, 0) + timedelta(days=1)).isoformat())
    assert source.requests != []
    entry = ReadEntry.SCHEDULED_PROGRESS
    assert await paused_of(gate).reading_stop(entry, AFTERNOON, DAY) is None


@pytest.mark.asyncio
async def test_the_clinic_picker_still_reads_under_a_stop():
    source = FakeSource(PAGE)
    _, gate = await gate_with_visit(source)
    await paused_of(gate).stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    result = await gate.list_clinics(
        "ntuh-main", "OPH", DAY.isoformat(), taipei(14, 0).isoformat()
    )
    assert result["available"] is True and source.urls != []


@pytest.mark.asyncio
async def test_save_and_edit_still_read_the_schedule_under_a_stop():
    source = FakeSource(PAGE, schedule=SCHEDULE_FIXTURE)
    _, gate = await gate_with_visit(source)
    evening = ReadSource("ntuh-main", "OPH", ClinicSession.EVENING)
    await paused_of(gate).stop_reading(
        evening, SCHEDULE_FIRST_VISIT, ReadingStopReason.ACCESS_DENIED
    )
    await gate.session_offered(
        "ntuh-main",
        "OPH",
        SCHEDULE_FIRST_VISIT.isoformat(),
        "evening",
        schedule_sim_now().isoformat(),
    )
    assert source.requests != []


@pytest.mark.asyncio
async def test_start_still_reads_the_schedule_and_is_refused_as_before():
    source = TwoPageSource(PAGE, progress())
    database, gate = await running_visit(source)
    repository = VisitRepository(CloudflareD1Store(database))
    await repository.lifecycle.stop("v", taipei(14, 0))
    await gate.scheduled_tick(taipei(14, 1).isoformat())
    await paused_of(gate).stop_reading(AFTERNOON, DAY, ReadingStopReason.ACCESS_DENIED)
    await seed_ntuh_at(database, gate, "s", DAY)
    result = await gate.start_visit("s", taipei(15, 0).isoformat())
    # Start's schedule check still asked the hospital; its progress read did not.
    assert source.requests != []
    assert "error" in result
    assert counts(database, "s")[:2] == ("unavailable", "access_denied")


# A stop stored by the reader before the module took it over


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored",
    [
        {f"T0|OPH|afternoon|blocked|{DAY}": {"blocked": True}},
        {f"T0|OPH|afternoon|{DAY}": {"blocked": True}},
    ],
)
async def test_a_stop_the_reader_stored_before_is_still_a_stop_until_the_day_ends(
    stored,
):
    source = TwoPageSource(PAGE, progress())
    database, gate = await running_visit(source)
    gate.ctx.storage.values[STATE_KEY] = json.dumps(stored)
    await tick_at(gate, 15, 0)
    assert source.requests == []
    assert counts(database, "v")[:2] == ("unavailable", "access_denied")
    paused = paused_of(gate)
    entry = ReadEntry.SCHEDULED_PROGRESS
    assert await paused.reading_stop(entry, AFTERNOON, DAY) == ReadingStop(
        "access_denied"
    )
    # Another read of the day does not lose it from the reader's storage.
    await tick_at(gate, 15, 5)
    assert source.requests == []
    await gate.scheduled_tick((taipei(0, 5) + timedelta(days=1)).isoformat())
    assert await paused.reading_stop(entry, AFTERNOON, DAY) is None
