"""The Staging copy source's fetcher and the cron's read (#365).

Fixture/mock evidence. The service binding is a fake whose responses have the
shape of a JavaScript `Response`: a status, headers, and a body read by chunk.
"""

from __future__ import annotations

import json
import sys
import types

import pytest

from next_is_you.ntuh_reader import (
    SELECTOR_PATH,
    FetchedPage,
    PageRequest,
    schedule_page_request,
)
from next_is_you.schedule_copy_source import CopySourceFetcher, read_copy_once


class _Buffer:
    """A JavaScript `ArrayBuffer`: only its size matters here."""

    def __init__(self, size: int) -> None:
        self.size = size


class _View:
    """A `Uint8Array`: a window on a buffer, holding the bytes a read put in it."""

    def __init__(self, buffer: _Buffer, data: bytes = b"") -> None:
        self.buffer = buffer
        self._data = data

    @classmethod
    def new(cls, source):  # noqa: A003 - the JavaScript name
        return cls(_Buffer(source) if isinstance(source, int) else source)

    def to_bytes(self) -> bytes:
        return self._data


@pytest.fixture(autouse=True)
def javascript(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand-ins for the `js` and `pyodide.ffi` modules that only exist in workerd."""
    monkeypatch.setitem(
        sys.modules,
        "js",
        types.SimpleNamespace(
            Object=types.SimpleNamespace(fromEntries=None), Uint8Array=_View
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "pyodide.ffi",
        types.SimpleNamespace(to_js=lambda value, **_: value),
    )


class _Body:
    def __init__(self, chunks: list[bytes]) -> None:
        self._reader = _Reader(chunks)

    def getReader(self, options):  # noqa: N802 - the JavaScript name
        assert options == {"mode": "byob"}
        return self._reader


class _Reader:
    """A bring-your-own-buffer reader: a read fills the view it is given."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)
        self.cancelled = False
        self.read_sizes: list[int] = []

    async def read(self, view: _View):
        self.read_sizes.append(view.buffer.size)
        if not self._chunks:
            return types.SimpleNamespace(done=True, value=_View(view.buffer))
        chunk = self._chunks.pop(0)
        if len(chunk) > view.buffer.size:
            self._chunks.insert(0, chunk[view.buffer.size :])
            chunk = chunk[: view.buffer.size]
        # The buffer is transferred: the result's view sits on a new one of the same size.
        return types.SimpleNamespace(
            done=False, value=_View(_Buffer(view.buffer.size), chunk)
        )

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
async def test_the_body_is_read_in_64_kib_buffers_that_are_reused() -> None:
    big = bytes(range(256)) * 600  # 153,600 bytes
    response = _Response(200, [big])
    source = _Source(response)

    async def hospital(request):
        raise AssertionError("a request to the hospital")

    page = await CopySourceFetcher(source, hospital)(schedule_page_request("MED"))
    chunks = await _chunks(page)

    assert b"".join(chunks) == big
    assert [len(c) for c in chunks] == [65_536, 65_536, 22_528]
    assert response.body._reader.read_sizes == [65_536] * 4  # the last read is the end


@pytest.mark.asyncio
async def test_an_unfinished_read_cancels_the_body() -> None:
    response = _Response(200, [b"ab", b"cde"])
    page = await CopySourceFetcher(_Source(response), None)(
        schedule_page_request("MED")
    )
    assert page.stream is not None

    await anext(page.stream)
    await page.stream.aclose()

    assert response.body._reader.cancelled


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
