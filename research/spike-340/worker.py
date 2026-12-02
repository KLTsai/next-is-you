"""#340 spike: four ways to read one clinic schedule page, each in one alarm.

Throwaway measurement code. It is not imported by the product. The driver
(`driver.py`) serves a committed capture on 127.0.0.1, arms one alarm per
measurement with `arm(case, url)`, and reads the CPU of the workerd process
around it. Date.now() and performance.now() do not advance during synchronous
work in workerd, so the alarm cannot time itself; its own report carries only
counts, byte sizes and the Pyodide heap size.
"""

from __future__ import annotations

import codecs
import json
import re

from workers import DurableObject, Response, WorkerEntrypoint

MODAL_START = '<div class="modal modal-lg fade"'
# What the card scan reads: a day date, a session header, a card button. A
# modal holds none of them, so a dropped modal ends at the next one.
NEXT_USEFUL = (
    '<button class="doctor-tag',
    '<span class="me-2 date">',
    '<div class="date" style="text-align:center">',
    "</html>",  # the page's end marker, kept so the scan can check for it
)
CARRY = max(len(MODAL_START), *(len(m) for m in NEXT_USEFUL))
WHITE_SPACE = re.compile(r"\s+")
DAY = re.compile(r'<div class="date" style="text-align:center">(\d+/\d+)')
SESSION = re.compile(r'<span class="me-2 date">([^<]+)</span>')
CARD = re.compile(
    r'<button class="doctor-tag[^"]*"[^>]*>.*?<div class="doc-name">([^<]+)</div>'
)


class ModalDropper:
    """Feeds on decoded text pieces; keeps everything except modal markup."""

    def __init__(self) -> None:
        self.buffer = ""
        self.in_modal = False
        self.kept: list[str] = []
        self.dropped = 0

    def feed(self, piece: str) -> None:
        self.buffer += piece
        self._drain(final=False)

    def finish(self) -> None:
        self._drain(final=True)

    def _drain(self, final: bool) -> None:
        buffer = self.buffer
        while True:
            if self.in_modal:
                cut = min(
                    (i for m in NEXT_USEFUL if (i := buffer.find(m)) >= 0),
                    default=-1,
                )
                if cut < 0:
                    self.dropped += len(buffer) - (0 if final else CARRY)
                    buffer = "" if final else buffer[-CARRY:]
                    break
                self.dropped += cut
                buffer = buffer[cut:]
                self.in_modal = False
            else:
                start = buffer.find(MODAL_START)
                if start < 0:
                    if final:
                        self.kept.append(WHITE_SPACE.sub(" ", buffer))
                        buffer = ""
                    else:
                        self.kept.append(WHITE_SPACE.sub(" ", buffer[:-CARRY]))
                        buffer = buffer[-CARRY:]
                    break
                self.kept.append(WHITE_SPACE.sub(" ", buffer[:start]))
                buffer = buffer[start + len(MODAL_START) :]
                self.in_modal = True
        self.buffer = buffer


def card_scan(text: str) -> dict:
    return {
        "days": len(DAY.findall(text)),
        "sessions": len(SESSION.findall(text)),
        "cards": len(CARD.findall(text)),
        "end_marker": text.rstrip().endswith("</html>"),
    }


def heap_bytes() -> int | None:
    try:
        import pyodide_js

        return int(pyodide_js._module.HEAP8.length)
    except Exception:
        return None


async def byob_pieces(url, size=64 * 1024):
    from js import ArrayBuffer, Object, Uint8Array, fetch
    from pyodide.ffi import to_js

    body = (await fetch(url)).body
    reader = body.getReader(to_js({"mode": "byob"}, dict_converter=Object.fromEntries))
    buffer = ArrayBuffer.new(size)
    while True:
        piece = await reader.read(Uint8Array.new(buffer))
        if piece.done:
            return
        buffer = piece.value.buffer
        yield piece.value


async def scan_pieces(pieces) -> dict:
    decoder = codecs.getincrementaldecoder("utf-8")()
    dropper = ModalDropper()
    total = chunks = 0
    async for piece in pieces:
        data = piece.to_bytes()
        total += len(data)
        chunks += 1
        dropper.feed(decoder.decode(data))
    dropper.feed(decoder.decode(b"", final=True))
    dropper.finish()
    kept = "".join(dropper.kept)
    return {
        "bytes": total,
        "chunks": chunks,
        "kept_chars": len(kept),
        "dropped_chars": dropper.dropped,
        **card_scan(kept),
    }


