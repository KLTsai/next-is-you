from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from http.cookies import SimpleCookie
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from local_worker import ROOT, local_worker, wrangler_dev


WRANGLER_CONFIG = ROOT / "wrangler.niy006.test.jsonc"


def _request(url: str, *, method: str = "GET", body=None, headers=None):
    data = (
        None
        if body is None
        else body.encode()
        if isinstance(body, str)
        else json.dumps(body).encode()
    )
    request = Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urlopen(request, timeout=10) as response:
            return response.status, response.read(), response.headers
    except HTTPError as error:
        return error.code, error.read(), error.headers


@contextmanager
def _local_test_worker(tmp_path, *recipient_ids):
    """A real Worker over an empty local D1 holding these consented recipients."""
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "index.html").write_text("<!doctype html>", encoding="utf-8")
    persist = tmp_path / "wrangler-state"
    persist.mkdir()
    environment = os.environ.copy()
    environment["CI"] = "1"
    migrations = subprocess.run(
        [
            sys.executable,
            "-m",
            "pywrangler",
            "d1",
            "migrations",
            "apply",
            "next-is-you-niy006-local-test",
            "--local",
            "--config",
            str(WRANGLER_CONFIG),
            "--persist-to",
            str(persist),
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert migrations.returncode == 0, migrations.stdout + migrations.stderr

    for recipient_id in recipient_ids:
        seed_recipient = subprocess.run(
            [
                sys.executable,
                "-m",
                "pywrangler",
                "d1",
                "execute",
                "next-is-you-niy006-local-test",
                "--local",
                "--config",
                str(WRANGLER_CONFIG),
                "--persist-to",
                str(persist),
                "--command",
                f"INSERT INTO recipients (id, line_subject, display_name, consented_at, friendship_checked_at, created_at) VALUES ('{recipient_id}', '{recipient_id}-subject', 'Synthetic recipient', '2026-09-29T00:00:00Z', '2026-09-29T00:00:00Z', '2026-09-29T00:00:00Z')",
            ],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        assert seed_recipient.returncode == 0, (
            seed_recipient.stdout + seed_recipient.stderr
        )

    with local_worker(
        wrangler_dev(WRANGLER_CONFIG, persist, "--assets", str(assets)),
        env=environment,
    ) as base_url:
        yield base_url


def _organizer_headers(base_url):
    status, _, login_headers = _request(
        base_url + "/__niy006_test/organizer-session",
        method="POST",
        body={},
        headers={"content-type": "application/json"},
    )
    assert status == 200
    cookies = SimpleCookie()
    for set_cookie in login_headers.get_all("Set-Cookie", []):
        cookies.load(set_cookie)
    session = cookies["__Host-ny_session"].value
    csrf = cookies["__Host-ny_csrf"].value
    return {
        "cookie": f"__Host-ny_session={session}; __Host-ny_csrf={csrf}",
        "x-csrf-token": csrf,
        "content-type": "application/json",
    }


def test_wrangler_draft_save_crosses_real_worker_durable_object_binding(tmp_path):
    with _local_test_worker(tmp_path, "niy024-local-recipient") as base_url:
        status, body, _ = _request(base_url + "/api/healthz")
        assert status == 200
        assert json.loads(body) == {"status": "ok", "mode": "local-test"}

        authorized = _organizer_headers(base_url)
        draft = {
            "hospital": "ntuh-main",
            "date": "2099-09-29",
            "department_code": "SYN",
            "clinic_code": "01/SYN-1/OPD",
            "session": "morning",
            "patient_number": 85,
            "recipient_ids": ["niy024-local-recipient"],
        }
        status, body, _ = _request(
            base_url + "/api/organizer/visits",
            method="POST",
            body=draft,
            headers=authorized,
        )
        assert status == 201, body.decode()
        visit_id = json.loads(body)["id"]
        edited = {
            **draft,
            "date": "2099-09-30",
            "clinic_code": "01/SYN-2/OPD",
            "session": "evening",
            "patient_number": 86,
            "version": 1,
        }
        status, body, _ = _request(
            base_url + f"/api/organizer/visits/{visit_id}",
            method="PATCH",
            body=edited,
            headers=authorized,
        )

        assert status == 200, body.decode()
        assert json.loads(body) == {"id": visit_id, "state": "draft"}
        status, body, _ = _request(
            base_url + "/api/organizer/visits", headers=authorized
        )
        assert status == 200
        saved = next(
            item for item in json.loads(body)["visits"] if item["id"] == visit_id
        )
        assert (saved["date"], saved["clinic_code"], saved["session"]) == (
            "2099-09-30",
            "01/SYN-2/OPD",
            "evening",
        )

        status, body, _ = _request(
            base_url + "/__niy006_test/seed",
            method="POST",
            body={
                "visit_id": "niy024-local-active",
                "recipient_id": "niy024-local-recipient",
                "visit_day": "2099-10-01",
                "patient_number": 85,
                "now": "2026-09-29T00:00:00Z",
            },
            headers={"content-type": "application/json"},
        )
        assert status == 201, body.decode()

        cases = [
            ("unauthorized", {}, draft, 401, None),
            (
                "invalid-csrf",
                {"cookie": authorized["cookie"]},
                draft,
                403,
                None,
            ),
            ("invalid-json", authorized, "{", 400, "invalid_request"),
            ("missing-fields", authorized, {}, 400, "invalid_request"),
            (
                "invalid-lifecycle",
                authorized,
                edited,
                409,
                "visit_action_not_allowed",
                "niy024-local-active",
            ),
        ]
        for case_data in cases:
            (
                case,
                request_headers,
                request_body,
                expected_status,
                error_code,
                *target,
            ) = case_data
            target_id = target[0] if target else visit_id
            status, response_body, _ = _request(
                base_url + f"/api/organizer/visits/{target_id}",
                method="PATCH",
                body=request_body,
                headers=request_headers,
            )
            assert status == expected_status, f"{case}: {response_body.decode()}"
            if error_code:
                assert json.loads(response_body) == {"error": {"code": error_code}}

        # Issue #163: the synthetic observation's progress fields cross the same
        # binding. Patient 85 is told of the people ahead only once the clinic has called.
        def test_control(operation, body):
            status, response_body, _ = _request(
                base_url + f"/__niy006_test/{operation}",
                method="POST",
                body=body,
                headers={"content-type": "application/json"},
            )
            return status, json.loads(response_body)

        observation = {"current_number": 82, "trustworthy": True}
        numbers = [[number, "checked_in", None] for number in range(73, 86)] + [
            [86, "checked_in", 2]
        ]
        for called, minute, events in ((False, 0, 0), (True, 2, 1)):
            assert test_control(
                "observation",
                {
                    **observation,
                    "progress": {"called_in_session": called, "numbers": numbers},
                },
            ) == (200, {"configured": True})
            status, tick = test_control("tick", {"now": f"2099-10-01T06:0{minute}:00Z"})
            assert status == 200 and tick["events_created"] == events, tick
        assert test_control(
            "observation", {**observation, "progress": {"numbers": [[85, "gone"]]}}
        ) == (400, {"configured": False})


def test_wrangler_recipient_removal_crosses_real_worker_durable_object_binding(
    tmp_path,
):
    with _local_test_worker(tmp_path, "r1", "r2") as base_url:
        authorized = _organizer_headers(base_url)
        status, body, _ = _request(
            base_url + "/api/organizer/visits",
            method="POST",
            body={
                "hospital": "ntuh-main",
                "date": "2099-09-29",
                "department_code": "SYN",
                "clinic_code": "01/SYN-1/OPD",
                "session": "morning",
                "patient_number": 85,
                "recipient_ids": ["r1", "r2"],
            },
            headers=authorized,
        )
        assert status == 201, body.decode()
        visit_url = base_url + f"/api/organizer/visits/{json.loads(body)['id']}"
        status, body, _ = _request(
            base_url + "/__niy006_test/observation",
            method="POST",
            body={"current_number": 82, "trustworthy": True},
            headers={"content-type": "application/json"},
        )
        assert status == 200, body.decode()
        status, body, _ = _request(
            visit_url + "/start",
            method="POST",
            headers=authorized,
            body={"version": 1},
        )
        assert status == 200, body.decode()
        assert json.loads(body)["state"] == "active"

        def remove(recipient_id):
            status, body, _ = _request(
                visit_url + f"/recipients/{recipient_id}",
                method="DELETE",
                headers=authorized,
            )
            return status, body

        assert remove("r2") == (204, b"")
        assert remove("r2") == (204, b"")
        status, body = remove("r1")
        assert (status, json.loads(body)) == (
            409,
            {"error": {"code": "visit_action_not_allowed"}},
        )
