"""The reader Worker's deployment config and deploy order (#342, ADR 0008)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from workflow_steps_support import argv, job_steps, runs

ROOT = Path(__file__).resolve().parents[1]

# main config, reader config, the workflow job that deploys both
ENVIRONMENTS = {
    "staging": (
        "wrangler.staging.jsonc",
        "reader-worker.staging.jsonc",
        ROOT / ".github/workflows/ci.yml",
        "deploy-staging",
    ),
    "production": (
        "wrangler.production.jsonc",
        "reader-worker.production.jsonc",
        ROOT / ".github/workflows/promote.yml",
        "deploy",
    ),
}


def _config(name: str) -> dict:
    # Wrangler configs are JSONC: whole-line comments only.
    text = (ROOT / name).read_text(encoding="utf-8")
    return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_main_worker_binds_the_reader_by_script_name_not_a_service(
    environment: str,
) -> None:
    main, reader, _, _ = ENVIRONMENTS[environment]
    main_config, reader_config = _config(main), _config(reader)

    bindings = {b["name"]: b for b in main_config["durable_objects"]["bindings"]}
    binding = bindings["SCHEDULE_READER"]
    assert binding["class_name"] == "ClinicScheduleReader"
    assert binding["script_name"] == reader_config["name"]
    assert "script_name" not in bindings["SEND_GATE"]
    assert "services" not in main_config


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_the_reader_worker_has_no_d1_no_route_and_no_live_switch(
    environment: str,
) -> None:
    main, reader, _, _ = ENVIRONMENTS[environment]
    config = _config(reader)

    assert "d1_databases" not in config
    assert "assets" not in config and "triggers" not in config
    assert "routes" not in config and config["workers_dev"] is False
    assert "NIY_LIVE" not in config.get("vars", {})
    assert config["exports"]["ClinicScheduleReader"]["type"] == "durable-object"
    assert config["name"] != _config(main)["name"]


def test_each_environment_has_a_reader_of_its_own() -> None:
    names = {_config(reader)["name"] for _, reader, _, _ in ENVIRONMENTS.values()}
    assert len(names) == len(ENVIRONMENTS)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_ci_deploys_the_reader_before_the_main_worker(environment: str) -> None:
    main, reader, workflow, job = ENVIRONMENTS[environment]
    configs = [
        argv(step)[argv(step).index("--config") + 1]
        for step in job_steps(workflow, job)
        if runs(step, "pywrangler", "deploy")
    ]

    assert configs == [reader, main]
