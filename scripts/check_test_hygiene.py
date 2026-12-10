"""Fail when a test reaches into private code, imports a test module or takes a UTC day,
and when production code takes a day from UTC or the local clock.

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

Rule 9 also binds production code. `check_production` reads `src/` (Python) and
`frontend/src/` (TypeScript and JavaScript) and fails on a day taken from the UTC
clock or the machine's local clock: `datetime.now(timezone.utc).date()`,
`date.today()`, `toISOString().slice(0, 10)`, `toLocaleDateString()` without
`timeZone`, `getDate()` and the like. A deliberate exception goes in
scripts/production_day_allowlist.txt as `path::kind` (`utc-day` or `local-day`);
that file also fails on a stale entry. scripts/ is out of scope on purpose:
scripts/cloudflare_usage.py counts UTC days because Cloudflare's quota resets at
00:00 UTC.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = Path(__file__).resolve().with_name("test_hygiene_allowlist.txt")
PRODUCTION_ALLOWLIST = (
    Path(__file__).resolve().with_name("production_day_allowlist.txt")
)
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


def _is_utc_zone(zone: ast.AST | None) -> bool:
    return (isinstance(zone, ast.Attribute) and zone.attr == "utc") or (
        isinstance(zone, ast.Name) and zone.id == "UTC"
    )


def _zone_argument(node: ast.Call, position: int) -> ast.AST | None:
    zone = node.args[position] if len(node.args) > position else None
    for keyword in node.keywords:
        if keyword.arg == "tz":
            zone = keyword.value
    return zone


def _is_utc_now(node: ast.AST) -> bool:
    """A UTC instant: `datetime.now(timezone.utc)`, `datetime.now(UTC)`,
    `datetime.utcnow()`, `datetime.fromtimestamp(t, UTC)` or `x.astimezone(UTC)`."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    attr = node.func.attr
    if attr == "utcnow":
        return True
    if attr == "now":
        return _is_utc_zone(_zone_argument(node, 0))
    if attr == "fromtimestamp":
        return _is_utc_zone(_zone_argument(node, 1))
    if attr == "astimezone":
        return _is_utc_zone(_zone_argument(node, 0))
    return False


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
    # Not `self.now()`: a clock handed in is a callable named `now`.
    owner = (
        func.value.id
        if isinstance(func.value, ast.Name)
        else func.value.attr
        if isinstance(func.value, ast.Attribute)
        else ""
    )
    return func.attr in {"today", "now"} and owner in {"date", "datetime"}


def _is_local_instant_day(node: ast.Call) -> bool:
    """`.date()` on `x.astimezone()` (the machine's zone), or `date.fromtimestamp(t)`."""
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "fromtimestamp":
        return isinstance(func.value, ast.Name) and func.value.id == "date"
    return func.attr == "date" and any(
        isinstance(inner, ast.Call)
        and isinstance(inner.func, ast.Attribute)
        and inner.func.attr == "astimezone"
        and not inner.args
        and not inner.keywords
        for inner in ast.walk(func.value)
    )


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


def _utc_names(scope: ast.AST) -> set[str]:
    """Names a scope binds once, to a UTC instant: `now = datetime.now(UTC)`."""
    bound: dict[str, int] = {}
    utc: set[str] = set()
    for node in ast.walk(scope):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound[node.id] = bound.get(node.id, 0) + 1
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and _is_utc_now(node.value)
        ):
            utc.add(node.targets[0].id)
    return {name for name in utc if bound[name] == 1}


def production_python_violations(source: str) -> list[tuple[int, str]]:
    """(line, kind) for each day taken from UTC or the local clock; kind is `utc-day` or `local-day`."""
    tree = ast.parse(source)
    found: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (
            _is_local_day(node) or _is_local_instant_day(node)
        ):
            found.add((node.lineno, "local-day"))
        if isinstance(node, ast.Call) and _utc_day(node):
            found.add((node.lineno, "utc-day"))
    # A name bound once, to a UTC instant, inside one function.
    for scope in ast.walk(tree):
        if not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        names = _utc_names(scope)
        for node in ast.walk(scope):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "date"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in names
            ):
                found.add((node.lineno, "utc-day"))
    return sorted(found)


_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"(?<!:)//[^\n]*")
_UTC_DAY_JS = re.compile(
    r"\.toISOString\(\)\s*\.\s*(?:slice|substring|substr|split)\b"
    r"|\.getUTC(?:FullYear|Month|Date|Day)\s*\("
)
_LOCAL_DAY_JS = re.compile(
    r"\.(?:getFullYear|getMonth|getDate|getDay|getTimezoneOffset|toDateString)\s*\("
)
# Formatters that use the browser's zone unless given a `timeZone`.
_ZONED_JS = re.compile(r"\b(?:toLocaleDateString|DateTimeFormat)\s*\(")


def _blank_comments(source: str) -> str:
    """The source with comments blanked, line numbers kept."""

    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    return _LINE_COMMENT.sub(blank, _BLOCK_COMMENT.sub(blank, source))


def _call_arguments(text: str, open_paren: int) -> str:
    depth = 0
    for index in range(open_paren, len(text)):
        depth += {"(": 1, ")": -1}.get(text[index], 0)
        if depth == 0:
            return text[open_paren : index + 1]
    return text[open_paren:]


def production_script_violations(source: str) -> list[tuple[int, str]]:
    """(line, kind) for each day taken from UTC or the browser's clock in TypeScript or JavaScript."""
    text = _blank_comments(source)
    line_of = lambda at: text.count("\n", 0, at) + 1  # noqa: E731
    found = [(line_of(m.start()), "utc-day") for m in _UTC_DAY_JS.finditer(text)]
    found += [(line_of(m.start()), "local-day") for m in _LOCAL_DAY_JS.finditer(text)]
    for match in _ZONED_JS.finditer(text):
        if "timeZone" not in _call_arguments(text, match.end() - 1):
            found.append((line_of(match.start()), "local-day"))
    return sorted(set(found))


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


def check_production(root: Path, allowlist: Path) -> list[str]:
    """Error messages for production code that takes a day from UTC or the local clock."""
    allowed = load_allowlist(allowlist)
    seen: set[str] = set()
    errors: list[str] = []
    sources = [
        (path, production_python_violations)
        for path in sorted((root / "src").rglob("*.py"))
    ] + [
        (path, production_script_violations)
        for suffix in ("ts", "js")
        for path in sorted((root / "frontend" / "src").rglob(f"*.{suffix}"))
    ]
    for path, scan in sources:
        rel = path.relative_to(root).as_posix()
        for line, kind in scan(path.read_text(encoding="utf-8")):
            key = f"{rel}::{kind}"
            seen.add(key)
            if key in allowed:
                continue
            why = (
                "takes a day from the UTC clock"
                if kind == "utc-day"
                else "takes a day from the machine's local clock"
            )
            errors.append(
                f"{rel}:{line}: {why}; the app's day is the Taipei day "
                f"(Asia/Taipei, UTC+8), so convert to Taipei first or give the "
                f"formatter timeZone: Asia/Taipei ({STANDARDS} rule 9)"
            )
    for key in sorted(allowed - seen):
        errors.append(
            f"{allowlist.name}: stale entry {key} matches no violation; delete the line"
        )
    return errors


def main() -> int:
    errors = check(ROOT / "tests", ALLOWLIST, ROOT)
    errors += check_production(ROOT, PRODUCTION_ALLOWLIST)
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
