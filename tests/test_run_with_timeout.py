"""scripts/run_with_timeout.py ends a hung command and its descendants."""

import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_with_timeout.py"


def run_script(seconds: str, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), seconds, "--", *command],
        capture_output=True,
        text=True,
        timeout=60,
    )


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_returns_the_command_exit_status_when_it_finishes_in_time() -> None:
    assert run_script("30", sys.executable, "-c", "raise SystemExit(7)").returncode == 7


def test_kills_a_descendant_that_outlives_its_parent(tmp_path: Path) -> None:
    pid_file = tmp_path / "grandchild.pid"
    parent = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(300)\n"
    )
    started = time.monotonic()
    result = run_script("2", sys.executable, "-c", parent)

    assert result.returncode == 124
    assert "exceeded 2s" in result.stderr
    assert time.monotonic() - started < 30
    grandchild = int(pid_file.read_text())
    deadline = time.monotonic() + 10
    while pid_alive(grandchild) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not pid_alive(grandchild)


def test_rejects_a_missing_command() -> None:
    assert run_script("5").returncode == 2
