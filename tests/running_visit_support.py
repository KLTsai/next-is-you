"""A running visit, and the send gate over a synthetic hospital, for the recheck tests."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import date, datetime, time
from typing import Any

from local_d1 import LocalD1
from reader_alarm_support import (
    CAPTURE_NOW,
    TAIPEI,
)
from scripted_reader_support import ScriptedReaderNamespace
from send_gate_support import (
    LocalContext,
    LocalDurableStorage,
    checked_in,
)
from synthetic_hospital import (
    FULL_SCHEDULE_ID,
    SyntheticScriptedScheduleReader,
    scripted_schedule_entry,
)
from visit_states import add_recipient_account

from next_is_you import hospital_registry
from next_is_you.domain import (
    ClinicMatch,
    ClinicScope,
    MatchKind,
    QueueObservation,
)
from next_is_you.local_test_runtime import scripted_progress_fields
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate

# The capture's "now", and a visit two days ahead of it.
NOW = CAPTURE_NOW
VISIT_DAY = date(2026, 11, 27)
CANCELLED = ClinicMatch(MatchKind.CANCELLED)
MATCHED = ClinicMatch(MatchKind.MATCHED)
CLINIC = "09/合成醫師甲/角膜"


async def a_running_visit(
    database: LocalD1,
    *,
    hospital: str = FULL_SCHEDULE_ID,
    clinic_code: str = CLINIC,
    visit_day: date = VISIT_DAY,
    session: str = "afternoon",
    patient_number: int = 85,
    visit_id: str = "v1",
    now: datetime = NOW,
) -> VisitRepository:
    store = CloudflareD1Store(database)
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital=hospital,
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=clinic_code,
        clinic_session=session,
        patient_number=patient_number,
        now=now,
    )
    await add_recipient_account(store, "r1")
    # The local-test LINE sender takes only an ID shaped like LINE's.
    database.connection.execute(
        "UPDATE recipients SET line_subject = ? WHERE id = 'r1'", ("U" + "1" * 32,)
    )
    assert await repository.add_recipient(visit_id, "r1", now)
    assert await repository.lifecycle.start(visit_id, now)
    return repository


def answering(match: ClinicMatch) -> SyntheticScriptedScheduleReader:
    return SyntheticScriptedScheduleReader(match, read=lambda scope, now: None)


def row(database: LocalD1, visit_id: str = "v1") -> dict[str, Any]:
    found = database.connection.execute(
        "SELECT * FROM visits WHERE id = ?", (visit_id,)
    ).fetchone()
    return {key: found[key] for key in found.keys()}


def events(database: LocalD1) -> dict[tuple[str, str], tuple[str, Any, Any]]:
    return {
        (str(e["recipient_id"]), str(e["event_kind"])): (
            e["outcome"],
            e["cancel_cause"],
            e["cancelled_at"],
        )
        for e in database.connection.execute("SELECT * FROM outbound_events")
    }


def send_record(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every column of every stored message, oldest first."""
    return [
        dict(row)
        for row in connection.execute("SELECT * FROM outbound_events ORDER BY rowid")
    ]


def a_send_gate(
    database: LocalD1, namespace: Any, storage: LocalDurableStorage | None = None
) -> SystemSendGate:
    """A local-test send gate over `database` and a `SCHEDULE_READER` binding."""
    return SystemSendGate(
        LocalContext(storage) if storage else LocalContext(),
        {
            "DB": database,
            "NIY006_LOCAL_TEST_MODE": "1",
            "NIY_ENVIRONMENT": "local-test",
            "NTUH_READER_ENABLED": "1",
            "SCHEDULE_READER": namespace,
        },
    )


class Gate:
    """The send gate over a synthetic hospital whose schedule the test scripts."""

    def __init__(self, monkeypatch) -> None:
        self.database = LocalD1()
        self.schedule = answering(MATCHED)
        self.progress_reads: list[ClinicScope] = []
        entry = scripted_schedule_entry(MATCHED, self._read)
        monkeypatch.setitem(
            hospital_registry.HOSPITAL_REGISTRY, FULL_SCHEDULE_ID, entry
        )

        # The reader object's side of the binding, the only way to the schedule.
        self.namespace = ScriptedReaderNamespace(self.schedule)
        self.storage = LocalDurableStorage()
        self.gate = a_send_gate(self.database, self.namespace, self.storage)

    def _read(self, scope: ClinicScope, now: datetime) -> QueueObservation:
        self.progress_reads.append(scope)
        return QueueObservation(
            scope,
            now.isoformat(),
            40,
            trustworthy_current=True,
            **scripted_progress_fields(checked_in(12)),
        )

    async def tick(self, when: datetime) -> dict[str, Any]:
        return await self.gate.scheduled_tick(when.isoformat())

    async def line_requests(self) -> list[Any]:
        return json.loads(await self.storage.get("test_line_requests") or "[]")


def session_starts_at_nine(monkeypatch) -> None:
    """Give the synthetic hospital a published start, which arms its check."""
    entry = hospital_registry.HOSPITAL_REGISTRY[FULL_SCHEDULE_ID]
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        FULL_SCHEDULE_ID,
        replace(
            entry,
            published_start=lambda scope: datetime.combine(
                scope.visit_date, time(9), tzinfo=TAIPEI
            ),
        ),
    )
