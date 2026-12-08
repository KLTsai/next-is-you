"""Scheduled alert evaluation and durable outbox delivery."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Awaitable, Callable, Mapping, Protocol

from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
    HospitalReader,
    MatchKind,
    MatchQuery,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
)
from next_is_you.hospital_registry import clinic_name
from next_is_you.line_messaging import LinePushResult
from next_is_you.paused_service import PausedService, ReadEntry
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.persistence import VisitRepository
from next_is_you.read_verdict import judge_read
from next_is_you.reminder_decision import after_page_understood, decide_reminders
from next_is_you.storage import TAIPEI
from next_is_you.visit_lifecycle import visit_cutoff

LINE_RETRY_WINDOW = timedelta(hours=24)
# The Taipei hours in which drafts are rechecked: from the first, up to but not
# including the second.
RECHECK_FROM = time(6)
RECHECK_UNTIL = time(22)
# Reasons that mean a schedule read failed transiently; the sweep leaves such
# drafts untouched and unmarked, so a later tick asks again. The reader decides
# when the hospital is read again (`schedule_recheck`, #343).
_SWEEP_TRANSIENT_REASONS = frozenset(
    ("no_observation", "access_denied", "timeout", "schema_drift")
)


class LineSender(Protocol):
    async def push_text(
        self, recipient_id: str, text: str, *, retry_key: str
    ) -> LinePushResult: ...


Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class TickPlan:
    visits_evaluated: int = 0
    events_created: int = 0
    event_ids: tuple[str, ...] = ()
    closed: int = 0
    drafts_rechecked: int = 0
    drafts_scope_mismatch: int = 0
    # (visit id, recipient id) of each reminder the cap of 8 blocked this tick.
    cap_reached: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class LifecycleCounts:
    stops_finalized: int = 0
    visits_expired: int = 0
    withdrawals_erased: int = 0
    pending_invitees_erased: int = 0
    drafts_deleted: int = 0
    visits_deleted: int = 0


@dataclass(frozen=True, slots=True)
class SendResult:
    outcome: str
    started: bool
    settled: bool = True


class OutboxScheduler:
    """Evaluate visits and send through an externally serialized system gate."""

    def __init__(
        self,
        repository: VisitRepository,
        hospital_reader: HospitalReader | None,
        line_sender: LineSender | None,
        clock: Clock,
        paused: PausedService,
        schedule: ScheduleCheck | None = None,
    ) -> None:
        self._paused = paused
        self._schedule = schedule
        self._visits = repository
        self._hospital = hospital_reader
        self._line = line_sender
        self._clock = clock

    async def run_lifecycle(self, now: datetime) -> LifecycleCounts:
        """Advance stored data through its lifecycle without any outside request.

        Runs on every tick that is not under a recovery hold, including ticks
        under the send hold. Sends interrupted by a prior invocation are marked
        unknown first so the steps that wait on them can proceed.
        """
        if now.tzinfo is None:
            raise ValueError("scheduler time must be timezone-aware")
        await self._visits.recover_in_flight_events(now)
        return LifecycleCounts(
            stops_finalized=await self._visits.lifecycle.finalize_stops(now),
            visits_expired=await self._visits.lifecycle.end_day_over_visits(now),
            withdrawals_erased=await self._visits.recipients.erase_settled_withdrawals(),
            pending_invitees_erased=(
                await self._visits.recipients.erase_lapsed_pending_invitees(now)
            ),
            drafts_deleted=await self._visits.lifecycle.delete_expired_drafts(now),
            visits_deleted=await self._visits.lifecycle.delete_expired_visits(now),
        )

    async def prepare_tick(self, now: datetime) -> TickPlan:
        """Read hospitals and queue reminders. Call `run_lifecycle` first."""
        if now.tzinfo is None:
            raise ValueError("scheduler time must be timezone-aware")

        rechecked, mismatched = await self._preflight_sweep(now)

        if self._hospital is None or self._line is None:
            return TickPlan(
                drafts_rechecked=rechecked, drafts_scope_mismatch=mismatched
            )

        rows = await self._visits.active_schedule_rows()
        by_visit: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            by_visit.setdefault(str(row["id"]), []).append(row)

        evaluated = 0
        created = 0
        closed = 0
        event_ids: list[str] = []
        cap_reached: list[tuple[str, str]] = []

        for visit_id, selected_rows in by_visit.items():
            visit = selected_rows[0]
            sample_time = self._clock()
            if sample_time.tzinfo is None:
                raise ValueError("scheduler clock must return an aware datetime")
            cutoff = visit_cutoff(
                datetime.fromisoformat(str(visit["visit_date"])).date()
            )
            if sample_time >= cutoff:
                closed += await self._visits.lifecycle.end_day_over_visits(sample_time)
                continue

            scope = _scope(visit)
            try:
                observation = await self._observe(scope, sample_time)
            except TimeoutError:
                observation = None
                source_status, source_reason = "unavailable", "timeout"
            except Exception:
                observation = None
                source_status, source_reason = "invalid", "invalid_data"
            else:
                verdict = judge_read(observation, scope, sample_time)
                if isinstance(observation, ReadSkipped):
                    # Not a failed read, and no number to evaluate.
                    if verdict.status is not None and verdict.reason is not None:
                        await self._visits.set_source_read(
                            visit_id, verdict.status, verdict.reason
                        )
                    if observation.progress is not None:
                        # A page was read and understood, so it ends a run of
                        # unusable reads and no earlier number stays shown.
                        state = await self._visits.reminder_state(visit_id)
                        await self._visits.commit_reminders(
                            visit_id,
                            after_page_understood(state.memory, observation.progress),
                            observed_at=_parse_time(observation.progress.observed_at),
                            now=sample_time,
                        )
                        # A reminder already queued is still owed its retry.
                        event_ids.extend(
                            str(event["id"])
                            for event in await self._visits.retryable_events(visit_id)
                        )
                    continue
                assert verdict.status is not None and verdict.reason is not None
                source_status, source_reason = verdict.status, verdict.reason
                if isinstance(observation, (ReadFailed, SourceRefused)):
                    observation = None
            await self._visits.set_source_read(visit_id, source_status, source_reason)
            recipients = tuple(str(row["recipient_id"]) for row in selected_rows)
            decision = decide_reminders(
                expected_scope=scope,
                clinic=clinic_name(scope),
                patient_number=int(visit["patient_number"]),
                observation=observation,
                recipients=recipients,
                state=await self._visits.reminder_state(visit_id),
            )
            created += await self._visits.commit_reminders(
                visit_id,
                decision,
                observed_at=(
                    _parse_time(observation.observed_at)
                    if observation is not None
                    else sample_time
                ),
                now=sample_time,
            )
            cap_reached.extend(
                (visit_id, recipient) for recipient in decision.cap_blocked
            )
            evaluated += 1

            event_ids.extend(
                str(event["id"])
                for event in await self._visits.retryable_events(visit_id)
            )

        return TickPlan(
            visits_evaluated=evaluated,
            events_created=created,
            event_ids=tuple(event_ids),
            closed=closed,
            drafts_rechecked=rechecked,
            drafts_scope_mismatch=mismatched,
            cap_reached=tuple(cap_reached),
        )

    async def _observe(self, scope: ClinicScope, now: datetime) -> Any:
        """The scheduled progress read, which the paused service module may hold back."""
        assert self._hospital is not None
        hospital = self._hospital
        return await self._paused.read_progress(
            ReadEntry.SCHEDULED_PROGRESS, scope, lambda: hospital.observe(scope, now)
        )

    async def _preflight_sweep(self, now: datetime) -> tuple[int, int]:
        """Re-validate every future draft once per Taipei day.

        Runs from 06:00 to 22:00 Taipei time (#343). Outside those hours the
        tick looks for no draft and calls no reader. The reader Worker starts no
        new read from 21:50, so a refusal reaches a tick the same evening.

        Asks the hospital's reader whether each draft is still on its clinic
        schedule and branches only on the answer. A draft that is no longer
        scheduled, or that the hospital cancelled, flips `latest_source_read_*`
        to the organizer-attention signal. A transient read failure leaves the
        draft untouched and unmarked, so the next tick asks again; the reader Worker
        retries the hospital's page 30 minutes after a failed read, then hourly, at
        most 5 times that Taipei day (`schedule_recheck`). A day the hospital
        has not published yet marks the draft checked today and changes nothing
        else, so it is asked again once the hospital publishes that day.
        """
        if self._schedule is None:
            return 0, 0
        local = now.astimezone(TAIPEI)
        if not RECHECK_FROM <= local.time() < RECHECK_UNTIL:
            return 0, 0
        today = local.date()
        drafts = await self._visits.drafts_due_for_preflight_sweep(today)
        if not drafts:
            return 0, 0
        rechecked = 0
        mismatched = 0
        for draft in drafts:
            try:
                query = MatchQuery(
                    hospital=str(draft["hospital"]),
                    department_code=str(draft["department_code"]),
                    visit_date=datetime.fromisoformat(str(draft["visit_date"])).date(),
                    session=ClinicSession(str(draft["clinic_session"])),
                    clinic_code=str(draft["clinic_code"]),
                )
            except ValueError:
                continue
            try:
                match = await self._schedule.match_clinic(
                    query, now, ReadEntry.DAILY_RECHECK
                )
            except Exception:
                # A transport exception leaves the draft untouched and
                # unmarked; a later tick asks again.
                continue
            draft_id = str(draft["id"])
            if match.kind is MatchKind.UNAVAILABLE:
                if match.reason in _SWEEP_TRANSIENT_REASONS:
                    continue
                # Non-transient unavailable (visit_date_past from a race
                # across midnight, scope_mismatch) is a real mismatch and
                # belongs on the draft as an organizer signal.
                await self._visits.set_source_read(
                    draft_id, "scope_mismatch", "scope_mismatch"
                )
                mismatched += 1
            elif match.kind is MatchKind.NOT_APPLICABLE:
                # No clinic schedule to check against: do not flag, leave the
                # source-read status alone, and mark the day so the draft is
                # not fetched again on every later tick.
                await self._visits.mark_preflight_checked(draft_id, today)
                continue
            elif match.kind is MatchKind.NOT_YET_PUBLISHED:
                # Nothing to check against yet: do not flag, leave the
                # source-read status alone, and ask again on a later day.
                await self._visits.mark_preflight_checked(draft_id, today)
                continue
            elif match.kind is MatchKind.MATCHED:
                # The draft still matches; clear a prior scope_mismatch flag
                # so an earlier bad run does not linger as a false alarm.
                await self._visits.set_source_read(
                    draft_id, "unavailable", "no_observation"
                )
            else:
                # Not scheduled, moved, or cancelled by the hospital.
                await self._visits.set_source_read(
                    draft_id, "scope_mismatch", "scope_mismatch"
                )
                mismatched += 1
            await self._visits.mark_preflight_checked(draft_id, today)
            rechecked += 1
        return rechecked, mismatched

    async def send_event(
        self,
        event_id: str,
        *,
        before_request: Callable[[str], Awaitable[None]] | None = None,
    ) -> SendResult:
        """Start one request after the caller acquires the system-wide gate."""
        if self._line is None:
            return SendResult("skipped", False)
        event = await self._visits.retryable_event(event_id)
        if event is None:
            return SendResult("skipped", False)

        send_time = self._clock()
        if send_time.tzinfo is None:
            raise ValueError("scheduler clock must return an aware datetime")
        cutoff = visit_cutoff(datetime.fromisoformat(str(event["visit_date"])).date())
        if send_time >= cutoff:
            await self._visits.lifecycle.end_day_over_visits(send_time)
            return SendResult("skipped", False)
        first_request = event.get("first_request_at")
        if first_request is not None and send_time >= (
            _parse_time(str(first_request)) + LINE_RETRY_WINDOW
        ):
            return SendResult("unknown", False)

        attempt_count = await self._visits.begin_event_attempt(event_id, send_time)
        if attempt_count is None:
            return SendResult("skipped", False)
        if before_request is not None:
            await before_request(event_id)
        request_time = self._clock()
        if request_time.tzinfo is None:
            raise ValueError("scheduler clock must return an aware datetime")
        if request_time >= cutoff:
            await self._visits.lifecycle.end_day_over_visits(request_time)
            await self._abort_before_request(event_id, attempt_count, event)
            return SendResult("skipped", False)
        if first_request is not None and request_time >= (
            _parse_time(str(first_request)) + LINE_RETRY_WINDOW
        ):
            await self._abort_before_request(event_id, attempt_count, event)
            return SendResult("unknown", False)
        try:
            payload = json.loads(str(event["payload_json"]))
            result = await self._line.push_text(
                str(event["line_subject"]),
                str(payload["text"]),
                retry_key=str(event["retry_key"]),
            )
            outcome = result.outcome
            error_code = (
                None
                if outcome == "accepted"
                else f"http_{result.status_code}"
                if result.status_code is not None
                else "transport_unknown"
            )
        except Exception:
            outcome = "unknown"
            error_code = "transport_exception"
        settled = self._clock()
        settled_ok = await self._visits.settle_event_attempt(
            event_id,
            attempt_count,
            outcome,
            settled,
            error_code,
        )
        return SendResult(outcome, True, settled_ok)

    async def _abort_before_request(
        self,
        event_id: str,
        attempt_count: int,
        event: Mapping[str, Any],
    ) -> None:
        if not await self._visits.abort_event_attempt(
            event_id,
            attempt_count,
            previous_outcome=str(event["outcome"]),
            previous_request_started_at=(
                str(event["request_started_at"])
                if event.get("request_started_at") is not None
                else None
            ),
            previous_first_request_at=(
                str(event["first_request_at"])
                if event.get("first_request_at") is not None
                else None
            ),
            previous_settled_at=(
                str(event["settled_at"])
                if event.get("settled_at") is not None
                else None
            ),
            previous_error_code=(
                str(event["error_code"])
                if event.get("error_code") is not None
                else None
            ),
        ):
            raise RuntimeError("prepared outbox attempt could not be rolled back")


def _scope(row: Mapping[str, Any]) -> ClinicScope:
    return ClinicScope(
        hospital=str(row["hospital"]),
        visit_date=datetime.fromisoformat(str(row["visit_date"])).date(),
        department_code=str(row["department_code"]),
        clinic_code=str(row["clinic_code"]),
        session=ClinicSession(str(row["clinic_session"])),
        doctor_code=str(row["doctor_code"])
        if row.get("doctor_code") is not None
        else None,
        room_code=str(row["room_code"]) if row.get("room_code") is not None else None,
    )


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("stored timestamps must be timezone-aware")
    return parsed
