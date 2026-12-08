"""The comparison that decides whether a Staging migration rehearsal passed.

Evidence: fixture/mock. Issue #111: a rehearsal passes only if the rehearsed
migration was applied and every row survived it.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "rehearsal_compare", ROOT / "scripts" / "migration-rehearsal" / "compare.py"
)
rehearsal_compare = importlib.util.module_from_spec(_spec)
sys.modules["rehearsal_compare"] = rehearsal_compare
_spec.loader.exec_module(rehearsal_compare)

REHEARSED = "0007_visits_hospital_unconstrained.sql"


def _snapshot(migrations: list[str]) -> list[dict]:
    return [
        {"results": [{"name": name} for name in migrations]},
        {"results": [{"id": "rehearsal-r-1"}]},
        {"results": []},
        {"results": [{"id": "rehearsal-v-active", "state": "active"}]},
        {
            "results": [
                {"visit_id": "rehearsal-v-active", "recipient_id": "rehearsal-r-1"}
            ]
        },
        {"results": [{"id": "rehearsal-e-near-01"}]},
        {"results": []},
    ]


BEFORE = _snapshot(["0006_preflight_sweep.sql"])
AFTER = _snapshot(["0006_preflight_sweep.sql", REHEARSED])


def test_every_row_kept_and_the_migration_applied_passes() -> None:
    assert rehearsal_compare.compare(BEFORE, AFTER, REHEARSED) == []


def test_a_snapshot_where_the_migration_never_applied_fails() -> None:
    problems = rehearsal_compare.compare(BEFORE, copy.deepcopy(BEFORE), REHEARSED)

    assert problems == [f"{REHEARSED} was not applied between the snapshots"]


def test_a_missing_child_row_fails() -> None:
    after = copy.deepcopy(AFTER)
    after[4]["results"] = []

    problems = rehearsal_compare.compare(BEFORE, after, REHEARSED)

    assert problems == ["visit_recipients: 1 row(s) missing or changed, -1 in count"]


def test_a_changed_value_fails() -> None:
    after = copy.deepcopy(AFTER)
    after[3]["results"][0]["state"] = "draft"

    problems = rehearsal_compare.compare(BEFORE, after, REHEARSED)

    assert problems == ["visits: 1 row(s) missing or changed, +0 in count"]


def test_a_foreign_key_violation_fails() -> None:
    after = copy.deepcopy(AFTER)
    after[6]["results"] = [{"table": "visit_recipients", "parent": "visits"}]

    problems = rehearsal_compare.compare(BEFORE, after, REHEARSED)

    assert problems == [
        "foreign key violations after: [{'table': 'visit_recipients', 'parent': 'visits'}]"
    ]


def test_the_ended_state_migration_passes_with_its_expected_row_changes() -> None:
    migration = "0011_visit_ended_state.sql"
    before = _snapshot(["0010_clinic_not_started_reason.sql"])
    after = _snapshot(["0010_clinic_not_started_reason.sql", migration])
    before[3]["results"] = [
        {"id": "v1", "state": "stopped", "stopped_at": "T1"},
        {"id": "v2", "state": "expired", "stopped_at": "T2"},
        {"id": "v3", "state": "active", "stopped_at": None},
    ]
    after[3]["results"] = [
        {
            "id": "v1",
            "state": "ended",
            "end_reason": "organizer_stopped",
            "ended_at": "T1",
        },
        {"id": "v2", "state": "ended", "end_reason": "day_over", "ended_at": "T2"},
        {"id": "v3", "state": "active", "end_reason": None, "ended_at": None},
    ]
    after[5]["results"] = [{"id": "rehearsal-e-near-01", "cancel_cause": None}]

    assert rehearsal_compare.compare(before, after, migration) == []

    after[3]["results"][1]["end_reason"] = "organizer_stopped"
    assert rehearsal_compare.compare(before, after, migration) == [
        "visits: 1 row(s) missing or changed, +0 in count"
    ]


def test_the_attention_reason_migration_passes_with_its_expected_row_changes() -> None:
    migration = "0012_attention_reasons.sql"
    before = _snapshot(["0011_visit_ended_state.sql"])
    after = _snapshot(["0011_visit_ended_state.sql", migration])
    before[3]["results"] = [{"id": "v1", "near_prev_observed_number": 70}]
    before[5]["results"] = [
        {"id": "e-near", "event_kind": "near"},
        {"id": "e-passed", "event_kind": "passed"},
    ]
    after[3]["results"] = [{"id": "v1", "version": 1}]
    after[5]["results"] = [
        {
            "id": "e-passed",
            "event_kind": "passed",
            "cancelled_at": None,
            "attention_reason": None,
        }
    ]

    assert rehearsal_compare.compare(before, after, migration) == []

    after[5]["results"] = []
    assert rehearsal_compare.compare(before, after, migration) == [
        "outbound_events: 1 row(s) missing or changed, -1 in count"
    ]


ENDED = "0011_visit_ended_state.sql"
ATTENTION = "0012_attention_reasons.sql"


def _across_both_migrations(added: list[str]) -> tuple[list[dict], list[dict]]:
    """Snapshots around 0011 and 0012, with `added` as the applied entries."""
    before = _snapshot(["0010_clinic_not_started_reason.sql"])
    after = _snapshot(["0010_clinic_not_started_reason.sql", *added])
    before[3]["results"] = [
        {
            "id": "v1",
            "state": "expired",
            "stopped_at": "T1",
            "near_prev_observed_number": 70,
        }
    ]
    after[3]["results"] = [
        {
            "id": "v1",
            "state": "ended",
            "end_reason": "day_over",
            "ended_at": "T1",
            "version": 1,
        }
    ]
    before[5]["results"] = [
        {"id": "e-near", "event_kind": "near"},
        {"id": "e-passed", "event_kind": "passed"},
    ]
    after[5]["results"] = [
        {
            "id": "e-passed",
            "event_kind": "passed",
            "cancel_cause": None,
            "cancelled_at": None,
            "attention_reason": None,
        }
    ]
    return before, after


def test_two_migrations_apply_their_expected_row_changes_in_order() -> None:
    before, after = _across_both_migrations([ENDED, ATTENTION])

    assert rehearsal_compare.compare(before, after, ENDED, ATTENTION) == []


@pytest.mark.parametrize(
    ("added", "named", "problem"),
    [
        (
            [ENDED, ATTENTION],
            [ATTENTION, ENDED],
            f"d1_migrations gained {ENDED}, {ATTENTION}, not {ATTENTION}, {ENDED}",
        ),
        (
            [ENDED],
            [ENDED, ATTENTION],
            f"{ATTENTION} was not applied between the snapshots",
        ),
        (
            [ENDED, ATTENTION],
            [ENDED],
            f"d1_migrations gained {ENDED}, {ATTENTION}, not {ENDED}",
        ),
    ],
    ids=["wrong order", "named but not applied", "applied but not named"],
)
def test_the_named_migrations_must_be_exactly_those_applied(
    added: list[str], named: list[str], problem: str
) -> None:
    before, after = _across_both_migrations(added)

    problems = rehearsal_compare.compare(before, after, *named)

    assert problem in problems


def test_the_command_takes_several_names_and_reports_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    paths = [tmp_path / "before.json", tmp_path / "after.json"]
    for path, snapshot in zip(paths, _across_both_migrations([ENDED, ATTENTION])):
        path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["compare.py", *map(str, paths), ENDED, ATTENTION])

    rehearsal_compare.main()

    assert f"Rehearsal passed: {ENDED}, {ATTENTION} applied" in capsys.readouterr().out
