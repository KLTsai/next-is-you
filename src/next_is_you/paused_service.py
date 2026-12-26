"""Whether this environment may send right now (the paused service module).

One in-process module owns the send state: live or not live, the send
interruption with its reason, the transitions into and out of an interruption,
and who may enter or end one. Every send and every "can it send" question asks
it, and nothing else reads or writes its storage.

Its storage is the send gate's Durable Object storage, the only adapter. How a
send enters an interruption stays ADR 0007's guarded write, and the digest save
after the gate's own writes stays in the gated store; neither is a transition
here. It also says whether the pre-live read, the one exception to "not live
reads no hospital", may run (#426).

The module also owns the reading stop: a hospital source that refused a read is
left alone for the rest of that Taipei day. A reader reports the refusal as a
`SourceRefused` result and keeps no stop of its own; the module records it,
and every read entry asks it before reading.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Awaitable, Callable, Mapping, Protocol, TypeVar

from next_is_you.access import Actor
from next_is_you.domain import ClinicScope, ClinicSession, SourceRefused

# Storage keys. A deployed environment already holds the first two, so they
# keep their names (no migration).
_HOLD_KEY = "recovery_hold"
_REASON_KEY = "recovery_hold_reason"
_STARTED_AT_KEY = "recovery_hold_started_at"
_ALERT_FAILURE_KEY = "recovery_hold_alert_failure"
_RECONCILED_AT_KEY = "reconciled_at"
_READING_STOPS_KEY = "reading_stops"


class DurableStorage(Protocol):
    """The slice of the send gate's Durable Object storage this module uses."""

    async def get(self, key: str) -> Any: ...

    async def put(self, key: str, value: Any) -> None: ...


class SendInterruptionReason(StrEnum):
    """Why a send was interrupted: every cause records one."""

    MANUAL_HOLD = "manual_hold"
    LEDGER_MISMATCH = "d1_ledger_mismatch"
    LEDGER_CHANGED_DURING_SEND = "d1_ledger_changed_during_send"
    OUTBOX_SETTLEMENT_MISSING = "outbox_settlement_missing"

    @property
    def text(self) -> str:
        return _REASON_TEXT[self]


# The captain's wording (#438), one per cause: the alert, the status and the
# paused-service panel all show it. The two ledger texts never say someone
# changed or restored the send record: the gate's own failed writes (ADR 0007
# cases 2-4) enter an interruption too.
_REASON_TEXT = {
    SendInterruptionReason.MANUAL_HOLD: "手動暫停了發送。",
    SendInterruptionReason.LEDGER_MISMATCH: "發送紀錄有變動，系統無法確認原因。",
    SendInterruptionReason.LEDGER_CHANGED_DURING_SEND: (
        "發送途中，發送紀錄有變動，系統無法確認原因。"
    ),
    SendInterruptionReason.OUTBOX_SETTLEMENT_MISSING: (
        "有一則 LINE 通知發送後，結果沒有記錄下來。"
    ),
}
_NO_REASON_TEXT = "沒有記錄到原因。"


class AlertFailure(StrEnum):
    """Why LINE did not take the alert, beyond the captain and sender reasons."""

    CAPTAIN_ID_INVALID = "captain_id_invalid"
    MONTHLY_LIMIT = "monthly_limit_reached"
    REFUSED = "line_refused"
    # A timeout, a 5xx or a broken call: LINE may or may not have taken it.
    UNCONFIRMED = "line_unconfirmed"


# One alert attempt, the bot info lookup and the push together. It bounds how
# long a LINE call that never answers can hold a tick or a gate call.
ALERT_TIMEOUT_SECONDS: float = 10


def reason_text(reason: str) -> str:
    """The wording for a stored reason code, an unknown or empty one included."""
    try:
        return SendInterruptionReason(reason).text
    except ValueError:
        return _NO_REASON_TEXT


@dataclass(frozen=True, slots=True)
class SendInterruption:
    """An interruption in force.

    The reason and start time are empty for an interruption stored before they
    were recorded. `alert_failure` says why the captain's alert did not go out,
    and is None when LINE accepted it, or when the interruption started before
    there was an alert, so none was sent.
    """

    reason: str
    started_at: str | None = None
    alert_failure: str | None = None


class ReadEntry(StrEnum):
    """Each way the main Worker reads a hospital, so each asks the module by name."""

    SCHEDULED_PROGRESS = "scheduled_progress"
    START_PROGRESS = "start_progress"
    CLINIC_PICKER = "clinic_picker"
    START_SCHEDULE = "start_schedule"
    DAILY_RECHECK = "daily_recheck"
    PRE_LIVE_DETAIL = "pre_live_detail"
    PRE_LIVE_SCHEDULE = "pre_live_schedule"


