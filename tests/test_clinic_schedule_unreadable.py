"""An unreadable clinic schedule changes nothing, wherever it is read (#341).

Fixture/mock evidence. The schedule is the real 眼科 page of 2026-11-25 (#205,
ADR 0006), streamed into the reader the way the Workers fetch API streams a
response, and made unreadable four ways: too large, too slow, cut off before
its end marker, and with a clinic count that does not match the page's own.
Each is driven through the gate the way the organizer page and the alarm reach
it: Start, the daily recheck and the clinic picker. The visits, the people and
the LINE account are synthetic.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import next_is_you.schedule_page_store as schedule_page_store
from next_is_you.ntuh_reader import FetchedPage, SCHEDULE_PATH
from next_is_you.ntuh_clinic_schedule import MAX_CLINIC_SCHEDULE_BYTES
from ntuh_reader_support import (
    FakeSource,
    StreamedPage,
    active_visit,
    counts,
    gate_with_visit,
    seed_ntuh_at,
    taipei,
)

CAPTURES = Path(__file__).parent / "fixtures" / "hospitals" / "ntuh_captures"
TAIPEI = timezone(timedelta(hours=8))
# The capture's own day, so the page's `MM/DD` columns are this window.
NOW = datetime(2026, 11, 25, 10, 16, tzinfo=TAIPEI)
VISIT_DAY = date(2026, 11, 26)
# A clinic on the page on 11/26: 06 診 侯鈞賀, morning.
CLINIC = "06/侯鈞賀/屈光矯正手術自費評估門診(近視、老花)"
SLICE = 64 * 1024


def _page() -> bytes:
    raw = (CAPTURES / "schedule_oph_2026-11-25_1015.html").read_bytes()
    return raw.split(b"\r\n", 1)[1]


def _slices(page: bytes) -> Iterator[bytes]:
    for start in range(0, len(page), SLICE):
        yield page[start : start + SLICE]


def readable(page: bytes) -> StreamedPage:
    return StreamedPage(lambda: _slices(page))


def too_large(page: bytes) -> StreamedPage:
    # The page with white space before its end, past the size the reader reads.
    end = page.index(b"</html>")

    def chunks() -> Iterator[bytes]:
        yield from _slices(page[:end])
        for _ in range(MAX_CLINIC_SCHEDULE_BYTES // SLICE + 1):
            yield b" " * SLICE
        yield page[end:]

    return StreamedPage(chunks)


def too_slow(page: bytes) -> StreamedPage:
    return StreamedPage(lambda: _slices(page), delay=0.05)


def cut_off(page: bytes) -> StreamedPage:
    return StreamedPage(lambda: _slices(page[: page.index(b"</html>")]))


def count_mismatch(page: bytes) -> StreamedPage:
    # One legend `doctor-tag` more: the page counts a clinic the read did not find.
    legend = b'<div class="doctor-tag">'
    assert legend in page
    return StreamedPage(
        lambda: _slices(page.replace(legend, legend + b"</div>" + legend, 1))
    )


UNREADABLE: dict[str, tuple[Callable[[bytes], StreamedPage], str]] = {
    "too large": (too_large, "schema_drift"),
    "too slow": (too_slow, "timeout"),
    "cut off": (cut_off, "schema_drift"),
    "count does not match": (count_mismatch, "schema_drift"),
}


@pytest.fixture(autouse=True)
def short_timeout(request, monkeypatch: pytest.MonkeyPatch) -> None:
    """The store step's lease, short enough for `too_slow` to run past it."""
    if "too slow" in request.node.name:
        monkeypatch.setattr(schedule_page_store, "LEASE", timedelta(seconds=0.5))


def _schedule_reads(source: FakeSource) -> int:
    return sum(r.url.startswith(SCHEDULE_PATH) for r in source.requests)


async def _draft(source: FakeSource):
    """A gate over `source` and a draft `d1` of the clinic on 11/26."""
    database, gate = await gate_with_visit(source)
    repository = await seed_ntuh_at(
        database, gate, "d1", VISIT_DAY, clinic_code=CLINIC, session="morning"
    )
    return database, gate, repository


@pytest.mark.asyncio
async def test_start_on_a_readable_page_starts_the_draft() -> None:
    database, gate, repository = await _draft(FakeSource(schedule=readable(_page())))
    assert await gate.start_visit("d1", NOW.isoformat()) == {"state": "active"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("make", "reason"), UNREADABLE.values(), ids=UNREADABLE.keys())
