"""One reader step: fetch a clinic schedule page and store it (#365, ADR 0008).

The page is too large to hold as text on the Free plan (NTUH 內科 is 7.9 MB), so
the body streams into rows of about 1 MiB in the reader object's SQLite storage
and no step holds more than one row of it. A read has a record: an id, the time
it began and a 30 s lease. The record is written before the fetch's first await,
so a caller that arrives while the fetch is in flight joins that read instead of
making a second hospital request.

A page becomes the stored page in one synchronous block (no await between the
mark and the delete of the older rows), so a reader of the rows sees the old page
or the new one, never a mix, and nothing accumulates.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable, Iterator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, NamedTuple, Protocol

from next_is_you.domain import Redirect
from next_is_you.ntuh_clinic_schedule import MAX_CLINIC_SCHEDULE_BYTES
from next_is_you.ntuh_reader import Fetcher, schedule_page_request, redirect_of

# A row stays well under the SQLite row limit (8 MB).
ROW_BYTES = 1_048_576
LEASE = timedelta(seconds=30)
_DENIED_STATUSES = frozenset({401, 403, 451})

STORED = "stored"
FETCHING = "fetching"
REFUSED = "refused"
FAILED = "failed"
# The page ran past `MAX_CLINIC_SCHEDULE_BYTES`: no longer the page this reads.
TOO_LARGE = "too_large"


# Starts a timer that calls `on_expire` after `seconds`, and returns a function
# that stops it. The reader needs a timer it can actually stop: see `js_deadline`.
Deadline = Callable[[float, Callable[[], None]], Callable[[], None]]


class Sql(Protocol):
    """The Durable Object's synchronous SQL: one statement, its rows as tuples."""

    def execute(self, query: str, *params: Any) -> list[tuple[Any, ...]]: ...


_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS page_reads ("
    " id TEXT PRIMARY KEY, started_at TEXT NOT NULL, lease_until TEXT NOT NULL,"
    " state TEXT NOT NULL, fetched_at TEXT, byte_count INTEGER, row_count INTEGER)",
    "CREATE TABLE IF NOT EXISTS page_rows ("
    " read_id TEXT NOT NULL, seq INTEGER NOT NULL, body BLOB NOT NULL,"
    " PRIMARY KEY (read_id, seq))",
    # The scan of a stored page (`schedule_page_scan`): one row per read with its
    # place and scanner state, and one row of cards per step.
    "CREATE TABLE IF NOT EXISTS page_scans ("
    " read_id TEXT PRIMARY KEY, today TEXT NOT NULL, next_step INTEGER NOT NULL,"
    " state TEXT NOT NULL, lease_until TEXT NOT NULL, outcome TEXT NOT NULL,"
    " fetched_at TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS scan_cards ("
    " read_id TEXT NOT NULL, step INTEGER NOT NULL, cards TEXT NOT NULL,"
    " PRIMARY KEY (read_id, step))",
    # The last page-driven read that failed, for the Start that waited on it (#368).
    "CREATE TABLE IF NOT EXISTS read_failure ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), status TEXT NOT NULL,"
    " failed_at TEXT NOT NULL)",
    # The start of the last pre-live read that ended here, and what it came to (#427).
    "CREATE TABLE IF NOT EXISTS pre_live_ended ("
    " id INTEGER PRIMARY KEY CHECK (id = 1), since TEXT NOT NULL,"
    " read TEXT NOT NULL)",
)


class ReadFailure(NamedTuple):
    """A read that failed: why, in the schedule read's words, and when."""

    status: str
    at: datetime


