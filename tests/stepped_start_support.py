"""A send gate bound to a real reader object, whose read a test steps by hand (#368).

The schedule page is the committed 眼科 capture (ADR 0006) at the moment it was
taken, since the stepped scan reads real page bytes.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from next_is_you.domain import ClinicSession, MatchQuery
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.schedule_reader_client import BINDING, ReaderWorkerSchedule
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from ntuh_reader_support import FakeSource, gate_with_visit, seed_ntuh_at
from reader_alarm_support import (
    CAPTURE_NOW,
    FakeClock,
    capture_body,
    capture_match,
    stepped,
    streamed,
)
from send_gate_support import LocalContext, LocalDurableStorage

# A clinic the capture lists on a later day.
LISTED: MatchQuery = capture_match("oph")


def schedule_source(page: Any = None) -> FakeSource:
    """A hospital whose schedule GET streams the captured schedule page."""
    return FakeSource(schedule=page or streamed(capture_body("oph")))


class ReaderNamespace:
    """The `SCHEDULE_READER` binding: every name reaches the one reader object."""

    def __init__(self, source: FakeSource, clock: FakeClock) -> None:
        self.worker = stepped(
            ClinicScheduleReader(LocalContext(LocalDurableStorage()), {}), clock
        )
        self.worker.fetcher = source
        self.names: list[str] = []

    def getByName(self, name: str) -> ClinicScheduleReader:
        self.names.append(name)
        return self.worker


async def completed_read(
    source: FakeSource, clock: FakeClock | None = None, department: str = "OPH"
) -> ReaderNamespace:
    """A reader object that has stepped one read of `source` to its end."""
    namespace = ReaderNamespace(source, clock or FakeClock(CAPTURE_NOW))
    client = ReaderWorkerSchedule(namespace)

    async def may_read_hospital() -> bool:
        return True

    for _ in range(200):
        step = await client.advance("ntuh-main", department, may_read_hospital)
        if step == "done":
            return namespace
    raise AssertionError("the read does not end")


class SteppedStartHarness:
    """One draft, its gate and the reader the gate and the page's steps reach."""

    def __init__(self, database: Any, gate: Any, namespace: ReaderNamespace) -> None:
        self.database = database
        self.gate = gate
        self.namespace = namespace
        self.source: FakeSource = namespace.worker.fetcher
        self.clock: FakeClock = namespace.worker.clock
        # The `since` of the read the picker's page was last told to step.
        self.picker_since = ""

    @classmethod
    async def with_draft(
        cls,
        source: FakeSource | None = None,
        *,
        visit_day: Any = LISTED.visit_date,
        session: ClinicSession = LISTED.session,
    ) -> "SteppedStartHarness":
        source = source or schedule_source()
        namespace = ReaderNamespace(source, FakeClock(CAPTURE_NOW))
        database, gate = await gate_with_visit(source, driven=False)
        gate.env[BINDING] = namespace
        await seed_ntuh_at(
            database,
            gate,
            "visit",
            visit_day,
            clinic_code=LISTED.clinic_code,
            session=session.value,
            patient=6,
        )
        return cls(database, gate, namespace)

    async def start(self, schedule_read: str = "") -> dict[str, Any]:
        return await self.gate.start_visit(
            "visit", self.clock.now.isoformat(), schedule_read
        )

    async def step(self, since: str = "") -> str:
        """One step request, as the main Worker sends it for the page."""
        return await ReaderWorkerSchedule(self.namespace).advance(
            "ntuh-main", "OPH", partial(self.gate.may_read_hospital, "ntuh-main"), since
        )

    async def read_to_the_end(self) -> int:
        for count in range(1, 100):
            if await self.step() == "done":
                return count
        raise AssertionError("the read does not end")

    async def visit(self) -> tuple[str, str, str]:
        repository = VisitRepository(CloudflareD1Store(self.database))
        row = await repository.get_visit("visit")
        return (
            row["state"],
            row["latest_source_read_status"],
            row["latest_source_read_reason"],
        )
