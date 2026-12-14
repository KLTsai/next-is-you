"""The daily recheck steps its clinic schedule read by alarm (#369, ADR 0008).

Fixture/mock evidence on the committed #205 captures (ADR 0006). The reader
object is a real `ClinicScheduleReader` over in-memory SQLite, its alarm is the
storage's alarm slot, and the clock is fake: a test fires the alarm at the time
it was set for, as the runtime does.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from next_is_you import schedule_wire as wire
from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    SourceRefused,
)
from next_is_you.ntuh_reader import FetchedPage, NtuhProgressReader
from next_is_you.schedule_page_store import LEASE
from next_is_you.schedule_reader_client import ReaderWorkerSchedule
from next_is_you.schedule_recheck import ALARM_GAP
from next_is_you.ntuh_clinic_schedule import parse_schedule
from ntuh_reader_support import FakeSource
from reader_alarm_support import (
    CAPTURE_DAY,
    CAPTURE_NOW as START,
    capture_body,
    capture_match,
    streamed,
)
from reader_recheck_support import RecheckHarness
from send_gate_support import LocalDurableStorage


def _harness(department: str = "oph") -> tuple[RecheckHarness, MatchQuery]:
    return (
        RecheckHarness(FakeSource(schedule=streamed(capture_body(department)))),
        capture_match(department),
    )


@pytest.mark.asyncio
async def test_a_recheck_with_no_read_starts_one_and_the_alarm_steps_it_to_the_next_tick() -> (
    None
):
    harness, query = _harness()

    first = await harness.tick(query)

    # The draft stays unchecked: a transient reason, and nothing was fetched yet.
    assert first.kind is MatchKind.UNAVAILABLE and first.reason == "no_observation"
    assert harness.page_requests() == 0
    assert harness.storage.alarm is not None

    fired = await harness.fire_alarms()

    # The 2,275,042-byte page: 1 store step and 18 scan steps of 128 KiB.
    assert fired == 19
    assert harness.page_requests() == 1
    second = await harness.tick(query)
    assert second.kind is MatchKind.MATCHED
    assert harness.storage.alarm is None


@pytest.mark.asyncio
async def test_drafts_of_one_department_share_one_read_and_no_tick_awaits_the_hospital() -> (
    None
):
    harness, query = _harness()
    other = MatchQuery(
        "ntuh-main", "OPH", query.visit_date, query.session, "no-such/clinic/code"
    )

    # Two drafts in one tick, then a tick while the read is still stepping.
    await harness.tick(query)
    await harness.tick(other)
    assert harness.page_requests() == 0
    await harness.fire_alarms()
    await harness.tick(query)
    await harness.tick(other)

    assert harness.page_requests() == 1
    assert (await harness.tick(query)).kind is MatchKind.MATCHED
    assert (await harness.tick(other)).kind is MatchKind.NOT_SCHEDULED


@pytest.mark.asyncio
async def test_the_objects_alarm_is_always_its_one_jobs_next_step() -> None:
    harness, query = _harness()
    sets: list[int] = []
    original = harness.storage.setAlarm

    async def spy(at: int) -> None:
        sets.append(at)
        await original(at)

    harness.storage.setAlarm = spy  # type: ignore[method-assign]

    await harness.tick(query)
    await harness.tick(query)
    # A second tick during the wait moves the alarm to the same time, not later.
    assert len(set(sets)) == 1
    assert sets[0] == int((START + timedelta(seconds=1)).timestamp() * 1000)

    await harness.fire_alarms()

    # Every step set the next alarm one gap after the step ran.
    assert harness.alarm_times[0] == START + timedelta(seconds=1)
    gaps = {b - a for a, b in zip(harness.alarm_times, harness.alarm_times[1:])}
    assert gaps == {timedelta(seconds=1)}


@pytest.mark.asyncio
async def test_a_moved_doctor_is_answered_alike_by_the_stepped_recheck_and_the_whole_page_parse() -> (
    None
):
    # 11/26 on the 眼科 page: 張逖文's one card is 上午, 03 診.
    harness, _ = _harness()
    query = MatchQuery(
        "ntuh-main", "OPH", date(2026, 11, 26), ClinicSession.MORNING, "05/張逖文/網膜"
    )
    _, whole = parse_schedule(capture_body("oph").decode("utf-8"), CAPTURE_DAY)
    # The same match over the schedule the whole page parses to.
    parsed = NtuhProgressReader(
        LocalDurableStorage(),
        FakeSource(schedule=streamed(capture_body("oph"))),
        stored_schedule=lambda: ("ok", whole),
    )

    await harness.tick(query)
    await harness.fire_alarms()
    stepped_answer = await harness.tick(query)

    assert stepped_answer == ClinicMatch(
        MatchKind.MOVED, moved_to=MovedTo("03", ClinicSession.MORNING)
    )
    assert stepped_answer == await parsed.match_clinic(query, START)


def test_the_alarm_gap_is_well_under_the_lease() -> None:
    assert ALARM_GAP * 10 <= LEASE


@pytest.mark.asyncio
async def test_a_full_read_survives_alarms_that_fire_late_by_seconds() -> None:
    harness, query = _harness()

    await harness.tick(query)
    # A step lands two seconds late each time, still far from the 30 s lease.
    await harness.fire_alarms(late=timedelta(seconds=2))

    assert (await harness.tick(query)).kind is MatchKind.MATCHED
    assert harness.page_requests() == 1


@pytest.mark.asyncio
async def test_a_read_of_an_earlier_day_does_not_answer_the_recheck() -> None:
    harness, query = _harness()
    await harness.tick(query)
    await harness.fire_alarms()
    assert harness.page_requests() == 1

    harness.clock.now = START + timedelta(days=1)
    next_day = await harness.tick(query)

    assert next_day.reason == "no_observation"
    await harness.fire_alarms()
    assert harness.page_requests() == 2


@pytest.mark.asyncio
async def test_a_refused_read_is_a_refusal_once_then_a_retry_reads_again() -> None:
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(403, "")))
    _, query = _harness()

    assert (await harness.tick(query)).reason == "no_observation"
    await harness.fire_alarms()

    refused = await ReaderWorkerSchedule(harness.namespace).recheck_clinic(
        query, harness.clock.now
    )
    assert isinstance(refused, SourceRefused)
    # The refusal was delivered; a read starts again at the retry time.
    assert harness.storage.alarm is None
    harness.clock.now = START + timedelta(minutes=30, seconds=1)
    await harness.tick(query)
    assert harness.storage.alarm is not None


@pytest.mark.asyncio
async def test_a_failed_read_leaves_the_draft_unchecked_until_the_retry_reads_again() -> (
    None
):
    harness = RecheckHarness(FakeSource(schedule=FetchedPage(500, "")))
    _, query = _harness()

    await harness.tick(query)
    await harness.fire_alarms()
    assert harness.storage.alarm is None
    harness.clock.now = START + timedelta(minutes=30, seconds=1)
    assert (await harness.tick(query)).reason == "no_observation"
    await harness.fire_alarms()

    assert harness.page_requests() == 2


@pytest.mark.asyncio
async def test_a_job_whose_alarm_chain_broke_is_started_again() -> None:
    harness, query = _harness()
    await harness.tick(query)
    harness.storage.alarm = None  # the chain broke: nothing will step it

    # A broken chain is a failed read: it is started again at the retry time.
    harness.clock.now = START + timedelta(minutes=30)
    await harness.tick(query)

    assert harness.storage.alarm is not None
    await harness.fire_alarms()
    assert (await harness.tick(query)).kind is MatchKind.MATCHED


@pytest.mark.asyncio
async def test_an_unknown_hospital_is_unsupported_and_starts_nothing() -> None:
    harness, query = _harness()

    answer = json.loads(
        await harness.worker.recheck_rpc(
            wire.encode_request(
                wire.MATCH_CLINIC,
                MatchQuery("nowhere", "OPH", query.visit_date, query.session, "x"),
                START,
            )
        )
    )

    assert answer == wire.UNSUPPORTED
    assert harness.storage.alarm is None
