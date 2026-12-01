"""Run a command under a wall-clock limit and kill its whole process tree on expiry.

macOS has no `timeout` command, so `npm run check` uses this instead:

    python3 scripts/run_with_timeout.py SECONDS -- COMMAND [ARG...]

The command runs in its own session. When the limit passes, the whole process
group gets SIGTERM, then SIGKILL after a short grace period, so a hung browser
or worker child cannot outlive the check. Exit status: the command's own, or 124
(the GNU `timeout` convention) when the limit expired.
"""

import os
import signal
import subprocess
import sys

TIMED_OUT = 124
GRACE_SECONDS = 5


def kill_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


def run(seconds: float, command: list[str]) -> int:
    process = subprocess.Popen(command, start_new_session=True)
    try:
        return process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        print(
            f"run_with_timeout: {' '.join(command)!r} exceeded {seconds:g}s; killing it",
            file=sys.stderr,
        )
        kill_group(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            pass
        kill_group(process.pid, signal.SIGKILL)
        process.wait()
        return TIMED_OUT
    except KeyboardInterrupt:
        kill_group(process.pid, signal.SIGTERM)
        process.wait()
        return 130


def main(argv: list[str]) -> int:
    if len(argv) < 4 or argv[2] != "--":
        print("usage: run_with_timeout.py SECONDS -- COMMAND [ARG...]", file=sys.stderr)
        return 2
    return run(float(argv[1]), argv[3:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
