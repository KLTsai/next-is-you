"""A reader object whose answers a test scripts, bound as `SCHEDULE_READER` (#418).

The schedule check reads a clinic schedule only through the reader object's
client, so a test that scripts a hospital's answers (a match, a roster, a read
that refuses) scripts them at the object's boundary: the real client, the wire
format and the schedule check run, and only the object's own reading is
replaced. A test that needs a real page reads it through a real
`ClinicScheduleReader` instead (`stepped_start_support.ReaderNamespace`).
"""

from __future__ import annotations

import json
from typing import Any

from next_is_you import schedule_wire as wire
from next_is_you.domain import ScheduleReader, SourceRefused


class ScriptedReaderObject:
    """The object's three calls, answered by a `ScheduleReader` double."""

    def __init__(self, reader: ScheduleReader) -> None:
        self.reader = reader
        self.names: list[str] = []

    async def answer_rpc(self, request_json: str) -> str:
        return await self._answer(request_json, refusal_at_top=False)

    async def recheck_rpc(self, request_json: str) -> str:
        return await self._answer(request_json, refusal_at_top=True)

    async def advance_rpc(self, request_json: str) -> str:
        return json.dumps({"read": wire.DONE})

    async def _answer(self, request_json: str, *, refusal_at_top: bool) -> str:
        operation, query, now = wire.decode_request(request_json)
        result = await wire.run_operation(self.reader, operation, query, now)
        if refusal_at_top and isinstance(result, SourceRefused):
            # The daily recheck's refusal is not a stored read's answer.
            return json.dumps(wire.REFUSED)
        return wire.encode_timed(now, wire.encode_answer(result), None)


class ScriptedReaderNamespace:
    """The `SCHEDULE_READER` binding: every name reaches the one scripted object."""

    def __init__(self, reader: ScheduleReader) -> None:
        self.object = ScriptedReaderObject(reader)

    def getByName(self, name: str) -> Any:
        self.object.names.append(name)
        return self.object
