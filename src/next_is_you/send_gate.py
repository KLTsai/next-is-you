"""System-wide Durable Object gate for scheduler and close actions."""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Sequence

from next_is_you.line_messaging import (
    LineBotInfoClient,
    LinePushClient,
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
    ClinicRoster,
    ClinicScope,
    ClinicSession,
    HospitalReader,
    MatchKind,
    MatchQuery,
    ReadFailed,
    QueueObservation,
    ReadSkipped,
    RosterQuery,
    SourceRefused,
    SourceCapability,
)
from next_is_you.hospital_registry import (
    ReaderDeps,
    RegistryHospitalReader,
    capability_of,
    forget_other_days,
    require_registered,
)
from next_is_you.local_test_runtime import (
    LocalTestHospitalReader,
    LocalTestLineTransport,
    scripted_progress_fields,
)
from next_is_you.ntuh_reader import WorkersFetcher
from next_is_you.paused_service import (
    PausedService,
    ReadEntry,
    env_field,
    SendInterruptionReason,
)
from next_is_you.refusal_catalog import (
    RefusalCode,
    SourceReadReason,
    SourceReadStatus,
)
from next_is_you.read_verdict import judge_read
from next_is_you.reminder_decision import after_start_read
from next_is_you.schedule_check import ScheduleCheck, ScheduleReaders
from next_is_you.schedule_reader_client import (
    BINDING as SCHEDULE_READER_BINDING,
    ReaderWorkerReaders,
)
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

