"""Run a command under a wall-clock limit and kill its whole process tree on expiry.

macOS has no `timeout` command, so `npm run check` uses this instead:

    python3 scripts/run_with_timeout.py SECONDS [--log PATH] -- COMMAND [ARG...]

The command runs in its own session. When the limit passes, the whole process
group gets SIGTERM, then SIGKILL after a short grace period, so a hung browser
or worker child cannot outlive the check. Exit status: the command's own, or 124
(the GNU `timeout` convention) when the limit expired.

With `--log`, stdout and stderr are also written to PATH, replacing what an
earlier run left there, and the last line records the exit status.
"""

import os
import signal
import subprocess
import sys
import threading
from typing import IO, BinaryIO

TIMED_OUT = 124
GRACE_SECONDS = 5


def kill_group(pgid: int, sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


class Tee:
    """Copies output to the terminal and the log."""

    def __init__(self, log: BinaryIO) -> None:
        self.log = log
        self.terminal: BinaryIO | None = sys.stdout.buffer

    def write(self, chunk: bytes) -> None:
        self.log.write(chunk)
        self.log.flush()
        if self.terminal is None:
            return
        try:
            self.terminal.write(chunk)
            self.terminal.flush()
        except BrokenPipeError:
            # The reader left, as `head` does. The run and its log go on.
            self.terminal = None
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())

    def copy(self, source: IO[bytes]) -> None:
        while chunk := os.read(source.fileno(), 65536):
            self.write(chunk)


def wait(process: subprocess.Popen[bytes], seconds: float, report) -> int:
    try:
        return process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        report(f"run_with_timeout: {process.args!r} exceeded {seconds:g}s; killing it")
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


def run(seconds: float, command: list[str]) -> int:
    process = subprocess.Popen(command, start_new_session=True)
    return wait(process, seconds, lambda line: print(line, file=sys.stderr))


def run_logged(seconds: float, command: list[str], log_path: str) -> int:
    with open(log_path, "wb") as log:
        tee = Tee(log)
        process = subprocess.Popen(
            command,
            start_new_session=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        assert process.stdout is not None
        copier = threading.Thread(target=tee.copy, args=(process.stdout,), daemon=True)
        copier.start()
        timed_out: list[str] = []
        status = wait(process, seconds, timed_out.append)
        copier.join(GRACE_SECONDS)
        if copier.is_alive():
            # A child the command left behind still holds the output open.
            kill_group(process.pid, signal.SIGKILL)
            copier.join(GRACE_SECONDS)
        for line in [*timed_out, f"run_with_timeout: exit {status}"]:
            tee.write(f"{line}\n".encode())
        return status


def main(argv: list[str]) -> int:
    usage = "usage: run_with_timeout.py SECONDS [--log PATH] -- COMMAND [ARG...]"
    match argv[1:]:
        case [seconds, "--", *command] if command:
            return run(float(seconds), command)
        case [seconds, "--log", log_path, "--", *command] if command:
            return run_logged(float(seconds), command, log_path)
    print(usage, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
