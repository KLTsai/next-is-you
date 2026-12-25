"""What every module that writes to D1 shares: statements, the store, time."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Protocol, Sequence
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
UTC = timezone.utc
# LINE forgets a retry key after a day; a later request could send a second copy.
LINE_RETRY_WINDOW = timedelta(hours=24)


# `Statement.operation` of the writes the send gate does not save straight to its
# send record (ADR 0007). One changes nothing the record's digest covers. A send
# result is saved only after the gate has checked what changed during the request.
OUTSIDE_SEND_RECORD = "outside_send_record"
SEND_RESULT = "send_result"


@dataclass(frozen=True, slots=True)
class Statement:
    sql: str
    values: tuple[Any, ...] = ()
    operation: str | None = None


class SqlStore(Protocol):
    async def execute(self, statement: Statement) -> int: ...

    async def fetch_all(self, statement: Statement) -> list[Mapping[str, Any]]: ...

    async def batch(self, statements: Sequence[Statement]) -> list[int]: ...

    async def fetch_batch(
        self, statements: Sequence[Statement]
    ) -> list[list[Mapping[str, Any]]]: ...


def outbox_payload(text: str) -> str:
    """An outbox message's `payload_json`."""
    return json.dumps({"text": text}, ensure_ascii=False, separators=(",", ":"))


def iso_utc(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