@dataclass(frozen=True, slots=True)
class PageRead:
    """What one read of a page came to, as every caller of that read gets it."""

    read_id: str
    status: str
    fetched_at: datetime | None = None
    byte_count: int = 0
    row_count: int = 0
    # What the stream delivered, for the Staging figure of #346.
    chunk_sizes: tuple[int, ...] = ()
    encoding: str | None = None
    http_status: int | None = None
    # Set for a refused read the source redirected.
    redirect: Redirect | None = None

    def figures(self) -> dict[str, Any]:
        sizes = self.chunk_sizes
        return {
            "read_id": self.read_id,
            "status": self.status,
            "bytes": self.byte_count,
            "rows": self.row_count,
            "chunks": len(sizes),
            "chunk_min": min(sizes, default=0),
            "chunk_max": max(sizes, default=0),
            "encoding": self.encoding,
            "http_status": self.http_status,
        }


class PageStore:
    """The stored page and the read record, in the object's SQLite storage."""

    def __init__(self, sql: Sql) -> None:
        self._sql = sql
        self.sql = sql
        for statement in _SCHEMA:
            sql.execute(statement)

    def reading(self, now: datetime) -> str | None:
        """The id of a read whose fetch is in flight and whose lease has not run out."""
        rows = self._sql.execute(
            "SELECT id FROM page_reads WHERE state = ? AND lease_until > ?",
            FETCHING,
            now.isoformat(),
        )
        return str(rows[0][0]) if rows else None

    def begin(self, read_id: str, now: datetime) -> None:
        # A read whose lease ran out never finished: its rows are dropped here.
        self._drop_unfinished()
        self._sql.execute(
            "INSERT INTO page_reads (id, started_at, lease_until, state)"
            " VALUES (?, ?, ?, ?)",
            read_id,
            now.isoformat(),
            (now + LEASE).isoformat(),
            FETCHING,
        )

    def add_row(self, read_id: str, seq: int, body: bytes) -> None:
        self._sql.execute(
            "INSERT INTO page_rows (read_id, seq, body) VALUES (?, ?, ?)",
            read_id,
            seq,
            body,
        )

    def complete(
        self, read_id: str, now: datetime, byte_count: int, row_count: int
    ) -> None:
        """Make this read's page the stored one and drop every older page.

        A scan still under way on an older page goes with it; a complete read
        stays until a newer one completes. A read forgotten while its page was
        streaming stores nothing.
        """
        if not self._sql.execute("SELECT 1 FROM page_reads WHERE id = ?", read_id):
            self._sql.execute("DELETE FROM page_rows WHERE read_id = ?", read_id)
            return
        self._sql.execute(
            "DELETE FROM scan_cards WHERE read_id IN"
            " (SELECT read_id FROM page_scans WHERE outcome = 'scanning')"
        )
        self._sql.execute("DELETE FROM page_scans WHERE outcome = 'scanning'")
        self._sql.execute(
            "DELETE FROM page_rows WHERE read_id <> ?"
            " AND read_id IN (SELECT id FROM page_reads WHERE state = ?)",
            read_id,
            STORED,
        )
        self._sql.execute("DELETE FROM page_reads WHERE state = ?", STORED)
        self._sql.execute(
            "UPDATE page_reads SET state = ?, fetched_at = ?, byte_count = ?,"
            " row_count = ? WHERE id = ?",
            STORED,
            now.isoformat(),
            byte_count,
            row_count,
            read_id,
        )

    def abandon(self, read_id: str) -> None:
        """Drop a read that did not finish, with the rows it wrote."""
        self._sql.execute("DELETE FROM page_rows WHERE read_id = ?", read_id)
        self._sql.execute("DELETE FROM page_reads WHERE id = ?", read_id)

    def forget(self) -> None:
        """Drop every page, scan and failure, a read still in flight included."""
        for table in (
            "page_rows",
            "page_reads",
            "scan_cards",
            "page_scans",
            "read_failure",
        ):
            self._sql.execute(f"DELETE FROM {table}")

    def end_pre_live(self, since: str, read: str) -> None:
        self._sql.execute(
            "INSERT OR REPLACE INTO pre_live_ended (id, since, read) VALUES (1, ?, ?)",
            since,
            read,
        )

    def pre_live_result(self, since: str) -> str | None:
        """What the pre-live read that started at `since` ended as, if it has."""
        rows = self._sql.execute(
            "SELECT read FROM pre_live_ended WHERE since = ?", since
        )
        return str(rows[0][0]) if rows else None

    def pre_live_ended(self, since: str) -> bool:
        """Whether the pre-live read that started at `since` has ended."""
        return bool(
            self._sql.execute("SELECT 1 FROM pre_live_ended WHERE since >= ?", since)
        )

    def stored(self) -> PageRead | None:
        rows = self._sql.execute(
            "SELECT id, fetched_at, byte_count, row_count FROM page_reads"
            " WHERE state = ?",
            STORED,
        )
        if not rows:
            return None
        read_id, fetched_at, byte_count, row_count = rows[0]
        return PageRead(
            str(read_id),
            STORED,
            datetime.fromisoformat(fetched_at),
            int(byte_count),
            int(row_count),
        )

    def stored_rows(self) -> Iterator[bytes]:
        """The stored page, one row at a time, in order."""
        page = self.stored()
        if page is None:
            return
        for index in range(page.row_count):
            rows = self._sql.execute(
                "SELECT body FROM page_rows WHERE read_id = ? AND seq = ?",
                page.read_id,
                index,
            )
            yield bytes(rows[0][0])

    def record_failure(self, status: str, now: datetime) -> None:
        self._sql.execute(
            "INSERT OR REPLACE INTO read_failure (id, status, failed_at)"
            " VALUES (1, ?, ?)",
            status,
            now.isoformat(),
        )

    def failure(self) -> ReadFailure | None:
        """The last failed read's status and time, or `None` when none failed."""
        rows = self._sql.execute("SELECT status, failed_at FROM read_failure")
        if not rows:
            return None
        return ReadFailure(str(rows[0][0]), datetime.fromisoformat(rows[0][1]))

    def _drop_unfinished(self) -> None:
        self._sql.execute(
            "DELETE FROM page_rows WHERE read_id IN"
            " (SELECT id FROM page_reads WHERE state = ?)",
            FETCHING,
        )
        self._sql.execute("DELETE FROM page_reads WHERE state = ?", FETCHING)


