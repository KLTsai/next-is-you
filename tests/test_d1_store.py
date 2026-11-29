from __future__ import annotations

from typing import Any, Sequence

import pytest

from local_d1 import LocalD1
from next_is_you.persistence import CloudflareD1Store, Statement


def seed_recipients(database: LocalD1, *ids: str) -> None:
    for recipient_id in ids:
        database.connection.execute(
            "INSERT INTO recipients (id, line_subject, display_name, created_at)"
            " VALUES (?, ?, ?, ?)",
            (
                recipient_id,
                f"line-{recipient_id}",
                recipient_id,
                "2026-11-20T00:00:00Z",
            ),
        )


class RecordingD1(LocalD1):
    """The local database that also keeps the statements it was asked to batch."""

    def __init__(self) -> None:
        super().__init__()
        self.batched: list[Any] = []

    async def batch(self, statements: Sequence[Any]) -> list[dict[str, Any]]:
        self.batched = list(statements)
        return await super().batch(statements)


@pytest.mark.asyncio
async def test_d1_store_uses_bound_prepared_statements_and_reads_results() -> None:
    binding = LocalD1()
    seed_recipients(binding, "r1", "r2")
    store = CloudflareD1Store(binding)

    assert await store.execute(Statement("UPDATE recipients SET active = ?", (0,))) == 2
    assert await store.fetch_all(
        Statement("SELECT id, active FROM recipients WHERE id = ?", ("r1",))
    ) == [{"id": "r1", "active": 0}]


@pytest.mark.asyncio
async def test_d1_store_batches_statements_and_reports_each_change_count() -> None:
    binding = RecordingD1()
    seed_recipients(binding, "r1", "r2")
    store = CloudflareD1Store(binding)

    changes = await store.batch(
        [
            Statement("DELETE FROM recipients WHERE id = ?", ("r1",)),
            Statement("DELETE FROM recipients WHERE id = ?", ("r2",)),
        ]
    )

    assert changes == [1, 1]
    assert [item.values for item in binding.batched] == [("r1",), ("r2",)]


@pytest.mark.asyncio
async def test_d1_store_reads_each_statement_of_a_batch_in_order() -> None:
    class Rows(list):
        """Rows as the Workers binding hands them over, still to be converted."""

        def to_py(self) -> list[Any]:
            return list(self)

    class ReadingBinding(RecordingD1):
        async def batch(self, statements: Sequence[Any]) -> list[dict[str, Any]]:
            self.batched = statements
            return [
                {"results": [{"id": "v1"}], "meta": {"changes": 0}},
                {"results": Rows([{"id": "r1"}]), "meta": {"changes": 0}},
            ]

    binding = ReadingBinding()

    rows = await CloudflareD1Store(binding).fetch_batch(
        [Statement("SELECT id FROM visits"), Statement("SELECT id FROM recipients")]
    )

    assert rows == [[{"id": "v1"}], [{"id": "r1"}]]
    assert [item.sql for item in binding.batched] == [
        "SELECT id FROM visits",
        "SELECT id FROM recipients",
    ]
