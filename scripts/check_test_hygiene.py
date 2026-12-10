"""Fail when a test reaches into private code, imports a test module or takes a UTC day.

CODING_STANDARDS.md rule 1 (assert through the public interface), rule 4 (one
shared fake per edge) and rule 9 (take every day from Taipei time) have a
mechanical part. A test module under tests/ must:

1. use no single-underscore name from another module: no `from m import _x`,
   no `obj._x` on something the module did not define, no
   `monkeypatch.setattr(target, "_x", ...)`. Dunder names are exempt.
2. import nothing from a module named `test_*`. Shared helpers live in helper
   modules such as tests/local_d1.py or tests/conftest.py.
3. take no day from a UTC clock: `datetime.now(timezone.utc)...date()` is rule 9.
   Every supported hospital is in Taiwan, so a day is a Taipei day
   (`taipei_time.taipei_day`). A UTC instant is fine; only a day taken from it is not.
4. read no day from the machine's local clock (`date.today()`, `datetime.today()`,
   `datetime.now()` with no zone): CI runs in UTC, so it is one day behind Taipei
   from 00:00 to 08:00. Rule 9.
5. install no browser page clock at the real time: `page.clock.install()` needs
   `time=`. Each fast-forward moves a page started minutes before Taipei midnight
   into the next day, and the page's own "today" changes under the test. Rule 9.

scripts/test_hygiene_allowlist.txt records each violation that predates this
check, one `path::name` per line. A violation missing from the list fails, and so
does a list entry that matches nothing, so the list can only shrink.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = Path(__file__).resolve().with_name("test_hygiene_allowlist.txt")
STANDARDS = "CODING_STANDARDS.md"

# Calls that name an attribute by string: getattr(obj, "_x"), monkeypatch.setattr(obj, "_x", v).
_BY_NAME = {"getattr", "setattr", "hasattr", "delattr"}
_SELF_NAMES = {"self", "cls"}


def _is_private(name: str) -> bool:
    return (
        name.startswith("_")
        and name != "_"
        and not (name.startswith("__") and name.endswith("__"))
    )


def _defined_here(tree: ast.AST) -> set[str]:
    """Private attribute names the module itself defines on its own classes."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(
                    item, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
                ):
                    names.add(item.name)
                elif isinstance(item, ast.Assign):
                    names.update(t.id for t in item.targets if isinstance(t, ast.Name))
                elif isinstance(item, ast.AnnAssign) and isinstance(
                    item.target, ast.Name
                ):
                    names.add(item.target.id)
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
            and node.value.id in _SELF_NAMES
        ):
            names.add(node.attr)
    return names


def _string_target_name(call: ast.Call) -> str | None:
    """The private name a by-string call reaches for, if any."""
    func = call.func
    called = (
        func.id
        if isinstance(func, ast.Name)
        else func.attr
        if isinstance(func, ast.Attribute)
        else ""
    )
    if called not in _BY_NAME:
        return None
    args = call.args
    if (
        len(args) >= 2
        and isinstance(args[1], ast.Constant)
        and isinstance(args[1].value, str)
    ):
        return args[1].value
    # monkeypatch.setattr("pkg.mod._x", value)
    if called in {"setattr", "delattr"} and args and isinstance(args[0], ast.Constant):
        if isinstance(args[0].value, str) and "." in args[0].value:
            return args[0].value.rsplit(".", 1)[1]
    return None


