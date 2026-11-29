"""System-wide Durable Object gate for scheduler and close actions."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Sequence, get_args

from next_is_you.line_messaging import (
    LineBotInfoClient,
    LinePushClient,
    LinePushHttpResponse,
    LinePushTransport,
    WorkersLineBotInfoClient,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.storage import TAIPEI, Statement
from next_is_you.visit_lifecycle import (
    ACTIVE,
    STOPPED,
    STOPPING,
    can_reopen_for_correction,
    can_start,
    can_stop,
    visit_cutoff,
)
from next_is_you.domain import (
    CallKind,
    ClinicRoster,
    ClinicScope,
    ClinicSession,
    ExpectedCall,
    HospitalReader,
    MatchKind,
    MatchQuery,
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    RosterQuery,
    SourceCapability,
)
from next_is_you.hospital_registry import (
    ReaderDeps,
    RegistryHospitalReader,
    capability_of,
    forget_other_days,
    require_registered,
)
from next_is_you.ntuh_reader import WorkersFetcher
from next_is_you.refusal_catalog import RefusalCode
from next_is_you.scheduler import LifecycleCounts, OutboxScheduler, TickPlan
from next_is_you.persistence import OUTSIDE_SEND_RECORD, SEND_RESULT

try:
    from workers import DurableObject as _DurableObjectBase
except ModuleNotFoundError as error:
    if error.name != "js":
        raise

    class _DurableObjectBase:
        def __init__(self, ctx: Any, env: Any) -> None:
            self.ctx = ctx
            self.env = env


# ADR 0005: the alarm drives the tick. A visit that is running keeps the
# one-minute cadence the reader expects; otherwise lifecycle chores run on a
# slower alarm.
ACTIVE_ALARM_DELAY = timedelta(minutes=1)
IDLE_ALARM_DELAY = timedelta(minutes=5)


class SystemSendGate(_DurableObjectBase):
    """One SQLite-backed Durable Object serializes every send and close action."""

    def __init__(self, ctx: Any, env: Any) -> None:
        super().__init__(ctx, env)
        self._lock = asyncio.Lock()
        self._stop_transition_lock = asyncio.Lock()
        self._test_request_started = asyncio.Event()
        self._test_request_release = asyncio.Event()

    async def alarm(self, alarm_info: Any = None) -> None:
        await self.alarm_tick()

    async def alarm_tick(self, now: str | None = None) -> dict[str, Any]:
        """Run one tick from the Durable Object alarm (ADR 0005).

        The next alarm is set before the tick runs, so a tick that is cut
        short still leaves the chain in place. The slow alarm goes first, so
        even a failed running-visit check leaves one.
        """
        tick_time = _datetime(now)
        await self._set_alarm(tick_time + IDLE_ALARM_DELAY)
        if await self._repository().has_running_visit():
            await self._set_alarm(tick_time + ACTIVE_ALARM_DELAY)
        return await self.scheduled_tick(now)

    async def ensure_alarm(self, now: str | None = None) -> None:
        """Watchdog for the Cron (ADR 0005): restore a missing alarm, never tick.

        It touches only this object's alarm, so a Worker invocation cut short
        while calling it cannot leave D1 or a tick half done.
        """
        if await self.ctx.storage.getAlarm() is None:
            await self._set_alarm(_datetime(now))

    async def _set_alarm(self, at: datetime, *, only_if_earlier: bool = False) -> None:
        due = _epoch_ms(at)
        current = await self.ctx.storage.getAlarm() if only_if_earlier else None
        if current is None or current > due:
            await self.ctx.storage.setAlarm(due)

    async def scheduled_tick(self, now: str | None = None) -> dict[str, Any]:
        result = await self._scheduled_tick(_datetime(now), now is not None)
        print(json.dumps({"event": "scheduled_tick", **result}))
        return result

    async def _scheduled_tick(
        self, tick_time: datetime, fixed_clock: bool
    ) -> dict[str, Any]:
        async with self._lock:
            await self._forget_other_days(tick_time)
            # A recovery hold freezes everything the ledger covers until the
            # captain reconciles; expired drafts are outside it and still go.
            if await self._recovery_held():
                return _held_result(await self._delete_expired_drafts(tick_time))
            if not await self._check_ledger():
                return {
                    **_held_result(await self._delete_expired_drafts(tick_time)),
                    "reason": "d1_ledger_mismatch",
                }
            clock = self.clock or (
                (lambda: tick_time)
                if fixed_clock
                else lambda: datetime.now(timezone.utc)
            )
            cleaned = await self._scheduler(clock, None).run_lifecycle(tick_time)
            line, unavailable = await self._line_sender()
            if line is None:
                # Not live, or no LINE token of this environment's own Official
                # Account: nothing below may read a hospital or call LINE.
                return {**_held_result(cleaned), "line_unavailable_reason": unavailable}
            scheduler = self._scheduler(clock, line)
            plan = await scheduler.prepare_tick(tick_time)

        result = {**_plan_result(plan), **asdict(cleaned)}
        for event_id in plan.event_ids:
            async with self._lock:
                if await self._held():
                    break
                if not await self._check_ledger():
                    break
                # Cleared before a send, not after: nothing then stands between
                # a checked result and saving it.
                await self._clear_request_context()
                outcome = await scheduler.send_event(
                    event_id,
                    before_request=self._before_request,
                )
                if outcome.started:
                    result["requests_started"] += 1
                    result[outcome.outcome] += 1
                if not outcome.settled:
                    await self.ctx.storage.put("recovery_hold", True)
                    result["held"] = True
                    result["reason"] = "outbox_settlement_missing"
                    break
                if outcome.started:
                    if not await self._request_ledger_matches(event_id):
                        await self.ctx.storage.put("recovery_hold", True)
                        await self.ctx.storage.put(
                            "recovery_hold_reason", "d1_ledger_changed_during_send"
                        )
                        result["held"] = True
                        result["reason"] = "d1_ledger_changed_during_send"
                        break
                await self._save_ledger()
                if await self._repository().lifecycle.finalize_stops(clock()):
                    await self._save_ledger()
        return result

    async def _forget_other_days(self, tick_time: datetime) -> None:
        """Drop reader state whose day is over, whatever holds the rest of the tick.

        Transient state in this object only, outside the ledger. A failure is
        logged and never stops the tick: the next one tries again.
        """
        try:
            await forget_other_days(
                self.ctx.storage, tick_time.astimezone(TAIPEI).date()
            )
        except Exception as error:
            print(
                json.dumps(
                    {
                        "event": "forget_other_days_failed",
                        "error": type(error).__name__,
                    }
                )
            )

    async def stop_visit(self, visit_id: str, now: str | None = None) -> str | None:
        """Stop a visit: its new state, a refusal code, or None when it is gone.

        A refusal code the catalog does not list raises.
        """
        answer = await self._stop_visit(visit_id, _datetime(now))
        if answer is None or answer in {STOPPING, STOPPED}:
            return answer
        return RefusalCode(answer).value

    async def _stop_visit(self, visit_id: str, timestamp: datetime) -> str | None:
        async with self._stop_transition_lock:
            event_id = await self.ctx.storage.get("inflight_event_id")
            repository = self._repository()
            if event_id and await repository.event_is_in_flight_for_visit(
                str(event_id), visit_id
            ):
                if not await self._check_ledger():
                    return RefusalCode.SCHEDULER_HELD
                await self.ctx.storage.put("inflight_stop_visit_id", visit_id)
                if await repository.lifecycle.request_stop_during_send(visit_id):
                    await self._save_ledger()
                    return "stopping"

        async with self._lock:
            repository = self._step_repository()
            await self._check_ledger()
            await repository.recover_in_flight_events(timestamp)
            visit = await repository.get_visit(visit_id)
            if visit is None:
                return None
            if not can_stop(visit["state"]):
                return RefusalCode.INVALID_LIFECYCLE_STATE
            state = await repository.lifecycle.stop(visit_id, timestamp)
            await self._save_ledger()
            return state

    async def update_draft(
        self,
        visit_id: str,
        *,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str,
        clinic_session: str,
        patient_number: int,
        recipient_ids: Sequence[str],
        now: datetime,
    ) -> bool:
        async with self._lock:
            return await self._repository().update_draft(
                visit_id=visit_id,
                hospital=hospital,
                visit_day=visit_day,
                department_code=department_code,
                clinic_code=clinic_code,
                clinic_session=clinic_session,
                patient_number=patient_number,
                recipient_ids=recipient_ids,
                now=now,
            )

    async def update_draft_rpc(self, request_json: str) -> bool:
        """Decode the primitive Worker RPC envelope before updating a draft."""
        request = json.loads(request_json)
        return await self.update_draft(
            visit_id=str(request["visit_id"]),
            hospital=str(request["hospital"]),
            visit_day=date.fromisoformat(str(request["visit_day"])),
            department_code=str(request["department_code"]),
            clinic_code=str(request["clinic_code"]),
            clinic_session=str(request["clinic_session"]),
            patient_number=int(request["patient_number"]),
            recipient_ids=tuple(str(value) for value in request["recipient_ids"]),
            now=_datetime(str(request["now"])),
        )

    async def add_visit_recipient(
        self, visit_id: str, recipient_id: str, now: datetime
    ) -> bool:
        async with self._lock:
            return await self._repository().add_recipient(visit_id, recipient_id, now)

    async def start_visit(
        self, visit_id: str, now: str | None = None
    ) -> dict[str, Any]:
        """Start only after the gate obtains a fresh trusted exact-scope sample.

        A visit_date in the past is refused first. Then the hospital's source
        capability decides the path. A full-schedule hospital is asked through
        `match_clinic` whether the draft is on its clinic schedule; the
        reader's answer (matched, not scheduled, cancelled, not yet published,
        unavailable) maps to the Start result, and a matched same-day draft
        gets the canonical clinic_code the reader returns. A current-number-only
        hospital has no schedule, so it skips that check and is refused on any
        day before the visit day, with nothing stored. Future-dated drafts that
        match transition to active without a live observation; the scheduler
        polls them on visit day. A started visit brings the next alarm within a
        minute, so the reader's cadence starts now (ADR 0005). While any other
        visit is active or stopping, Start is refused first with
        `another_visit_running` and stores nothing. A refusal code the catalog
        does not list raises.
        """
        timestamp = _datetime(now)
        result = await self._start_visit(visit_id, timestamp)
        if result.get("state") == ACTIVE:
            await self._set_alarm(timestamp + ACTIVE_ALARM_DELAY, only_if_earlier=True)
        if "error" in result:
            result["error"] = RefusalCode(result["error"]).value
        return result

    async def _start_visit(self, visit_id: str, timestamp: datetime) -> dict[str, Any]:
        async with self._lock:
            repository = self._step_repository()
            visit = await repository.get_visit(visit_id)
            if visit is None:
                return {"error": RefusalCode.VISIT_NOT_FOUND}
            if not can_start(visit["state"]):
                return {"error": RefusalCode.INVALID_LIFECYCLE_STATE}
            # One running visit at a time (#172): the tick is not split per
            # visit yet, so a second one would exceed the Free plan CPU limit.
            # Checked under the gate lock before anything is read or stored.
            if await repository.has_other_running_visit(visit_id):
                return {"error": RefusalCode.ANOTHER_VISIT_RUNNING}
            visit_date = date.fromisoformat(str(visit["visit_date"]))
            today = timestamp.astimezone(TAIPEI).date()
            if visit_date < today:
                await repository.set_source_read(
                    visit_id, "scope_mismatch", "scope_mismatch"
                )
                return {"error": RefusalCode.VISIT_DATE_PAST}
            if timestamp >= visit_cutoff(visit_date):
                return {"error": RefusalCode.INVALID_LIFECYCLE_STATE}
            if not await self._check_ledger():
                return {"error": RefusalCode.SCHEDULER_HELD}
            reader = await self._reader()
            if reader is None:
                await repository.set_source_read(
                    visit_id, "unavailable", "no_observation"
                )
                return {"error": RefusalCode.OBSERVATION_UNAVAILABLE}

            current_number_only = (
                isinstance(reader, RegistryHospitalReader)
                and capability_of(str(visit["hospital"]))
                is SourceCapability.CURRENT_NUMBER_ONLY
            )
            # Set once the hospital's own clinic schedule or roster has named
            # the visit's clinic, which is what lets Start wait for the first
            # number instead of refusing.
            clinic_identified = False
            substitute_doctor = False
            if current_number_only:
                # No clinic schedule exists to check against, so the hospital can
                # confirm the clinic only on the visit day. The backend decides
                # what today is; a refusal here changes nothing.
                if visit_date > today:
                    return {
                        "error": RefusalCode.START_ON_VISIT_DAY_ONLY,
                        "visit_date": visit_date.isoformat(),
                    }
                clinic_code = str(visit["clinic_code"])
            elif isinstance(reader, RegistryHospitalReader):
                preflight = await self._preflight_validate(
                    repository, visit_id, visit, visit_date, reader, timestamp
                )
                if "error" in preflight:
                    return preflight
                clinic_code = preflight["clinic_code"]
                clinic_identified = True
                substitute_doctor = bool(preflight.get("substitute_doctor"))
                if visit_date > today:
                    if not await repository.lifecycle.start(visit_id, timestamp):
                        return {"error": RefusalCode.INELIGIBLE_RECIPIENTS}
                    await repository.set_source_read(
                        visit_id, "unavailable", "no_observation"
                    )
                    await self._save_ledger()
                    return {"state": "active"}
            else:
                # Local-test stub readers have no live schedule; pre-flight is
                # skipped and the authoritative gate stays observe_for_start.
                clinic_code = str(visit["clinic_code"])

            try:
                scope = ClinicScope(
                    hospital=str(visit["hospital"]),
                    visit_date=visit_date,
                    department_code=str(visit["department_code"]),
                    clinic_code=clinic_code,
                    session=ClinicSession(str(visit["clinic_session"])),
                    doctor_code=str(visit["doctor_code"])
                    if visit.get("doctor_code")
                    else None,
                    room_code=str(visit["room_code"])
                    if visit.get("room_code")
                    else None,
                )
            except (ValueError, TypeError, KeyError):
                await repository.set_source_read(visit_id, "invalid", "invalid_data")
                return {"error": RefusalCode.OBSERVATION_INVALID}
            observation = await reader.observe_for_start(scope, timestamp)
            if (
                clinic_identified
                and isinstance(observation, ReadSkipped)
                and observation.reason in _START_WAITS
            ):
                # The card is identified; waiting for its next number is the
                # reader's job, so Start is accepted and the visit runs once the
                # clinic calls. A situation no one has observed yet sends nothing
                # and is recorded by the reader, so it does not refuse Start either.
                if not await repository.lifecycle.start(visit_id, timestamp):
                    return {"error": RefusalCode.INELIGIBLE_RECIPIENTS}
                await repository.set_source_read(
                    visit_id,
                    *(observation.source_read or ("unavailable", "no_observation")),
                )
                await self._save_ledger()
                return {"state": "active"}
            if isinstance(observation, (ReadSkipped, ReadFailed)):
                status, reason = (
                    (observation.status, observation.reason)
                    if isinstance(observation, ReadFailed)
                    else observation.source_read or ("unavailable", "no_observation")
                )
                await repository.set_source_read(visit_id, status, reason)
                if reason == "ambiguous_match":
                    return {"error": RefusalCode.CLINIC_AMBIGUOUS}
                if current_number_only:
                    return {"error": _current_number_only_error(observation)}
                return {"error": _START_ERRORS[status]}
            if observation is None:
                await repository.set_source_read(
                    visit_id, "unavailable", "no_observation"
                )
                if current_number_only:
                    return {"error": RefusalCode.HOSPITAL_PAGE_UNREACHABLE}
                return {"error": RefusalCode.OBSERVATION_UNAVAILABLE}
            try:
                observed_at = _datetime(observation.observed_at)
            except (AttributeError, TypeError, ValueError):
                await repository.set_source_read(visit_id, "invalid", "invalid_data")
                return {"error": RefusalCode.OBSERVATION_INVALID}
            if observed_at > timestamp or timestamp - observed_at > timedelta(
                minutes=2
            ):
                await repository.set_source_read(visit_id, "stale", "stale_sample")
                return {"error": RefusalCode.OBSERVATION_STALE}
            if observation.scope != scope:
                await repository.set_source_read(
                    visit_id, "scope_mismatch", "scope_mismatch"
                )
                return {"error": RefusalCode.OBSERVATION_SCOPE_MISMATCH}
            if (
                not observation.trustworthy_current
                or isinstance(observation.current_number, bool)
                or not isinstance(observation.current_number, int)
                or observation.current_number < 1
            ):
                await repository.set_source_read(
                    visit_id, "untrusted", "untrusted_source"
                )
                return {"error": RefusalCode.OBSERVATION_UNTRUSTED}
            if not await repository.lifecycle.start(visit_id, timestamp):
                return {"error": RefusalCode.INELIGIBLE_RECIPIENTS}
            await repository.update_observation(
                visit_id,
                current_number=observation.current_number,
                observed_at=observed_at,
                consecutive_unusable_reads=0,
            )
            await repository.set_source_read(
                visit_id,
                "usable",
                "substitute_doctor"
                if observation.substitute_doctor or substitute_doctor
                else "none",
            )
            await self._save_ledger()
            return {"state": "active"}

    async def _preflight_validate(
        self,
        repository: VisitRepository,
        visit_id: str,
        visit: Mapping[str, Any],
        visit_date: date,
        reader: HospitalReader,
        timestamp: datetime,
    ) -> dict[str, Any]:
        """Pre-flight checks before Start admits a draft to monitoring.

        Returns `{"clinic_code": "..."}` on success (the clinic_code may have
        been rewritten by the resolve step), or `{"error": "..."}` with one
        of the Issue #58 error codes.
        """
        # `start_visit`, the only caller, has already refused a past visit date
        # with the same timestamp, so the visit day here is today or later.
        today = timestamp.astimezone(TAIPEI).date()

        try:
            hospital_enum = str(visit["hospital"])
            session_enum = ClinicSession(str(visit["clinic_session"]))
        except (ValueError, TypeError, KeyError):
            await repository.set_source_read(visit_id, "invalid", "invalid_data")
            return {"error": RefusalCode.OBSERVATION_INVALID}

        clinic_code = str(visit["clinic_code"])

        match = await reader.match_clinic(
            MatchQuery(
                hospital=hospital_enum,
                department_code=str(visit["department_code"]),
                visit_date=visit_date,
                session=session_enum,
                clinic_code=clinic_code,
            ),
            timestamp,
        )
        if match.kind is MatchKind.NOT_YET_PUBLISHED:
            # Nothing to check against yet: the draft is valid and merely
            # early, so it is kept unchanged (ticket #101), matching the sweep.
            refusal: dict[str, Any] = {
                "error": RefusalCode.VISIT_DATE_OUT_OF_SCHEDULE_WINDOW
            }
            if match.schedule_end is not None:
                refusal["schedule_end"] = match.schedule_end.isoformat()
            if match.release_time is not None:
                refusal["release_time"] = match.release_time.isoformat()
            return refusal
        if match.kind in (MatchKind.NOT_SCHEDULED, MatchKind.CANCELLED):
            await repository.set_source_read(
                visit_id, "scope_mismatch", "scope_mismatch"
            )
            return {"error": RefusalCode.DOCTOR_NOT_SCHEDULED}
        if match.kind is MatchKind.NOT_APPLICABLE:
            # Start has no schedule to consult for this hospital, so it cannot
            # admit the draft: fail closed like any unavailable schedule.
            await repository.set_source_read(visit_id, "unavailable", "no_observation")
            return {"error": RefusalCode.SCHEDULE_UNAVAILABLE}
        if match.kind is MatchKind.UNAVAILABLE:
            if match.reason == "visit_date_past":
                await repository.set_source_read(
                    visit_id, "scope_mismatch", "scope_mismatch"
                )
                return {"error": RefusalCode.VISIT_DATE_PAST}
            if match.reason == "scope_mismatch":
                await repository.set_source_read(
                    visit_id, "scope_mismatch", "scope_mismatch"
                )
                return {"error": RefusalCode.OBSERVATION_SCOPE_MISMATCH}
            if match.reason == "invalid_data":
                await repository.set_source_read(visit_id, "invalid", "invalid_data")
                return {"error": RefusalCode.OBSERVATION_INVALID}
            if match.reason == "ambiguous_match":
                # Several of the day's cards fit, so no card is guessed.
                await repository.set_source_read(visit_id, "invalid", "ambiguous_match")
                return {"error": RefusalCode.CLINIC_AMBIGUOUS}
            source_reason_map = {
                "no_observation": "no_observation",
                "schema_drift": "schema_drift",
                "schema": "schema_drift",
                "access_denied": "access_denied",
                "timeout": "timeout",
                "challenge": "access_denied",
                "denied": "access_denied",
            }
            source_reason = source_reason_map.get(match.reason, "no_observation")
            await repository.set_source_read(visit_id, "unavailable", source_reason)
            return {"error": RefusalCode.SCHEDULE_UNAVAILABLE}

        if (
            visit_date == today
            and match.clinic_code
            and match.clinic_code != clinic_code
        ):
            await repository.update_clinic_code(visit_id, match.clinic_code)
            clinic_code = match.clinic_code
        return {
            "clinic_code": clinic_code,
            "substitute_doctor": match.substitute_doctor,
        }

    async def correct_stopped_visit(
        self,
        visit_id: str,
        *,
        hospital: str,
        visit_day: date,
        department_code: str,
        clinic_code: str,
        clinic_session: str,
        patient_number: int,
        recipient_ids: tuple[str, ...],
    ) -> bool:
        """Reopen an ended logical series without resetting alert history."""
        async with self._lock:
            repository = self._repository()
            if not await self._check_ledger():
                return False
            visit = await repository.get_visit(visit_id)
            if visit is None or not can_reopen_for_correction(visit["state"]):
                return False
            existing = await repository.selected_recipient_ids(visit_id)
            selected = set(recipient_ids)
            # First Start freezes additions. Corrections can narrow the roster while
            # retaining each selected recipient's prior event uniqueness rows.
            if not selected or not selected.issubset(existing):
                return False
            if not await repository.lifecycle.reopen_for_correction(visit_id):
                return False
            # Saved write by write here: the step store would also save after each
            # draft-only write, past D1's per-call query limit sooner.
            await self._save_ledger()
            if not await repository.correct_clinic(
                visit_id=visit_id,
                hospital=hospital,
                visit_day=visit_day,
                department_code=department_code,
                clinic_code=clinic_code,
                clinic_session=clinic_session,
                patient_number=patient_number,
                doctor_code=None,
                room_code=None,
            ):
                return False
            for recipient_id in existing - selected:
                await repository.lifecycle.remove_recipient(visit_id, recipient_id)
                await repository.erase_removed_recipient_events(visit_id, recipient_id)
                await self._save_ledger()
            await repository.set_source_read(visit_id, "unavailable", "no_observation")
            await self._save_ledger()
            return True

    async def correct_stopped_visit_rpc(self, request_json: str) -> bool:
        """Decode the primitive Worker RPC envelope before correcting a visit."""
        request = json.loads(request_json)
        return await self.correct_stopped_visit(
            visit_id=str(request["visit_id"]),
            hospital=str(request["hospital"]),
            visit_day=date.fromisoformat(str(request["visit_day"])),
            department_code=str(request["department_code"]),
            clinic_code=str(request["clinic_code"]),
            clinic_session=str(request["clinic_session"]),
            patient_number=int(request["patient_number"]),
            recipient_ids=tuple(str(value) for value in request["recipient_ids"]),
        )

    async def remove_visit_recipient(
        self, visit_id: str, recipient_id: str, now: str | None = None
    ) -> bool:
        async with self._lock:
            timestamp = _datetime(now)
            repository = self._step_repository()
            await self._check_ledger()
            await repository.recover_in_flight_events(timestamp)
            removed = await repository.lifecycle.remove_recipient(
                visit_id, recipient_id
            )
            if removed:
                await repository.erase_removed_recipient_events(visit_id, recipient_id)
            await self._save_ledger()
            return removed

    async def withdraw_recipient(
        self, recipient_id: str, now: str | None = None
    ) -> bool:
        async with self._lock:
            timestamp = _datetime(now)
            repository = self._step_repository()
            await self._check_ledger()
            await repository.recover_in_flight_events(timestamp)
            withdrawn = await repository.withdraw_recipient(recipient_id)
            await self._save_ledger()
            return withdrawn

    async def hold_for_reconciliation(self) -> bool:
        async with self._lock:
            timestamp = datetime.now(timezone.utc)
            await self._check_ledger()
            await self._repository().recover_in_flight_events(timestamp)
            await self._save_ledger()
            await self.ctx.storage.put("recovery_hold", True)
            return True

    async def resume_after_reconciliation(self, reconciled: bool) -> bool:
        if reconciled is not True or not local_test_mode(self.env):
            return False
        async with self._lock:
            if not await self._held():
                return False
            await self._save_ledger()
            await self._clear_request_context()
            await self.ctx.storage.put("recovery_hold", False)
            await self.ctx.storage.put("recovery_hold_reason", "")
            await self.ctx.storage.put(
                "reconciled_at", datetime.now(timezone.utc).isoformat()
            )
            return True

    async def correct_test_watch(
        self,
        visit_id: str,
        visit_day: str,
        patient_number: int,
        now: str,
    ) -> bool:
        self._require_test_mode()
        async with self._lock:
            timestamp = _datetime(now)
            repository = self._repository()
            if not await self._check_ledger():
                return False
            await repository.recover_in_flight_events(timestamp)
            if await repository.lifecycle.stop(visit_id, timestamp) != "stopped":
                return False
            if not await repository.lifecycle.reopen_for_correction(visit_id):
                return False
            if not await repository.correct_clinic(
                visit_id=visit_id,
                hospital="ntuh-main",
                visit_day=datetime.fromisoformat(visit_day).date(),
                department_code="SYN",
                clinic_code="SYN-2",
                clinic_session="afternoon",
                patient_number=patient_number,
                doctor_code="SYN-DOC-2",
                room_code="SYN-ROOM-2",
            ):
                return False
            started = await repository.lifecycle.start(visit_id, timestamp)
            await self._save_ledger()
            return started

    async def restore_test_state(self) -> bool:
        self._require_test_mode()
        store = CloudflareD1Store(_field(self.env, "DB"))
        await store.execute(Statement("DELETE FROM outbound_events"))
        return True

    async def recovery_held(self) -> bool:
        return await self._held()

    async def sending_interrupted(self) -> bool:
        # A send interruption is the recovery hold only. An environment that is
        # not live yet sends nothing either, but that is not an interruption.
        return await self._recovery_held()

    async def scheduler_status(self) -> dict[str, Any]:
        recovery_hold = await self._recovery_held()
        line, unavailable = await self._line_sender()
        return {
            "held": unavailable is not None or recovery_hold,
            "live": committed_live(self.env),
            "recovery_hold": recovery_hold,
            "hospital_reader_available": line is not None
            and self._hospital_reader() is not None,
            # Why LINE messages cannot be sent, or None when they can.
            "line_unavailable_reason": unavailable,
        }

    async def _delete_expired_drafts(self, now: datetime) -> LifecycleCounts:
        return LifecycleCounts(
            drafts_deleted=await self._repository().lifecycle.delete_expired_drafts(now)
        )

    async def _recovery_held(self) -> bool:
        return (await self.ctx.storage.get("recovery_hold")) is True

    async def _held(self) -> bool:
        # Only a live environment (its committed config, #237) or the synthetic
        # local rehearsal can send; a token or resume request cannot make one live.
        return not _can_send(self.env) or await self._recovery_held()

    async def _check_ledger(self) -> bool:
        digest = await self._repository().scheduler_ledger_digest()
        stored = await self.ctx.storage.get("scheduler_ledger_digest")
        if stored is None:
            await self.ctx.storage.put("scheduler_ledger_digest", digest)
            return True
        if str(stored) != digest:
            await self.ctx.storage.put("recovery_hold", True)
            await self.ctx.storage.put("recovery_hold_reason", "d1_ledger_mismatch")
            return False
        return True

    async def _before_request(self, event_id: str) -> None:
        digest = await self._repository().scheduler_ledger_digest(
            exclude_event_id=event_id
        )
        await self.ctx.storage.put("inflight_event_id", event_id)
        await self.ctx.storage.put("inflight_context_digest", digest)
        await self.ctx.storage.put("inflight_stop_visit_id", "")

    async def _request_ledger_matches(self, event_id: str) -> bool:
        stored_event_id = await self.ctx.storage.get("inflight_event_id")
        stored_digest = await self.ctx.storage.get("inflight_context_digest")
        if stored_event_id != event_id or not stored_digest:
            return False
        allowed_stopping_visit_id = await self.ctx.storage.get("inflight_stop_visit_id")
        current_digest = await self._repository().scheduler_ledger_digest(
            exclude_event_id=event_id,
            allow_stopping_visit_id=(
                str(allowed_stopping_visit_id) if allowed_stopping_visit_id else None
            ),
        )
        return str(stored_digest) == current_digest

    async def _clear_request_context(self) -> None:
        await self.ctx.storage.put("inflight_event_id", "")
        await self.ctx.storage.put("inflight_context_digest", "")
        await self.ctx.storage.put("inflight_stop_visit_id", "")

    async def _save_ledger(self) -> None:
        digest = await self._repository().scheduler_ledger_digest()
        await self.ctx.storage.put("scheduler_ledger_digest", digest)

    def _repository(self) -> VisitRepository:
        binding = _field(self.env, "DB")
        if binding is None:
            raise RuntimeError("D1 binding is unavailable")
        return VisitRepository(CloudflareD1Store(binding))

    def _step_repository(self) -> VisitRepository:
        """The repository a gate step writes through once it holds the gate lock."""
        return VisitRepository(
            _GateStepStore(_field(self.env, "DB"), self._save_ledger)
        )

    def hospital_reader(self) -> HospitalReader | None:
        """The reader this gate reads with, for local tests that observe it directly."""
        self._require_test_mode()
        return self._hospital_reader()

    async def _reader(self) -> HospitalReader | None:
        """The hospital reader, only while LINE messages can be sent too.

        Reading and sending go together (#237): a live environment without a
        LINE token of its own Official Account reads no hospital, so Start
        cannot activate a visit that would never get a reminder.
        """
        line, _ = await self._line_sender()
        return self._hospital_reader() if line is not None else None

    def _hospital_reader(self) -> HospitalReader | None:
        """No hospital reader unless the environment is live (#237).

        The synthetic local rehearsal reads its scripted stub, or the real
        reader when `NTUH_READER_ENABLED` asks for it.
        """
        if self.hospital_reader_override is not None:
            return self.hospital_reader_override
        if local_test_mode(self.env):
            if str(_field(self.env, "NTUH_READER_ENABLED", "")) != "1":
                return _TestHospitalReader(self.ctx.storage)
        elif not committed_live(self.env):
            return None
        return RegistryHospitalReader(
            ReaderDeps(storage=self.ctx.storage, fetch=self.ntuh_fetcher)
        )

    async def list_clinics(
        self, hospital: str, department_code: str, visit_date: str, now: str
    ) -> dict[str, Any]:
        """Serve the setup picker a department's clinics for a day, or why not.

        Held the same way reads are: with no reader (production before the Issue
        #22 pilot) the roster is simply unavailable, so the picker degrades to
        manual entry. Arguments and the result stay JSON-friendly for the gate's
        RPC boundary.
        """
        reader = await self._reader()
        lister = getattr(reader, "list_clinics", None)
        if lister is None:
            return {"available": False, "reason": "no_observation", "clinics": []}
        try:
            query = RosterQuery(
                hospital=require_registered(hospital),
                department_code=department_code,
                visit_date=date.fromisoformat(visit_date),
            )
            when = _datetime(now)
        except (ValueError, TypeError):
            return {"available": False, "reason": "invalid_data", "clinics": []}
        roster: ClinicRoster = await lister(query, when)
        result: dict[str, Any] = {
            "available": roster.available,
            "reason": roster.reason,
            "clinics": [
                {
                    "session": option.session.value,
                    "room": option.room,
                    "doctor": option.doctor,
                    "clinic_type": option.clinic_type,
                    "clinic_code": option.clinic_code,
                    "label": option.label,
                    "details": [
                        {"label": name, "value": value}
                        for name, value in option.details
                    ],
                }
                for option in roster.clinics
            ],
        }
        # Optional fields, present only when the reader states them for a day
        # the hospital has not published yet.
        if roster.schedule_end is not None:
            result["schedule_end"] = roster.schedule_end.isoformat()
        if roster.release_time is not None:
            result["release_time"] = roster.release_time.isoformat()
        return result

    # The system edges. Fixtures replace them on an instance; the defaults reach
    # the real hospital and LINE (None sends through the Workers fetch API).
    ntuh_fetcher = WorkersFetcher()
    line_transport: LinePushTransport | None = None
    line_bot_info: LineBotInfoClient = WorkersLineBotInfoClient()
    # A fixture that reads through its own reader sets this; None builds the
    # environment's own reader.
    hospital_reader_override: HospitalReader | None = None
    # A fixture sets the clock the scheduler reads during a tick; None reads the
    # tick's own time.
    clock: Callable[[], datetime] | None = None

    async def _line_sender(self) -> tuple[LinePushClient | None, str | None]:
        """The LINE client this environment may send with, or why there is none.

        A live environment sends only with a token of its own Official Account:
        the basic ID LINE reports for the token must equal the one committed in
        `LINE_BOT_BASIC_ID`. LINE's answer is kept per token, so LINE is asked
        again only when the token changes; the kept basic ID is compared with
        the committed one on every call. An unreadable answer is not kept and
        is asked again on the next tick.
        """
        if local_test_mode(self.env):
            return LinePushClient(
                "local-test-only-token", _TestLineTransport(self)
            ), None
        if not committed_live(self.env):
            return None, "not_live"
        token = str(_field(self.env, "LINE_CHANNEL_ACCESS_TOKEN", "") or "").strip()
        if not token:
            return None, "line_token_missing"
        expected = str(_field(self.env, "LINE_BOT_BASIC_ID", "") or "").strip()
        if not expected:
            return None, "line_account_not_committed"
        fingerprint = hashlib.sha256(token.encode()).hexdigest()
        checked = json.loads(await self.ctx.storage.get("line_account_check") or "{}")
        if checked.get("token_sha256") == fingerprint:
            basic_id = checked.get("basic_id")
        else:
            basic_id = await self.line_bot_info.basic_id(token)
            if basic_id is not None:
                await self.ctx.storage.put(
                    "line_account_check",
                    json.dumps({"token_sha256": fingerprint, "basic_id": basic_id}),
                )
        if basic_id is None:
            return None, "line_account_unverified"
        if basic_id != expected:
            return None, "line_token_other_account"
        return LinePushClient(token, self.line_transport), None

    def _scheduler(self, clock, line: LinePushClient | None) -> OutboxScheduler:
        return OutboxScheduler(
            self._step_repository(),
            self._hospital_reader(),
            line,
            clock,
        )

    async def set_test_observation(
        self,
        current_number: int | None,
        trustworthy: bool = True,
        progress: dict[str, Any] | None = None,
    ) -> bool:
        """Script the local synthetic observation, progress fields included.

        `progress` takes the observation's own progress fields by name:
        highest_called_number, current_flag, check_in_order, check_in_position,
        called_in_session, expected `[[number, kind, position]]` and numbers
        `[[number, state, position]]`. `called_in_session` false makes the read a
        clinic that has not started, and `check_in_order` true one with no called
        number, as a hospital's reader reports them.
        """
        self._require_test_mode()
        try:
            _test_progress_fields(progress or {})
        except (AttributeError, KeyError, TypeError, ValueError):
            return False
        await self.ctx.storage.put("test_progress", json.dumps(progress or {}))
        await self.ctx.storage.put(
            "test_current_number", current_number if current_number is not None else -1
        )
        await self.ctx.storage.put("test_trustworthy", trustworthy)
        return True

    async def set_test_line_mode(self, mode: str) -> bool:
        self._require_test_mode()
        if mode not in {"accepted", "failed", "unknown", "wait", "crash_once"}:
            raise ValueError("unknown test LINE mode")
        self._test_request_started.clear()
        self._test_request_release.clear()
        await self.ctx.storage.put("test_line_mode", mode)
        return True

    async def wait_test_request_started(self) -> bool:
        self._require_test_mode()
        await self._test_request_started.wait()
        return True

    async def release_test_request(self) -> bool:
        self._require_test_mode()
        self._test_request_release.set()
        return True

    async def seed_pending_test_recipient(self, recipient_id: str, now: str) -> str:
        """Create a recipient who joined by invitation but has not consented yet."""
        self._require_test_mode()
        timestamp = _datetime(now).isoformat().replace("+00:00", "Z")
        subject = "U" + hashlib.sha256(recipient_id.encode()).hexdigest()[:32]
        store = CloudflareD1Store(_field(self.env, "DB"))
        await store.execute(
            Statement(
                """INSERT OR IGNORE INTO recipients (
                    id, line_subject, display_name, consented_at,
                    friendship_checked_at, active, created_at
                ) VALUES (?, ?, 'Synthetic joiner', NULL, ?, 0, ?)""",
                (recipient_id, subject, timestamp, timestamp),
            )
        )
        return subject

    async def seed_test_visit(
        self,
        visit_id: str,
        recipient_id: str,
        visit_day: str,
        patient_number: int,
        now: str,
    ) -> bool:
        self._require_test_mode()
        timestamp = _datetime(now)
        if not await self._check_ledger():
            return False
        store = CloudflareD1Store(_field(self.env, "DB"))
        await store.execute(
            Statement(
                """INSERT OR IGNORE INTO recipients (
                    id, line_subject, display_name, consented_at,
                    friendship_checked_at, active, created_at
                ) VALUES (?, ?, 'Synthetic recipient', ?, ?, 1, ?)""",
                (
                    recipient_id,
                    "U" + hashlib.sha256(recipient_id.encode()).hexdigest()[:32],
                    timestamp.isoformat().replace("+00:00", "Z"),
                    timestamp.isoformat().replace("+00:00", "Z"),
                    timestamp.isoformat().replace("+00:00", "Z"),
                ),
            )
        )
        repository = VisitRepository(store)
        day = datetime.fromisoformat(visit_day).date()
        await repository.create_draft(
            visit_id=visit_id,
            hospital="ntuh-main",
            visit_day=day,
            department_code="SYN",
            clinic_code="SYN-1",
            clinic_session="afternoon",
            patient_number=patient_number,
            now=timestamp,
            doctor_code="SYN-DOC",
            room_code="SYN-ROOM",
        )
        await repository.add_recipient(visit_id, recipient_id, timestamp)
        started = await repository.lifecycle.start(visit_id, timestamp)
        await self._save_ledger()
        return started

    async def test_snapshot(self) -> dict[str, Any]:
        self._require_test_mode()
        store = CloudflareD1Store(_field(self.env, "DB"))
        events = await store.fetch_all(
            Statement(
                """SELECT id, visit_id, recipient_id, event_kind, retry_key,
                    payload_json, outcome, attempt_count, first_request_at
                FROM outbound_events ORDER BY created_at, id"""
            )
        )
        return {
            "held": await self._held(),
            "events": [dict(row) for row in events],
            "line_requests": json.loads(
                await self.ctx.storage.get("test_line_requests") or "[]"
            ),
            "last_request_had_outbox": await self.ctx.storage.get(
                "test_last_request_had_outbox"
            ),
        }

    def _require_test_mode(self) -> None:
        if not local_test_mode(self.env):
            raise RuntimeError("local scheduler test controls are disabled")


class _GateStepStore(CloudflareD1Store):
    """Saves the send record after each write a gate step makes (ADR 0007).

    A later statement that raises then leaves nothing unsaved, so the next check
    does not take the gate's own write for an outside change. A statement that
    raises saves nothing, so a change made from outside is still found.
    """

    def __init__(self, binding: Any, save: Callable[[], Awaitable[None]]) -> None:
        super().__init__(binding)
        self._save = save

    async def execute(self, statement: Statement) -> int:
        changes = await super().execute(statement)
        if changes and statement.operation not in (OUTSIDE_SEND_RECORD, SEND_RESULT):
            await self._save()
        return changes

    async def batch(self, statements: Sequence[Statement]) -> list[int]:
        changes = await super().batch(statements)
        await self._save()
        return changes


_START_WAITS = frozenset(
    (
        "clinic_not_started",
        "blank_after_call",
        "check_in_order",
        "unobserved_situation",
    )
)

_START_ERRORS = {
    "unavailable": RefusalCode.OBSERVATION_UNAVAILABLE,
    "stale": RefusalCode.OBSERVATION_STALE,
    "scope_mismatch": RefusalCode.OBSERVATION_SCOPE_MISMATCH,
    "untrusted": RefusalCode.OBSERVATION_UNTRUSTED,
    "invalid": RefusalCode.OBSERVATION_INVALID,
}


def _current_number_only_error(
    observation: ReadSkipped | ReadFailed,
) -> RefusalCode:
    """Split a refused Start read into "cannot find the clinic" and "unreachable".

    A skipped read means the hospital answered but the clinic is not open yet or
    is over; an empty or mismatched answer means the clinic is not shown. Any
    other unavailable read means the hospital page could not be read.
    """
    if isinstance(observation, ReadSkipped):
        if observation.reason in {"clinic_not_started", "clinic_ended"}:
            return RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC
        return RefusalCode.HOSPITAL_PAGE_UNREACHABLE
    if observation.reason in {"empty_result", "scope_mismatch", "ambiguous_match"}:
        return RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC
    if observation.status == "unavailable":
        return RefusalCode.HOSPITAL_PAGE_UNREACHABLE
    return _START_ERRORS.get(observation.status, RefusalCode.OBSERVATION_UNAVAILABLE)


def _test_progress_fields(progress: Mapping[str, Any]) -> dict[str, Any]:
    """The synthetic observation's progress fields; raises on one it cannot hold."""
    unknown = set(progress) - {
        "highest_called_number",
        "current_flag",
        "check_in_order",
        "check_in_position",
        "called_in_session",
        "expected",
        "numbers",
    }
    if unknown:
        raise ValueError(f"unknown progress fields: {sorted(unknown)}")
    flag = progress.get("current_flag")
    if flag is not None and flag not in set(get_args(CallKind)) - {"check_in"}:
        raise ValueError("unknown current_flag")
    expected = tuple(ExpectedCall(*item) for item in progress.get("expected", []))
    if any(e.kind is not None and e.kind not in get_args(CallKind) for e in expected):
        raise ValueError("unknown expected kind")
    numbers = tuple(NumberStatus(*item) for item in progress.get("numbers", []))
    if any(n.state not in get_args(NumberState) for n in numbers):
        raise ValueError("unknown number state")
    for value in (
        progress.get("highest_called_number"),
        progress.get("check_in_position"),
        *(e.number for e in expected),
        *(e.check_in_position for e in expected),
        *(n.number for n in numbers),
        *(n.check_in_position for n in numbers),
    ):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError("a number is a positive integer")
    called = progress.get("called_in_session")
    check_in_order = progress.get("check_in_order", False)
    if not (called is None or type(called) is bool) or type(check_in_order) is not bool:
        raise ValueError("a yes-or-no field is true or false")
    return {
        "highest_called_number": progress.get("highest_called_number"),
        "current_flag": flag,
        "check_in_order": check_in_order,
        "check_in_position": progress.get("check_in_position"),
        "called_in_session": called,
        "expected": expected,
        "numbers": numbers if "numbers" in progress else None,
    }


class _TestHospitalReader:
    def __init__(self, storage: Any) -> None:
        self._storage = storage

    async def observe(self, scope, now):
        stored = await self._storage.get("test_current_number")
        current_number = int(stored) if stored is not None and int(stored) > 0 else None
        observation = QueueObservation(
            scope=scope,
            observed_at=now.isoformat(),
            current_number=current_number,
            trustworthy_current=(await self._storage.get("test_trustworthy")) is True,
            **_test_progress_fields(
                json.loads(await self._storage.get("test_progress") or "{}")
            ),
        )
        # The same outcomes a hospital's reader gives for these two facts, so the
        # local rehearsal cannot evaluate a number a reader would never report.
        waiting = (
            "clinic_not_started"
            if observation.called_in_session is False
            else "check_in_order"
            if observation.check_in_order
            else None
        )
        if waiting is not None:
            return ReadSkipped(
                waiting, progress=replace(observation, trustworthy_current=False)
            )
        return observation if current_number is not None else None

    async def observe_for_start(self, scope, now):
        # The test reader makes no distinction between Start and scheduled reads.
        return await self.observe(scope, now)

    async def list_clinics(self, query, now):
        # The stub has no schedule, so the picker falls back to manual entry.
        return ClinicRoster(False, (), "no_observation")


class _TestLineTransport:
    def __init__(self, gate: SystemSendGate) -> None:
        self._gate = gate

    async def post(self, url: str, *, headers: dict[str, str], body: str):
        self._gate._require_test_mode()
        store = CloudflareD1Store(_field(self._gate.env, "DB"))
        matches = await store.fetch_all(
            Statement(
                "SELECT outcome FROM outbound_events WHERE retry_key = ?",
                (headers["X-Line-Retry-Key"],),
            )
        )
        await self._gate.ctx.storage.put("test_last_request_had_outbox", bool(matches))
        history = json.loads(
            await self._gate.ctx.storage.get("test_line_requests") or "[]"
        )
        history.append(
            {
                "retry_key": headers["X-Line-Retry-Key"],
                "body": body,
                "outbox_persisted": bool(matches),
            }
        )
        await self._gate.ctx.storage.put(
            "test_line_requests", json.dumps(history, separators=(",", ":"))
        )
        mode = await self._gate.ctx.storage.get("test_line_mode") or "accepted"
        self._gate._test_request_started.set()
        if mode == "wait":
            await self._gate._test_request_release.wait()
        elif mode == "crash_once":
            await self._gate.ctx.storage.put("test_line_mode", "accepted")
            raise asyncio.CancelledError
        status = {
            "accepted": 200,
            "failed": 400,
            "unknown": 500,
            "wait": 200,
        }[mode]
        return LinePushHttpResponse(status_code=status, request_id="local-test-request")


def committed_live(env: Any) -> bool:
    """Whether the environment is live (GLOSSARY.md: Live), from its committed config.

    `NIY_LIVE` is a var in the environment's own `wrangler.*.jsonc`, so every
    deploy writes the committed value (#237). Only the exact string "true" is
    live; anything else, a missing value included, is not.
    """
    return _field(env, "NIY_LIVE", "") == "true"


def _can_send(env: Any) -> bool:
    return local_test_mode(env) or committed_live(env)


def local_test_mode(env: Any) -> bool:
    value = _field(env, "NIY006_LOCAL_TEST_MODE", "")
    return str(_field(env, "NIY_ENVIRONMENT", "")) == "local-test" and str(value) == "1"


def _field(value: Any, key: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(key, default)
    return getattr(value, key, default) if value is not None else default


def _epoch_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _datetime(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("gate timestamps must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _held_result(cleaned: LifecycleCounts) -> dict[str, Any]:
    return {"held": True, **asdict(cleaned)}


def _plan_result(plan: TickPlan) -> dict[str, Any]:
    return {
        "held": False,
        "visits_evaluated": plan.visits_evaluated,
        "events_created": plan.events_created,
        "requests_started": 0,
        "accepted": 0,
        "failed": 0,
        "unknown": 0,
        "closed": plan.closed,
    }
