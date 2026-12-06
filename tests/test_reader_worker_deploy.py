"""The reader Worker's deployment config and deploy order (#342, ADR 0008)."""

from __future__ import annotations

import json
import re
import subprocess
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
    assert "assets" not in config
    assert "routes" not in config and config["workers_dev"] is False
    assert "NIY_LIVE" not in config.get("vars", {})
    assert config["exports"]["ClinicScheduleReader"]["type"] == "durable-object"
    assert config["name"] != _config(main)["name"]


def test_only_the_staging_reader_has_the_copy_source_binding_and_the_cron() -> None:
    staging = _config("reader-worker.staging.jsonc")
    production = _config("reader-worker.production.jsonc")
    source = _config("copy-source-worker.staging.jsonc")

    assert staging["services"] == [
        {"binding": "SCHEDULE_COPY_SOURCE", "service": source["name"]}
    ]
    assert len(staging["triggers"]["crons"]) == 1
    for name in ("services", "triggers"):
        assert name not in production
    assert "SCHEDULE_COPY_SOURCE" not in json.dumps(production)


def test_the_copy_source_worker_has_no_public_url_and_serves_one_capture() -> None:
    config = _config("copy-source-worker.staging.jsonc")

    assert config["workers_dev"] is False and config["preview_urls"] is False
    assert "routes" not in config and "route" not in config
    assets = ROOT / config["assets"]["directory"]
    assert (assets / "schedule_med_2026-11-25_1015.html").is_file()
    assert (assets / ".assetsignore").read_text().split() == [
        "*",
        "!schedule_med_2026-11-25_1015.html",
        "!.assetsignore",
    ]


def test_ci_deploys_the_copy_source_before_the_staging_reader_and_promote_never_does() -> (
    None
):
    staging = [
        step.get("name")
        for step in job_steps(ENVIRONMENTS["staging"][2], "deploy-staging")
    ]
    assert staging.index("Deploy copy source Worker (staging)") < staging.index(
        "Deploy reader Worker (staging)"
    )
    promote = job_steps(ENVIRONMENTS["production"][2], "deploy")
    assert not [
        step
        for step in promote
        if runs(step, "pywrangler", "deploy")
        and any("copy-source" in word for word in argv(step))
    ]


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


def _run_reader_step(tmp_path: Path, *, with_config: bool) -> tuple[str, str]:
    """Run the production reader step in a checkout with a fake `uv`."""
    step = next(
        s
        for s in job_steps(ENVIRONMENTS["production"][2], "deploy")
        if s.get("name") == "Deploy reader Worker"
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "uv.log"
    fake = bin_dir / "uv"
    fake.write_text(f'#!/bin/sh\necho "$@" >> {log}\n', encoding="utf-8")
    fake.chmod(0o755)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    if with_config:
        (checkout / "reader-worker.production.jsonc").write_text("{}")
    result = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=checkout,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return (log.read_text() if log.exists() else ""), result.stdout


def test_promote_skips_the_reader_deploy_for_a_version_without_a_reader_config(
    tmp_path: Path,
) -> None:
    deployed, said = _run_reader_step(tmp_path, with_config=False)

    assert deployed == ""
    assert "skipping the reader Worker deploy" in said


def test_promote_deploys_the_reader_for_a_version_with_a_reader_config(
    tmp_path: Path,
) -> None:
    deployed, _ = _run_reader_step(tmp_path, with_config=True)

    assert deployed.split() == [
        "run",
        "python",
        "-m",
        "pywrangler",
        "deploy",
        "--config",
        "reader-worker.production.jsonc",
    ]