# Today's answer (#179 widens it): a reading stop holds back the progress reads
# only, and the captain's pre-live reads of either page. The schedule reads for
# organizers (picker, Start's schedule check, the daily recheck) still go ahead.
_HELD_BY_READING_STOP = frozenset(
    (
        ReadEntry.SCHEDULED_PROGRESS,
        ReadEntry.START_PROGRESS,
        ReadEntry.PRE_LIVE_DETAIL,
        ReadEntry.PRE_LIVE_SCHEDULE,
    )
)


class ReadingStopReason(StrEnum):
    """Why reading stopped. Today a refused read is the only cause."""

    ACCESS_DENIED = "access_denied"


@dataclass(frozen=True, slots=True)
class ReadSource:
    """The part of a hospital one reading stop covers: a department's session."""

    hospital: str
    department_code: str
    session: ClinicSession | None

    @classmethod
    def of(cls, scope: ClinicScope) -> "ReadSource":
        return cls(scope.hospital, scope.department_code, scope.session)

    def stop_key(self, day: date) -> str:
        session = self.session.value if self.session is not None else "*"
        return f"{self.hospital}|{self.department_code}|{session}|{day}"


@dataclass(frozen=True, slots=True)
class ReadingStop:
    reason: str


_Read = TypeVar("_Read")

# Sends the captain's alert for a cause: None, or why it did not go out.
CaptainAlert = Callable[[SendInterruptionReason], Awaitable[str | None]]


def committed_live(env: Any) -> bool:
    """Whether the environment is live (GLOSSARY.md: Live), from its committed config.

    `NIY_LIVE` is a var in the environment's own `wrangler.*.jsonc`, so every
    deploy writes the committed value (#237). Only the exact string "true" is
    live; anything else, a missing value included, is not.
    """
    return env_field(env, "NIY_LIVE", "") == "true"


def local_test_mode(env: Any) -> bool:
    value = env_field(env, "NIY006_LOCAL_TEST_MODE", "")
    return (
        str(env_field(env, "NIY_ENVIRONMENT", "")) == "local-test" and str(value) == "1"
    )


def may_change_send_interruption(actor: Actor) -> bool:
    """Whether this actor may enter or end a send interruption by hand.

    Only the captain may. Organizers get neither interrupt nor resume.
    """
    return actor.is_captain


