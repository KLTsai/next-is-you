"""The scripted hospital of the pre-live read tests: three committed NTUH pages (#426)."""

from __future__ import annotations

import asyncio

from next_is_you.ntuh_reader import (
    DETAIL_PATH,
    FetchedPage,
    PageRequest,
)
from ntuh_captures_support import CAPTURES
from ntuh_reader_support import SELECTOR


def capture(name: str) -> str:
    return (CAPTURES / f"{name}.html").read_text(encoding="utf-8")


CAPTURED_LIST = capture("list_med_am_2026-11-25_1015")
# The captured list with its first two cards (01 診, 02 診) linking nowhere, so
# the first linked card is 03 診, the room of the captured detail page.
LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked", 2)
DETAIL = capture("detail_med03_2026-11-25_1015")
# The capture's cards with no link to a detail page.
UNLINKED_LIST = CAPTURED_LIST.replace("ServiceIDSE", "Unlinked")


class Source:
    """The hospital's three pages; any of them may be swapped or made to hang."""

    def __init__(self, *, listed=LIST, detail=DETAIL, hang: bool = False) -> None:
        self.listed, self.detail, self.hang = listed, detail, hang
        self.requests: list[PageRequest] = []
        self.release = asyncio.Event()

    @property
    def urls(self) -> list[str]:
        return [request.url.split("?")[0] for request in self.requests]

    async def __call__(self, request: PageRequest) -> FetchedPage:
        self.requests.append(request)
        if self.hang:
            await self.release.wait()
        if request.url.startswith(DETAIL_PATH):
            page = self.detail
        elif request.method == "POST":
            page = self.listed
        else:
            page = SELECTOR
        return page if isinstance(page, FetchedPage) else FetchedPage(200, page)
