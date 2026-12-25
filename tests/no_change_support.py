"""The kept no-change records, read as `docs/HTTPS-SERVICE.md` says to read them."""

from __future__ import annotations

from typing import Any

from local_d1 import LocalD1


def no_change_records(database: LocalD1) -> list[dict[str, Any]]:
    """Every column of every record, so a column added later is seen."""
    rows = database.connection.execute("SELECT * FROM no_change_records")
    return [dict(row) for row in rows]
