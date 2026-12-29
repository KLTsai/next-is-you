"""Scheduled alert evaluation and durable outbox delivery."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Awaitable, Callable, Mapping, Protocol

from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.attention_reasons import AttentionReason, confirmed_mismatch
from next_is_you.clinic_memory import longest_no_change
from next_is_you.domain import (
    ClinicMatch,
    ClinicSlot,
    ClinicScope,
    ClinicSession,
    HospitalReader,
    MatchKind,
    MatchQuery,
    MovedTo,
    QueueObservation,
    ReadFailed,
)
from next_is_you.hospital_registry import (
    clinic_name,
    is_after_published_start,
    published_start_of,
)
from next_is_you.line_messaging import LinePushResult
from next_is_you.organizer_notice import NoticeSettings
from next_is_you.paused_service import PausedService
from next_is_you.schedule_check import ScheduleCheck
from next_is_you.persistence import (
    MAX_LINE_ATTEMPTS,
    MONTHLY_LIMIT_REACHED,
    RETRIES_EXHAUSTED,
    VisitRepository,
)
from next_is_you.read_verdict import JudgedRead, judged_read
from next_is_you.refusal_catalog import (
    CARD_MISSING,
    CARDS_AMBIGUOUS,
    CLINIC_TO_BE_CHOSEN,
    SUBSTITUTE_DOCTOR,
    ReasonClass,
    SourceReadReason,
)
from next_is_you.reminder_decision import decide_reminders
from next_is_you.storage import LINE_RETRY_WINDOW, TAIPEI
from next_is_you.visit_lifecycle import ACTIVE, DRAFT, visit_cutoff

# The Taipei hours in which visits are rechecked: from the first, up to but not
# including the second.
RECHECK_FROM = time(6)
RECHECK_UNTIL = time(22)
# How long before the session's published start a running visit's clinic is
# checked on its day (#484).
VISIT_DAY_CHECK_LEAD = timedelta(hours=2)
# Reasons that mean a schedule read failed transiently; the sweep leaves such
# visits untouched and unmarked, so a later tick asks again. The reader decides
# when the hospital is read again (`schedule_recheck`, #343).
_RECHECK_TRANSIENT_REASONS = frozenset(
    ("no_observation", "access_denied", "timeout", "schema_drift")
)


class LineSender(Protocol):
    async def push_text(
        self, recipient_id: str, text: str, *, retry_key: str
    ) -> LinePushResult: ...

    async def remaining_messages(self) -> float | None: ...


Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class TickPlan:
    visits_evaluated: int = 0
    events_created: int = 0
    event_ids: tuple[str, ...] = ()
    closed: int = 0
    # Drafts and running visits the daily recheck answered about.
    rechecked: int = 0
    confirmed_mismatches: int = 0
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
    # What LINE's answer says of the month's allowance.
    newly_accepted: bool = False
    monthly_limit: bool = False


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
        notice_settings: NoticeSettings = NoticeSettings(),
    ) -> None:
        self._paused = paused
        self._schedule = schedule
        self._notice_settings = notice_settings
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
        await self._visits.clear_attention_reasons_of_past_months(now)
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

    async def prepare_tick(
        self, now: datetime, *, monthly_limit: bool = False
    ) -> TickPlan:
        """Read hospitals and queue messages. Call `run_lifecycle` first.

        `monthly_limit` says LINE's allowance for this month is known to be used
        up.
        """
        if now.tzinfo is None:
            raise ValueError("scheduler time must be timezone-aware")

        cap_reached: list[tuple[str, str]] = []
        rechecked, mismatched, created = await self._daily_recheck(now, cap_reached)

        if self._hospital is None or self._line is None:
            return TickPlan(
                events_created=created,
                rechecked=rechecked,
                confirmed_mismatches=mismatched,
                cap_reached=tuple(cap_reached),
            )

        # Before the reads, so a visit ending in this tick is not listed twice.
        event_ids: list[str] = await self._visits.owed_events()
        rows = await self._visits.active_schedule_rows()
        by_visit: dict[str, list[Mapping[str, Any]]] = {}
        for row in rows:
            by_visit.setdefault(str(row["id"]), []).append(row)

        evaluated = 0
        closed = 0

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
                read = await self._observe(scope, sample_time)
            except TimeoutError:
                read = ReadFailed("unavailable", "timeout")
            except Exception:
                read = ReadFailed("invalid", "invalid_data")
            judged = judged_read(read, scope, sample_time)
            if judged.moved_to is not None:
                # A draft is not read, so nothing else comes of this read.
                message_ids, capped = await self._return_moved(
                    visit, scope, judged.moved_to, sample_time
                )
                cap_reached.extend((visit_id, recipient) for recipient in capped)
                event_ids.extend(message_ids)
                created += len(message_ids)
                mismatched += 1
                continue
            if judged.verdict.status is not None and judged.verdict.reason is not None:
                await self._visits.set_source_read(
                    visit_id, judged.verdict.status, judged.verdict.reason
                )
            await self._record_card_finding(visit, judged, sample_time)
            decision = decide_reminders(
                expected_scope=scope,
                clinic=clinic_name(scope),
                patient_number=int(visit["patient_number"]),
                read=judged,
                recipients=tuple(str(row["recipient_id"]) for row in selected_rows),
                state=await self._visits.reminder_state(visit_id),
                after_published_start=is_after_published_start(scope, sample_time),
            )
            if decision is not None:
                created += await self._visits.commit_reminders(
                    visit_id,
                    decision,
                    observed_at=(
                        _parse_time(judged.page.observed_at)
                        if judged.page is not None
                        else sample_time
                    ),
                    now=sample_time,
                    longest_no_change_minutes=_no_change_minutes(judged.page, visit),
                )
                cap_reached.extend(
                    (visit_id, recipient) for recipient in decision.cap_blocked
                )
            # A message already queued is still owed its retry, whether or not
            # this read decided anything: most ticks fetch no page.
            event_ids.extend(
                str(event["id"])
                for event in await self._visits.retryable_events(visit_id)
            )
            if judged.skip_reason is None:
                evaluated += 1

        # After the reads, so a reason one of them found or cleared is seen, and
        # after the reminders in the order of requests.
        queued = await self._visits.organizer_notices.queue(
            now,
            self._notice_settings,
            monthly_limit=monthly_limit,
            other_requests=len(event_ids),
            remaining_messages=self._remaining_messages,
        )
        created += queued.created
        event_ids.extend(queued.event_ids)

        return TickPlan(
            visits_evaluated=evaluated,
            events_created=created,
            event_ids=tuple(event_ids),
            closed=closed,
            rechecked=rechecked,
            confirmed_mismatches=mismatched,
            cap_reached=tuple(cap_reached),
        )

    async def _return_moved(
        self,
        visit: Mapping[str, Any],
        scope: ClinicScope,
        moved_to: MovedTo,
        now: datetime,
    ) -> tuple[list[str], list[str]]:
        """Return a visit whose doctor the day's list shows in another room.

        Returns what `VisitRepository.return_to_draft` does.
        """
        reason = confirmed_mismatch(ClinicMatch(MatchKind.MOVED, moved_to=moved_to))
        assert reason is not None
        clinic = MatchQuery(
            hospital=scope.hospital,
            department_code=scope.department_code,
            visit_date=scope.visit_date,
            session=scope.session,
            clinic_code=scope.clinic_code,
        )
        return await self._visits.return_to_draft(str(visit["id"]), clinic, reason, now)

    async def _record_card_finding(
        self, visit: Mapping[str, Any], judged: JudgedRead, now: datetime
    ) -> None:
        """Mark the visit with what this read found of its card (#544).

        Only a read that found something changes anything: one that could not
        read the list, or was not due, leaves the reasons as they are. The reader
        reads from one hour before the session's published start, so nothing is
        found earlier. Nothing is written for what the visit already stores.
        """
        raised: str | None = None
        cleared: set[str] = set()
        page = judged.page
        substitute = (
            judged.substitute_doctor
            or judged.verdict.reason is SourceReadReason.SUBSTITUTE_DOCTOR
            or (page is not None and page.substitute_doctor)
        )
        if judged.card_absent:
            raised, cleared = CARD_MISSING, {CARDS_AMBIGUOUS}
        elif judged.verdict.reason is SourceReadReason.AMBIGUOUS_MATCH:
            raised, cleared = CARDS_AMBIGUOUS, {CARD_MISSING}
        elif page is not None or judged.card_found or substitute:
            cleared = {CARD_MISSING, CARDS_AMBIGUOUS}
            raised = SUBSTITUTE_DOCTOR if substitute else None
        stored = set(str(visit["stored_reasons"] or "").split(","))
        cleared &= stored
        if raised in stored:
            raised = None
        if raised or cleared:
            await self._visits.record_card_finding(
                str(visit["id"]), raised=raised, cleared=cleared, now=now
            )

    async def _observe(self, scope: ClinicScope, now: datetime) -> Any:
        """The scheduled progress read, which the paused service module may hold back."""
        assert self._hospital is not None
        hospital = self._hospital
        return await self._paused.read_hospital(
            scope.hospital, now, lambda: hospital.observe(scope, now)
        )

    async def _daily_recheck(
        self, now: datetime, cap_reached: list[tuple[str, str]]
    ) -> tuple[int, int, int]:
        """Re-validate every future draft and running visit once per Taipei day.

        A running visit's own day is checked once more, from
        `VISIT_DAY_CHECK_LEAD` before the session's published start and only
        until that start (#484). It asks the schedule's rows for today, from a
        read made since the check's time, and neither the day's earlier mark nor
        its earlier reads hold it back.

        Runs from 06:00 to 22:00 Taipei time (#343). Outside those hours the
        tick looks for no visit and calls no reader. The reader Worker starts no
        new read from 21:50, so a refusal reaches a tick the same evening.

        Asks the hospital's reader whether each visit is still on its clinic
        schedule and branches only on the answer. A confirmed mismatch marks a
        draft with its attention reason, and returns a running visit to draft
        with it (#483); a match clears one a draft carries. The source-read
        status of a draft is left alone, since nothing here reads the clinic's
        progress. A transient read failure leaves the visit untouched and
        unmarked, so the next tick asks again; the reader Worker retries the
        hospital's page 30 minutes after a failed read, then hourly, at most 5
        times that Taipei day (`schedule_recheck`). A day the hospital has not
        published yet marks the visit checked today and changes nothing else, so
        it is asked again once the hospital publishes that day.

        Returns the visits rechecked, the mismatches confirmed and the messages
        stored, adding to `cap_reached` each one the cap blocked.
        """
        if self._schedule is None:
            return 0, 0, 0
        local = now.astimezone(TAIPEI)
        if not RECHECK_FROM <= local.time() < RECHECK_UNTIL:
            return 0, 0, 0
        today = local.date()
        due = await self._visits.visits_due_for_recheck(today)
        if not due:
            return 0, 0, 0
        rechecked = 0
        mismatched = 0
        created = 0
        for visit in due:
            # A running visit always has its clinic chosen.
            if visit["clinic_code"] is None:
                if await self._recheck_to_be_chosen(visit, now):
                    rechecked += 1
                continue
            try:
                query = MatchQuery(
                    hospital=str(visit["hospital"]),
                    department_code=str(visit["department_code"]),
                    visit_date=datetime.fromisoformat(str(visit["visit_date"])).date(),
                    session=ClinicSession(str(visit["clinic_session"])),
                    clinic_code=str(visit["clinic_code"]),
                )
            except ValueError:
                continue
            check_from = None
            if visit["state"] == ACTIVE and query.visit_date == today:
                start = published_start_of(_scope(visit))
                if start is None or not start - VISIT_DAY_CHECK_LEAD <= now < start:
                    continue
                check_from = start - VISIT_DAY_CHECK_LEAD
            try:
                if check_from is None:
                    match = await self._schedule.match_clinic(query, now)
                else:
                    started = visit["last_started_at"]
                    match = await self._schedule.match_today(
                        query,
                        now,
                        check_from,
                        None if started is None else datetime.fromisoformat(started),
                    )
            except Exception:
                # A transport exception leaves the visit untouched and
                # unmarked; a later tick asks again.
                continue
            visit_id = str(visit["id"])
            if (
                match.kind is MatchKind.UNAVAILABLE
                and match.reason in _RECHECK_TRANSIENT_REASONS
            ):
                continue
            if match.kind in (MatchKind.NOT_APPLICABLE, MatchKind.NOT_YET_PUBLISHED):
                # Nothing to check against: reasons stay, and the day is marked
                # so the visit is not asked again before the next one.
                await self._mark_rechecked(visit_id, today, check_from)
                continue
            reason = confirmed_mismatch(match)
            if reason is not None:
                if visit["state"] == ACTIVE:
                    message_ids, capped = await self._visits.return_to_draft(
                        visit_id, query, reason, now
                    )
                    created += len(message_ids)
                    cap_reached.extend((visit_id, recipient) for recipient in capped)
                else:
                    await self._visits.raise_attention_reason(
                        visit_id,
                        reason,
                        guard=still_the_draft_of(visit_id, query),
                        now=now,
                    )
                mismatched += 1
            elif match.kind is MatchKind.MATCHED and visit["state"] == DRAFT:
                await self._visits.clear_attention_reasons(
                    visit_id, (ReasonClass.CONFIRMED_MISMATCH,)
                )
            await self._mark_rechecked(visit_id, today, check_from)
            rechecked += 1
        return rechecked, mismatched, created

    async def _mark_rechecked(
        self, visit_id: str, today: date, check_from: datetime | None
    ) -> None:
        if check_from is None:
            await self._visits.mark_preflight_checked(visit_id, today)
        else:
            await self._visits.mark_visit_day_checked(visit_id)

    async def _recheck_to_be_chosen(
        self, draft: Mapping[str, Any], now: datetime
    ) -> bool:
        """Mark a draft that names no clinic once its day's clinics can be listed.

        A list that cannot be read leaves the draft unchecked for a later tick.
        On the visit day so does every answer with no clinic to pick, whatever
        its reason: the day has no other tick to wait for.
        """
        assert self._schedule is not None
        try:
            clinic = ClinicSlot(
                hospital=str(draft["hospital"]),
                department_code=str(draft["department_code"]),
                visit_date=datetime.fromisoformat(str(draft["visit_date"])).date(),
                session=ClinicSession(str(draft["clinic_session"])),
            )
        except ValueError:
            return False
        try:
            roster = await self._schedule.recheck_roster(clinic.roster_query, now)
        except Exception:
            return False
        if roster is None or roster.reason in _RECHECK_TRANSIENT_REASONS:
            return False
        draft_id = str(draft["id"])
        today = now.astimezone(TAIPEI).date()
        listed = roster.available and bool(roster.clinics)
        if clinic.visit_date == today and not listed:
            return False
        if listed:
            await self._visits.raise_attention_reason(
                draft_id,
                AttentionReason(CLINIC_TO_BE_CHOSEN),
                guard=still_the_draft_of(draft_id, clinic),
                now=now,
            )
        await self._visits.mark_preflight_checked(draft_id, today)
        return True

    async def _remaining_messages(self) -> float | None:
        return None if self._line is None else await self._line.remaining_messages()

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
        newly_accepted = monthly_limit = False
        try:
            payload = json.loads(str(event["payload_json"]))
            result = await self._line.push_text(
                str(event["line_subject"]),
                str(payload["text"]),
                retry_key=str(event["retry_key"]),
            )
            outcome = result.outcome
            newly_accepted = result.newly_accepted
            monthly_limit = result.monthly_limit
            error_code = (
                None
                if outcome == "accepted"
                else MONTHLY_LIMIT_REACHED
                if monthly_limit
                else f"http_{result.status_code}"
                if result.status_code is not None
                else "transport_unknown"
            )
        except Exception:
            outcome = "unknown"
            error_code = "transport_exception"
        if outcome == "unknown" and attempt_count >= MAX_LINE_ATTEMPTS:
            outcome, error_code = "failed", RETRIES_EXHAUSTED
        settled = self._clock()
        settled_ok = await self._visits.settle_event_attempt(
            event_id,
            attempt_count,
            outcome,
            settled,
            error_code,
            newly_accepted=newly_accepted,
        )
        return SendResult(outcome, True, settled_ok, newly_accepted, monthly_limit)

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


def _no_change_minutes(
    page: QueueObservation | None, visit: Mapping[str, Any]
) -> int | None:
    """The longest the page stood still during this visit, in whole minutes."""
    if page is None or page.no_change_stretches is None:
        return None
    # A visit started before `last_started_at` was stored has only its first start.
    started = datetime.fromisoformat(
        str(visit["last_started_at"] or visit["started_at"])
    )
    stretch = longest_no_change(page.no_change_stretches, started)
    return int(stretch.total_seconds() // 60)


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("stored timestamps must be timezone-aware")
    return parsed
