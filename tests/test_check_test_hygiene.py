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
