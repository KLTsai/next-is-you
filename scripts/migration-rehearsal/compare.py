"""Compare two snapshots taken with snapshot.sql around rehearsed migrations.

Usage:
    python scripts/migration-rehearsal/compare.py before.json after.json <migration file name>...

Name every migration applied between the two snapshots, in the order applied:
    python scripts/migration-rehearsal/compare.py before.json after.json 0011_visit_ended_state.sql 0012_attention_reasons.sql

Each file is the output of `d1 execute ... --json --command "<snapshot.sql>"`
(see docs/CI-CD.md, Staging rehearsal). Exits non-zero unless exactly the named
migrations were applied between the two snapshots, every other table holds the
rows those migrations should leave, and the foreign key check is empty.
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
ATTENTION_MIGRATION = "0012_attention_reasons.sql"
_END_REASON = {"stopped": "organizer_stopped", "expired": "day_over"}


def _expected_after(name: str, rows: list[dict], migration: str) -> list[dict]:
    """The rows a table should hold after `migration`, from its rows before.

    Every migration keeps rows as they were, except 0011 (#360), which merges
    `stopped` and `expired` into `ended` and renames `stopped_at`, and 0012
    (#393), which deletes the `near` reminders with their previous observed
    number and adds columns.
    """
    if migration == ATTENTION_MIGRATION:
        return _after_attention_reasons(name, rows)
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


def _after_attention_reasons(name: str, rows: list[dict]) -> list[dict]:
    if name == "visits":
        return [
            {k: v for k, v in row.items() if k != "near_prev_observed_number"}
            | {"version": 1}
            for row in rows
        ]
    if name == "outbound_events":
        return [
            {**row, "cancelled_at": None, "attention_reason": None}
            for row in rows
            if row["event_kind"] != "near"
        ]
    return rows


def compare(before: list[dict], after: list[dict], *migrations: str) -> list[str]:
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
            unapplied = [m for m in migrations if m not in added]
            problems += [
                f"{m} was not applied between the snapshots" for m in unapplied
            ]
            if not unapplied and added != list(migrations):
                problems.append(
                    f"d1_migrations gained {', '.join(added)}, "
                    f"not {', '.join(migrations)}"
                )
        elif name == "foreign_key_check":
            if new_rows:
                problems.append(f"foreign key violations after: {new_rows}")
        else:
            expected = old_rows
            for migration in migrations:
                expected = _expected_after(name, expected, migration)
            if expected == new_rows:
                continue
            missing = [row for row in expected if row not in new_rows]
            problems.append(
                f"{name}: {len(missing)} row(s) missing or changed, "
                f"{len(new_rows) - len(expected):+d} in count"
            )
    return problems


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    before_path, after_path, *migrations = sys.argv[1:]
    problems = compare(
        json.loads(Path(before_path).read_text(encoding="utf-8")),
        json.loads(Path(after_path).read_text(encoding="utf-8")),
        *migrations,
    )
    if problems:
        raise SystemExit("\n".join(["Rehearsal FAILED:", *problems]))
    print(
        f"Rehearsal passed: {', '.join(migrations)} applied, "
        "every row as expected, no foreign key violation."
    )


if __name__ == "__main__":
    main()
