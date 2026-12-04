"""Compare two snapshots taken with snapshot.sql around a rehearsed migration.

Usage:
    python scripts/migration-rehearsal/compare.py before.json after.json <migration file name>

Each file is the output of `d1 execute ... --json --command "<snapshot.sql>"`
(see docs/CI-CD.md, Staging rehearsal). Exits non-zero unless the named
migration was applied between the two snapshots, every other table keeps every
row unchanged, and the foreign key check is empty.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SECTIONS = (
    "d1_migrations",
    "recipients",
    "invitations",
    "visits",
    "visit_recipients",
    "outbound_events",
    "foreign_key_check",
)


ENDED_MIGRATION = "0011_visit_ended_state.sql"
_END_REASON = {"stopped": "organizer_stopped", "expired": "day_over"}


def _expected_after(name: str, rows: list[dict], migration: str) -> list[dict]:
    """The rows a table should hold after `migration`, from its rows before.

    Every migration keeps rows as they were, except 0011 (#360), which merges
    `stopped` and `expired` into `ended` and renames `stopped_at`.
    """
    if migration != ENDED_MIGRATION:
        return rows
    if name == "visits":
        expected = []
        for row in rows:
            row = dict(row)
            if "stopped_at" in row:
                row["ended_at"] = row.pop("stopped_at")
            reason = _END_REASON.get(row.get("state"))
            row["end_reason"] = reason
            if reason:
                row["state"] = "ended"
            expected.append(row)
        return expected
    if name == "outbound_events":
        return [{**row, "cancel_cause": None} for row in rows]
    return rows


def _same_rows(old_rows: list[dict], new_rows: list[dict]) -> bool:
    """Equal as rows, whatever order the columns come in."""
    return old_rows == new_rows or (
        len(old_rows) == len(new_rows)
        and all(
            dict(old) == dict(new) for old, new in zip(old_rows, new_rows, strict=True)
        )
    )


def compare(before: list[dict], after: list[dict], migration: str) -> list[str]:
    if len(before) != len(SECTIONS) or len(after) != len(SECTIONS):
        return [f"expected {len(SECTIONS)} result sets from snapshot.sql"]
    problems = []
    for name, old, new in zip(SECTIONS, before, after):
        old_rows, new_rows = old["results"], new["results"]
        print(f"{name:18} before={len(old_rows):4} after={len(new_rows):4}")
        if name == "d1_migrations":
            if new_rows[: len(old_rows)] != old_rows:
                problems.append("d1_migrations lost or reordered earlier entries")
            added = [row["name"] for row in new_rows[len(old_rows) :]]
            if migration not in added:
                problems.append(f"{migration} was not applied between the snapshots")
        elif name == "foreign_key_check":
            if new_rows:
                problems.append(f"foreign key violations after: {new_rows}")
        elif not _same_rows(_expected_after(name, old_rows, migration), new_rows):
            old_rows = _expected_after(name, old_rows, migration)
            missing = [row for row in old_rows if row not in new_rows]
            problems.append(
                f"{name}: {len(missing)} row(s) missing or changed, "
                f"{len(new_rows) - len(old_rows):+d} in count"
            )
    return problems


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    before_path, after_path, migration = sys.argv[1:4]
    problems = compare(
        json.loads(Path(before_path).read_text(encoding="utf-8")),
        json.loads(Path(after_path).read_text(encoding="utf-8")),
        migration,
    )
    if problems:
        raise SystemExit("\n".join(["Rehearsal FAILED:", *problems]))
    print(
        f"Rehearsal passed: {migration} applied, every row unchanged, no foreign key violation."
    )


if __name__ == "__main__":
    main()
