"""Replay what the 2026-11-25 captures show outside ophthalmology through the reader (#250).

Fixture/mock evidence, ADR 0006. The four detail page fields #249 found are read
by what the page proves: a later block needs a page-proven highest called that
went down, a blank light after a call is a skipped read and calling again is an
ordinary read, the list card's number only counts while no detail page can be
read, and a check-in-order clinic's light is the number being seen.

The captures hold no raw 已叫最大號 that goes down (0 of 30 sequences), no list
card that disagrees with a detail page the reader follows, and nothing the
reader can replay for a proven highest called that goes down. Pages edited from
a capture are named so, and say what was edited. Nothing here reaches the
hospital.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
    QueueObservation,
    ReadSkipped,
)
from next_is_you.ntuh_reader import STATE_KEY
from next_is_you.read_verdict import reads_current_number

from ntuh_captures_support import capture
from ntuh_reader_support import TwoPageSource, reader
from send_gate_support import LocalDurableStorage

TAIPEI = timezone(timedelta(hours=8))
DAY = date(2026, 11, 25)


def at(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 25, hour, minute, tzinfo=TAIPEI)


def clinic(department: str, code: str, session: ClinicSession) -> ClinicScope:
    return ClinicScope("ntuh-main", DAY, department, code, session)


MED03 = clinic("MED", "03診/蔡偉/醫師約診", ClinicSession.AFTERNOON)
SURG05 = clinic("SURG", "05診/黃書健/普通門診", ClinicSession.AFTERNOON)
MED03_MORNING = clinic("MED", "03診/廖偉智/醫師約診", ClinicSession.MORNING)
ORTH07 = clinic("ORTH", "07診/王廷明/普通門診", ClinicSession.AFTERNOON)

MED_BEFORE_OPEN = "detail_med03_before_open_2026-11-25_1245.html"
MED_JUST_OPEN = "detail_med03_just_open_2026-11-25_1350.html"
MED_MIDWAY = "detail_med03_midway_2026-11-25_1500.html"


def edited_highest(name: str, highest: int, expected: tuple[int, ...]) -> str:
    """A capture edited only in its 已叫最大號 and 預計叫號 (the numbers it names)."""
    page = capture(name)
    page, replaced = re.subn(
        r'(<div class="biggest-number">.*?<div class="number">\s*)\d+',
        lambda match: f"{match.group(1)}{highest:03d}",
        page,
        count=1,
        flags=re.DOTALL,
    )
    assert replaced == 1
    entries = "".join(
        '<span class="expected-item">'
        f'<span class="number">{number:03d}</span>'
        '<span class="type">(順號)</span></span>'
        for number in expected
    )
    page, replaced = re.subn(
        r'(<div class="expected-inline mt-1">).*?(</div>\s*</div>\s*</div>\s*</div>)',
        lambda match: f"{match.group(1)}{entries}{match.group(2)}",
        page,
        count=1,
        flags=re.DOTALL,
    )
    assert replaced == 1
    return page


def edited_light(name: str, light: int) -> str:
    """A capture edited only in its current light."""
    page, replaced = re.subn(
        r'(<div class="number">\s*)\d{3}(\s*</div>\s*<div class="according-to-order-inside">)',
        lambda match: f"{match.group(1)}{light:03d}{match.group(2)}",
        capture(name),
        count=1,
    )
    assert replaced == 1
    return page


def stored(state: LocalDurableStorage) -> dict:
    (entry,) = json.loads(state.values[STATE_KEY]).values()
    return entry


@pytest.fixture
def med_clinic_called():
    """內科 03診 read before it opened and again just after, so it has called."""

    async def build(detail_after: str):
        state = LocalDurableStorage()
        source = TwoPageSource(
            capture("list_med_pm_before_open_2026-11-25_1245.html"),
            capture(MED_BEFORE_OPEN),
        )
        r = reader(source, state)
        before = await r.observe(MED03, at(12, 45))
        assert before == ReadSkipped("clinic_not_started", progress=before.progress)
        source.listed = capture("list_med_pm_just_open_2026-11-25_1350.html")
        source.detail = capture(MED_JUST_OPEN)
        opened = await r.observe(MED03, at(13, 50))
        assert isinstance(opened, QueueObservation) and opened.current_number == 2
        source.detail = detail_after
        return r, source, state

    return build


@pytest.mark.asyncio
async def test_a_raw_highest_called_that_goes_down_unproven_records_no_later_block(
    med_clinic_called,
):
    # The midway page (light 10, highest 12 listed as 已報到, so not proven). The
    # next page is that capture edited only in 已叫最大號 (12 to 11) and 預計叫號
    # (10, 11, 12 to 10, 11): no page proves either number was called.
    r, source, state = await med_clinic_called(capture(MED_MIDWAY))
    midway = await r.observe(MED03, at(15, 0))
    assert isinstance(midway, QueueObservation) and midway.current_number == 10
    assert midway.highest_called_number is None

    source.detail = edited_highest(MED_MIDWAY, highest=11, expected=(10, 11))
    lower = await r.observe(MED03, at(15, 2))
    assert isinstance(lower, QueueObservation)
    assert lower.current_number == 10
    assert lower.called_in_session is True
    assert lower.highest_called_number is None
    assert [e.number for e in lower.expected] == [10, 11]
    assert "unobserved" not in stored(state)


@pytest.mark.asyncio
async def test_a_proven_highest_called_that_goes_down_still_records_a_later_block(
    med_clinic_called, capsys
):
    # Edited from the midway capture: 已叫最大號 10 is the number 看診中 there, so
    # it is proven. The just-open page edited to 已叫最大號 2 (also 看診中) is lower.
    r, source, state = await med_clinic_called(
        edited_highest(MED_MIDWAY, highest=10, expected=(10, 11, 12))
    )
    proven = await r.observe(MED03, at(15, 0))
    assert isinstance(proven, QueueObservation)
    assert proven.highest_called_number == 10

    source.detail = edited_highest(MED_JUST_OPEN, highest=2, expected=(2, 3, 4))
    later = await r.observe(MED03, at(15, 2))
    assert later == ReadSkipped(
        "unobserved_situation",
        unobserved="later_block_opening",
        progress=later.progress,
    )
    assert later.progress.current_number == 2
    assert stored(state)["unobserved"] == ["later_block_opening"]
    assert "ntuh_unobserved_situation" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_a_blank_light_that_returns_records_no_unobserved_situation_and_ends_nothing(
    capsys,
):
    # 外科部 05診: 13:50 blank light ("------"), 15:00 light 14. The blank page
    # comes back three times as it would after a pause, and the light returns.
    dashes = capture("detail_surg05_dashes_2026-11-25_1350.html")
    midway = capture("detail_surg05_midway_2026-11-25_1500.html")
    state = LocalDurableStorage()
    source = TwoPageSource(
        capture("list_surg_pm_just_open_2026-11-25_1350.html"), dashes
    )
    r = reader(source, state)

    waiting = await r.observe(SURG05, at(13, 50))
    assert isinstance(waiting, ReadSkipped) and waiting.reason == "clinic_not_started"
    source.detail = midway
    called = await r.observe(SURG05, at(15, 0))
    assert isinstance(called, QueueObservation) and called.current_number == 14

    source.detail = dashes
    for minute in (2, 4, 6):
        blank = await r.observe(SURG05, at(15, minute))
        assert blank == ReadSkipped("blank_after_call", progress=blank.progress)
        assert blank.progress.called_in_session is True
        assert blank.progress.numbers

    source.detail = midway
    again = await r.observe(SURG05, at(15, 8))
    assert isinstance(again, QueueObservation) and again.current_number == 14
    assert "unobserved" not in stored(state)
    assert "ended" not in stored(state)
    assert "ntuh_unobserved_situation" not in capsys.readouterr().out


@pytest.mark.asyncio
async def test_a_list_card_that_differs_from_the_detail_page_neither_calls_nor_drops_the_link():
    # 內科 03診 廖偉智, morning of 2026-11-25. The 10:15 list card shows 016 and
    # its detail page shows 16. The page here is that capture edited only in its
    # light (16 to 15), so card and page differ as on 內科 02診 (card 002, page
    # 003) that day, whose page is not committed.
    page = edited_light("detail_med03_2026-11-25_1015.html", 15)
    source = TwoPageSource(capture("list_med_am_2026-11-25_1015.html"), page)
    state = LocalDurableStorage()
    r = reader(source, state)

    first = await r.observe(MED03_MORNING, at(10, 15))
    assert isinstance(first, ReadSkipped) and first.reason == "clinic_not_started"
    assert first.progress.called_in_session is False
    assert "called" not in stored(state)
    for minute in (17, 19, 21, 23):
        read = await r.observe(MED03_MORNING, at(10, minute))
        assert isinstance(read, ReadSkipped) and read.reason == "clinic_not_started"
    assert stored(state)["service_id"] == "8148281"
    assert "failed_link" not in stored(state)
    # One list ask found the card; the page is the clinic's from then on.
    assert source.list_posts == 1

    # A change on the detail page is what counts as a call.
    source.detail = edited_light("detail_med03_2026-11-25_1015.html", 17)
    called = await r.observe(MED03_MORNING, at(10, 25))
    assert isinstance(called, QueueObservation) and called.current_number == 17
    assert called.called_in_session is True


@pytest.mark.asyncio
async def test_with_no_readable_detail_page_the_list_card_still_starts_the_clinic():
    # The same card with its link removed is read from the list alone.
    listed = capture("list_med_am_2026-11-25_1015.html").replace(
        "ClinicCurrentLightNoDetail?ServiceIDSE=8148281", "#"
    )
    source = TwoPageSource(listed, capture("detail_med03_2026-11-25_1015.html"))
    r = reader(source)
    read = await r.observe(MED03_MORNING, at(10, 15))
    assert isinstance(read, QueueObservation)
    assert read.current_number == 16 and read.called_in_session is True
    assert source.detail_urls == []


@pytest.mark.asyncio
async def test_a_check_in_order_clinic_reports_the_light_it_shows_as_the_current_light():
    # 骨科 07診 at 13:50: card 019, page 019 報到順序27 with 19 看診中.
    source = TwoPageSource(
        capture("list_orth_pm_before_open_2026-11-25_1245.html"),
        capture("detail_orth07_check_in_order_2026-11-25_1350.html"),
    )
    r = reader(source)
    assert (await r.observe(ORTH07, at(12, 45))).reason == "clinic_not_started"
    source.listed = capture("list_orth_pm_just_open_2026-11-25_1350.html")
    read = await r.observe(ORTH07, at(13, 50))
    assert isinstance(read, ReadSkipped)
    assert read.progress.current_number == 19
    assert read.progress.check_in_order is True
    assert read.progress.check_in_position == 27
    seen = [n for n in read.progress.numbers if n.number == 19]
    assert [n.state for n in seen] == ["in_consultation"]
    # The light is the number being seen. No current-number rule reads it.
    assert reads_current_number(read.progress, ORTH07) is False
