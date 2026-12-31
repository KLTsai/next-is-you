"""Fail when a test reaches into private code, queries storage, imports a test module or
takes a UTC day, and when production code takes a day from UTC or the local clock.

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

6. as a `test_*.py` module or a behave step module, hold no SQL `SELECT`: read
   state back through the interface a caller uses. Rule 1. Shared fakes in helper
   modules may query. The allowlist names the enclosing function,
   `path::sql-in-<function>`.

A TypeScript test under tests/ is held to 3, 4 and 5. It has no allowlist.

scripts/test_hygiene_allowlist.txt records each violation that predates this
check, one `path::name` per line. A violation missing from the list fails, and so
does a list entry that matches nothing, so the list can only shrink.

Rule 9 also binds production code. `check_production` reads `src/` (Python) and
`frontend/src/` (TypeScript and JavaScript) and fails on a day taken from the UTC
clock or the machine's local clock: `datetime.now(timezone.utc).date()`,
`date.today()`, `toISOString().slice(0, 10)`, `toLocaleDateString()` without
`timeZone`, `getDate()` and the like. A UTC instant converted with
`.astimezone(TAIPEI)` is a Taipei day. A deliberate exception is a comment on the
reported line itself, `rule9-allow: utc-day` (or `local-day`) with the reason; it
allows that line only, and one that matches nothing fails. scripts/ is out of scope on purpose:
scripts/cloudflare_usage.py counts UTC days because Cloudflare's quota resets at
00:00 UTC.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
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


# Anchored, so a fault-injection trigger or prose naming a SELECT passes.
_SQL_READ = re.compile(r"\A\s*(?:SELECT|WITH)\b.*?\bFROM\b", re.DOTALL)


def sql_reads_in(source: str) -> list[tuple[int, str, str]]:
    """(line, name, "sql") for each SQL query a test module writes (rule 1)."""
    found: list[tuple[int, str, str]] = []

    def walk(node: ast.AST, function: str) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            function = node.name
        # An f-string is one query: judge it by the text it starts with.
        if isinstance(node, ast.JoinedStr):
            node_value = "".join(
                part.value if isinstance(part, ast.Constant) else "?"
                for part in node.values
            )
        else:
            node_value = node.value if isinstance(node, ast.Constant) else None
        if isinstance(node_value, str) and _SQL_READ.match(node_value):
            found.append((node.lineno, f"sql-in-{function}", "sql"))
        if not isinstance(node, ast.JoinedStr):
            for child in ast.iter_child_nodes(node):
                walk(child, function)

    walk(ast.parse(source), "module")
    return found


def _is_taipei_zone(zone: ast.AST | None) -> bool:
    """`TAIPEI`, `<module>.TAIPEI` or `ZoneInfo("Asia/Taipei")`."""
    if isinstance(zone, ast.Name):
        return zone.id == "TAIPEI"
    if isinstance(zone, ast.Attribute):
        return zone.attr == "TAIPEI"
    return (
        isinstance(zone, ast.Call)
        and bool(zone.args)
        and isinstance(zone.args[0], ast.Constant)
        and zone.args[0].value == "Asia/Taipei"
    )


def _unconverted(node: ast.AST) -> Iterator[ast.AST]:
    """`ast.walk`, not entering anything already converted to Taipei time."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "astimezone"
        and _is_taipei_zone(_zone_argument(node, 0))
    ):
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from _unconverted(child)


def _is_local_instant(node: ast.AST) -> bool:
    """An instant in the machine's zone: `x.astimezone()` or `datetime.fromtimestamp(t)`."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    if node.func.attr == "astimezone":
        return not node.args and not node.keywords
    owner = node.func.value
    return (
        node.func.attr == "fromtimestamp"
        and isinstance(owner, ast.Name)
        and owner.id == "datetime"
        and _zone_argument(node, 1) is None
    )


# A strftime directive that writes some part of a date.
_DATE_DIRECTIVE = re.compile(r"%[-#]?[aAbBcdDeFGhjmuUVwWxyY]")


def _method_receiver(node: ast.AST, method: str) -> ast.expr | None:
    """`x` in the call `x.<method>(...)`."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == method
    ):
        return node.func.value
    return None


def _formatted_day_receiver(node: ast.AST) -> ast.expr | None:
    """`x` in `x.strftime("%Y-%m-%d")` or `x.isoformat()[:10]`."""
    if isinstance(node, ast.Call):
        fmt = node.args[0] if node.args else None
        if (
            isinstance(fmt, ast.Constant)
            and isinstance(fmt.value, str)
            and _DATE_DIRECTIVE.search(fmt.value)
        ):
            return _method_receiver(node, "strftime")
        return None
    if (
        isinstance(node, ast.Subscript)
        and isinstance(node.slice, ast.Slice)
        and isinstance(node.slice.upper, ast.Constant)
        and node.slice.upper.value == 10
    ):
        return _method_receiver(node.value, "isoformat")
    return None


def _root_names(node: ast.AST) -> Iterator[str]:
    """The names an instant may come from: `x`, `x + delta`, `x.replace(...)`,
    `x or y` and `x if c else y`."""
    if isinstance(node, ast.Name):
        yield node.id
        return
    if isinstance(node, ast.BinOp):
        parts = [node.left, node.right]
    elif isinstance(node, ast.BoolOp):
        parts = node.values
    elif isinstance(node, ast.IfExp):
        parts = [node.body, node.orelse]
    else:
        receiver = _method_receiver(node, "replace")
        parts = [] if receiver is None else [receiver]
    for part in parts:
        yield from _root_names(part)