class Spike(DurableObject):
    def __init__(self, ctx, env):
        super().__init__(ctx, env)
        self.pending = None
        self.report = None

    async def arm(self, case: str, url: str) -> str:
        self.pending = (case, url)
        self.report = None
        await self.ctx.storage.setAlarm(__import__("js").Date.now() + 5)
        return "armed"

    async def status(self) -> str:
        return json.dumps(self.report)

    async def alarm(self, alarm_info=None):
        case, url = self.pending
        before = heap_bytes()
        try:
            detail = await getattr(self, f"case_{case}")(url)
            error = None
        except Exception as exc:  # the report is the point of the spike
            detail, error = {}, f"{type(exc).__name__}: {exc}"
        self.report = {
            "case": case,
            "error": error,
            "heap_before": before,
            "heap_after": heap_bytes(),
            **detail,
        }

    async def case_noop(self, url):
        return {}

    async def case_a_text(self, url):
        from js import fetch

        response = await fetch(url)
        text = await response.text()  # a Python str: the conversion is inside
        return {"chars": len(text)}

    async def case_b_stream_js(self, url):
        """Stream the body and discard it; bytes never enter Python."""
        from js import fetch

        reader = (await fetch(url)).body.getReader()
        total = chunks = 0
        while True:
            piece = await reader.read()
            if piece.done:
                break
            total += piece.value.length
            chunks += 1
        return {"bytes": total, "chunks": chunks}

    async def case_b_stream_py(self, url):
        """Stream the body, copy each chunk into Python bytes, discard it."""
        from js import fetch

        reader = (await fetch(url)).body.getReader()
        total = chunks = 0
        while True:
            piece = await reader.read()
            if piece.done:
                break
            total += len(piece.value.to_bytes())
            chunks += 1
        return {"bytes": total, "chunks": chunks}

    async def case_b_byob_js(self, url):
        """(b) with 64 KiB bring-your-own-buffer reads; bytes stay in JS."""
        total = chunks = 0
        async for piece in byob_pieces(url):
            total += piece.length
            chunks += 1
        return {"bytes": total, "chunks": chunks}

    async def case_c_stream_drop_scan(self, url):
        """Stream, drop modal markup and white space, then scan the cards."""
        from js import fetch

        reader = (await fetch(url)).body.getReader()

        async def pieces():
            while True:
                piece = await reader.read()
                if piece.done:
                    return
                yield piece.value

        return await scan_pieces(pieces())

    async def case_c_byob_drop_scan(self, url):
        """(c) with 64 KiB bring-your-own-buffer reads."""
        return await scan_pieces(byob_pieces(url))

    async def case_d0_arraybuffer_only(self, url):
        """The fetch and arrayBuffer() of (d) without the SQLite writes."""
        from js import fetch

        buffer = await (await fetch(url)).arrayBuffer()
        return {"bytes": int(buffer.byteLength)}

    async def case_f_fetch_cancel(self, url):
        """Floor: the request and its headers, body cancelled unread."""
        from js import fetch

        response = await fetch(url)
        await response.body.cancel()
        return {"status": int(response.status)}

    async def _store(self, url, rows_of):
        from js import fetch

        buffer = await (await fetch(url)).arrayBuffer()
        size = int(buffer.byteLength)
        sql = self.ctx.storage.sql
        sql.exec("DROP TABLE IF EXISTS page")
        sql.exec("CREATE TABLE page (part INTEGER PRIMARY KEY, body BLOB NOT NULL)")
        step = rows_of or size
        part = 0
        for start in range(0, size, step):
            sql.exec(
                "INSERT INTO page (part, body) VALUES (?, ?)",
                part,
                buffer.slice(start, min(start + step, size)),
            )
            part += 1
        return {"bytes": size, "rows": part}

    async def case_d_store_one_row(self, url):
        return await self._store(url, None)

    async def case_d_store_1mib_rows(self, url):
        return await self._store(url, 1 << 20)

    async def case_d_store_4mib_rows(self, url):
        return await self._store(url, 4 << 20)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = request.url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
        stub = self.env.SPIKE.getByName("spike")
        if path == "healthz":
            return Response("ok")
        if path == "arm":
            query = request.url.split("?", 1)[1]
            params = dict(p.split("=", 1) for p in query.split("&"))
            from urllib.parse import unquote

            return Response(await stub.arm(params["case"], unquote(params["url"])))
        return Response(await stub.status())