def loop_deadline(seconds: float, on_expire: Callable[[], None]) -> Callable[[], None]:
    """A deadline on the running event loop, for any runtime with a real `call_later`."""
    handle = asyncio.get_running_loop().call_later(seconds, on_expire)
    return handle.cancel


@dataclass(slots=True)
class PageReader:
    """The store step: one fetch of a department page, stored, joined by concurrent callers."""

    store: PageStore
    fetch: Fetcher
    now: Callable[[], datetime]
    new_id: Callable[[], str] = lambda: uuid.uuid4().hex
    deadline: Deadline = loop_deadline
    _inflight: asyncio.Task[PageRead] | None = field(default=None, init=False)

    async def read(self, department_code: str) -> PageRead:
        """Fetch and store the page, or join the read already fetching it."""
        if self._inflight is not None:
            return await asyncio.shield(self._inflight)
        joined = self.store.reading(self.now())
        if joined is not None:
            # Another invocation's fetch: this object restarted mid-read, so
            # nothing here can wait on it.
            return PageRead(joined, FETCHING)
        read_id = self.new_id()
        started = self.now()
        self.store.begin(read_id, started)
        task = asyncio.ensure_future(self._fetch_and_store(read_id, department_code))
        self._inflight = task
        task.add_done_callback(self._clear)
        return await asyncio.shield(task)

    def _clear(self, task: asyncio.Task[PageRead]) -> None:
        if self._inflight is task:
            self._inflight = None

    async def _fetch_and_store(self, read_id: str, department_code: str) -> PageRead:
        task = asyncio.current_task()
        expired = False

        def expire() -> None:
            nonlocal expired
            expired = True
            if task is not None:
                task.cancel()

        stop = self.deadline(LEASE.total_seconds(), expire)
        try:
            return await self._stream_into_rows(read_id, department_code)
        except asyncio.CancelledError:
            self.store.abandon(read_id)
            if expired:
                raise TimeoutError("the page read outlasted its lease") from None
            raise
        except BaseException:
            self.store.abandon(read_id)
            raise
        finally:
            stop()

    async def _stream_into_rows(self, read_id: str, department_code: str) -> PageRead:
        request = schedule_page_request(department_code)
        page = await self.fetch(request)
        if page.status != 200 or page.stream is None:
            self.store.abandon(read_id)
            redirect = redirect_of(page, request.url)
            refused = page.status in _DENIED_STATUSES or redirect is not None
            return PageRead(
                read_id,
                REFUSED if refused else FAILED,
                http_status=page.status,
                encoding=page.encoding,
                redirect=redirect,
            )
        buffer = bytearray()
        sizes: list[int] = []
        total = rows = 0
        async with aclosing(page.stream) as chunks:
            async for chunk in chunks:
                sizes.append(len(chunk))
                total += len(chunk)
                if total > MAX_CLINIC_SCHEDULE_BYTES:
                    self.store.abandon(read_id)
                    return PageRead(
                        read_id,
                        TOO_LARGE,
                        byte_count=total,
                        chunk_sizes=tuple(sizes),
                        encoding=page.encoding,
                        http_status=200,
                    )
                buffer += chunk
                while len(buffer) >= ROW_BYTES:
                    self.store.add_row(read_id, rows, bytes(buffer[:ROW_BYTES]))
                    del buffer[:ROW_BYTES]
                    rows += 1
        if buffer:
            self.store.add_row(read_id, rows, bytes(buffer))
            rows += 1
        fetched_at = self.now()
        self.store.complete(read_id, fetched_at, total, rows)
        return PageRead(
            read_id,
            STORED,
            fetched_at,
            total,
            rows,
            tuple(sizes),
            page.encoding,
            200,
        )


