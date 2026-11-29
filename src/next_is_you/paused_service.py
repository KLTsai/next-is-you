"""Whether this environment may send right now (the paused service module).

One in-process module owns the send state: live or not live, the send
interruption with its reason, the transitions into and out of an interruption,
and who may enter or end one. Every send and every "can it send" question asks
it, and nothing else reads or writes its storage.

Its storage is the send gate's Durable Object storage, the only adapter. How a
send enters an interruption stays ADR 0007's guarded write, and the digest save
after the gate's own writes stays in the gated store; neither is a transition
here. The pre-live read (#242) and the reading stop (#260) join this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Mapping, Protocol

from next_is_you.access import Actor

# Storage keys. A deployed environment already holds the first two, so they
# keep their names (no migration).
_HOLD_KEY = "recovery_hold"
_REASON_KEY = "recovery_hold_reason"
_RECONCILED_AT_KEY = "reconciled_at"


class DurableStorage(Protocol):
    """The slice of the send gate's Durable Object storage this module uses."""

    async def get(self, key: str) -> Any: ...

    async def put(self, key: str, value: Any) -> None: ...


class SendInterruptionReason(StrEnum):
    """Why a send was interrupted, for the causes that record one today."""

    LEDGER_MISMATCH = "d1_ledger_mismatch"
    LEDGER_CHANGED_DURING_SEND = "d1_ledger_changed_during_send"


@dataclass(frozen=True, slots=True)
class SendInterruption:
    """An interruption in force. The reason is empty when its cause stores none."""

    reason: str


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

    Today an organizer may, the captain included (#238 narrows it).
    """
    return actor.is_organizer


class PausedService:
    def __init__(self, storage: DurableStorage, env: Any) -> None:
        self._storage = storage
        self._env = env

    @property
    def live(self) -> bool:
        return committed_live(self._env)

    @property
    def local_test(self) -> bool:
        return local_test_mode(self._env)

    async def send_interruption(self) -> SendInterruption | None:
        """The interruption in force, or None. Not being live is not one."""
        if (await self._storage.get(_HOLD_KEY)) is not True:
            return None
        return SendInterruption(str(await self._storage.get(_REASON_KEY) or ""))

    async def may_send(self) -> bool:
        """Whether a send may go out now.

        Only a live environment (its committed config) or the synthetic local
        rehearsal can send, and never during an interruption; a token or a
        resume request cannot make an environment live.
        """
        can_send = self.local_test or self.live
        return can_send and await self.send_interruption() is None

    async def interrupt_send(
        self, reason: SendInterruptionReason | None = None
    ) -> None:
        """Enter an interruption. Without a reason, an earlier reason stays."""
        await self._storage.put(_HOLD_KEY, True)
        if reason is not None:
            await self._storage.put(_REASON_KEY, reason.value)

    async def can_resume_send(self) -> bool:
        return self.local_test and await self.send_interruption() is not None

    async def resume_send(self, now: datetime) -> bool:
        """End the interruption. Refused, and nothing written, when it cannot end."""
        if not await self.can_resume_send():
            return False
        await self._storage.put(_HOLD_KEY, False)
        await self._storage.put(_REASON_KEY, "")
        await self._storage.put(_RECONCILED_AT_KEY, now.isoformat())
        return True


def env_field(value: Any, key: str, default: Any = None) -> Any:
    """One setting of the Worker env, whether it is a mapping or an object."""
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default) if value is not None else default