def _is_utc_now(node: ast.AST) -> bool:
    """`datetime.now(timezone.utc)`, `datetime.now(UTC)` or `datetime.utcnow()`."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    if node.func.attr == "utcnow":
        return True
    if node.func.attr != "now":
        return False
    zone = node.args[0] if node.args else None
    for keyword in node.keywords:
        if keyword.arg == "tz":
            zone = keyword.value
    return (isinstance(zone, ast.Attribute) and zone.attr == "utc") or (
        isinstance(zone, ast.Name) and zone.id == "UTC"
    )


def _utc_day(node: ast.Call) -> bool:
    """A `.date()` call on an expression built from the UTC clock."""
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "date"
        and any(_is_utc_now(inner) for inner in ast.walk(func.value))
    )


def _is_local_day(node: ast.Call) -> bool:
    """`date.today()`, `datetime.today()` or `datetime.now()` with no zone."""
    func = node.func
    if not isinstance(func, ast.Attribute) or node.args or node.keywords:
        return False
    return func.attr in {"today", "now"}


def _is_real_time_page_clock(node: ast.Call) -> bool:
    """`<page>.clock.install()` given no time."""
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "install"
        and isinstance(func.value, ast.Attribute)
        and func.value.attr == "clock"
        and not node.args
        and not any(keyword.arg == "time" for keyword in node.keywords)
    )


def violations_in(source: str) -> list[tuple[int, str, str]]:
    """(line, name, kind) for each rule 1, rule 4 or rule 9 violation in one module."""
    tree = ast.parse(source)
    own = _defined_here(tree)
    found: list[tuple[int, str, str]] = []

    def private(line: int, name: str) -> None:
        if _is_private(name):
            found.append((line, name, "private"))

    def test_module(line: int, dotted: str) -> None:
        last = dotted.rsplit(".", 1)[-1]
        if last.startswith("test_"):
            found.append((line, last, "test-import"))

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module:
                test_module(node.lineno, node.module)
            for alias in node.names:
                private(node.lineno, alias.name)
                # `from tests import test_x` names a module; `from helpers import
                # test_helper` names a function and is not a test-module import.
                package = (node.module or "").rsplit(".", 1)[-1]
                if alias.name.startswith("test_") and package in {"", "tests"}:
                    found.append((node.lineno, alias.name, "test-import"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                test_module(node.lineno, alias.name)
        elif isinstance(node, ast.Attribute):
            from_self = (
                isinstance(node.value, ast.Name) and node.value.id in _SELF_NAMES
            )
            if not from_self and node.attr not in own:
                private(node.lineno, node.attr)
        elif isinstance(node, ast.Call):
            if _utc_day(node):
                found.append((node.lineno, "date", "utc-day"))
            if _is_local_day(node):
                found.append((node.lineno, node.func.attr, "local-day"))
            if _is_real_time_page_clock(node):
                found.append((node.lineno, "clock.install", "page-clock"))
            name = _string_target_name(node)
            if name is not None and name not in own:
                private(node.lineno, name)
    return found


def load_allowlist(path: Path) -> set[str]:
    if not path.exists():
        return set()
    entries = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            entries.add(line)
    return entries


def check(tests_dir: Path, allowlist: Path, root: Path) -> list[str]:
    """Error messages; empty when every violation is allowlisted and no entry is stale."""
    allowed = load_allowlist(allowlist)
    seen: set[str] = set()
    errors: list[str] = []
    for path in sorted(tests_dir.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        for line, name, kind in violations_in(path.read_text(encoding="utf-8")):
            key = f"{rel}::{name}"
            seen.add(key)
            if key in allowed:
                continue
            if kind == "test-import":
                why = f"imports from the test module {name}; move the shared helper to a helper module"
                rule = "rule 4"
            elif kind == "local-day":
                why = f".{name}() reads the machine's local clock; use taipei_time.taipei_day, or give datetime.now() a zone"
                rule = "rule 9"
            elif kind == "page-clock":
                why = "clock.install() starts the page clock at the real time; pass time= so a run near Taipei midnight cannot cross a day"
                rule = "rule 9"
            elif kind == "utc-day":
                why = "takes a day from the UTC clock; use taipei_time.taipei_day, since every hospital is in Taiwan"
                rule = "rule 9"
            else:
                why = (
                    f"uses the private name {name}; assert through the public interface"
                )
                rule = "rule 1"
            errors.append(f"{rel}:{line}: {why} ({STANDARDS} {rule})")
    for key in sorted(allowed - seen):
        errors.append(
            f"{allowlist.name}: stale entry {key} matches no violation; delete the line"
        )
    return errors


def main() -> int:
    errors = check(ROOT / "tests", ALLOWLIST, ROOT)
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(
            f"{len(errors)} test hygiene problem(s). See {STANDARDS}.", file=sys.stderr
        )
        return 1
    print("Test hygiene check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
