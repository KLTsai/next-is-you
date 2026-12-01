"""scripts/pr_body_gate.py rejects a backticked issue number after a closing keyword."""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "pr_body_gate.py"
sys.path.insert(0, str(SCRIPT.parent))

import pr_body_gate  # noqa: E402


@pytest.mark.parametrize(
    "body",
    [
        "Closes `#12`",
        "closes `#12`",
        "Fixes `#3`.",
        "Resolves: `#40`",
        "Refs `#7`",
        "Closes `KLTsai/next-is-you#9`",
        "## Summary\n\nDoes a thing.\n\nCloses  ` #12 `\n",
    ],
)
def test_backticked_reference_is_rejected(body):
    assert pr_body_gate.check(body) is not None


def test_message_names_the_offending_text():
    message = pr_body_gate.check("Summary\n\nFixes `#3`\n")
    assert message is not None and "Fixes `#3`" in message


@pytest.mark.parametrize(
    "body",
    [
        "Closes #12",
        "Refs #7\nRefs #8",
        "Fixes KLTsai/next-is-you#9",
        "Closes #12, see `#13` for background",
        "The `#12` heading is unrelated",
        "Use `Closes #12` in the body",
        "",
    ],
)
def test_other_bodies_are_allowed(body):
    assert pr_body_gate.check(body) is None


def run(body: str):
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={"BODY": body},
        capture_output=True,
        text=True,
    )


def test_cli_exit_codes():
    bad = run("Closes `#12`")
    assert bad.returncode == 1 and "Closes `#12`" in bad.stderr
    assert run("Closes #12").returncode == 0
    assert run("").returncode == 0
