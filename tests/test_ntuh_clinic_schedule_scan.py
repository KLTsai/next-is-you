"""The resumable clinic schedule scan over real NTUH pages (#341, ADR 0006).

Fixture/mock evidence. The pages are the five #205 captures of 2026-11-25. A
read in slices saves its state as JSON after every slice and continues from
what was saved, as the bounded steps of #346 will, and must find what one pass
over the whole page finds. Nothing here reaches the hospital.
"""

from __future__ import annotations

import asyncio
import json
import tracemalloc
from datetime import date
from functools import cache
from pathlib import Path

import pytest

from next_is_you.domain import ClinicSession
from next_is_you.ntuh_clinic_schedule import (
    MAX_CARRY_BYTES,
    SLICE_BYTES,
    ClinicSchedule,
    ClinicScheduleScan,
    ScheduleRow,
    parse_schedule,
    read_clinic_schedule,
)

CAPTURES = Path(__file__).parent / "fixtures" / "hospitals" / "ntuh_captures"
TODAY = date(2026, 11, 25)
DEPARTMENTS = ("med", "surg", "oph", "orth", "neur")
# Clinics on each page, counted by hand: `grep -o '<button class="doctor-tag'`.
CLINICS_ON_PAGE = {"med": 485, "surg": 251, "oph": 136, "orth": 126, "neur": 115}


@cache
def page_bytes(dept: str) -> bytes:
    """A capture's bytes as served: CRLF kept, the header comment dropped."""
    raw = (CAPTURES / f"schedule_{dept}_2026-11-25_1015.html").read_bytes()
    header, page = raw.split(b"\r\n", 1)
    assert header.startswith(b"<!-- Captured 2026-11-25 ")
    return page


def page_text(dept: str) -> str:
    return page_bytes(dept).decode("utf-8")


def read_in_slices(page: bytes, cuts: list[int]) -> tuple[str, ClinicSchedule]:
    """Read `page` cut at `cuts`, saving the state as JSON after every slice."""
    saved = ClinicScheduleScan(TODAY).saved()
    rows: list[ScheduleRow] = []
    for start, end in zip([0, *cuts], [*cuts, len(page)]):
        state = ClinicScheduleScan.restored(json.loads(json.dumps(saved)))
        state, found = state.feed(page[start:end])
        rows.extend(found)
        saved = state.saved()
    return ClinicScheduleScan.restored(saved).finish(rows)


@cache
def one_pass(dept: str) -> tuple[str, ClinicSchedule]:
    return parse_schedule(page_text(dept), TODAY)


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_one_pass_reads_every_clinic_on_the_page(dept: str) -> None:
    status, schedule = one_pass(dept)
    assert status == "ok"
    assert len(schedule.rows) == CLINICS_ON_PAGE[dept]
    assert schedule.unreadable == frozenset()


@pytest.mark.parametrize("dept", DEPARTMENTS)
@pytest.mark.parametrize("slice_bytes", [1009, 4096, 65536])
def test_a_read_in_slices_finds_what_one_pass_finds(
    dept: str, slice_bytes: int
) -> None:
    page = page_bytes(dept)
    cuts = list(range(slice_bytes, len(page), slice_bytes))
    assert read_in_slices(page, cuts) == one_pass(dept)


# Places on the 眼科 page a slice boundary may cut, each by the bytes it cuts
# through: a three-byte character of a doctor's name, the card's `doctor-tag`
# class, the modal that follows the card, the card's end, a date header, a
# session header and the page's end marker.
BOUNDARIES = {
    "multi-byte character": "楊中美".encode(),
    "doctor-tag": b'<button class="doctor-tag',
    "modal delimiter": b'<div class="modal modal-lg fade"',
    "card end": b"</button>",
    "date header": b'<div class="date" style="text-align:center">11/26',
    "session header": '<span class="me-2 date">下午門診</span>'.encode(),
    "end marker": b"</html>",
}


@pytest.mark.parametrize("cut_through", BOUNDARIES.values(), ids=BOUNDARIES.keys())
def test_every_boundary_inside_a_marker_reads_the_same(cut_through: bytes) -> None:
    page = page_bytes("oph")
    at = page.index(cut_through)
    for offset in range(len(cut_through) + 1):
        assert read_in_slices(page, [at + offset]) == one_pass("oph"), offset


def test_a_page_read_one_byte_at_a_time_reads_the_same() -> None:
    # The page's last card, its modal and the end marker, one byte per slice.
    page = page_bytes("oph")
    last_card = page.rindex(b'<button class="doctor-tag')
    cuts = [*range(65536, last_card, 65536), *range(last_card, len(page))]
    assert read_in_slices(page, cuts) == one_pass("oph")


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_a_step_keeps_no_more_than_its_bound_between_slices(dept: str) -> None:
    page = page_bytes(dept)
    state = ClinicScheduleScan(TODAY)
    for start in range(0, len(page), 4096):
        state, _ = state.feed(page[start : start + 4096])
        assert len(state.carry) <= MAX_CARRY_BYTES
        assert len(json.dumps(state.saved())) <= 2 * MAX_CARRY_BYTES
    assert state.result() == "ok"