async def test_start_on_an_unreadable_page_reports_it_and_keeps_the_draft(
    make, reason: str
) -> None:
    source = FakeSource(schedule=make(_page()))
    database, gate, repository = await _draft(source)
    assert await gate.start_visit("d1", NOW.isoformat()) == {
        "error": "schedule_unavailable"
    }
    visit = await repository.get_visit("d1")
    assert (visit["state"], visit["clinic_code"]) == ("draft", CLINIC)
    assert counts(database, "d1")[:2] == ("unavailable", reason)
    assert _schedule_reads(source) == 1


@pytest.mark.asyncio
async def test_a_too_large_page_stops_the_read_at_the_size_bound() -> None:
    page = too_large(_page())
    source = FakeSource(schedule=page)
    _, gate, _ = await _draft(source)
    await gate.start_visit("d1", NOW.isoformat())
    # The real page's 35 chunks end in a part chunk (46,199 bytes), so 245 chunks
    # hold 16,036,983 bytes: the first total past 16,000,000.
    assert page.chunks_sent == 245


@pytest.mark.asyncio
async def test_the_daily_recheck_of_a_readable_page_marks_the_draft_checked() -> None:
    database, gate, repository = await _draft(FakeSource(schedule=readable(_page())))
    # The tick starts the reader object's read and goes on; its alarm steps it.
    await gate.scheduled_tick(NOW.isoformat())
    await gate.read_in_the_background()
    await gate.scheduled_tick(NOW.isoformat())
    visit = await repository.get_visit("d1")
    assert visit["preflight_last_checked_date"] == "2026-11-25"


@pytest.mark.asyncio
@pytest.mark.parametrize(("make", "reason"), UNREADABLE.values(), ids=UNREADABLE.keys())
async def test_the_daily_recheck_of_an_unreadable_page_leaves_the_draft(
    make, reason: str
) -> None:
    source = FakeSource(schedule=make(_page()))
    database, gate, repository = await _draft(source)
    before = await repository.get_visit("d1")
    await gate.scheduled_tick(NOW.isoformat())
    await gate.read_in_the_background()
    await gate.scheduled_tick(NOW.isoformat())
    assert await repository.get_visit("d1") == before
    assert _schedule_reads(source) == 1


@pytest.mark.asyncio
async def test_the_picker_on_a_readable_page_lists_the_clinics() -> None:
    _, gate, _ = await _draft(FakeSource(schedule=readable(_page())))
    answer = await gate.list_clinics("ntuh-main", "OPH", "2026-11-26", NOW.isoformat())
    assert answer["available"]
    # 11/26 on the 眼科 page: 13 cards, one of them 停診.
    assert len(answer["clinics"]) == 12
    assert "incomplete" not in answer


@pytest.mark.asyncio
@pytest.mark.parametrize(("make", "reason"), UNREADABLE.values(), ids=UNREADABLE.keys())
async def test_the_picker_on_an_unreadable_page_offers_no_clinic(
    make, reason: str
) -> None:
    _, gate, _ = await _draft(FakeSource(schedule=make(_page())))
    answer = await gate.list_clinics("ntuh-main", "OPH", "2026-11-26", NOW.isoformat())
    # The failure is kept with the time it was read, like a read that stored.
    assert datetime.fromisoformat(answer.pop("schedule_read_at")) == NOW
    assert answer == {"available": False, "reason": reason, "clinics": []}


def _card_unreadable(page: bytes) -> bytes:
    """The page with the draft's own card on 11/26 unreadable: no bar between
    doctor and room. The rest of the page reads."""
    card = '<div class="doc-name">侯鈞賀 | 06 診</div>'.encode()
    assert page.index(card) < page.index(
        b'<div class="date" style="text-align:center">11/27'
    )
    return page.replace(card, '<div class="doc-name">侯鈞賀 06 診</div>'.encode(), 1)


