"""The hospital's website for one real clinic, read by the product's own reader.

Its pages are the captures of one eye clinic on 2026-11-25. What nobody captured,
such as the same page with only its light changed, is given as the value the
reader takes from a page.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from next_is_you.ntuh_detail import ProgressObservation, parse_detail_page
from next_is_you.ntuh_reader import FetchedPage
from ntuh_captures_support import capture, detail
from ntuh_reader_support import TwoPageSource

LIST = "list_oph_pm_midway_2026-11-25_1500.html"
NOT_CALLED = "detail_oph07_checked_in_not_called_2026-11-25_1350.html"
CALLING = "detail_oph07_midway_2026-11-25_1500.html"
OUT_OF_SERVICE = FetchedPage(503, "")
# What `dsl.md` calls 眼科門診.
VISIT_FIELDS = {
    "department_code": "OPH",
    "clinic_code": "07診/夏昀/普通門診",
    "session": "afternoon",
}


def _one_status_changed() -> Any:
    first = next(n for n in detail(CALLING).numbers if n.state == "not_checked_in")
    return tuple(
        replace(item, state="checked_in") if item == first else item
        for item in detail(CALLING).numbers
    )


# 項目 in `dsl.md`, as the one field that differs from the calling page.
CHANGES = {
    "已叫最大號": lambda: {"highest_called": 68},
    "一個號碼的狀態": lambda: {"numbers": _one_status_changed()},
    "目前燈號": lambda: {"current_light": 16},
    "燈號的種類": lambda: {"current_flag": "passed"},
    "預計叫號": lambda: {"expected": ()},
    "列出的號碼": lambda: {"numbers": detail(CALLING).numbers[1:]},
}


class EyeClinicSite(TwoPageSource):
    def __init__(self) -> None:
        super().__init__(capture(LIST), capture(NOT_CALLED))

    def page(self) -> ProgressObservation:
        """The captured page now served, as the reader takes it."""
        status, page = parse_detail_page(self.detail)
        assert status == "ok" and page is not None
        return page

    def start_calling(self) -> None:
        self.detail = capture(CALLING)

    def change(self, item: str) -> None:
        changed = CHANGES[item]()
        page = detail(CALLING)
        assert all(getattr(page, name) != value for name, value in changed.items())
        self.detail = replace(page, **changed)

    def drop_number(self, number: int) -> None:
        page = detail(CALLING)
        left = tuple(item for item in page.numbers if item.number != number)
        assert len(left) == len(page.numbers) - 1
        self.detail = replace(page, numbers=left)

    def is_down(self) -> bool:
        return self.detail == self.listed == OUT_OF_SERVICE

    def go_down(self) -> None:
        self.detail = self.listed = OUT_OF_SERVICE

    def come_back(self) -> None:
        self.listed = capture(LIST)
        self.start_calling()
