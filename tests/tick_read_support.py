"""A running visit read through the scheduler's tick with a scripted hospital.

Evidence: fixture/mock. The hospital reader is the one fake (the system edge);
the visit, its recipients and its events live in LocalD1 and are read back
through the repository and the gate's own snapshot.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from local_d1 import LocalD1
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.storage import Statement
from send_gate_support import accept_database_edits, make_gate, seed

START = datetime.fromisoformat("2026-09-27T13:00:00+00:00")


def minute(index: int) -> str:
    return (START + timedelta(minutes=index)).isoformat().replace("+00:00", "Z")


class ScriptedReader:
    """Answers each scheduled read from a script, in order.

    An entry is a read result, an exception to raise, or a function of the
    scope and the read time that returns one of those.
    """

    def __init__(self, *script: Any) -> None:
        self._script = list(script)

    async def observe(self, scope, now):
        entry = self._script.pop(0)
        if callable(entry):
            entry = entry(scope, now)
        if isinstance(entry, BaseException):
            raise entry
        return entry

    async def observe_for_start(self, scope, now):
        return await self.observe(scope, now)


async def running_visit(
    reader: ScriptedReader,
    *,
    second_recipient: bool = False,
    patient_number: int = 85,
):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate, now=minute(0), patient_number=patient_number)
    repository = VisitRepository(CloudflareD1Store(database))
    if second_recipient:
        timestamp = START.isoformat()
        await CloudflareD1Store(database).execute(
            Statement(
                """INSERT INTO recipients (id, line_subject, display_name,
                consented_at, friendship_checked_at, active, created_at) VALUES
                ('r2', 'synthetic-r2', 'Synthetic two', ?, ?, 1, ?)""",
                (timestamp, timestamp, timestamp),
            )
        )
        await CloudflareD1Store(database).execute(
            Statement(
                "INSERT INTO visit_recipients (visit_id, recipient_id, selected_at)"
                " VALUES ('v1', 'r2', ?)",
                (timestamp,),
            )
        )
        await accept_database_edits(gate)
    gate.hospital_reader_override = reader
    return gate, repository


async def queued(gate) -> list[tuple[str, str]]:
    snapshot = await gate.test_snapshot()
    return [
        (event["recipient_id"], event["event_kind"]) for event in snapshot["events"]
    ]
