"""The clinic schedule operations asked of a real reader object, as a page drives them (#418).

`ScheduleView` answers `list_clinics`, `offered_sessions` and `match_clinic` for a
test of a hospital's matching rules, the way a deployed environment does: from
the reader object's stored read. A call that needs a schedule the object does
not hold steps one read of the scripted source to its end (the organizer page's
steps), then asks again, so what the rules answer is what the object stores and
decodes, not a whole page parsed in one call. Only the clock is the test's.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from next_is_you import schedule_wire as wire
from next_is_you.domain import (
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    MatchQuery,
    RosterQuery,
    SourceRefused,
)
from next_is_you.ntuh_reader import NtuhProgressReader
from next_is_you.schedule_reader_client import ReaderWorkerSchedule
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from reader_alarm_support import FakeClock, stepped
from send_gate_support import LocalContext, LocalDurableStorage


class _Namespace:
    def __init__(self, worker: ClinicScheduleReader) -> None:
        self.worker = worker

    def getByName(self, name: str) -> ClinicScheduleReader:
        return self.worker


async def _always() -> bool:
    return True


class ScheduleView:
    def __init__(self, source: Any, start: datetime | None = None) -> None:
        self.clock = FakeClock(start or datetime(2026, 1, 1).astimezone())
        self.worker = stepped(
            ClinicScheduleReader(LocalContext(LocalDurableStorage()), {}), self.clock
        )
        self.worker.fetcher = source
        self._client = ReaderWorkerSchedule(_Namespace(self.worker))

    async def list_clinics(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | SourceRefused:
        text = await self._answer(wire.LIST_CLINICS, query, now)
        return wire.decode_roster(text)

    async def offered_sessions(
        self, query: RosterQuery, now: datetime
    ) -> frozenset[ClinicSession] | SourceRefused | None:
        text = await self._answer(wire.OFFERED_SESSIONS, query, now)
        return wire.decode_sessions(text)

    async def match_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        return wire.decode_match(await self._answer(wire.MATCH_CLINIC, query, now))

    async def match_today(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        return wire.decode_match(await self._answer(wire.MATCH_TODAY, query, now))

    async def match_live_list(self, query: MatchQuery) -> ClinicMatch | SourceRefused:
        reader = NtuhProgressReader(LocalDurableStorage(), self.worker.fetcher)
        return await reader.match_live_list(query)

    async def _answer(
        self, operation: str, query: RosterQuery | MatchQuery, now: datetime
    ) -> str:
        self.clock.now = now
        stub = self.worker
        text = await stub.answer_rpc(wire.encode_request(operation, query, now))
        assert not wire.is_unsupported(text), (
            "the reader object does not know the hospital"
        )
        if wire.decode_timed(text) is None:
            for _ in range(200):
                step = await self._client.advance(
                    query.hospital, query.department_code, _always, now.isoformat()
                )
                if step == wire.DONE:
                    break
            else:
                raise AssertionError("the read does not end")
            text = await stub.answer_rpc(
                wire.encode_request(operation, query, now, after_read=True)
            )
        timed = wire.decode_timed(text)
        assert timed is not None, "the reader object answered no read after its steps"
        return timed[1]
