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
async def test_the_local_test_configuration_reads_through_the_doubles() -> None:
    gate, repository, _ = await _gate_with_a_scripted_draft(_vars(LOCAL_TEST_CONFIG))

    assert await gate.start_visit("draft", START_TIME) == {"state": "active"}
    assert (await repository.get_visit("draft"))["state"] == "active"


@pytest.mark.asyncio
@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
async def test_a_deployed_configuration_does_not_read_through_the_doubles(
    config: str,
) -> None:
    # Storage holds exactly what the doubles would read and the draft is ready,
    # so only the configuration stands between Start and the stub observation.
    gate, repository, _ = await _gate_with_a_scripted_draft(_vars(config))

    result = await gate.start_visit("draft", START_TIME)
    assert "error" in result
    assert (await repository.get_visit("draft"))["state"] == "draft"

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


TICK_TIME = "2026-09-27T13:00:00Z"


async def _due_reminder_gate(
    env_vars: dict,
) -> tuple[SystemSendGate, _Storage, LocalD1]:
    """A running visit with a due reminder, and a gate built from `env_vars`.

    The visit is seeded and observed through a gate under the local test
    configuration, sharing database and storage with the returned gate. That
    gate reads through a reader the test supplies, so no reader selection
    stands between a due reminder and its LINE sender.
    """
    database = LocalD1()
    context = _Context()
    seeding = SystemSendGate(context, {"DB": database, **_vars(LOCAL_TEST_CONFIG)})
    assert await seeding.seed_test_visit("v1", "r1", "2026-09-27", 85, TICK_TIME)
    assert await seeding.set_test_observation(82)
    gate = SystemSendGate(context, {"DB": database, **env_vars})
    gate.hospital_reader_override = local_test_runtime.LocalTestHospitalReader(
        context.storage
    )
    return gate, context.storage, database


def _event_count(database: LocalD1) -> int:
    return database.connection.execute(
        "SELECT COUNT(*) FROM outbound_events WHERE visit_id = 'v1'"
    ).fetchone()[0]


@pytest.mark.asyncio
async def test_the_local_test_configuration_sends_a_due_reminder_through_the_double() -> (
    None
):
    gate, storage, database = await _due_reminder_gate(_vars(LOCAL_TEST_CONFIG))

    result = await gate.scheduled_tick(TICK_TIME)

    assert result["requests_started"] == 1
    assert len(json.loads(await storage.get("test_line_requests"))) == 1
    assert _event_count(database) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
async def test_a_deployed_configuration_sends_nothing_through_the_line_double(
    config: str,
) -> None:
    # The reader is supplied, so only the LINE sender's selection is under test.
    gate, storage, database = await _due_reminder_gate(_vars(config))

    result = await gate.scheduled_tick(TICK_TIME)

    # No sender means no reminder is even prepared, and nothing reaches the double.
    assert _event_count(database) == 0
    assert await storage.get("test_line_requests") is None
    assert result["line_unavailable_reason"]


class _VerifiedLineAccount:
    async def basic_id(self, channel_access_token: str) -> str:
        return "@synthetic"


async def _unreachable_hospital(request):
    raise OSError("the synthetic hospital is unreachable")


@pytest.mark.asyncio
@pytest.mark.parametrize("config", DEPLOYED_CONFIGS)
async def test_a_live_deployed_configuration_reads_the_hospital_not_the_double(
    config: str,
) -> None:
    # Live with a verified LINE account, so the LINE sender is real and only the
    # hospital reader's selection stands between Start and the stub observation.
    live = {
        **_vars(config),
        "NIY_LIVE": "true",
        "LINE_CHANNEL_ACCESS_TOKEN": "synthetic-token",
        "LINE_BOT_BASIC_ID": "@synthetic",
    }
    gate, repository, _ = await _gate_with_a_scripted_draft(live)
    gate.line_bot_info = _VerifiedLineAccount()
    gate.ntuh_fetcher = _unreachable_hospital

    result = await gate.start_visit("draft", START_TIME)

    # The real reader refuses the synthetic clinic as outside its registry; the
    # double would have answered with the scripted observation and activated it.
    assert result == {"error": "observation_scope_mismatch"}
    assert (await repository.get_visit("draft"))["state"] == "draft"
