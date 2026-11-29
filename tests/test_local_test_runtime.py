"""The local test runtime's doubles are chosen by test configuration only (#301)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_d1 import LocalD1
from next_is_you import local_test_runtime, send_gate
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

    async def get(self, key: str):
        return self.values.get(key)

    async def put(self, key: str, value: object) -> None:
        self.values[key] = value


class _Context:
    def __init__(self) -> None:
        self.storage = _Storage()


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