def _scope_names(
    scope: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[set[str], set[str], set[str]]:
    """(names bound once to a UTC instant, names bound once to a local instant,
    parameters never assigned a value that is not built from themselves)."""
    bound: dict[str, int] = {}
    utc: set[str] = set()
    local: set[str] = set()
    converted: set[str] = set()
    for node in ast.walk(scope):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound[node.id] = bound.get(node.id, 0) + 1
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if not isinstance(target, ast.Name):
            continue
        if _is_utc_now(value):
            utc.add(target.id)
        if _is_local_instant(value):
            local.add(target.id)
        if target.id not in _root_names(value):
            converted.add(target.id)
    args = scope.args
    parameters = {
        arg.arg
        for arg in (
            *args.posonlyargs,
            *args.args,
            *args.kwonlyargs,
            args.vararg,
            args.kwarg,
        )
        if arg is not None
    }
    once = {name for name, times in bound.items() if times == 1}
    return utc & once, local & once, parameters - converted


def _is_date_fromtimestamp(node: ast.Call) -> bool:
    """`date.fromtimestamp(t)`: the day in the machine's zone."""
    owner = _method_receiver(node, "fromtimestamp")
    return isinstance(owner, ast.Name) and owner.id == "date"


def production_python_violations(source: str) -> list[tuple[int, str]]:
    """(line, kind) for each day taken from UTC or the local clock; kind is `utc-day` or `local-day`."""
    tree = ast.parse(source)
    found: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (
            _is_local_day(node) or _is_date_fromtimestamp(node)
        ):
            found.add((node.lineno, "local-day"))
        receiver = _method_receiver(node, "date") or _formatted_day_receiver(node)
        if receiver is None:
            continue
        for inner in _unconverted(receiver):
            if _is_utc_now(inner):
                found.add((node.lineno, "utc-day"))
            if _is_local_instant(inner):
                found.add((node.lineno, "local-day"))
    # A name that holds an instant inside one function.
    for scope in ast.walk(tree):
        if not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        utc, local, parameters = _scope_names(scope)
        for node in ast.walk(scope):
            date_of = _method_receiver(node, "date")
            formatted = _formatted_day_receiver(node)
            # A parameter's zone is unknown, so `.date()` on it needs converting.
            # Formatting one does not count: it may be a `date`.
            for receiver, names, kind in (
                (date_of, utc | parameters, "utc-day"),
                (formatted, utc, "utc-day"),
                (date_of or formatted, local, "local-day"),
            ):
                if receiver is not None and names.intersection(_root_names(receiver)):
                    found.add((node.lineno, kind))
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
_UTC_ZONE_JS = re.compile(
    r"""\btimeZone\s*:\s*["'`](?:Etc/)?(?:UTC|GMT)["'`]""", re.IGNORECASE
)
# A production line that takes such a day on purpose says so in its own comment.
_ALLOWED_LINE = re.compile(r"(?:#|//|/\*)\s*rule9-allow:\s*(utc-day|local-day)\b")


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
        arguments = _call_arguments(text, match.end() - 1)
        if "timeZone" not in arguments:
            found.append((line_of(match.start()), "local-day"))
        elif _UTC_ZONE_JS.search(arguments):
            found.append((line_of(match.start()), "utc-day"))
    return sorted(set(found))


_PAGE_CLOCK_JS = re.compile(r"\bclock\s*\.\s*install\s*\(")


def script_test_violations(source: str) -> list[tuple[int, str]]:
    """(line, kind) for each rule 9 violation in a TypeScript test."""
    text = _blank_comments(source)
    found = production_script_violations(source)
    for match in _PAGE_CLOCK_JS.finditer(text):
        if not re.search(r"\btime\b", _call_arguments(text, match.end() - 1)):
            found.append((text.count("\n", 0, match.start()) + 1, "page-clock"))
    return sorted(found)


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
        source = path.read_text(encoding="utf-8")
        found = violations_in(source)
        if path.name.startswith("test_") or "steps" in path.relative_to(root).parts:
            found += sql_reads_in(source)
        for line, name, kind in found:
            key = f"{rel}::{name}"
            seen.add(key)
            if key in allowed:
                continue
            if kind == "test-import":
                why = f"imports from the test module {name}; move the shared helper to a helper module"
                rule = "rule 4"
            elif kind == "sql":
                why = "queries storage with SQL; read state back through the public interface"
                rule = "rule 1"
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
    for path in sorted(tests_dir.rglob("*.ts")):
        rel = path.relative_to(root).as_posix()
        # playwright-bdd writes its generated specs there.
        if ".features-gen" in path.parts:
            continue
        for line, kind in script_test_violations(path.read_text(encoding="utf-8")):
            why = {
                "utc-day": "takes a day from the UTC clock",
                "local-day": "takes a day from the machine's local clock",
                "page-clock": "clock.install() starts the page clock at the real time; pass time:",
            }[kind]
            errors.append(
                f"{rel}:{line}: {why}; a day in a test is a Taipei day "
                f"(Asia/Taipei) ({STANDARDS} rule 9)"
            )
    for key in sorted(allowed - seen):
        errors.append(
            f"{allowlist.name}: stale entry {key} matches no violation; delete the line"
        )
    return errors


def check_production(root: Path) -> list[str]:
    """Error messages for production code that takes a day from UTC or the local clock."""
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
        source = path.read_text(encoding="utf-8")
        found = set(scan(source))
        allowed = {
            (line, kind)
            for line, text in enumerate(source.split("\n"), 1)
            for kind in _ALLOWED_LINE.findall(text)
        }
        for line, kind in sorted(found - allowed):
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
        for line, kind in sorted(allowed - found):
            errors.append(
                f"{rel}:{line}: stale rule9-allow: {kind} matches no violation "
                f"on this line; delete the comment"
            )
    return errors


def main() -> int:
    errors = check(ROOT / "tests", ALLOWLIST, ROOT)
    errors += check_production(ROOT)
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
