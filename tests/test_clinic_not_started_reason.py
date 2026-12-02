"""A running visit whose clinic has not started says so on the card (#330).

Fixture/mock evidence: the real NTUH captures of 2026-11-25 are read through the
registry reader and a scheduler tick; only the hospital transport is a fake.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pytest

from next_is_you.domain import ClinicScope, ClinicSession, QueueObservation, ReadSkipped
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.read_verdict import judge_read
from next_is_you.ntuh_reader import FetchedPage
from ntuh_captures_support import capture
from visit_day_support import tick_every_minute
from ntuh_reader_support import TwoPageSource, gate_with_visit, seed_ntuh_at

TAIPEI = timezone(timedelta(hours=8))
DAY = date(2026, 11, 25)
SCOPE = ClinicScope(
    "ntuh-main", DAY, "OPH", "03診/蔡偉/醫師約診", ClinicSession.AFTERNOON
)
NOW = datetime(2026, 11, 25, 12, 45, tzinfo=TAIPEI)


def facts(**changes) -> QueueObservation:
    fields = {"numbers": (), "called_in_session": False, "current_number": None}
    return QueueObservation(
        scope=SCOPE, observed_at=NOW.isoformat(), **{**fields, **changes}
    )


@pytest.mark.parametrize(
    ("skipped", "reason"),
    [
        (ReadSkipped("clinic_not_started", progress=facts()), "clinic_not_started"),
        # No page facts: another day than the visit's, or no page read.
        (ReadSkipped("clinic_not_started"), "no_observation"),
        # A list card carries no page's numbers.
        (
            ReadSkipped("clinic_not_started", progress=facts(numbers=None)),
            "no_observation",
        ),
        # A light or a highest called the session has not proved.
        (
            ReadSkipped("clinic_not_started", progress=facts(current_number=15)),
            "no_observation",
        ),
        (
            ReadSkipped("clinic_not_started", progress=facts(highest_called_number=4)),
            "no_observation",
        ),
        (
            ReadSkipped("clinic_not_started", progress=facts(check_in_order=True)),
            "no_observation",
        ),
        (
            ReadSkipped("clinic_not_started", substitute_doctor=True, progress=facts()),
            "substitute_doctor",
        ),
        (ReadSkipped("check_in_order", progress=facts()), "no_observation"),
        (ReadSkipped("unobserved_situation", progress=facts()), "no_observation"),
        (ReadSkipped("blank_after_call", progress=facts()), "empty_result"),
    ],
)
def test_only_a_blank_readable_page_is_a_clinic_not_started(skipped, reason):
    assert judge_read(skipped, SCOPE, NOW).reason == reason


async def _stored_reason(listed: str, detail: str, scope: ClinicScope, tick: datetime):
    source = TwoPageSource(capture(listed), capture(detail))
    database, gate = await gate_with_visit(source)
    # The registry offers 眼科 only, so the visit is filed under OPH; the reader
    # follows the card by clinic code and does not look at the department.
    await seed_ntuh_at(database, gate, "v", scope.visit_date)
    database.connection.execute(
        "UPDATE visits SET clinic_code = ?", (scope.clinic_code,)
    )
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start(
        "v", datetime.combine(scope.visit_date, time(0, 1), TAIPEI)
    )
    # The first read finds the card on the session's list; the next reads follow
    # its detail page.
    await tick_every_minute(gate, tick, tick + timedelta(minutes=35))
    stored = database.connection.execute(
        "SELECT latest_source_read_reason FROM visits WHERE id = 'v'"
    ).fetchone()
    return stored[0]


@pytest.mark.asyncio
async def test_a_running_visit_on_a_blank_readable_page_stores_clinic_not_started():
    reason = await _stored_reason(
        "list_med_pm_before_open_2026-11-25_1245.html",
        "detail_med03_before_open_2026-11-25_1245.html",
        SCOPE,
        NOW,
    )
    assert reason == "clinic_not_started"


@pytest.mark.asyncio
async def test_a_check_in_order_clinic_keeps_no_observation():
    scope = ClinicScope(
        "ntuh-main", DAY, "OPH", "07診/王廷明/普通門診", ClinicSession.AFTERNOON
    )
    reason = await _stored_reason(
        "list_orth_pm_just_open_2026-11-25_1350.html",
        "detail_orth07_check_in_order_2026-11-25_1350.html",
        scope,
        datetime(2026, 11, 25, 13, 50, tzinfo=TAIPEI),
    )
    assert reason == "no_observation"


@pytest.mark.asyncio
async def test_a_page_showing_a_light_no_read_saw_change_keeps_no_observation():
    reason = await _stored_reason(
        "list_med_pm_before_open_2026-11-25_1245.html",
        "detail_med03_midway_2026-11-25_1500.html",
        SCOPE,
        NOW,
    )
    assert reason == "no_observation"


@pytest.mark.asyncio
async def test_a_page_gone_blank_after_a_call_keeps_empty_result():
    # The page is blank, then shows a light it did not show before (a call), then
    # goes blank again: never "not started".
    blank = capture("detail_med03_before_open_2026-11-25_1245.html")
    source = TwoPageSource(
        capture("list_med_pm_before_open_2026-11-25_1245.html"), blank
    )
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY)
    database.connection.execute(
        "UPDATE visits SET clinic_code = ?", (SCOPE.clinic_code,)
    )
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start(
        "v", datetime.combine(DAY, time(0, 1), TAIPEI)
    )

    async def ticks(start_minute: int, minutes: int) -> str:
        begin = datetime(2026, 11, 25, 15, 0, tzinfo=TAIPEI) + timedelta(
            minutes=start_minute
        )
        await tick_every_minute(gate, begin, begin + timedelta(minutes=minutes))
        return database.connection.execute(
            "SELECT latest_source_read_reason FROM visits WHERE id = 'v'"
        ).fetchone()[0]

    assert await ticks(0, 5) == "clinic_not_started"
    source.detail = capture("detail_med03_midway_2026-11-25_1500.html")
    assert await ticks(6, 5) == "none"
    source.detail = blank
    assert await ticks(12, 5) == "empty_result"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "reason"), [(503, "no_observation"), (403, "access_denied")]
)
async def test_a_page_that_cannot_be_read_keeps_its_existing_reason(status, reason):
    source = TwoPageSource(FetchedPage(status, ""), FetchedPage(status, ""))
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY)
    database.connection.execute(
        "UPDATE visits SET clinic_code = ?", (SCOPE.clinic_code,)
    )
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start(
        "v", datetime.combine(DAY, time(0, 1), TAIPEI)
    )
    await tick_every_minute(gate, NOW, NOW + timedelta(minutes=5))
    stored = database.connection.execute(
        "SELECT latest_source_read_reason FROM visits WHERE id = 'v'"
    ).fetchone()
    assert stored[0] == reason
