"""The Durable Object's SQLite storage, as sqlite3 in memory (the shared fake for that edge)."""

from __future__ import annotations

import sqlite3
from typing import Any


class LocalSql:
    """The `Sql` port over a private in-memory database."""

    def __init__(self) -> None:
        # A browser journey builds it on one thread and serves from another.
        self._db = sqlite3.connect(":memory:", check_same_thread=False)

    def execute(self, query: str, *params: Any) -> list[tuple[Any, ...]]:
        return self._db.execute(query, params).fetchall()

    def row_sizes(self) -> list[int]:
        """The byte size of every stored row, as the storage holds them."""
        return [
            size
            for (size,) in self._db.execute(
                "SELECT length(body) FROM page_rows ORDER BY read_id, seq"
            )
        ]

    def row_count(self) -> int:
        return int(self._db.execute("SELECT count(*) FROM page_rows").fetchone()[0])
