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

The module also owns the reading stop, which covers one hospital whole in this
environment. A clear refusal holds until the captain clears it, a redirect until
the Taipei day ends. A reader reports either as a `SourceRefused` result and
keeps no stop of its own; the module records it, tells the captain, and every
read asks it first.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Awaitable, Callable, Mapping, Protocol, TypeVar

from next_is_you.access import Actor
from next_is_you.domain import Redirect, SourceRefused
from next_is_you.hospital_registry import HOSPITAL_REGISTRY
from next_is_you.refusal_catalog import RefusalCode
from next_is_you.storage import TAIPEI

# Storage keys. A deployed environment already holds the first two, so they
# keep their names (no migration).
_HOLD_KEY = "recovery_hold"
_REASON_KEY = "recovery_hold_reason"
_STARTED_AT_KEY = "recovery_hold_started_at"
_ALERT_FAILURE_KEY = "recovery_hold_alert_failure"
_RECONCILED_AT_KEY = "reconciled_at"
_READING_STOPS_KEY = "hospital_reading_stops"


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


class ReadingStopReason(StrEnum):
    """Why a hospital's reading stopped."""

    REFUSED = "refused"
    REDIRECTED = "redirected"


@dataclass(frozen=True, slots=True)
class ReadingStop:
    """A reading stop in force for one hospital.

    `redirect` is set for a redirect stop. `alert_failure` says why the captain's
    alert did not go out, and is None when LINE accepted it.
    """

    hospital: str
    reason: ReadingStopReason
    started_at: str
    redirect: Redirect | None = None
    alert_failure: str | None = None

    @property
    def refusal_code(self) -> RefusalCode:
        """What Start and the clinic picker answer while this stop holds."""
        if self.reason is ReadingStopReason.REDIRECTED:
            return RefusalCode.HOSPITAL_READING_PAUSED_TODAY
        return RefusalCode.HOSPITAL_READING_STOPPED

    def alert_text(self) -> str:
        """The captain's alert, which holds no patient data."""
        entry = HOSPITAL_REGISTRY.get(self.hospital)
        name = self.hospital if entry is None else entry.display_name
        if self.reason is ReadingStopReason.REDIRECTED:
            return f"今天暫停讀取{name}。\n原因：院方網頁轉到別的網址。明天會自動恢復。"
        return f"已停止讀取{name}。\n原因：院方拒絕讀取。在你清除之前不會再讀。"


_Read = TypeVar("_Read")

# Sends the captain one alert with this wording: None, or why it did not go out.
CaptainAlert = Callable[[str], Awaitable[str | None]]