# ADR 0007, #272: reads of the digest after a gate write, the first one included.
_OWN_WRITE_DIGEST_READS = 3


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
            if await self._paused().send_interruption() is not None:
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
                if not await self._paused().may_send():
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
                    await self._paused().interrupt_send()
                    result["held"] = True
                    result["reason"] = "outbox_settlement_missing"
                    break
                if outcome.started:
                    if not await self._request_ledger_matches(event_id):
                        await self._paused().interrupt_send(
                            SendInterruptionReason.LEDGER_CHANGED_DURING_SEND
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
            today = tick_time.astimezone(TAIPEI).date()
            await forget_other_days(self.ctx.storage, today)
            await self._paused().end_reading_stops_before(today)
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
                    repository,
                    visit_id,
                    visit,
                    visit_date,
                    self._schedule_check(reader),
                    timestamp,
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
            observation = await self._paused().read_progress(
                ReadEntry.START_PROGRESS,
                scope,
                lambda: reader.observe_for_start(scope, timestamp),
            )
            verdict = judge_read(observation, scope, timestamp)
            # A skipped read that records nothing still refuses Start as an
            # unavailable read.
            status = verdict.status or SourceReadStatus.UNAVAILABLE
            reason = verdict.reason or SourceReadReason.NO_OBSERVATION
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
                await repository.set_source_read(visit_id, status, reason)
                await self._save_ledger()
                return {"state": "active"}
            if not verdict.usable:
                await repository.set_source_read(visit_id, status, reason)
                if reason is SourceReadReason.AMBIGUOUS_MATCH:
                    return {"error": RefusalCode.CLINIC_AMBIGUOUS}
                if current_number_only and isinstance(
                    observation, (ReadSkipped, ReadFailed, SourceRefused)
                ):
                    return {"error": _current_number_only_error(observation)}
                if current_number_only and observation is None:
                    return {"error": RefusalCode.HOSPITAL_PAGE_UNREACHABLE}
                return {"error": _START_ERRORS[status]}
            assert isinstance(observation, QueueObservation)
            observed_at = _datetime(observation.observed_at)
            if not await repository.lifecycle.start(visit_id, timestamp):
                return {"error": RefusalCode.INELIGIBLE_RECIPIENTS}
            await repository.commit_reminders(
                visit_id,
                after_start_read(
                    (await repository.reminder_state(visit_id)).memory,
                    observation,
                ),
                observed_at=observed_at,
                now=timestamp,
            )
            await repository.set_source_read(
                visit_id,
                SourceReadStatus.USABLE,
                SourceReadReason.SUBSTITUTE_DOCTOR
                if substitute_doctor
                else verdict.reason or SourceReadReason.NONE,
            )
            await self._save_ledger()
            return {"state": "active"}

    async def _preflight_validate(
        self,
        repository: VisitRepository,
        visit_id: str,
        visit: Mapping[str, Any],
        visit_date: date,
        schedule: ScheduleCheck | None,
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

        assert schedule is not None  # only a registry reader reaches pre-flight
        match = await schedule.match_clinic(
            MatchQuery(
                hospital=hospital_enum,
                department_code=str(visit["department_code"]),
                visit_date=visit_date,
                session=session_enum,
                clinic_code=clinic_code,
            ),
            timestamp,
            ReadEntry.START_SCHEDULE,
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
        if match.kind is MatchKind.SESSION_NOT_OFFERED:
            # The stored draft stays exactly as it is.
            return {"error": RefusalCode.SESSION_NOT_OFFERED}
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
            withdrawn = await repository.recipients.withdraw(recipient_id)
            await self._save_ledger()
            return withdrawn

    async def hold_for_reconciliation(self) -> bool:
        async with self._lock:
            timestamp = datetime.now(timezone.utc)
            await self._check_ledger()
            await self._repository().recover_in_flight_events(timestamp)
            await self._save_ledger()
            await self._paused().interrupt_send()
            return True

    async def resume_after_reconciliation(self, reconciled: bool) -> bool:
        if reconciled is not True:
            return False
        async with self._lock:
            paused = self._paused()
            if not await paused.can_resume_send():
                return False
            await self._save_ledger()
            await self._clear_request_context()
            return await paused.resume_send(datetime.now(timezone.utc))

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
        store = CloudflareD1Store(env_field(self.env, "DB"))
        await store.execute(Statement("DELETE FROM outbound_events"))
        return True

    async def recovery_held(self) -> bool:
        return not await self._paused().may_send()

    async def sending_interrupted(self) -> bool:
        # An environment that is not live yet sends nothing either, but that is
        # not an interruption.
        return await self._paused().send_interruption() is not None

    async def scheduler_status(self) -> dict[str, Any]:
        paused = self._paused()
        recovery_hold = await paused.send_interruption() is not None
        line, unavailable = await self._line_sender()
        return {
            "held": unavailable is not None or recovery_hold,
            "live": paused.live,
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

    def _paused(self) -> PausedService:
        return PausedService(self.ctx.storage, self.env)

    async def _check_ledger(self) -> bool:
        digest = await self._repository().scheduler_ledger_digest()
        stored = await self.ctx.storage.get("scheduler_ledger_digest")
        if stored is None:
            await self.ctx.storage.put("scheduler_ledger_digest", digest)
            return True
        if str(stored) != digest:
            await self._paused().interrupt_send(SendInterruptionReason.LEDGER_MISMATCH)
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
        digest = await self._read_digest_after_own_write()
        await self.ctx.storage.put("scheduler_ledger_digest", digest)

    async def _read_digest_after_own_write(self) -> str:
        """Reads the digest, retrying at once so one D1 error is not an interruption.

        The gate reads it after every write on every tick, so one transient error
        would otherwise interrupt sending (ADR 0007, #272). The retries are
        immediate and few, so a failing read cannot hold the gate lock for long.
        """
        for attempt in range(_OWN_WRITE_DIGEST_READS):
            try:
                return await self._repository().scheduler_ledger_digest()
            except Exception:
                if attempt == _OWN_WRITE_DIGEST_READS - 1:
                    raise
        raise AssertionError("unreachable")

    def _repository(self) -> VisitRepository:
        binding = env_field(self.env, "DB")
        if binding is None:
            raise RuntimeError("D1 binding is unavailable")
        return VisitRepository(CloudflareD1Store(binding))

    def _step_repository(self) -> VisitRepository:
        """The repository a gate step writes through once it holds the gate lock."""
        return VisitRepository(
            _GateStepStore(env_field(self.env, "DB"), self._save_ledger)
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
        if self._paused().local_test:
            if str(env_field(self.env, "NTUH_READER_ENABLED", "")) != "1":
                return LocalTestHospitalReader(self.ctx.storage)
        elif not self._paused().live:
            return None
        return RegistryHospitalReader(
            ReaderDeps(storage=self.ctx.storage, fetch=self.ntuh_fetcher)
        )

    async def session_offered(
        self,
        hospital: str,
        department_code: str,
        visit_date: str,
        session: str,
        now: str,
    ) -> bool | None:
        """Whether the hospital's schedule lists the session, or `None` if unknown.

        Save and edit ask it before they store a draft. With no reader, or a
        reader that cannot say, nothing is refused.
        """
        check = self._schedule_check(await self._reader())
        if check is None:
            return None
        try:
            query = RosterQuery(
                hospital=require_registered(hospital),
                department_code=department_code,
                visit_date=date.fromisoformat(visit_date),
            )
            return await check.session_offered(
                query, ClinicSession(session), _datetime(now)
            )
        except (ValueError, TypeError):
            return None

    async def list_clinics(
        self, hospital: str, department_code: str, visit_date: str, now: str
    ) -> dict[str, Any]:
        """Serve the setup picker a department's clinics for a day, or why not.

        Held the same way reads are: with no reader (production before the Issue
        #22 pilot) the roster is simply unavailable, so the picker degrades to
        manual entry. Arguments and the result stay JSON-friendly for the gate's
        RPC boundary.
        """
        check = self._schedule_check(await self._reader())
        if check is None:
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
        roster: ClinicRoster = await check.list_clinics(query, when)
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
        # The sessions the published schedule lists for that day, when it says.
        sessions = await check.offered_sessions(query, when)
        if sessions is not None:
            result["offered_sessions"] = sorted(s.value for s in sessions)
        # Present only when a clinic of that day did not read, so the list may
        # lack a doctor the hospital lists.
        if roster.incomplete:
            result["incomplete"] = True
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
        if self._paused().local_test:
            transport = LocalTestLineTransport(
                database=env_field(self.env, "DB"),
                storage=self.ctx.storage,
                started=self._test_request_started,
                release=self._test_request_release,
            )
            return LinePushClient("local-test-only-token", transport), None
        if not self._paused().live:
            return None, "not_live"
        token = str(env_field(self.env, "LINE_CHANNEL_ACCESS_TOKEN", "") or "").strip()
        if not token:
            return None, "line_token_missing"
        expected = str(env_field(self.env, "LINE_BOT_BASIC_ID", "") or "").strip()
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
        reader = self._hospital_reader()
        return OutboxScheduler(
            self._step_repository(),
            reader,
            line,
            clock,
            self._paused(),
            self._schedule_check(reader),
        )

    def _schedule_check(self, reader: HospitalReader | None) -> ScheduleCheck | None:
        """The one schedule check module, over the readers the registry names.

        Only the registry's reader has a clinic schedule; a local-test stub or no
        reader has none, so the picker degrades to manual entry and Start skips
        its pre-flight. With the `SCHEDULE_READER` binding the read happens in the
        reader Worker; without it (local runs and tests) in this process.
        """
        if not isinstance(reader, RegistryHospitalReader):
            return None
        readers: ScheduleReaders = reader
        namespace = env_field(self.env, SCHEDULE_READER_BINDING)
        if namespace is not None:
            # Deployed: the schedule is read in the reader Worker (ADR 0008), never here.
            readers = ReaderWorkerReaders(namespace)
        return ScheduleCheck(readers, self._paused())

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
            scripted_progress_fields(progress or {})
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
        store = CloudflareD1Store(env_field(self.env, "DB"))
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
        store = CloudflareD1Store(env_field(self.env, "DB"))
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
        store = CloudflareD1Store(env_field(self.env, "DB"))
        events = await store.fetch_all(
            Statement(
                """SELECT id, visit_id, recipient_id, event_kind, retry_key,
                    payload_json, outcome, attempt_count, first_request_at
                FROM outbound_events ORDER BY created_at, id"""
            )
        )
        return {
            "held": not await self._paused().may_send(),
            "events": [dict(row) for row in events],
            "line_requests": json.loads(
                await self.ctx.storage.get("test_line_requests") or "[]"
            ),
            "last_request_had_outbox": await self.ctx.storage.get(
                "test_last_request_had_outbox"
            ),
        }

    def _require_test_mode(self) -> None:
        if not self._paused().local_test:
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
    observation: ReadSkipped | ReadFailed | SourceRefused,
) -> RefusalCode:
    """Split a refused Start read into "cannot find the clinic" and "unreachable".

    A skipped read means the hospital answered but the clinic is not open yet or
    is over; an empty or mismatched answer means the clinic is not shown. Any
    other unavailable read means the hospital page could not be read.
    """
    if isinstance(observation, SourceRefused):
        return RefusalCode.HOSPITAL_PAGE_UNREACHABLE
    if isinstance(observation, ReadSkipped):
        if observation.reason in {"clinic_not_started", "clinic_ended"}:
            return RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC
        return RefusalCode.HOSPITAL_PAGE_UNREACHABLE
    if observation.reason in {"empty_result", "scope_mismatch", "ambiguous_match"}:
        return RefusalCode.HOSPITAL_CANNOT_FIND_CLINIC
    if observation.status == "unavailable":
        return RefusalCode.HOSPITAL_PAGE_UNREACHABLE
    return _START_ERRORS.get(observation.status, RefusalCode.OBSERVATION_UNAVAILABLE)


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
