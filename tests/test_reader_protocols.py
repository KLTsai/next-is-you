"""Every reader adapter and test double keeps up with the Protocol it stands in for (#348).

A Protocol that gains a method must fail here, in the fast suite, and not in a
browser run. Argument and return types are out of scope: names, async-ness and
parameter names and kinds only.
"""

from __future__ import annotations

import pytest
from reader_conformance import (
    PARTIAL_DOUBLES,
    find_doubles,
    mismatches,
    protocols_for,
    signature_of,
)

from next_is_you.domain import HospitalReader, ScheduleReader
from next_is_you.hospital_registry import HOSPITAL_REGISTRY, RegistryHospitalReader
from next_is_you.local_test_runtime import LocalTestHospitalReader
from next_is_you.ntuh_reader import NtuhProgressReader
from next_is_you.schedule_check import SteppedPicker, SteppedRecheck, SteppedStart
from next_is_you.schedule_reader_client import ReaderWorkerSchedule


def _methods_of(reader_type: type):
    return {
        name: signature_of(getattr(reader_type, name))
        for name in dir(reader_type)
        if not name.startswith("_") and callable(getattr(reader_type, name))
    }


REAL_READERS = {
    "NtuhProgressReader": NtuhProgressReader,
    "RegistryHospitalReader": RegistryHospitalReader,
    "LocalTestHospitalReader": LocalTestHospitalReader,
} | {
    f"registry[{hospital}].reader_type": entry.reader_type
    for hospital, entry in HOSPITAL_REGISTRY.items()
    if entry.reader_type is not None
}


def test_every_real_reader_has_what_the_protocols_declare() -> None:
    problems = []
    for name, reader_type in REAL_READERS.items():
        methods = _methods_of(reader_type)
        problems += mismatches(name, methods, HospitalReader)
        # A reader that offers a clinic schedule offers all of it. The registry hands
        # out schedule readers through `schedule_reader`, and the local test
        # reader only offers `list_clinics`, so the gate falls back to manual entry.
        if name != "LocalTestHospitalReader" and (
            {"list_clinics", "match_clinic"} & methods.keys()
        ):
            problems += mismatches(name, methods, ScheduleReader)
    assert not problems, "\n".join(problems)


def test_the_reader_worker_client_has_what_the_stepped_protocols_declare() -> None:
    problems = []
    for protocol in (SteppedRecheck, SteppedStart, SteppedPicker):
        problems += mismatches(
            "ReaderWorkerSchedule", _methods_of(ReaderWorkerSchedule), protocol
        )
    assert not problems, "\n".join(problems)


def test_every_test_double_has_what_its_protocol_declares() -> None:
    problems = []
    for double in find_doubles():
        for protocol in protocols_for(double.methods):
            found = mismatches(double.key, double.methods, protocol)
            if double.key in PARTIAL_DOUBLES:
                # A partial double may omit methods, but what it defines must match.
                found = [message for message in found if " is missing " not in message]
            problems += found
    assert not problems, (
        "\n".join(problems) + "\nComplete the double, or list it in PARTIAL_DOUBLES in "
        "tests/reader_conformance.py with the reason it implements only part."
    )


def test_a_partial_double_is_still_a_double_the_scan_finds() -> None:
    found = {double.key for double in find_doubles()}
    stale = sorted(set(PARTIAL_DOUBLES) - found)
    assert not stale, f"PARTIAL_DOUBLES names doubles that no longer exist: {stale}"
    complete = sorted(
        double.key
        for double in find_doubles()
        if double.key in PARTIAL_DOUBLES
        and not any(
            mismatches(double.key, double.methods, protocol)
            for protocol in protocols_for(double.methods)
        )
    )
    assert not complete, f"These doubles are complete, so unlist them: {complete}"


def test_a_double_that_misses_a_method_is_named_with_the_method(tmp_path) -> None:
    (tmp_path / "test_fake.py").write_text(
        "class Fake:\n"
        "    async def observe(self, scope, now): ...\n"
        "    async def observe_for_start(self, scope, now): ...\n"
        "    async def list_clinics(self, query, now): ...\n"
    )
    [double] = find_doubles(tmp_path)
    messages = [
        message
        for protocol in protocols_for(double.methods)
        for message in mismatches(double.key, double.methods, protocol)
    ]
    assert "test_fake.py::Fake is missing ScheduleReader.match_clinic" in messages


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "async def observe(self, expected, now): ...",
            "takes (('expected', 'POSITIONAL_OR_KEYWORD')",
        ),
        ("def observe(self, scope, now): ...", "must be `async def`"),
    ],
)
def test_a_double_with_the_wrong_signature_is_named(tmp_path, source, expected) -> None:
    (tmp_path / "test_fake.py").write_text(
        f"class Fake:\n    {source}\n    async def observe_for_start(self, scope, now): ...\n"
    )
    [double] = find_doubles(tmp_path)
    [message] = mismatches(double.key, double.methods, HospitalReader)
    assert message.startswith("test_fake.py::Fake.observe") and expected in message
