"""The test hygiene check that `npm run lint` and CI run, fed small synthetic test trees.

Evidence: fixture/mock. Issue #299: a test uses no private name from another
module and imports no other test module; existing violations sit in an allowlist
that can only shrink.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_test_hygiene", ROOT / "scripts" / "check_test_hygiene.py"
)
check_test_hygiene = importlib.util.module_from_spec(_spec)
sys.modules["check_test_hygiene"] = check_test_hygiene
_spec.loader.exec_module(check_test_hygiene)


def run(tmp_path: Path, source: str, allowlist: str = "") -> list[str]:
    tests = tmp_path / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "test_sample.py").write_text(source, encoding="utf-8")
    allow = tmp_path / "allowlist.txt"
    allow.write_text(allowlist, encoding="utf-8")
    return check_test_hygiene.check(tests, allow, tmp_path)


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("from next_is_you.ntuh_reader import _number\n", "_number"),
        ("def test_a(gate):\n    assert gate._hospital_reader\n", "_hospital_reader"),
        (
            "def test_a(monkeypatch, r):\n    monkeypatch.setattr(r, '_outcome', None)\n",
            "_outcome",
        ),
        (
            "def test_a(monkeypatch):\n    monkeypatch.setattr('pkg.mod._read', None)\n",
            "_read",
        ),
    ],
    ids=["import", "attribute", "monkeypatch-by-name", "monkeypatch-by-path"],
)
def test_a_private_name_from_another_module_fails(tmp_path, source, name):
    errors = run(tmp_path, source)

    assert len(errors) == 1
    assert "tests/test_sample.py" in errors[0]
    assert name in errors[0]
    assert "CODING_STANDARDS.md" in errors[0]


@pytest.mark.parametrize(
    "source",
    [
        "from test_ntuh_reader import reader\n",
        "from tests.test_ntuh_reader import reader\n",
        "import test_ntuh_reader\n",
        "from tests import test_ntuh_reader\n",
        "import tests.test_ntuh_reader as reader_tests\n",
        "from . import test_ntuh_reader\n",
        "from .test_ntuh_reader import reader\n",
    ],
)
def test_importing_another_test_module_fails(tmp_path, source):
    errors = run(tmp_path, source)

    assert len(errors) == 1
    assert "tests/test_sample.py" in errors[0]
    assert "test_ntuh_reader" in errors[0]
    assert "CODING_STANDARDS.md" in errors[0]


def test_a_function_named_test_in_a_helper_module_is_not_a_test_module(tmp_path):
    assert run(tmp_path, "from local_d1 import test_database\n") == []


def test_each_violation_cites_its_own_rule(tmp_path):
    private = run(tmp_path, "from m import _x\n")
    imported = run(tmp_path, "from test_a import b\n")

    assert private[0].endswith("(CODING_STANDARDS.md rule 1)")
    assert imported[0].endswith("(CODING_STANDARDS.md rule 4)")


@pytest.mark.parametrize(
    "expression",
    [
        "datetime.now(timezone.utc).date()",
        "(datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()",
        "datetime.now(tz=timezone.utc).date()",
        "datetime.now(UTC).date()",
        "datetime.utcnow().date()",
    ],
)
def test_a_day_taken_from_the_utc_clock_fails(tmp_path, expression):
    errors = run(tmp_path, f"def test_a():\n    day = {expression}\n")

    assert len(errors) == 1
    assert errors[0].endswith("(CODING_STANDARDS.md rule 9)")


@pytest.mark.parametrize(
    "expression",
    [
        "datetime.now(timezone.utc) + timedelta(days=1)",
        "datetime.now(timezone.utc).isoformat()",
        "(datetime.now(TAIPEI) + timedelta(days=1)).date()",
        "taipei_day(1)",
    ],
)
def test_a_utc_instant_and_a_taipei_day_pass(tmp_path, expression):
    assert run(tmp_path, f"def test_a():\n    value = {expression}\n") == []


@pytest.mark.parametrize(
    "call",
    [
        "page.clock.install()",
        "self.page.clock.install()",
        "organizer.page.clock.install(run_for=5)",
    ],
)
def test_a_page_clock_installed_at_the_real_time_fails(tmp_path, call):
    errors = run(tmp_path, f"def test_a(page):\n    {call}\n")

    assert len(errors) == 1
    assert "clock.install" in errors[0]
    assert errors[0].endswith("(CODING_STANDARDS.md rule 9)")


@pytest.mark.parametrize(
    "call",
    [
        "page.clock.install(time=NOON)",
        "page.clock.install(NOON)",
        "self.page.clock.install(time=taipei_noon())",
        "page.clock.fast_forward(60_000)",
        "installer.install()",
    ],
)
def test_a_page_clock_given_a_time_passes(tmp_path, call):
    assert run(tmp_path, f"def test_a(page):\n    {call}\n") == []


@pytest.mark.parametrize(
    "expression",
    ["date.today()", "datetime.today()", "datetime.now()"],
)
def test_a_day_taken_from_the_local_clock_fails(tmp_path, expression):
    errors = run(tmp_path, f"def test_a():\n    day = {expression}\n")

    assert len(errors) == 1
    assert "local clock" in errors[0]
    assert errors[0].endswith("(CODING_STANDARDS.md rule 9)")


def test_an_instant_with_an_explicit_zone_passes(tmp_path):
    source = "def test_a():\n    moment = datetime.now(TAIPEI)\n"

    assert run(tmp_path, source) == []


def test_dunder_names_and_a_helper_module_import_pass(tmp_path):
    source = (
        "from local_d1 import LocalD1\n"
        "def test_a(obj):\n"
        "    assert obj.__class__ and __name__\n"
    )

    assert run(tmp_path, source) == []


def test_a_module_may_use_private_names_it_defines_itself(tmp_path):
    source = (
        "class Fake:\n"
        "    def __init__(self):\n"
        "        self._calls = []\n"
        "def test_a():\n"
        "    assert Fake()._calls == []\n"
    )

    assert run(tmp_path, source) == []


def test_an_allowlisted_violation_passes(tmp_path):
    source = "from test_ntuh_reader import reader\n"

    assert run(tmp_path, source, "tests/test_sample.py::test_ntuh_reader\n") == []


def test_an_allowlist_only_covers_the_listed_name(tmp_path):
    source = "from test_ntuh_reader import reader\nfrom m import _x\n"

    errors = run(tmp_path, source, "tests/test_sample.py::test_ntuh_reader\n")

    assert len(errors) == 1
    assert "_x" in errors[0]


def test_a_stale_allowlist_entry_fails(tmp_path):
    errors = run(tmp_path, "x = 1\n", "# comment\ntests/test_sample.py::_gone\n")

    assert len(errors) == 1
    assert "stale" in errors[0]
    assert "tests/test_sample.py::_gone" in errors[0]


def test_the_repository_passes_with_its_allowlist():
    errors = check_test_hygiene.check(
        ROOT / "tests", check_test_hygiene.ALLOWLIST, ROOT
    )

    assert errors == []


# --- production code: a day is a Taipei day (CODING_STANDARDS.md rule 9) -----


def run_production(tmp_path: Path, files: dict[str, str]) -> list[str]:
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    return check_test_hygiene.check_production(tmp_path)


@pytest.mark.parametrize(
    "expression",
    [
        "datetime.now(timezone.utc).date()",
        "datetime.now(tz=UTC).date()",
        "(datetime.now(timezone.utc) + timedelta(days=1)).date()",
        "datetime.utcnow().date()",
        "datetime.fromtimestamp(1.5, timezone.utc).date()",
        "moment.astimezone(timezone.utc).date()",
        "moment.astimezone().date()",
        "date.fromtimestamp(1.5)",
        "date.today()",
        "datetime.today()",
        "datetime.now()",
        "moment.date()",
        "(moment + timedelta(days=1)).date()",
        "moment.replace(hour=0).date()",
        "datetime.fromtimestamp(1.5).date()",
        "datetime.now(timezone.utc).isoformat()[:10]",
        "datetime.now(timezone.utc).isoformat()[0:10]",
        "datetime.now(timezone.utc).strftime('%Y-%m-%d')",
        "datetime.fromtimestamp(1.5).strftime('%m/%d')",
        "datetime.fromtimestamp(1.5).isoformat()[:10]",
        "datetime.now(timezone.utc).astimezone(other_zone).date()",
    ],
)
def test_production_python_that_takes_a_day_from_utc_or_the_local_clock_fails(
    tmp_path, expression
):
    errors = run_production(
        tmp_path,
        {"src/next_is_you/clock.py": f"def f(moment):\n    return {expression}\n"},
    )

    assert len(errors) == 1
    assert errors[0].startswith("src/next_is_you/clock.py:2:")
    assert errors[0].endswith("(CODING_STANDARDS.md rule 9)")


def test_production_python_that_takes_a_day_from_a_name_bound_to_a_utc_instant_fails(
    tmp_path,
):
    source = "def f():\n    now = datetime.now(timezone.utc)\n    return now.date()\n"

    errors = run_production(tmp_path, {"src/mod.py": source})

    assert len(errors) == 1


@pytest.mark.parametrize(
    "body",
    [
        # Rebinding a parameter from itself does not convert it.
        "moment = moment or datetime.now(UTC)\n    return moment.date()",
        "moment = moment if moment else clock()\n    return moment.date()",
        "moment = moment.replace(microsecond=0)\n    return moment.date()",
        "moment = moment + timedelta(days=1)\n    return moment.date()",
        # A name that holds an instant, however it is assigned.
        "n: datetime = datetime.now(UTC)\n    return n.date()",
        "n = datetime.fromtimestamp(1.5)\n    return n.date()",
        "n = datetime.fromtimestamp(1.5)\n    return n.strftime('%Y-%m-%d')",
    ],
)
def test_production_python_that_takes_a_day_from_an_assigned_name_fails(tmp_path, body):
    source = f"def f(moment=None):\n    {body}\n"

    errors = run_production(tmp_path, {"src/mod.py": source})

    assert len(errors) == 1
    assert errors[0].startswith("src/mod.py:3:")


@pytest.mark.parametrize(
    "source",
    [
        # An instant may be UTC; only a day taken from it is not.
        "def f():\n    return datetime.now(timezone.utc)\n",
        "def f():\n    return datetime.now(timezone.utc).isoformat()\n",
        "def f(t):\n    return t.astimezone(TAIPEI).date()\n",
        "def f():\n    return datetime.now(timezone.utc).astimezone(TAIPEI).date()\n",
        "def f(t):\n    return datetime.fromtimestamp(t, timezone.utc).astimezone(TAIPEI).date()\n",
        "def f(t):\n    return datetime.fromtimestamp(t).astimezone(taipei_time.TAIPEI).date()\n",
        "def f():\n    return datetime.now(UTC).astimezone(tz=ZoneInfo('Asia/Taipei')).date()\n",
        "def f():\n    return (datetime.now(UTC).astimezone(TAIPEI) + timedelta(days=1)).date()\n",
        "def f():\n    return datetime.now(UTC).astimezone(TAIPEI).isoformat()[:10]\n",
        "def f():\n    return datetime.now(UTC).astimezone(TAIPEI).strftime('%Y-%m-%d')\n",
        # A time of day or a whole instant is not a day.
        "def f():\n    return datetime.now(UTC).strftime('%H:%M:%S')\n",
        "def f():\n    return datetime.now(UTC).isoformat()[:19]\n",
        # A `date` handed in has no zone to get wrong when it is formatted.
        "def f(day):\n    return day.isoformat()[:10], day.strftime('%m/%d')\n",
        "def f():\n    return datetime.now(TAIPEI).date()\n",
        "def f(text):\n    return datetime.fromisoformat(text).date()\n",
        # A name rebound to Taipei time before the day is read.
        "def f():\n    now = datetime.now(timezone.utc)\n    now = now.astimezone(TAIPEI)\n    return now.date()\n",
        # A parameter converted before the day is read.
        "def f(now):\n    now = now.astimezone(TAIPEI)\n    return now.date()\n",
    ],
)
def test_production_python_that_keeps_a_utc_instant_or_a_taipei_day_passes(
    tmp_path, source
):
    assert run_production(tmp_path, {"src/mod.py": source}) == []


@pytest.mark.parametrize(
    "line",
    [
        "const f = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC' });",
        'const day = when.toLocaleDateString("en-CA", { timeZone: "Etc/UTC" });',
        "const day = new Date().toISOString().slice(0, 10);",
        "const day = when.toISOString().split('T')[0];",
        "const day = new Date().toLocaleDateString();",
        "const day = new Date().toLocaleDateString('en-CA');",
        "const day = new Date().toDateString();",
        "const f = new Intl.DateTimeFormat('en-CA', { year: 'numeric' });",
        "const y = new Date().getFullYear();",
        "const d = when.getDate();",
        "const d = when.getUTCDate();",
        "const d = when.getDay();",
        "const d = when.getTimezoneOffset();",
    ],
)
@pytest.mark.parametrize("path", ["frontend/src/main.ts", "frontend/src/x.js"])
def test_production_frontend_that_takes_a_day_from_utc_or_the_local_clock_fails(
    tmp_path, line, path
):
    errors = run_production(tmp_path, {path: f"{line}\n"})

    assert len(errors) == 1
    assert errors[0].startswith(f"{path}:1:")
    assert errors[0].endswith("(CODING_STANDARDS.md rule 9)")


@pytest.mark.parametrize(
    "source",
    [
        "const f = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Taipei' });\n",
        "const f = new Intl.DateTimeFormat('zh-TW', {\n  timeZone: 'Asia/Taipei',\n  year: 'numeric',\n});\n",
        "const day = when.toLocaleDateString('en-CA', { timeZone: 'Asia/Taipei' });\n",
        "const at = new Date(value).toISOString();\n",
        "const n = (1234.5).toLocaleString();\n",
        "// a comment may say toISOString().slice(0, 10) and date.today()\n",
        "/* new Date().getDate() */ const x = 1;\n",
    ],
)
def test_production_frontend_with_a_taipei_zone_or_an_instant_passes(tmp_path, source):
    assert run_production(tmp_path, {"frontend/src/main.ts": source}) == []


def test_production_code_outside_src_is_not_checked(tmp_path):
    source = "def f():\n    return date.today()\n"

    assert run_production(tmp_path, {"scripts/cloudflare_usage.py": source}) == []


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (
            "src/mod.py",
            "def f():\n    return date.today()  # rule9-allow: local-day - why\n",
        ),
        (
            "frontend/src/main.ts",
            "const d = when.getDate(); // rule9-allow: local-day - why\n",
        ),
    ],
)
def test_an_allowed_production_line_passes(tmp_path, path, source):
    assert run_production(tmp_path, {path: source}) == []


def test_an_allowed_line_silences_only_itself(tmp_path):
    source = (
        "def f():\n"
        "    a = date.today()  # rule9-allow: local-day - why\n"
        "    b = date.today()\n"
    )

    errors = run_production(tmp_path, {"src/mod.py": source})

    assert len(errors) == 1
    assert errors[0].startswith("src/mod.py:3:")


@pytest.mark.parametrize(
    "line",
    [
        "x = 1  # rule9-allow: local-day - why",
        # The marker names one kind; another kind on the line still fails.
        "x = date.today()  # rule9-allow: utc-day - why",
    ],
)
def test_a_marker_that_allows_nothing_on_its_line_fails_as_stale(tmp_path, line):
    errors = run_production(tmp_path, {"src/mod.py": f"{line}\n"})

    assert any("stale" in error and "src/mod.py:1:" in error for error in errors)


def test_the_production_code_passes():
    assert check_test_hygiene.check_production(ROOT) == []


def test_a_clock_handed_in_and_called_now_is_not_the_local_clock(tmp_path):
    source = "def f(self):\n    return self.now()\n"

    assert run_production(tmp_path, {"src/mod.py": source}) == []


def test_a_sql_read_in_a_test_fails_and_names_its_function(tmp_path):
    source = "def visit(db):\n    return db.all('SELECT state FROM visits')\n"

    errors = run(tmp_path, source)

    assert len(errors) == 1
    assert "tests/test_sample.py:2" in errors[0]
    assert "rule 1" in errors[0]
    assert run(tmp_path, source, "tests/test_sample.py::sql-in-visit\n") == []


def test_an_f_string_query_fails_once(tmp_path):
    source = "def count(db, t):\n    db.all(f'SELECT COUNT(*) FROM {t}')\n"

    assert len(run(tmp_path, source)) == 1


def test_a_write_or_a_fault_injecting_trigger_is_not_a_read(tmp_path):
    source = (
        "A = 'UPDATE visits SET state = 1'\n"
        "B = 'CREATE TRIGGER t BEFORE UPDATE ON v BEGIN SELECT RAISE(ABORT, 1); END'\n"
    )

    assert run(tmp_path, source) == []


def test_a_sql_entry_that_matches_nothing_is_stale(tmp_path):
    errors = run(tmp_path, "A = 1\n", "tests/test_sample.py::sql-in-visit\n")

    assert len(errors) == 1
    assert "stale entry" in errors[0]


def run_bdd(tmp_path: Path, path: str, source: str) -> list[str]:
    target = tmp_path / "tests" / "bdd" / path
    target.parent.mkdir(parents=True)
    target.write_text(source, encoding="utf-8")
    return check_test_hygiene.check(
        tmp_path / "tests", tmp_path / "allowlist.txt", tmp_path
    )


def test_a_sql_read_in_a_behave_step_fails_and_in_its_support_passes(tmp_path):
    source = "def visit(db):\n    return db.all('SELECT state FROM visits')\n"

    errors = run_bdd(tmp_path / "a", "backend/features/steps/visit.py", source)

    assert len(errors) == 1
    assert "steps/visit.py:2" in errors[0]
    assert run_bdd(tmp_path / "b", "backend/features/support/w.py", source) == []


@pytest.mark.parametrize(
    "line",
    [
        "const day = new Date().toISOString().slice(0, 10);",
        "const day = new Date().getDate();",
        'const day = new Intl.DateTimeFormat("en-CA").format(now);',
        "await page.clock.install();",
    ],
)
def test_a_typescript_test_that_takes_no_taipei_day_fails(tmp_path, line):
    errors = run_bdd(tmp_path, "frontend/features/steps/a.ts", f"\n{line}\n")

    assert len(errors) == 1
    assert "steps/a.ts:2" in errors[0]
    assert "rule 9" in errors[0]


def test_a_typescript_test_on_taipei_time_passes(tmp_path):
    source = (
        'new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei" }).format(now);\n'
        'await page.clock.install({ time: new Date("2026-09-27T12:00:00+08:00") });\n'
    )

    assert run_bdd(tmp_path, "frontend/features/steps/a.ts", source) == []


def test_generated_specs_are_not_checked(tmp_path):
    source = "await page.clock.install();\n"

    assert run_bdd(tmp_path, "frontend/.features-gen/a.spec.ts", source) == []
