"""Readers of the committed NTUH captures, shared by the capture replay tests."""

from __future__ import annotations

from pathlib import Path
from next_is_you.ntuh_reader import ListRow, parse_light_table
from next_is_you.ntuh_detail import (
    NumberStatus,
    ProgressObservation,
    parse_detail_page,
)


CAPTURES = Path(__file__).parent / "fixtures" / "hospitals" / "ntuh_captures"


# The status words of the page's 所有燈號狀態 list, as a person reads them.
_STATES = {
    "未報到": "not_checked_in",
    "初診": "first_visit",
    "已報到": "checked_in",
    "看診中": "in_consultation",
}


def capture(name: str) -> str:
    return (CAPTURES / name).read_text(encoding="utf-8")


def numbers_as_shown(listing: str) -> tuple[NumberStatus, ...]:
    """The 所有燈號狀態 list written the way the page shows it.

    It maps the page's visible words, while the parser reads the tag classes, so
    the two disagree when the parser misreads a tag.

    "2 未報到 14 報到10" is number 2 not checked in and number 14 checked in as the
    tenth to check in.
    """
    words = listing.split()
    statuses = []
    for number, status in zip(words[::2], words[1::2], strict=True):
        if status.startswith("報到"):
            statuses.append(NumberStatus(int(number), "checked_in", int(status[2:])))
        else:
            statuses.append(NumberStatus(int(number), _STATES[status]))
    return tuple(statuses)


_LIGHTS_FROM = "<!--目前燈號-->"
_LIGHTS_TO = '<div class="clinic-progress">'


def before_the_call(name: str) -> str:
    """The capture with its light, 已叫最大號 and 預計叫號 blank, as before the clinic calls.

    The three blocks are the ones of `detail_surg05_dashes_2026-11-25_1350.html`,
    a real page before its first call, and everything else is the capture's own.
    A reader that sees this page first has a baseline to measure the capture
    against (#250).
    """
    blank = capture("detail_surg05_dashes_2026-11-25_1350.html")
    page = capture(name)
    head, rest = page.split(_LIGHTS_FROM, 1)
    _, tail = rest.split(_LIGHTS_TO, 1)
    middle = blank.split(_LIGHTS_FROM, 1)[1].split(_LIGHTS_TO, 1)[0]
    return f"{head}{_LIGHTS_FROM}{middle}{_LIGHTS_TO}{tail}"


def detail(name: str) -> ProgressObservation:
    status, observation = parse_detail_page(capture(name))
    assert status == "ok"
    assert observation is not None
    return observation


def cards(name: str) -> list[ListRow]:
    status, rows = parse_light_table(capture(name))
    assert status == "ok"
    return rows
