"""scripts/delivery_state.py loaded as a module, for the tests that call it directly."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "delivery_state", ROOT / "scripts" / "delivery_state.py"
)
delivery_state = importlib.util.module_from_spec(_spec)
sys.modules["delivery_state"] = delivery_state
_spec.loader.exec_module(delivery_state)
