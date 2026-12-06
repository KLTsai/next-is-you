"""The Staging copy source's fetcher and the cron's read (#365).

Fixture/mock evidence. The service binding is a fake whose responses have the
shape of a JavaScript `Response`: a status, headers, and a body read by chunk.
"""

from __future__ import annotations

import json

import pytest

from next_is_you.ntuh_reader import (
    SELECTOR_PATH,
    FetchedPage,
    PageRequest,
    schedule_page_request,
)
from next_is_you.schedule_copy_source import CopySourceFetcher, read_copy_once


class _Value:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def to_bytes(self) -> bytes:
        return self._data


class _Body:
    def __init__(self, chunks: list[bytes]) -> None:
        self._reader = _Reader(chunks)

    def getReader(self):  # noqa: N802 - the JavaScript name
        return self._reader


class _Reader:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.cancelled = False

    async def read(self):
        if not self._chunks:
            return type("Result", (), {"done": True, "value": None})()
        return type(
            "Result", (), {"done": False, "value": _Value(self._chunks.pop(0))}
        )()

    async def cancel(self) -> None:
        self.cancelled = True


class _Headers:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get(self, name: str):
        return self._values.get(name)

    def getSetCookie(self):  # noqa: N802 - the JavaScript name
        return []


class _Response:
    def __init__(self, status: int, chunks: list[bytes], headers=None) -> None:
        self.status = status
        self.headers = _Headers(headers or {})
        self.body = _Body(chunks)


class _Source:
    def __init__(self, response: _Response) -> None:
        self.response = response
        self.urls: list[str] = []

    async def fetch(self, url: str) -> _Response:
        self.urls.append(url)
        return self.response


async def _chunks(page: FetchedPage) -> list[bytes]:
    assert page.stream is not None
    return [chunk async for chunk in page.stream]


@pytest.mark.asyncio
async def test_the_schedule_get_reads_the_copy_and_reports_what_the_stream_delivered() -> (
    None
):
    source = _Source(_Response(200, [b"ab", b"cde"], {"Content-Encoding": "gzip"}))

    async def hospital(request):
        raise AssertionError("a request to the hospital")

    page = await CopySourceFetcher(source, hospital)(schedule_page_request("MED"))

    assert source.urls == [
        "https://copy-source.invalid/schedule_med_2026-11-25_1015.html"
    ]
    assert (page.status, page.encoding) == (200, "gzip")
    assert await _chunks(page) == [b"ab", b"cde"]


@pytest.mark.asyncio
async def test_any_other_request_still_goes_where_it_went() -> None:
    source = _Source(_Response(200, []))
    seen: list[PageRequest] = []

    async def hospital(request):
        seen.append(request)
        return FetchedPage(200, "selector")

    request = PageRequest(f"{SELECTOR_PATH}?vHospCode=T0")
    page = await CopySourceFetcher(source, hospital)(request)

    assert (page.body, seen, source.urls) == ("selector", [request], [])


@pytest.mark.asyncio
async def test_the_cron_reads_the_copy_only_where_the_binding_exists() -> None:
    names: list[str] = []

    class Stub:
        async def store_page_rpc(self, hospital, department):
            return json.dumps({"hospital": hospital, "department": department})

    class Namespace:
        def getByName(self, name):
            names.append(name)
            return Stub()

    assert await read_copy_once({"CLINIC_SCHEDULE_READER": Namespace()}) is None
    assert names == []

    answer = await read_copy_once(
        {"CLINIC_SCHEDULE_READER": Namespace(), "SCHEDULE_COPY_SOURCE": object()}
    )

    assert names == ["ntuh-main:MED"]
    assert json.loads(answer) == {"hospital": "ntuh-main", "department": "MED"}