class PausedService:
    def __init__(
        self,
        storage: DurableStorage,
        env: Any,
        held: frozenset[ReadEntry] = _HELD_BY_READING_STOP,
        alert: CaptainAlert | None = None,
        claim: asyncio.Lock | None = None,
        alert_seconds: float = ALERT_TIMEOUT_SECONDS,
    ) -> None:
        self._storage = storage
        self._env = env
        # The read entries a reading stop holds back; today's rule by default.
        self._held = held
        # Tells the captain that an interruption started (`captain_alert.py`).
        # Only the send gate, which alone enters one, passes it.
        self._alert = alert
        self._alert_seconds = alert_seconds
        # Makes looking for an interruption and entering one a single step.
        # Callers that build a module per call pass one lock to all of them.
        self._claim = claim or asyncio.Lock()

    @property
    def live(self) -> bool:
        return committed_live(self._env)

    @property
    def local_test(self) -> bool:
        return local_test_mode(self._env)

    @property
    def may_pre_live_read(self) -> bool:
        """Whether the captain may start a pre-live read here (#426).

        Only before the environment is live. A local rehearsal runs one only
        when it was asked to use the real reader, as for every other read.
        """
        if self.local_test:
            return str(env_field(self._env, "NTUH_READER_ENABLED", "")) == "1"
        return not self.live

    async def send_interruption(self) -> SendInterruption | None:
        """The interruption in force, or None. Not being live is not one."""
        if (await self._storage.get(_HOLD_KEY)) is not True:
            return None
        return SendInterruption(
            str(await self._storage.get(_REASON_KEY) or ""),
            (await self._storage.get(_STARTED_AT_KEY)) or None,
            (await self._storage.get(_ALERT_FAILURE_KEY)) or None,
        )

    async def may_send(self) -> bool:
        """Whether a send may go out now.

        Only a live environment (its committed config) or the synthetic local
        rehearsal can send, and never during an interruption; a token or a
        resume request cannot make an environment live.
        """
        can_send = self.local_test or self.live
        return can_send and await self.send_interruption() is None

    async def interrupt_send(
        self, reason: SendInterruptionReason, now: datetime
    ) -> bool:
        """Enter an interruption: the one entry every cause goes through.

        While one is in force, its first reason and start time stay; a later
        cause goes to the Worker log only, and this returns False. A new one
        alerts the captain once; a failed alert is recorded and never raised.
        """
        async with self._claim:
            if await self.send_interruption() is not None:
                print(
                    json.dumps(
                        {"event": "send_interruption_ignored", "reason": reason.value}
                    )
                )
                return False
            if self._alert is not None:
                # Stored before the hold, so a Worker cut short at any point
                # does not leave an interruption that reads as alerted.
                await self._record_alert(AlertFailure.UNCONFIRMED)
            await self._storage.put(_HOLD_KEY, True)
            await self._storage.put(_REASON_KEY, reason.value)
            await self._storage.put(_STARTED_AT_KEY, now.isoformat())
        if self._alert is not None:
            await self._alert_captain(self._alert, reason)
        return True

    async def _alert_captain(
        self, alert: CaptainAlert, reason: SendInterruptionReason
    ) -> None:
        try:
            failure = await asyncio.wait_for(alert(reason), self._alert_seconds)
        except Exception as error:
            print(
                json.dumps(
                    {"event": "captain_alert_failed", "error": type(error).__name__}
                )
            )
            return
        await self._record_alert(failure)
        if failure:
            print(json.dumps({"event": "captain_alert_failed", "reason": failure}))

    async def _record_alert(self, failure: str | None) -> None:
        """Keep how the alert went. A failed write never stops an interruption."""
        try:
            await self._storage.put(_ALERT_FAILURE_KEY, str(failure or ""))
        except Exception as error:
            print(
                json.dumps(
                    {
                        "event": "captain_alert_record_failed",
                        "error": type(error).__name__,
                    }
                )
            )

    async def can_resume_send(self) -> bool:
        """Whether there is an interruption to end, in any environment (#241)."""
        return await self.send_interruption() is not None

    async def resume_send(self, now: datetime) -> bool:
        """End the interruption. With none in force it succeeds and writes nothing."""
        if not await self.can_resume_send():
            return True
        await self._storage.put(_HOLD_KEY, False)
        await self._storage.put(_REASON_KEY, "")
        await self._storage.put(_STARTED_AT_KEY, "")
        await self._storage.put(_ALERT_FAILURE_KEY, "")
        await self._storage.put(_RECONCILED_AT_KEY, now.isoformat())
        return True

    async def reading_stop(
        self, entry: ReadEntry, source: ReadSource, day: date
    ) -> ReadingStop | None:
        """The reading stop that holds back this read entry, or None to read."""
        if entry not in self._held:
            return None
        recorded = (await self._reading_stops()).get(source.stop_key(day))
        if recorded is None:
            return None
        return ReadingStop(str(recorded.get("reason", "")))

    async def stop_reading(
        self, source: ReadSource, day: date, reason: ReadingStopReason
    ) -> bool:
        """Enter a reading stop for the day. Refused, and nothing written, when in force."""
        stops = await self._reading_stops()
        key = source.stop_key(day)
        if key in stops:
            return False
        stops[key] = {"reason": reason.value}
        await self._storage.put(_READING_STOPS_KEY, json.dumps(stops))
        return True

    async def end_reading_stops_before(self, today: date) -> bool:
        """Leave the stops of days that are over. Nothing is written when none is."""
        stops = await self._reading_stops()
        kept = {key: stop for key, stop in stops.items() if key.endswith(f"|{today}")}
        if kept == stops:
            return False
        await self._storage.put(_READING_STOPS_KEY, json.dumps(kept))
        return True

    async def read_progress(
        self,
        entry: ReadEntry,
        scope: ClinicScope,
        read: Callable[[], Awaitable[_Read]],
    ) -> _Read | SourceRefused:
        """Run a progress read unless a stop holds it, and record a refusal it reports."""
        return await self.read_source(
            entry, ReadSource.of(scope), scope.visit_date, read
        )

    async def read_source(
        self,
        entry: ReadEntry,
        source: ReadSource,
        day: date,
        read: Callable[[], Awaitable[_Read]],
    ) -> _Read | SourceRefused:
        """Run a read of a source unless a stop holds it, and record a refusal it reports."""
        if await self.reading_stop(entry, source, day) is not None:
            return SourceRefused()
        result = await read()
        if isinstance(result, SourceRefused):
            await self.stop_reading(source, day, ReadingStopReason.ACCESS_DENIED)
        return result

    async def _reading_stops(self) -> dict[str, Any]:
        try:
            loaded = json.loads(await self._storage.get(_READING_STOPS_KEY) or "{}")
        except (TypeError, ValueError):
            return {}
        return loaded if isinstance(loaded, dict) else {}


def env_field(value: Any, key: str, default: Any = None) -> Any:
    """One setting of the Worker env, whether it is a mapping or an object."""
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default) if value is not None else default
