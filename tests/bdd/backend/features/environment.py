"""behave hooks: a fresh world for every Example, and no run without Examples."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Step definitions import the helpers in features/support.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support.world import World  # noqa: E402


examples_run: list[str] = []


def before_scenario(context: Any, scenario: Any) -> None:
    context.world = World()


def after_scenario(context: Any, scenario: Any) -> None:
    context.world.close()
    examples_run.append(scenario.name)


def after_all(context: Any) -> None:
    # behave itself reports success when the .feature files hold no Example.
    assert examples_run, "behave ran no Example"
