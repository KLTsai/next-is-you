"""`scripts/pr_screenshots.py` shoots a scenario at three widths, one sheet per state.

Evidence: local integration (a real browser over the fake API). Issue #515.
"""

from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

import pytest

from worktree_bootstrap import require_frontend_toolchain

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = """
def shoot(organizer, snap):
    (draft,) = organizer.open("draft")
    snap("page")
    organizer.press(organizer.button("展開草稿"))
    snap("draft-card", organizer.card(draft))
"""

pytestmark = pytest.mark.browser


def test_each_state_becomes_one_sheet_holding_all_three_widths(tmp_path):
    require_frontend_toolchain()
    scenario = tmp_path / "scenario.py"
    scenario.write_text(SCENARIO, encoding="utf-8")
    out = tmp_path / "out"

    subprocess.run(
        [sys.executable, "scripts/pr_screenshots.py", scenario, "--out", out],
        cwd=ROOT,
        check=True,
    )

    assert sorted(sheet.name for sheet in out.iterdir()) == [
        "draft-card.png",
        "page.png",
    ]
    width = struct.unpack(">I", (out / "page.png").read_bytes()[16:20])[0]
    assert width >= 360 + 390 + 1280