def interruption_alert_text(reason: SendInterruptionReason) -> str:
    return f"LINE 通知已暫停發送。\n原因：{reason.text}"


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
        alert: CaptainAlert | None = None,
        claim: asyncio.Lock | None = None,
        alert_seconds: float = ALERT_TIMEOUT_SECONDS,
    ) -> None:
        self._storage = storage
        self._env = env
        # Tells the captain that an interruption or a reading stop started
        # (`captain_alert.py`). The send gate, which alone enters either, passes it.
        self._alert = alert
        self._alert_seconds = alert_seconds
        # Makes looking for an interruption or a stop and entering one a single step.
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
            sent, failure = await self._alert_captain(
                self._alert, interruption_alert_text(reason)
            )
            if sent:
                await self._record_alert(failure)
        return True

    async def _alert_captain(
        self, alert: CaptainAlert, text: str
    ) -> tuple[bool, str | None]:
        """Whether the alert came to an answer, and why it did not go out."""
        try:
            failure = await asyncio.wait_for(alert(text), self._alert_seconds)
        except Exception as error:
            print(
                json.dumps(
                    {"event": "captain_alert_failed", "error": type(error).__name__}
                )
            )
            return False, None
        if failure:
            print(json.dumps({"event": "captain_alert_failed", "reason": failure}))
        return True, failure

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

    async def resume_send(self, now: datetime) -> None:
        """End the interruption, in any environment (#241). Writes nothing when
        none is in force."""
        if await self.send_interruption() is None:
            return
        await self._storage.put(_HOLD_KEY, False)
        await self._storage.put(_REASON_KEY, "")
        await self._storage.put(_STARTED_AT_KEY, "")
        await self._storage.put(_ALERT_FAILURE_KEY, "")
        await self._storage.put(_RECONCILED_AT_KEY, now.isoformat())

    async def reading_stop(self, hospital: str, now: datetime) -> ReadingStop | None:
        """The reading stop in force for the hospital, or None to read."""
        return (await self.reading_stops(now)).get(hospital)

    async def reading_stops(self, now: datetime) -> dict[str, ReadingStop]:
        """Every stop in force, by hospital. A redirect stop ends with its day."""
        today = now.astimezone(TAIPEI).date()
        return {
            hospital: _stop_from(hospital, stored)
            for hospital, stored in (await self._stored_stops()).items()
            if _in_force(stored, today)
        }

    async def stop_reading(
        self, hospital: str, refused: SourceRefused, now: datetime
    ) -> bool:
        """Stop reading the hospital and tell the captain.

        A stop in force stays as it is and nothing is written, except that a
        clear refusal replaces a redirect stop, which would otherwise end.
        """
        reason = (
            ReadingStopReason.REFUSED
            if refused.redirect is None
            else ReadingStopReason.REDIRECTED
        )
        stop = ReadingStop(hospital, reason, now.isoformat(), refused.redirect)
        async with self._claim:
            current = await self.reading_stop(hospital, now)
            if current is not None and (
                current.reason is ReadingStopReason.REFUSED
                or reason is ReadingStopReason.REDIRECTED
            ):
                return False
            # Stored as unconfirmed, so a Worker cut short while alerting does
            # not leave a stop that reads as alerted.
            await self._put_stop(
                stop, AlertFailure.UNCONFIRMED if self._alert else None
            )
        if self._alert is not None:
            sent, failure = await self._alert_captain(self._alert, stop.alert_text())
            if sent:
                async with self._claim:
                    # While LINE was answering the captain may have cleared
                    # it, or a refusal replaced this redirect.
                    current = await self.reading_stop(hospital, now)
                    if current is not None and (
                        current.reason,
                        current.started_at,
                    ) == (stop.reason, stop.started_at):
                        await self._put_stop(stop, failure)
        return True

    async def clear_reading_stop(self, hospital: str) -> None:
        """End the hospital's stop, if one is stored. Sending is not touched."""
        async with self._claim:
            stops = await self._stored_stops()
            if stops.pop(hospital, None) is not None:
                await self._storage.put(_READING_STOPS_KEY, json.dumps(stops))

    async def end_reading_stops_before(self, today: date) -> bool:
        """Drop the redirect stops of days that are over. Nothing is written when none is."""
        stops = await self._stored_stops()
        kept = {
            hospital: stop for hospital, stop in stops.items() if _in_force(stop, today)
        }
        if kept == stops:
            return False
        await self._storage.put(_READING_STOPS_KEY, json.dumps(kept))
        return True

    async def read_hospital(
        self,
        hospital: str,
        now: datetime,
        read: Callable[[], Awaitable[_Read]],
    ) -> _Read | SourceRefused:
        """Run a read of the hospital unless a stop holds it, and record a refusal."""
        stop = await self.reading_stop(hospital, now)
        if stop is not None:
            return SourceRefused(stop.redirect)
        result = await read()
        if isinstance(result, SourceRefused):
            await self.stop_reading(hospital, result, now)
        return result

    async def _put_stop(self, stop: ReadingStop, alert_failure: str | None) -> None:
        stops = await self._stored_stops()
        redirect = stop.redirect
        stops[stop.hospital] = {
            "reason": stop.reason.value,
            "started_at": stop.started_at,
            "alert_failure": str(alert_failure) if alert_failure else "",
        } | (
            {}
            if redirect is None
            else {
                "status": redirect.status,
                "same_host": redirect.same_host,
                "same_path": redirect.same_path,
            }
        )
        await self._storage.put(_READING_STOPS_KEY, json.dumps(stops))

    async def _stored_stops(self) -> dict[str, Any]:
        try:
            loaded = json.loads(await self._storage.get(_READING_STOPS_KEY) or "{}")
        except (TypeError, ValueError):
            return {}
        return loaded if isinstance(loaded, dict) else {}


def _in_force(stored: Mapping[str, Any], today: date) -> bool:
    if stored.get("reason") != ReadingStopReason.REDIRECTED:
        return True
    started = datetime.fromisoformat(str(stored["started_at"]))
    return started.astimezone(TAIPEI).date() == today


def _stop_from(hospital: str, stored: Mapping[str, Any]) -> ReadingStop:
    reason = ReadingStopReason(stored["reason"])
    redirect = (
        Redirect(stored["status"], stored["same_host"], stored["same_path"])
        if reason is ReadingStopReason.REDIRECTED
        else None
    )
    return ReadingStop(
        hospital,
        reason,
        str(stored["started_at"]),
        redirect,
        stored.get("alert_failure") or None,
    )


def env_field(value: Any, key: str, default: Any = None) -> Any:
    """One setting of the Worker env, whether it is a mapping or an object."""
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default) if value is not None else default
