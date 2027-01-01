"""What a visit ended after 60 minutes with no change (#507) leaves behind, Start on
such a clinic, and the longest time a page stood still before it moved (#509).

Fixture/mock: real captured pages served by `TwoPageSource`, the send gate's
scheduled tick on a fixed clock, and the visit and its reminders read back
through the repository and the gate's snapshot.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from next_is_you.domain import ClinicScope, ClinicSession, ReadSkipped
from next_is_you.ntuh_reader import FetchedPage
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.reminder_decision import Reminder, ReminderDecision, ReminderMemory
from no_change_support import no_change_records
from ntuh_captures_support import before_the_call, capture, detail
from ntuh_reader_support import (
    DAY,
    TwoPageSource,
    gate_with_visit,
    reader,
    seed_ntuh_at,
    taipei,
)
from send_gate_support import accept_database_edits
from visit_day_support import tick_every_minute

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("serve_reader_values")]

# 眼科 07診, midway through the afternoon of 2026-11-25; 28 is checked in.
LIST = "list_oph_pm_midway_2026-11-25_1500.html"
PAGE = "detail_oph07_midway_2026-11-25_1500.html"
CLINIC = "07診/夏昀/普通門診"
PATIENT = 28
QUIET = ("ended", "clinic_quiet")


async def running(detail, *, patient: int = PATIENT):
    """A running visit on the captured clinic, whose page is `detail` for now."""
    source = TwoPageSource(capture(LIST), detail)
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, clinic_code=CLINIC, patient=patient)
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start("v", taipei(0, 1))
    return source, gate, repository


async def ending(repository) -> tuple[str, str | None]:
    visit = await repository.get_visit("v")
    assert visit is not None
    return visit["state"], visit["end_reason"]


async def called_at_14_02(*, patient: int = PATIENT):
    """The page read before the clinic calls, then the captured page at 14:02."""
    source, gate, repository = await running(before_the_call(PAGE), patient=patient)
    await tick_every_minute(gate, taipei(14, 0), taipei(14, 1))
    source.detail = capture(PAGE)
    await tick_every_minute(gate, taipei(14, 2), taipei(14, 2))
    return source, gate, repository


def page_of(**changes):
    """The captured page as a reader value, with `changes` made to it."""
    return replace(detail(PAGE), **changes)


DOWN = FetchedPage(503, "")


async def down_from_14_10_to_15_29(gate, source):
    await tick_every_minute(gate, taipei(14, 3), taipei(14, 9))
    listed = source.listed
    source.detail = source.listed = DOWN
    await tick_every_minute(gate, taipei(14, 10), taipei(15, 29))
    source.listed = listed


async def reminders(gate) -> list[tuple[str, str, str | None, int]]:
    snapshot = await gate.test_snapshot()
    return [
        (e["event_kind"], e["outcome"], e["cancel_cause"], e["attempt_count"])
        for e in snapshot["events"]
        if e["outcome"] != "skipped"
    ]


async def test_the_end_cancels_every_unsettled_reminder_and_sends_none():
    source, gate, repository = await running(before_the_call(PAGE))
    await gate.set_test_line_mode("unknown")
    await tick_every_minute(gate, taipei(14, 0), taipei(14, 1))
    source.detail = capture(PAGE)
    await tick_every_minute(gate, taipei(14, 2), taipei(14, 2))
    await repository.commit_reminders(
        "v",
        ReminderDecision(
            (Reminder("r1", "almost_turn", "synthetic", False),), ReminderMemory()
        ),
        observed_at=taipei(14, 3),
        now=taipei(14, 3),
    )
    await accept_database_edits(gate)
    await gate.set_test_line_mode("accepted")

    # No tick ran for over an hour: this one reads before it sends.
    await tick_every_minute(gate, taipei(15, 10), taipei(15, 20))

    assert await ending(repository) == QUIET
    assert await reminders(gate) == [
        ("checked_in", "cancelled", "clinic_quiet", 1),
        ("almost_turn", "cancelled", "clinic_quiet", 0),
    ]


async def test_the_visit_and_its_data_are_deleted_48_hours_after_it_ended():
    source, gate, repository = await called_at_14_02()
    await tick_every_minute(gate, taipei(14, 3), taipei(15, 2))
    ended_at = taipei(15, 2)

    await gate.scheduled_tick((ended_at + timedelta(hours=48, seconds=-1)).isoformat())
    assert await repository.get_visit("v") is not None
    await gate.scheduled_tick((ended_at + timedelta(hours=48)).isoformat())

    assert await repository.get_visit("v") is None
    assert await reminders(gate) == []


async def test_a_quiet_clinic_is_not_read_again_and_answers_start_as_ended():
    source = TwoPageSource(capture(LIST), before_the_call(PAGE))
    r = reader(source)
    clinic = ClinicScope("ntuh-main", DAY, "OPH", CLINIC, ClinicSession.AFTERNOON)
    await r.observe(clinic, taipei(14, 0))
    source.detail = capture(PAGE)
    await r.observe(clinic, taipei(14, 2))

    # Start reads first, an hour on, and the page is unchanged.
    assert await r.observe_for_start(clinic, taipei(15, 5)) == ReadSkipped(
        "clinic_quiet"
    )
    requests = len(source.requests)
    assert await r.observe(clinic, taipei(15, 7)) == ReadSkipped("clinic_quiet")
    assert len(source.requests) == requests


async def draft_on_the_same_clinic(gate):
    """A second visit on the captured clinic, saved and not yet started."""
    await seed_ntuh_at(
        gate.env["DB"], gate, "w", DAY, clinic_code=CLINIC, patient=PATIENT + 1
    )
    await accept_database_edits(gate)


async def test_start_on_a_clinic_decided_as_ended_is_refused_as_looking_ended():
    source, gate, repository = await called_at_14_02()
    await tick_every_minute(gate, taipei(14, 3), taipei(15, 2))
    assert await ending(repository) == QUIET
    await draft_on_the_same_clinic(gate)

    result = await gate.start_visit("w", taipei(15, 5).isoformat())

    assert result == {"error": "clinic_looks_ended"}
    assert (await repository.get_visit("w"))["state"] == "draft"


async def test_start_whose_own_read_finds_the_clinic_quiet_is_refused_the_same():
    source, gate, repository = await called_at_14_02()
    assert await repository.lifecycle.stop("v", taipei(14, 3))
    await draft_on_the_same_clinic(gate)
    # No tick runs after the Stop, so the next read is Start's own, an hour on.

    result = await gate.start_visit("w", taipei(15, 30).isoformat())

    assert result == {"error": "clinic_looks_ended"}


async def test_start_on_a_blank_clinic_not_yet_decided_as_ended_is_accepted():
    source, gate, repository = await called_at_14_02()
    source.detail = page_of(current_light=None)
    await tick_every_minute(gate, taipei(14, 3), taipei(14, 30))
    assert await repository.lifecycle.stop("v", taipei(14, 31))
    await draft_on_the_same_clinic(gate)

    result = await gate.start_visit("w", taipei(14, 40).isoformat())

    assert result == {"state": "active"}


async def moved_after_40_minutes():
    """Called at 14:02, unchanged until the page moves at 14:42."""
    source, gate, repository = await called_at_14_02()
    await tick_every_minute(gate, taipei(14, 3), taipei(14, 41))
    source.detail = page_of(current_light=16)
    await tick_every_minute(gate, taipei(14, 42), taipei(14, 42))
    return source, gate, repository


def record(minutes: int, end_reason: str) -> dict:
    return {
        "visit_date": "2026-10-22",
        "department_code": "OPH",
        "clinic_session": "afternoon",
        "longest_minutes": minutes,
        "end_reason": end_reason,
    }


async def test_a_page_that_stood_still_for_40_minutes_and_moved_records_40():
    source, gate, repository = await moved_after_40_minutes()

    # The hour with no change that ends the visit is not one the page moved after.
    await tick_every_minute(gate, taipei(14, 43), taipei(15, 42))

    assert await ending(repository) == QUIET
    assert no_change_records(gate.env["DB"]) == [record(40, "clinic_quiet")]


@pytest.mark.parametrize(
    "started, earlier, minutes",
    [
        # The page stood still from 14:02 to 14:42: the second visit saw 12 of
        # them. The first stopped before the page moved.
        (taipei(14, 30), 0, 12),
        # The first visit was running when the page moved; the second was not.
        (taipei(14, 45), 40, 0),
    ],
    ids=["during the stretch", "after the stretch"],
)
async def test_a_visit_records_only_what_happened_during_it(started, earlier, minutes):
    source, gate, repository = await called_at_14_02()
    await draft_on_the_same_clinic(gate)

    async def read_until(last):
        """A tick every minute from 14:03; the page moves at 14:42."""
        now = taipei(14, 3)
        while now <= last:
            if now == started:
                assert await repository.lifecycle.stop("v", now) == "ended"
                await accept_database_edits(gate)
                assert await gate.start_visit("w", now.isoformat()) == {
                    "state": "active"
                }
            if now == taipei(14, 42):
                source.detail = page_of(current_light=16)
            await gate.scheduled_tick(now.isoformat())
            now += timedelta(minutes=1)

    await read_until(taipei(14, 50))
    assert await repository.lifecycle.stop("w", taipei(14, 51)) == "ended"

    assert no_change_records(gate.env["DB"]) == [
        record(earlier, "organizer_stopped"),
        record(minutes, "organizer_stopped"),
    ]


async def test_time_the_page_could_not_be_read_is_not_counted_as_standing_still():
    source, gate, repository = await called_at_14_02()
    await down_from_14_10_to_15_29(gate, source)
    source.detail = page_of(current_light=16)
    await tick_every_minute(gate, taipei(15, 30), taipei(15, 33))

    assert await repository.lifecycle.stop("v", taipei(15, 34)) == "ended"

    # Read unchanged from 14:02 to 14:08; the next readable page had moved.
    assert no_change_records(gate.env["DB"]) == [record(6, "organizer_stopped")]


async def test_the_record_outlives_the_visit_and_names_no_one():
    source, gate, repository = await moved_after_40_minutes()
    assert await repository.lifecycle.stop("v", taipei(14, 43)) == "ended"
    # A second Stop at the same moment changes nothing.
    assert await repository.lifecycle.stop("v", taipei(14, 43)) == "ended"
    await accept_database_edits(gate)

    await gate.scheduled_tick((taipei(14, 43) + timedelta(hours=48)).isoformat())

    assert await repository.get_visit("v") is None
    assert no_change_records(gate.env["DB"]) == [record(40, "organizer_stopped")]


async def test_a_visit_ended_at_its_days_cutoff_keeps_its_record():
    source, gate, repository = await moved_after_40_minutes()

    await gate.scheduled_tick(taipei(23, 59).isoformat())

    assert no_change_records(gate.env["DB"]) == [record(40, "day_over")]


async def test_a_visit_whose_clinic_never_called_records_nothing():
    source, gate, repository = await running(before_the_call(PAGE))
    await tick_every_minute(gate, taipei(14, 0), taipei(15, 0))

    assert await repository.lifecycle.stop("v", taipei(15, 1)) == "ended"

    assert no_change_records(gate.env["DB"]) == []


async def test_writing_the_record_causes_no_send_interruption_on_the_next_tick():
    source, gate, repository = await moved_after_40_minutes()
    await tick_every_minute(gate, taipei(14, 43), taipei(15, 42))
    assert no_change_records(gate.env["DB"]) == [record(40, "clinic_quiet")]

    result = await gate.scheduled_tick(taipei(15, 43).isoformat())

    assert result["held"] is False
    assert (await gate.test_snapshot())["held"] is False