def log_line(department_code: str, result: PageRead) -> str:
    """The figures of one read as one log line, for `wrangler tail` and Workers Logs."""
    return json.dumps(
        {"event": "schedule_page_read", "department": department_code}
        | result.figures()
    )


def js_deadline(seconds: float, on_expire: Callable[[], None]) -> Callable[[], None]:
    """A deadline on JavaScript's `setTimeout`, cleared when it is stopped.

    Pyodide's event loop schedules `call_later` with `setTimeout` and never clears
    it when the handle is cancelled, so a cancelled `asyncio.timeout` left the
    reader object invoked until it fired: 30 s of wall time on Staging for a page
    stored in about 1 s (#378).
    """
    from js import clearTimeout, setTimeout
    from pyodide.ffi import create_once_callable

    fired = False

    def expire() -> None:
        nonlocal fired
        fired = True
        on_expire()

    callback = create_once_callable(expire)
    timer = setTimeout(callback, int(seconds * 1000))

    def stop() -> None:
        if not fired:
            clearTimeout(timer)
            callback.destroy()

    return stop


class WorkersSql:
    """`ctx.storage.sql` of a Durable Object, behind the `Sql` port."""

    def __init__(self, sql: Any) -> None:
        self._sql = sql

    def execute(self, query: str, *params: Any) -> list[tuple[Any, ...]]:
        bound = [_blob(p) if isinstance(p, (bytes, bytearray)) else p for p in params]
        rows = self._sql.exec(query, *bound).raw().toArray()
        if hasattr(rows, "to_py"):
            rows = rows.to_py()
        return [tuple(row) for row in rows]


def _blob(data: bytes | bytearray) -> Any:
    """A JavaScript `ArrayBuffer` of the bytes, copied in one pass.

    `to_js` of a Python buffer converts it element by element, which cost about
    9 s of CPU for one 內科 page in local workerd; `assign` copies it as one block.
    """
    from js import Uint8Array

    array = Uint8Array.new(len(data))
    array.assign(data)
    return array.buffer
