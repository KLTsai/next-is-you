"""The local stand-in for the D1 database, shared by every test that needs one.

`LocalD1` is the D1 binding, the thing the Worker's environment holds as `DB`.
`LocalStore` is the product's own D1 adapter over it, for code that takes a
repository store. Both reach the same SQLite database through `connection`.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterator, Sequence

from next_is_you.persistence import CloudflareD1Store

MIGRATIONS = sorted((Path(__file__).resolve().parents[1] / "migrations").glob("*.sql"))


class Prepared:
    def __init__(self, database: LocalD1, sql: str, values: tuple[Any, ...] = ()):
        self.database = database
        self.sql = sql
        self.values = values

    def bind(self, *values: Any) -> Prepared:
        return Prepared(self.database, self.sql, values)

    async def run(self) -> dict[str, Any]:
        self.database.check_write(self.sql)
        cursor = self.database.connection.execute(self.sql, self.values)
        changes = cursor.rowcount
        await self.database.interleave(self.sql)
        return {"meta": {"changes": changes}}

    async def all(self) -> dict[str, Any]:
        cursor = self.database.connection.execute(self.sql, self.values)
        rows = [dict(row) for row in cursor.fetchall()]
        await self.database.interleave(self.sql)
        return {"results": rows}


class LocalD1:
    """An in-memory database with every migration applied and foreign keys on."""

    def __init__(self) -> None:
        # An in-process HTTP app may be served from another thread.
        self.connection = sqlite3.connect(
            ":memory:", isolation_level=None, check_same_thread=False
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._interleavings: list[tuple[str, Callable[[], Awaitable[None]]]] = []
        self._failing_batches: list[str] = []
        self._failing_writes: list[str] = []
        for migration in MIGRATIONS:
            self.connection.executescript(migration.read_text(encoding="utf-8"))

    def run_after(
        self, sql_fragment: str, other_request: Callable[[], Awaitable[None]]
    ) -> None:
        """Let another request's statements land right after the next matching one.

        A statement sent on its own gives other requests the chance to run
        before the caller's next statement; this hook is that chance, taken
        once. A `batch` is one transaction and never yields, so the hook does
        not fire inside one, as on D1.
        """
        self._interleavings.append((sql_fragment, other_request))

    def fail_batches(self, sql_fragment: str) -> None:
        """Fail every later `batch` holding a matching statement, as D1 does when
        it cannot be reached."""
        self._failing_batches.append(sql_fragment)

    def fail_writes(self, sql_fragment: str) -> None:
        """Like `fail_batches`, for a matching statement sent on its own."""
        self._failing_writes.append(sql_fragment)

    def check_write(self, sql: str) -> None:
        if any(fragment in sql for fragment in self._failing_writes):
            raise RuntimeError("D1 is unavailable")

    @contextmanager
    def failing_batches(self, sql_fragment: str) -> Iterator[None]:
        """`fail_batches` for this block only: afterwards D1 answers again."""
        self.fail_batches(sql_fragment)
        try:
            yield
        finally:
            self._failing_batches.remove(sql_fragment)

    @property
    def pending_interleavings(self) -> int:
        """How many `run_after` hooks have not fired yet."""
        return len(self._interleavings)

    async def interleave(self, sql: str) -> None:
        for entry in list(self._interleavings):
            fragment, other_request = entry
            if fragment in sql:
                self._interleavings.remove(entry)
                await other_request()

    def prepare(self, sql: str) -> Prepared:
        return Prepared(self, sql)

    async def batch(self, statements: Sequence[Prepared]) -> list[dict[str, Any]]:
        if any(
            fragment in item.sql
            for fragment in self._failing_batches
            for item in statements
        ):
            raise RuntimeError("D1 is unavailable")
        self.connection.execute("BEGIN")
        try:
            results = []
            for item in statements:
                cursor = self.connection.execute(item.sql, item.values)
                rows = [dict(row) for row in cursor.fetchall()]
                results.append({"results": rows, "meta": {"changes": cursor.rowcount}})
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
        self.connection.execute("COMMIT")
        return results


class LocalStore(CloudflareD1Store):
    """A repository store over its own local database."""

    def __init__(self, database: LocalD1 | None = None) -> None:
        self.database = database or LocalD1()
        super().__init__(self.database)

    @property
    def connection(self) -> sqlite3.Connection:
        return self.database.connection
