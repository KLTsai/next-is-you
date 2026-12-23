"""The hospital of the pre-live read tests: committed NTUH captures (#426)."""

from __future__ import annotations

from ntuh_captures_support import CAPTURES
from ntuh_reader_support import TwoPageSource


def capture(name: str) -> str:
    return (CAPTURES / f"{name}.html").read_text(encoding="utf-8")


CAPTURED_LIST = capture("list_med_am_2026-11-25_1015")
# The captured list with its first two cards (01 診, 02 診) linking nowhere, so
# the first linked card is 03 診, the room of the captured detail page.
LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked", 2)
DETAIL = capture("detail_med03_2026-11-25_1015")
# The capture's cards with no link to a detail page.
UNLINKED_LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked")


def hospital(listed=LIST, detail=DETAIL, **options) -> TwoPageSource:
    """The captured pages; `options` as `TwoPageSource` takes them."""
    return TwoPageSource(listed, detail, **options)
