"""The daily recheck against a real reader object, on a fake clock (#369, #343)."""

from __future__ import annotations

from datetime import datetime, timedelta

from next_is_you.domain import ClinicMatch, MatchQuery
from next_is_you.paused_service import ReadEntry
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.schedule_reader_client import ReaderWorkerReaders
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from ntuh_reader_support import FakeSource
from reader_alarm_support import CAPTURE_NOW, FakeClock, fire_alarms, stepped
from send_gate_support import LocalContext, LocalDurableStorage, a_paused_service


class _Stub:
    """The object as the binding reaches it: only the RPC methods cross."""

    def __init__(self, harness: RecheckHarness) -> None:
        self._harness = harness

    async def recheck_rpc(self, request_json: str) -> str:
        return await self._harness.worker.recheck_rpc(request_json)


class RecheckNamespace:
    def __init__(self, harness: RecheckHarness) -> None:
        self.stub = _Stub(harness)
        self.names: list[str] = []

    def getByName(self, name: str) -> _Stub:
        self.names.append(name)
        return self.stub


class RecheckHarness:
    def __init__(self, source: FakeSource) -> None:
        self.clock = FakeClock(CAPTURE_NOW)
        self.storage = LocalDurableStorage()
        self.source = source
        self.worker = stepped(
            ClinicScheduleReader(LocalContext(self.storage), {}), self.clock
        )
        self.worker.fetcher = source
        self.alarm_times: list[datetime] = []
        self.namespace = RecheckNamespace(self)
        self.check = ScheduleCheck(
            ReaderWorkerReaders(self.namespace), a_paused_service()
        )
        self._asked_before = 0

    def use(self, source: FakeSource) -> None:
        """The hospital now answers as `source` does."""
        self._asked_before = self.page_requests()
        self.source = source
        self.restart()  # the object keeps the fetcher it first read with

    def restart(self) -> None:
        """A new object over the same storage, as after an eviction."""
        old = self.worker
        self.worker = stepped(
            ClinicScheduleReader(LocalContext(self.storage), {}), self.clock
        )
        self.worker.open_sql = old.open_sql
        self.worker.fetcher = self.source

    def page_requests(self) -> int:
        asked = len([r for r in self.source.requests if "Schedule" in r.url])
        return self._asked_before + asked

    async def tick(self, query: MatchQuery) -> ClinicMatch:
        return await self.check.match_clinic(
            query, self.clock.now, ReadEntry.DAILY_RECHECK
        )

    async def fire_alarms(self, late: timedelta = timedelta(0)) -> int:
        return await fire_alarms(
            self.worker, self.storage, self.clock, late, self.alarm_times.append
        )
