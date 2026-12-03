"""A D1 double that counts the queries of each invocation (#278, #352).

It counts the way the D1 limits page says: each query is one, and one
`db.batch()` call is one whatever it holds. It refuses every query past
`budget` within an invocation. Each call under `CountingD1.invoke` stands for one
Worker or Durable Object invocation, with its own count.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Awaitable, Iterator, Sequence, TypeVar

from local_d1 import LocalD1, Prepared

T = TypeVar("T")


class TooManyQueries(RuntimeError):
    pass


@dataclass
class Count:
    queries: int = 0


class CountedStatement:
    def __init__(self, database: CountingD1, inner: Prepared) -> None:
        self.database = database
        self.inner = inner

    def bind(self, *values: Any) -> CountedStatement:
        return CountedStatement(self.database, self.inner.bind(*values))

    async def run(self) -> dict[str, Any]:
        self.database.count_query()
        return await self.inner.run()

    async def all(self) -> dict[str, Any]:
        self.database.count_query()
        return await self.inner.all()


class CountingD1(LocalD1):
    """The local database, counting the queries of each invocation."""

    def __init__(self, budget: int) -> None:
        super().__init__()
        self.budget = budget
        self._current: ContextVar[Count | None] = ContextVar("count", default=None)

    def prepare(self, sql: str) -> CountedStatement:
        return CountedStatement(self, super().prepare(sql))

    async def batch(self, statements: Sequence[CountedStatement]):
        self.count_query()
        return await super().batch([item.inner for item in statements])

    def count_query(self) -> None:
        count = self._current.get()
        if count is None:
            return
        count.queries += 1
        if count.queries > self.budget:
            raise TooManyQueries("Too many API requests by single Worker invocation")

    @contextlib.contextmanager
    def invocation(self) -> Iterator[Count]:
        count = Count()
        token = self._current.set(count)
        try:
            yield count
        finally:
            self._current.reset(token)

    async def invoke(self, call: Awaitable[T]) -> T:
        with self.invocation():
            return await call
