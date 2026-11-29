"""The local test runtime's doubles are chosen by test configuration only (#301)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from local_d1 import LocalD1
from next_is_you import local_test_runtime, send_gate
from next_is_you.persistence import CloudflareD1Store, Statement, VisitRepository
from next_is_you.send_gate import SystemSendGate, local_test_mode

ROOT = Path(__file__).resolve().parents[1]
LOCAL_TEST_CONFIG = "wrangler.niy006.test.jsonc"
DEPLOYED_CONFIGS = (
    "wrangler.jsonc",
    "wrangler.staging.jsonc",
    "wrangler.production.jsonc",
    "wrangler.production.example.jsonc",
)


def _vars(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))["vars"]


class _Storage:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.alarm: int | None = None

    async def get(self, key: str):
        return self.values.get(key)

    async def put(self, key: str, value: object) -> None:
        self.values[key] = value

    async def getAlarm(self) -> int | None:
        return self.alarm

    async def setAlarm(self, scheduled_time: int) -> None:
        self.alarm = scheduled_time


class _Context:
    def __init__(self) -> None:
        self.storage = _Storage()


async def _gate_with_a_scripted_draft(
    env_vars: dict,
) -> tuple[SystemSendGate, VisitRepository, _Storage]:
    """A gate whose storage already holds what the doubles read, plus a draft to Start."""
    database = LocalD1()
    context = _Context()
    context.storage.values.update(
        {"test_current_number": 70, "test_trustworthy": True, "test_progress": "{}"}
    )
    timestamp = datetime.fromisoformat("2026-09-27T13:00:00+00:00")
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (timestamp.isoformat(), timestamp.isoformat(), timestamp.isoformat()),
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id="draft",
        hospital="ntuh-main",
        visit_day=timestamp.date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=85,
        now=timestamp,
    )
    assert await repository.add_recipient("draft", "r1", timestamp)
    return (
        SystemSendGate(context, {"DB": database, **env_vars}),
        repository,
        context.storage,
    )


START_TIME = "2026-09-27T13:00:00+00:00"


@pytest.mark.asyncio
async def test_the_local_test_configuration_reads_and_sends_through_the_doubles() -> (
    None
):
    gate, repository, _ = await _gate_with_a_scripted_draft(_vars(LOCAL_TEST_CONFIG))

    assert await gate.start_visit("draft", START_TIME) == {"state": "active"}
    assert (await repository.get_visit("draft"))["state"] == "active"


@pytest.mark.asyncio
@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
async def test_a_deployed_configuration_neither_reads_nor_sends_through_the_doubles(
    config: str,
) -> None:
    # Storage holds exactly what the doubles would read and the draft is ready,
    # so only the configuration stands between Start and the stub observation.
    gate, repository, storage = await _gate_with_a_scripted_draft(_vars(config))

    result = await gate.start_visit("draft", START_TIME)
    assert "error" in result
    assert (await repository.get_visit("draft"))["state"] == "draft"

    await gate.scheduled_tick(START_TIME)
    assert "test_line_requests" not in storage.values
    assert await gate.list_clinics("ntuh-main", "MED", "2026-09-27", START_TIME) == {
        "available": False,
        "reason": "no_observation",
        "clinics": [],
    }


def test_the_local_test_configuration_selects_the_doubles() -> None:
    assert local_test_mode(_vars(LOCAL_TEST_CONFIG))


@pytest.mark.asyncio
@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
async def test_a_deployed_configuration_cannot_select_the_doubles(
    config: str,
) -> None:
    deployed = _vars(config)
    assert not local_test_mode(deployed)

    # The controls that script the doubles refuse to run outside local test mode.
    gate = SystemSendGate(_Context(), {"DB": LocalD1(), **deployed})
    with pytest.raises(RuntimeError):
        await gate.set_test_line_mode("accepted")
    with pytest.raises(RuntimeError):
        await gate.set_test_observation(70, trustworthy=True)


@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
def test_naming_the_environment_local_test_alone_does_not_select_the_doubles(
    config: str,
) -> None:
    named = {**_vars(config), "NIY_ENVIRONMENT": "local-test"}
    assert not local_test_mode(named)


def test_the_gate_module_defines_no_test_double() -> None:
    defined_here = [
        name
        for name, value in vars(send_gate).items()
        if isinstance(value, type)
        and value.__module__ == send_gate.__name__
        and name.lstrip("_").startswith(("Test", "LocalTest"))
    ]
    assert defined_here == []
    assert local_test_runtime.LocalTestHospitalReader.__module__ == (
        local_test_runtime.__name__
    )
    assert local_test_runtime.LocalTestLineTransport.__module__ == (
        local_test_runtime.__name__
    )
