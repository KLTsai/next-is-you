"""Readers of the committed workflow files, shared by the deployment config tests."""

from __future__ import annotations

import shlex
from pathlib import Path
import yaml


def job_steps(workflow: Path, job: str) -> list[dict]:
    return yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"][job]["steps"]


def argv(step: dict) -> list[str]:
    """The shell words of a step's run script, comments left out."""
    return shlex.split(str(step.get("run", "")), comments=True)


def runs(step: dict, *words: str) -> bool:
    """Whether the step's run script has these words in a row."""
    tokens = argv(step)
    return any(
        tokens[start : start + len(words)] == list(words)
        for start in range(len(tokens))
    )
