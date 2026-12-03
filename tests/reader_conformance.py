"""Find every hand-written hospital reader double and every real reader, so one test can hold them to their Protocols.

A class under `tests/` stands in for a Protocol when it defines one of that
Protocol's methods: `observe` or `observe_for_start` for `HospitalReader`,
`list_clinics` or `match_clinic` for `ScheduleReader`. The scan finds such classes by
reading the test sources, so a new double is checked without anyone listing it,
and a double nested inside a test function is found like any other.

A double that implements only part of a Protocol on purpose, because the one test
that uses it never reaches the rest, is listed once in `PARTIAL_DOUBLES` with the
reason. That list is the only place a double is registered (CODING_STANDARDS rule 4).
A class that inherits from another class is not scanned: its base is checked, and a
subclass that overrides a method still has to be named in `PARTIAL_DOUBLES` or
satisfy the Protocol itself.
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass
from pathlib import Path

from next_is_you.domain import HospitalReader, ScheduleReader

TESTS = Path(__file__).resolve().parent
PROTOCOLS: tuple[type, ...] = (HospitalReader, ScheduleReader)

# "path under tests/::Class" -> why it declares only part of the Protocol.
PARTIAL_DOUBLES: dict[str, str] = {
    "test_current_number_only.py::Matcher": "the preflight sweep only calls match_clinic",
    "test_preflight_sweep.py::FakeRosterReader": "the preflight sweep only calls match_clinic",
    "test_d1_query_budget.py::ScriptedReader": "the scheduler reads through observe alone",
}


@dataclass(frozen=True)
class Signature:
    """A method's parameter names and kinds, without `self`."""

    is_async: bool
    parameters: tuple[tuple[str, str], ...]


def protocol_methods(protocol: type) -> dict[str, Signature]:
    """The coroutine methods a Protocol declares, with their signatures."""
    methods: dict[str, Signature] = {}
    for name, member in vars(protocol).items():
        if name.startswith("_") or not inspect.isfunction(member):
            continue
        parameters = tuple(
            (parameter.name, parameter.kind.name)
            for parameter in list(inspect.signature(member).parameters.values())[1:]
        )
        methods[name] = Signature(inspect.iscoroutinefunction(member), parameters)
    return methods


def signature_of(function: object) -> Signature:
    """The same description for a method on a real class."""
    parameters = tuple(
        (parameter.name, parameter.kind.name)
        for parameter in list(inspect.signature(function).parameters.values())[1:]
    )
    return Signature(inspect.iscoroutinefunction(function), parameters)


def _ast_signature(node: ast.AsyncFunctionDef | ast.FunctionDef) -> Signature:
    arguments = node.args
    parameters: list[tuple[str, str]] = []
    parameters += [(a.arg, "POSITIONAL_ONLY") for a in arguments.posonlyargs]
    parameters += [(a.arg, "POSITIONAL_OR_KEYWORD") for a in arguments.args]
    if arguments.vararg:
        parameters.append((arguments.vararg.arg, "VAR_POSITIONAL"))
    parameters += [(a.arg, "KEYWORD_ONLY") for a in arguments.kwonlyargs]
    if arguments.kwarg:
        parameters.append((arguments.kwarg.arg, "VAR_KEYWORD"))
    return Signature(isinstance(node, ast.AsyncFunctionDef), tuple(parameters[1:]))


@dataclass(frozen=True)
class Double:
    """A test class that stands in for a reader Protocol."""

    key: str
    methods: dict[str, Signature]


def find_doubles(root: Path = TESTS) -> list[Double]:
    """Every class under `root` that defines a Protocol method and inherits nothing."""
    declared = {name for protocol in PROTOCOLS for name in protocol_methods(protocol)}
    found: list[Double] = []
    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.bases:
                continue
            methods = {
                item.name: _ast_signature(item)
                for item in node.body
                if isinstance(item, ast.AsyncFunctionDef | ast.FunctionDef)
            }
            if declared & methods.keys():
                found.append(Double(f"{path.name}::{node.name}", methods))
    return found


def mismatches(name: str, methods: dict[str, Signature], protocol: type) -> list[str]:
    """What `name` lacks or gets wrong against `protocol`, one sentence each."""
    problems = []
    for method, wanted in protocol_methods(protocol).items():
        have = methods.get(method)
        if have is None:
            problems.append(f"{name} is missing {protocol.__name__}.{method}")
        elif not have.is_async:
            problems.append(f"{name}.{method} must be `async def`")
        elif have.parameters != wanted.parameters:
            problems.append(
                f"{name}.{method} takes {have.parameters}, "
                f"{protocol.__name__} declares {wanted.parameters}"
            )
    return problems


def protocols_for(methods: dict[str, Signature] | set[str]) -> list[type]:
    """The Protocols a class with these methods claims to stand in for."""
    return [
        protocol
        for protocol in PROTOCOLS
        if set(protocol_methods(protocol)) & set(methods)
    ]