def test_a_step_on_the_largest_page_holds_its_slice_not_the_page() -> None:
    # 內科, 7.9 MB: no step holds more than a few copies of its 64 KiB slice and
    # the carry, against about 105 MB for the whole-page parse it replaced.
    page = page_bytes("med")
    slices = [page[start : start + 65536] for start in range(0, len(page), 65536)]
    state = ClinicScheduleScan(TODAY)
    peaks = []
    for data in slices:
        tracemalloc.start()
        state, _ = state.feed(data)
        peaks.append(tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
    assert state.result() == "ok"
    assert max(peaks) <= 4 * 65536 + MAX_CARRY_BYTES


# A page is complete only when it ends, every card reads and the count matches.
def _without_end(page: str) -> str:
    return page[: page.index("</html>")]


def _one_card_more_counted(page: str) -> str:
    # One more `doctor-tag` than clinics: the page's own count says a card is
    # missing.
    legend = '<div class="doctor-tag">'
    assert legend in page
    return page.replace(legend, legend + "</div>" + legend, 1)


def _cut_in_half(page: str) -> str:
    return page[: len(page) // 2]


def _unknown_session(page: str) -> str:
    return page.replace(
        '<span class="me-2 date">下午門診</span>',
        '<span class="me-2 date">晚上</span>',
        1,
    )


def _unreadable_date(page: str) -> str:
    return page.replace(
        '<div class="date" style="text-align:center">11/26',
        '<div class="date" style="text-align:center">明天',
        1,
    )


INCOMPLETE = {
    "no end marker": _without_end,
    "cut off mid-page": _cut_in_half,
    "count does not match": _one_card_more_counted,
    "unknown session header": _unknown_session,
    "unreadable date": _unreadable_date,
}


@pytest.mark.parametrize("broken", INCOMPLETE.values(), ids=INCOMPLETE.keys())
def test_an_incomplete_page_is_unreadable(broken) -> None:
    assert one_pass("oph")[0] == "ok"
    assert parse_schedule(broken(page_text("oph")), TODAY) == (
        "schema_drift",
        ClinicSchedule(),
    )


def test_a_card_left_open_past_the_carry_bound_is_unreadable() -> None:
    page = page_bytes("oph")
    at = page.index(b"</button>", page.index(b'<button class="doctor-tag'))
    broken = page[:at] + b" " * 2 * MAX_CARRY_BYTES + page[at:]
    cuts = list(range(4096, len(broken), 4096))
    assert read_in_slices(broken, cuts) == ("schema_drift", ClinicSchedule())


# 蔡紫薰's only card on the 眼科 page: 11/26, afternoon.
ONE_CARD = '<div class="doc-name">蔡紫薰 | 01 診</div>'
ONE_CARD_SLOT = (date(2026, 11, 26), ClinicSession.AFTERNOON)

# A card whose doctor or room cannot be read, each way it can happen.
UNREADABLE_CARDS = {
    "no bar between doctor and room": '<div class="doc-name">蔡紫薰 01 診</div>',
    "no doctor name": '<div class="name">蔡紫薰 | 01 診</div>',
    "doctor name not UTF-8": '<div class="doc-name">\udcff | 01 診</div>',
}


def _with_card(page: str, card: str) -> bytes:
    assert page.count(ONE_CARD) == 1
    return page.replace(ONE_CARD, card).encode("utf-8", "surrogateescape")


@pytest.mark.parametrize("card", UNREADABLE_CARDS.values(), ids=UNREADABLE_CARDS.keys())
def test_a_card_that_does_not_read_leaves_the_other_clinics_readable(
    card: str,
) -> None:
    # Only the clinics of that card's day and session are in doubt: a clinic
    # missing there may be on it, so it is never read as not scheduled.
    status, schedule = read_in_slices(_with_card(page_text("oph"), card), [])
    assert status == "ok"
    assert schedule.unreadable == frozenset({ONE_CARD_SLOT})
    expected = [r for r in one_pass("oph")[1].rows if r.doctor != "蔡紫薰"]
    assert list(schedule.rows) == expected


def test_a_card_that_does_not_read_is_kept_across_saved_slices() -> None:
    page = _with_card(page_text("oph"), UNREADABLE_CARDS["no doctor name"])
    cuts = list(range(1009, len(page), 1009))
    assert read_in_slices(page, cuts) == read_in_slices(page, [])


def test_a_page_where_no_card_reads_is_unreadable() -> None:
    page = page_text("oph").replace('class="doc-name"', 'class="name"')
    assert parse_schedule(page, TODAY) == ("schema_drift", ClinicSchedule())


def test_a_card_without_its_specialty_line_still_reads() -> None:
    page = page_bytes("oph")
    at = page.index(ONE_CARD.encode())
    start = page.index(b'<div class="sub-spec"', at)
    end = page.index(b"</div>", start) + len(b"</div>")
    status, schedule = parse_schedule(
        (page[:start] + page[end:]).decode("utf-8"), TODAY
    )
    assert status == "ok"
    [row] = [r for r in schedule.rows if r.doctor == "蔡紫薰"]
    assert (row.room, row.clinic_type, row.department) == ("01", "", "")
    assert len(schedule.rows) == CLINICS_ON_PAGE["oph"]


def test_a_doctor_name_inside_a_tag_reads_as_its_text() -> None:
    page = page_text("oph").replace(
        ONE_CARD, '<div class="doc-name"><span>蔡紫薰</span> | 01 診</div>'
    )
    assert parse_schedule(page, TODAY) == one_pass("oph")


def test_a_card_field_sharing_its_class_attribute_still_reads() -> None:
    # 魏以宣's 停診 card on the 眼科 page, each field's div given one more
    # class, as markup drift may: the clinic still reads as cancelled.
    page = page_bytes("oph")
    at = page.index("魏以宣 | 12 診".encode(), page.index(b"<body"))
    while "停診".encode() not in page[at : page.index(b"</button>", at)]:
        at = page.index("魏以宣 | 12 診".encode(), at + 1)
    start = page.rindex(b'<button class="doctor-tag', 0, at)
    end = page.index(b"</button>", at)
    card = page[start:end]
    assert card.count(b'class="first-reg"') == 1
    drifted = (
        card.replace(b'class="doc-name"', b'class="doc-name fw-bold"')
        .replace(b'class="first-reg"', b'class="tag-red first-reg text-white"')
        .replace(b'class="sub-spec"', b'class="sub-spec small"')
    )
    status, schedule = read_in_slices(page[:start] + drifted + page[end:], [])
    assert (status, schedule) == one_pass("oph")
    [row] = [r for r in schedule.rows if (r.doctor, r.status) == ("魏以宣", "停診")]
    assert row.room == "12"


@pytest.mark.parametrize(
    "wording", ["Please complete the CAPTCHA", "拒絕存取", "403 Forbidden"]
)
def test_refusal_wording_on_a_whole_schedule_page_is_not_a_refusal(
    wording: str,
) -> None:
    # A refusal page replaces the schedule; a page read whole is the schedule,
    # whatever its script or text says. The wording is kept for the log.
    page = page_text("oph")
    at = len(page) // 2
    page = page[:at] + f"<p>{wording}</p>" + page[at:]
    status, schedule = parse_schedule(page, TODAY)
    assert (status, schedule.rows) == ("ok", one_pass("oph")[1].rows)
    assert schedule.refusal_wording in {"challenge", "denied"}
    assert one_pass("oph")[1].refusal_wording is None


@pytest.mark.parametrize(
    ("marker", "reason"),
    [("Please complete the CAPTCHA", "challenge"), ("拒絕存取", "denied")],
)
def test_a_refusal_cut_by_a_slice_boundary_is_still_found(
    marker: str, reason: str
) -> None:
    # A refusal page is not a whole schedule: here, one cut off before its end.
    page = _without_end(page_text("oph"))
    at = len(page) // 2
    page = page[:at] + f"<p>{marker}</p>" + page[at:]
    encoded = page.encode()
    cut = encoded.index(marker.encode()) + 3
    assert read_in_slices(encoded, [cut]) == (reason, ClinicSchedule())


def test_a_stream_of_large_chunks_is_still_read_in_bounded_slices() -> None:
    # The runtime chooses the chunk size. Here it hands over the 7.9 MB 內科 page
    # in four chunks of about 2 MB; the scan still holds only bounded slices,
    # where scanning each chunk whole would hold several copies of it (8 MB).
    page = page_bytes("med")
    quarter = len(page) // 4 + 1

    async def chunks():
        for start in range(0, len(page), quarter):
            yield page[start : start + quarter]

    async def read():
        tracemalloc.start()
        status, schedule = await read_clinic_schedule(chunks(), TODAY)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        return status, schedule, peak

    status, schedule, peak = asyncio.run(read())
    assert (status, len(schedule.rows)) == ("ok", 485)
    # The stream's own chunks (the one read and the next being made), the rows
    # found (under 512 KiB), and the scan's own bound.
    assert peak <= 2 * quarter + 512 * 1024 + 4 * SLICE_BYTES + MAX_CARRY_BYTES
