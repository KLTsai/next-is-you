"""Shoot the organizer page at 360, 390 and 1280 px, one sheet per state.

    uv run python scripts/pr_screenshots.py scenario.py --out shots/

A scenario is a throwaway file that drives one page and names each state:

    def shoot(organizer, snap):
        (draft,) = organizer.open("draft")
        snap("page")
        snap("draft-card", organizer.card(draft))

`organizer` is an `OrganizerPage` over `FakeBackend` (tests/organizer_page.py),
so the data is synthetic and the evidence is fixture/mock. `snap(name)` shoots
the screen, or one locator. The scenario runs once per width, and each state is
written as `<name>.png` with the widths side by side. The run fails if a page
scrolls sideways or clips a control.
"""

from __future__ import annotations

import argparse
import base64
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "src")]

from organizer_page import FakeBackend, OrganizerPage  # noqa: E402
from screens import SCREENS  # noqa: E402

WIDTHS = {
    360: {**SCREENS["phone"], "viewport": {"width": 360, "height": 780}},
    390: SCREENS["phone"],
    1280: SCREENS["desktop"],
}


def _sheet(browser, images: list[tuple[int, bytes]], out: Path) -> None:
    cells = "".join(
        f"<figure><figcaption>{width} px</figcaption>"
        f'<img src="data:image/png;base64,{base64.b64encode(image).decode()}"></figure>'
        for width, image in images
    )
    page = browser.new_page(viewport={"width": 320, "height": 200})
    page.set_content(
        "<style>body{display:flex;align-items:flex-start;gap:16px;padding:8px;"
        "margin:0;width:max-content;background:#888;font:14px sans-serif}"
        f"figure{{margin:0}}img{{display:block}}</style>{cells}"
    )
    page.screenshot(path=out, full_page=True)
    page.close()


def run(scenario: Path, out: Path) -> list[Path]:
    shoot = runpy.run_path(str(scenario))["shoot"]
    states: dict[str, list[tuple[int, bytes]]] = {}
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as playwright:
        dist = Path(temporary) / "dist"
        subprocess.run(
            ["npx", "vite", "build", "--outDir", str(dist), "--emptyOutDir"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        browser = playwright.chromium.launch()
        for width, screen in WIDTHS.items():
            context = browser.new_context(**screen)
            page = context.new_page()
            organizer = OrganizerPage(page, FakeBackend(dist), touch=width != 1280)

            def snap(name: str, locator=None) -> None:
                assert organizer.overflow() == {"scroll": 0, "clipped": []}, (
                    f"{name} at {width} px scrolls sideways or clips a control"
                )
                image = (locator or page).screenshot(scale="css", animations="disabled")
                states.setdefault(name, []).append((width, image))

            shoot(organizer, snap)
            organizer.close()
            context.close()
        sheets = []
        for name, images in states.items():
            sheets.append(out / f"{name}.png")
            _sheet(browser, images, sheets[-1])
        browser.close()
    return sheets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for sheet in run(args.scenario, args.out):
        print(sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