@pytest.mark.asyncio
async def test_start_with_the_draft_s_card_unreadable_keeps_the_draft() -> None:
    # The clinic may be on that card: never "the doctor is not scheduled" (#341).
    source = FakeSource(schedule=readable(_card_unreadable(_page())))
    database, gate, repository = await _draft(source)
    assert await gate.start_visit("d1", NOW.isoformat()) == {
        "error": "schedule_unavailable"
    }
    visit = await repository.get_visit("d1")
    assert (visit["state"], visit["clinic_code"]) == ("draft", CLINIC)
    assert counts(database, "d1")[:2] == ("unavailable", "schema_drift")


def _doubt_lines(output: str) -> list[dict]:
    return [
        json.loads(line)
        for line in output.splitlines()
        if "ntuh_schedule_read_with_doubt" in line
    ]


DOUBT = {
    "event": "ntuh_schedule_read_with_doubt",
    "department": "OPH",
    "unreadable": ["2026-11-26 morning"],
    "refusal_wording": None,
}


@pytest.mark.asyncio
async def test_a_page_driven_read_with_an_unreadable_card_is_logged(capsys) -> None:
    source = FakeSource(schedule=readable(_card_unreadable(_page())))
    _, gate, _ = await _draft(source)
    await gate.start_visit("d1", NOW.isoformat())
    assert _doubt_lines(capsys.readouterr().out) == [DOUBT]


@pytest.mark.asyncio
async def test_a_background_read_with_an_unreadable_card_is_logged(capsys) -> None:
    source = FakeSource(schedule=readable(_card_unreadable(_page())))
    _, gate, _ = await _draft(source)
    await gate.scheduled_tick(NOW.isoformat())
    await gate.read_in_the_background()
    assert _doubt_lines(capsys.readouterr().out) == [DOUBT]


@pytest.mark.asyncio
async def test_the_daily_recheck_with_the_draft_s_card_unreadable_leaves_it() -> None:
    source = FakeSource(schedule=readable(_card_unreadable(_page())))
    database, gate, repository = await _draft(source)
    before = await repository.get_visit("d1")
    await gate.scheduled_tick(NOW.isoformat())
    await gate.read_in_the_background()
    await gate.scheduled_tick(NOW.isoformat())
    assert await repository.get_visit("d1") == before


@pytest.mark.asyncio
async def test_the_picker_with_one_card_unreadable_lists_the_rest_and_says_so() -> None:
    _, gate, _ = await _draft(FakeSource(schedule=readable(_card_unreadable(_page()))))
    answer = await gate.list_clinics("ntuh-main", "OPH", "2026-11-26", NOW.isoformat())
    assert answer["available"] and answer["incomplete"] is True
    assert len(answer["clinics"]) == 11
    assert "侯鈞賀" not in {c["doctor"] for c in answer["clinics"] if c["room"] == "06"}
    readable_day = await gate.list_clinics(
        "ntuh-main", "OPH", "2026-11-27", NOW.isoformat()
    )
    assert readable_day["available"] and "incomplete" not in readable_day


# The daily recheck runs first in the alarm that reads running visits and sends
# their LINE messages (`scheduler.py`, `prepare_tick`). A visit runs on
# 2026-10-22 while a draft of 10-26 is rechecked against an unreadable page.
@pytest.mark.asyncio
@pytest.mark.parametrize(("make", "reason"), UNREADABLE.values(), ids=UNREADABLE.keys())
async def test_a_running_visit_is_read_and_sent_after_an_unreadable_recheck(
    make, reason: str
) -> None:
    # The visit's list reads fail three times, which sends the unavailable alert.
    source = FakeSource(FetchedPage(503, ""), schedule=make(_page()))
    database, gate = await gate_with_visit(source)
    await active_visit(database, gate)
    repository = await seed_ntuh_at(
        database,
        gate,
        "later",
        date(2026, 10, 26),
        clinic_code=CLINIC,
        session="morning",
    )
    draft = await repository.get_visit("later")
    created = 0
    for minute in (2, 3, 5):
        result = await gate.scheduled_tick(taipei(15, minute).isoformat())
        created += result["events_created"]
        await gate.read_in_the_background()
    # The recheck's retry schedule starts one read here, not one per tick (#343).
    assert _schedule_reads(source) == 1
    assert len(source.urls) == 3
    assert created == 1
    snapshot = await gate.test_snapshot()
    assert [e["event_kind"] for e in snapshot["events"]] == ["unavailable"]
    assert len(snapshot["line_requests"]) == 1
    assert await repository.get_visit("later") == draft
