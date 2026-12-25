"""Doubles for the local test runtime (`wrangler.niy006.test.jsonc`).

`SystemSendGate` picks these only when `local_test_mode` holds: the environment
is named "local-test" and `NIY006_LOCAL_TEST_MODE` is "1". Neither is set in
the staging or production configuration (CODING_STANDARDS.md rule 6).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from typing import Any, Mapping, get_args

from next_is_you.clinic_memory import waiting_reason
from next_is_you.domain import (
    CallKind,
    ClinicOption,
    ClinicRoster,
    ClinicSession,
    clinic_label,
    ExpectedCall,
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadSkipped,
)
from next_is_you.line_messaging import LinePushHttpResponse
from next_is_you.persistence import CloudflareD1Store
from next_is_you.storage import Statement


def scripted_progress_fields(progress: Mapping[str, Any]) -> dict[str, Any]:
    """The synthetic observation's progress fields; raises on one it cannot hold."""
    unknown = set(progress) - {
        "highest_called_number",
        "current_flag",
        "check_in_order",
        "check_in_position",
        "last_check_in_position",
        "called_in_session",
        "expected",
        "numbers",
        "clinic_quiet",
    }
    if unknown:
        raise ValueError(f"unknown progress fields: {sorted(unknown)}")
    flag = progress.get("current_flag")
    if flag is not None and flag not in set(get_args(CallKind)) - {"check_in"}:
        raise ValueError("unknown current_flag")
    expected = tuple(ExpectedCall(*item) for item in progress.get("expected", []))
    if any(e.kind is not None and e.kind not in get_args(CallKind) for e in expected):
        raise ValueError("unknown expected kind")
    numbers = tuple(NumberStatus(*item) for item in progress.get("numbers", []))
    if any(n.state not in get_args(NumberState) for n in numbers):
        raise ValueError("unknown number state")
    for value in (
        progress.get("highest_called_number"),
        progress.get("check_in_position"),
        progress.get("last_check_in_position"),
        *(e.number for e in expected),
        *(e.check_in_position for e in expected),
        *(n.number for n in numbers),
        *(n.check_in_position for n in numbers),
    ):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError("a number is a positive integer")
    called = progress.get("called_in_session")
    check_in_order = progress.get("check_in_order", False)
    quiet = progress.get("clinic_quiet", False)
    if (
        not (called is None or type(called) is bool)
        or type(check_in_order) is not bool
        or type(quiet) is not bool
    ):
        raise ValueError("a yes-or-no field is true or false")
    return {
        "highest_called_number": progress.get("highest_called_number"),
        "current_flag": flag,
        "check_in_order": check_in_order,
        "check_in_position": progress.get("check_in_position"),
        "last_check_in_position": progress.get("last_check_in_position"),
        "called_in_session": called,
        "expected": expected,
        "numbers": numbers if "numbers" in progress else None,
        "clinic_quiet": quiet,
    }


def _synthetic_clinic(session: ClinicSession, room: str, doctor: str) -> ClinicOption:
    name = {ClinicSession.MORNING: "早診", ClinicSession.AFTERNOON: "午診"}[session]
    return ClinicOption(
        session=session,
        room=room,
        doctor=doctor,
        clinic_type="門診約診",
        clinic_code=f"{room}/{doctor}/門診約診",
        label=clinic_label(room, doctor, name),
    )


# What the local rehearsal's picker offers for any day: the organizer picks a
# clinic, as with a hospital that publishes a clinic schedule (#150). Invented.
LOCAL_TEST_ROSTER = ClinicRoster(
    True,
    (
        _synthetic_clinic(ClinicSession.MORNING, "02 診", "合成醫師乙"),
        _synthetic_clinic(ClinicSession.AFTERNOON, "11 診", "合成醫師丙"),
        _synthetic_clinic(ClinicSession.AFTERNOON, "SYN-1 診", "合成醫師甲"),
        _synthetic_clinic(ClinicSession.AFTERNOON, "SYN-DRAFT 診", "合成醫師甲"),
    ),
    "ok",
)


class LocalTestHospitalReader:
    def __init__(self, storage: Any) -> None:
        self._storage = storage

    async def observe(self, scope, now):
        stored = await self._storage.get("test_current_number")
        current_number = int(stored) if stored is not None and int(stored) > 0 else None
        observation = QueueObservation(
            scope=scope,
            observed_at=now.isoformat(),
            current_number=current_number,
            trustworthy_current=(await self._storage.get("test_trustworthy")) is True,
            **scripted_progress_fields(
                json.loads(await self._storage.get("test_progress") or "{}")
            ),
        )
        # The same outcomes a hospital's reader gives for these two facts, so the
        # local rehearsal cannot evaluate a number a reader would never report.
        waiting = waiting_reason(
            observation.called_in_session, observation.check_in_order
        )
        if waiting is not None:
            return ReadSkipped(
                waiting, progress=replace(observation, trustworthy_current=False)
            )
        return observation if current_number is not None else None

    async def observe_for_start(self, scope, now):
        # The test reader makes no distinction between Start and scheduled reads.
        return await self.observe(scope, now)


class LocalTestLineTransport:
    """Stands in for LINE's HTTP API; `test_line_mode` in storage scripts its reply.

    `started` is set when a request arrives and a `wait` reply holds until
    `release` is set, so a test can stop the gate mid-request.
    """

    def __init__(
        self,
        *,
        database: Any,
        storage: Any,
        started: asyncio.Event,
        release: asyncio.Event,
    ) -> None:
        self._database = database
        self._storage = storage
        self._started = started
        self._release = release

    async def get(self, url: str, *, headers: dict[str, str]):
        """The quota endpoints, as `set_test_line_quota` scripts them."""
        reads = await self._storage.get("test_line_quota_reads") or []
        await self._storage.put("test_line_quota_reads", [*reads, url])
        value, used = await self._storage.get("test_line_quota") or ["none", 0]
        if value == "failed":
            return LinePushHttpResponse(status_code=500)
        if url.endswith("/consumption"):
            answer: dict[str, Any] = {"totalUsage": used}
        elif value == "none":
            answer = {"type": "none"}
        else:
            answer = {"type": "limited", "value": value}
        return LinePushHttpResponse(status_code=200, body=json.dumps(answer))

    async def post(self, url: str, *, headers: dict[str, str], body: str):
        store = CloudflareD1Store(self._database)
        matches = await store.fetch_all(
            Statement(
                "SELECT outcome FROM outbound_events WHERE retry_key = ?",
                (headers["X-Line-Retry-Key"],),
            )
        )
        await self._storage.put("test_last_request_had_outbox", bool(matches))
        history = json.loads(await self._storage.get("test_line_requests") or "[]")
        history.append(
            {
                "retry_key": headers["X-Line-Retry-Key"],
                "body": body,
                "outbox_persisted": bool(matches),
            }
        )
        await self._storage.put(
            "test_line_requests", json.dumps(history, separators=(",", ":"))
        )
        mode = await self._storage.get("test_line_mode") or "accepted"
        self._started.set()
        if mode == "wait":
            await self._release.wait()
        elif mode == "crash_once":
            await self._storage.put("test_line_mode", "accepted")
            raise asyncio.CancelledError
        elif mode == "monthly_limit":
            return LinePushHttpResponse(
                status_code=429,
                body='{"message":"You have reached your monthly limit."}',
                request_id="local-test-request",
            )
        status = {
            "accepted": 200,
            "failed": 400,
            "unknown": 500,
            "wait": 200,
        }[mode]
        return LinePushHttpResponse(status_code=status, request_id="local-test-request")
