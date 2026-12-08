"""The streamed read of a JavaScript response body (#365).

Fixture/mock evidence. The response is a fake with the shape of a JavaScript
`Response`: a status, headers, and a body read by chunk.
"""

from __future__ import annotations

import sys
import types

import pytest

from next_is_you.ntuh_reader import FetchedPage, page_from_response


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


async def _chunks(page: FetchedPage) -> list[bytes]:
    assert page.stream is not None
    return [chunk async for chunk in page.stream]


@pytest.mark.asyncio
async def test_a_streamed_page_reports_what_the_stream_delivered() -> None:
    response = _Response(200, [b"ab", b"cde"], {"Content-Encoding": "gzip"})

    page = await page_from_response(response, stream=True)

    assert (page.status, page.encoding) == (200, "gzip")
    assert await _chunks(page) == [b"ab", b"cde"]


@pytest.mark.asyncio
async def test_the_body_is_read_in_64_kib_buffers_that_are_reused() -> None:
    big = bytes(range(256)) * 600  # 153,600 bytes
    response = _Response(200, [big])

    chunks = await _chunks(await page_from_response(response, stream=True))

    assert b"".join(chunks) == big
    assert [len(c) for c in chunks] == [65_536, 65_536, 22_528]
    assert response.body._reader.read_sizes == [65_536] * 4  # the last read is the end


@pytest.mark.asyncio
async def test_an_unfinished_read_cancels_the_body() -> None:
    response = _Response(200, [b"ab", b"cde"])
    page = await page_from_response(response, stream=True)
    assert page.stream is not None

    await anext(page.stream)
    await page.stream.aclose()

    assert response.body._reader.cancelled
