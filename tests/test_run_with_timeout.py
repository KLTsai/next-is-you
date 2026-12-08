"""scripts/run_with_timeout.py ends a hung command and its descendants."""

import json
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


def run_logged(log: Path, seconds: str, code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), seconds, "--log", str(log), "--"]
        + [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_a_log_keeps_the_output_and_the_exit_status(tmp_path: Path) -> None:
    log = tmp_path / "check.log"
    log.write_text("an earlier run\n")

    result = run_logged(
        log,
        "30",
        "import sys\n"
        "print('to stdout', flush=True)\n"
        "print('to stderr', file=sys.stderr)\n"
        "raise SystemExit(7)\n",
    )

    assert result.returncode == 7
    printed = "to stdout\nto stderr\nrun_with_timeout: exit 7\n"
    assert result.stdout == printed
    assert log.read_text() == printed


def test_a_log_records_a_run_that_hit_the_limit(tmp_path: Path) -> None:
    log = tmp_path / "check.log"

    result = run_logged(log, "1", "import time\ntime.sleep(300)\n")

    assert result.returncode == 124
    assert "exceeded 1s" in log.read_text()
    assert log.read_text().endswith("run_with_timeout: exit 124\n")


def test_a_log_is_complete_when_the_terminal_stops_reading(tmp_path: Path) -> None:
    log = tmp_path / "check.log"
    code = "for number in range(20000):\n    print('line', number)\n"
    process = subprocess.Popen(
        [sys.executable, str(SCRIPT), "30", "--log", str(log), "--"]
        + [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
    )
    assert process.stdout is not None
    process.stdout.close()

    assert process.wait(timeout=60) == 0
    assert log.read_text().endswith("line 19999\nrun_with_timeout: exit 0\n")


def test_npm_run_check_logs_inside_the_worktree_it_runs_in() -> None:
    root = SCRIPT.parents[1]
    check = json.loads((root / "package.json").read_text())["scripts"]["check"]

    assert " --log .check.log -- " in check
    assert ".check.log" in (root / ".gitignore").read_text().splitlines()


def test_rejects_a_missing_command() -> None:
    assert run_script("5").returncode == 2
