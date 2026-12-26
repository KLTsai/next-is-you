"""One browser journey case for every answer Start can give (#146, #429).

`test_start_refusal_journeys.py` presses Start once per case, and
`test_refusal_catalog.py` fails when this list and the backend catalog differ,
so a new Start refusal code needs a case here. Start looks codes up in both the
Start refusals and the request errors, so the request errors it can answer have
a case too (`START_REQUEST_ERRORS`). A case states what makes the real
backend answer with its code and the text the organizer must then read.

`journey` is the in-process harness of
`test_local_acceptance_hospital_fallbacks.py`. This module does not import it,
so the catalog test runs without the browser tooling.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Callable

from next_is_you.domain import (
    ClinicMatch,
    ClinicScope,
    ClinicSession,
    MatchKind,
    MovedTo,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    Redirect,
    SourceRefused,
)
from next_is_you.hospital_registry import HOSPITAL_REGISTRY, HospitalEntry
from next_is_you.paused_service import PausedService
from next_is_you.persistence import VisitRepository
from reader_alarm_support import FakeClock
from stepped_start_support import ReaderNamespace, schedule_source
from synthetic_hospital import (
    FULL_SCHEDULE_ID,
    SCRIPTED_SCHEDULE_NAME,
    SYNTHETIC_ID,
    Result,
    SyntheticSource,
    scripted_schedule_entry,
    synthetic_entry,
)

DRAFT_ID = "draft-under-test"
RUNNING_ID = "visit-already-running"
RECIPIENT_ID = "selected-family"
CLINIC_CODE = "A-12"

YESTERDAY = date(2026, 9, 26)
TODAY = date(2026, 9, 27)
TOMORROW = date(2026, 9, 28)
UNPUBLISHED_DAY = date(2026, 10, 20)
# 21:01 in Taipei on TODAY.
NOW = datetime.fromisoformat("2026-09-27T13:01:00+00:00")
# 23:59 in Taipei on TODAY, when the day's visits close.
CUTOFF = datetime.fromisoformat("2026-09-27T15:59:00+00:00")

MATCHED = ClinicMatch(MatchKind.MATCHED, clinic_code=CLINIC_CODE)


def usable_read(scope: ClinicScope, now: datetime) -> QueueObservation:
    return QueueObservation(scope, now.isoformat(), 70, trustworthy_current=True)


def full_schedule_registration(
    match: ClinicMatch = MATCHED,
    read: Callable[[ClinicScope, datetime], Result] = usable_read,
) -> tuple[str, HospitalEntry]:
    return FULL_SCHEDULE_ID, scripted_schedule_entry(match, read)


def current_number_only_registration(
    outcome: int | None | Exception,
) -> tuple[str, HospitalEntry]:
    return SYNTHETIC_ID, synthetic_entry(SyntheticSource(outcome))


async def seed_draft(
    journey: Any, visit_id: str, case: StartRefusalCase, patient_number: int = 85
) -> None:
    visits = VisitRepository(journey.database)
    await visits.create_draft(
        visit_id=visit_id,
        hospital=case.hospital[0],
        visit_day=case.visit_day,
        department_code="OPH",
        clinic_code=case.clinic_code,
        clinic_session="afternoon",
        patient_number=patient_number,
        now=case.now,
    )
    assert await visits.add_recipient(visit_id, RECIPIENT_ID, case.now)


def another_visit_is_running(journey: Any, case: StartRefusalCase) -> None:
    async def run_another() -> None:
        # Another number: no two open visits share an appointment.
        await seed_draft(journey, RUNNING_ID, case, patient_number=86)
        visits = VisitRepository(journey.database)
        assert await visits.lifecycle.start(RUNNING_ID, case.now)

    asyncio.run(run_another())


OTHER_DRAFT_ID = "draft-of-the-same-clinic"


def another_draft_holds_the_clinic(journey: Any, case: StartRefusalCase) -> None:
    """Start resolves the draft's old clinic code onto this draft's (#151)."""

    async def draft_it() -> None:
        await seed_draft(
            journey, OTHER_DRAFT_ID, replace(case, clinic_code=CLINIC_CODE)
        )

    asyncio.run(draft_it())


def reader_whose_reads_are_too_old(journey: Any, case: StartRefusalCase) -> None:
    """A real reader Worker whose clock is behind, so no read is fresh for Start (#368)."""
    clock = FakeClock(case.now - timedelta(seconds=61))
    journey.bind_schedule_reader(ReaderNamespace(schedule_source(), clock))


def reader_that_answers_moved(journey: Any, case: StartRefusalCase) -> None:
    """The reader object says the drafted clinic's doctor is now in room 09, in the morning."""
    moved = ClinicMatch(MatchKind.MOVED, moved_to=MovedTo("09", ClinicSession.MORNING))
    journey.bind_scripted_schedule(scripted_schedule_entry(moved, usable_read))


def hospital_reading_is_stopped(refused: SourceRefused) -> Any:
    """The hospital refused or redirected an earlier read today."""

    def arrange(journey: Any, case: StartRefusalCase) -> None:
        paused = PausedService(journey.gate.ctx.storage, journey.gate.env)
        asyncio.run(paused.stop_reading(case.hospital[0], refused, case.now))

    return arrange


@dataclass(frozen=True, kw_only=True)
class StartRefusalCase:
    code: str
    text: str
    # The hospital's registry id and entry, registered for this case only.
    hospital: tuple[str, HospitalEntry] = full_schedule_registration()
    clinic_code: str | None = CLINIC_CODE
    visit_day: date = TOMORROW
    now: datetime = NOW
    # What else is true before the page is opened.
    arrange: Callable[[Any, StartRefusalCase], None] = lambda journey, case: None
    # What changes after the page is open, just before Start is pressed.
    before_press: Callable[[Any], None] = lambda journey: None


# The request errors a Start can answer: the gate is missing, the visit is gone,
# or its state no longer allows Start.
START_REQUEST_ERRORS = frozenset(
    {
        "service_unavailable",
        "visit_not_found",
        "visit_action_not_allowed",
        "duplicate_visit",
    }
)

START_REFUSAL_CASES: tuple[StartRefusalCase, ...] = (
    StartRefusalCase(
        code="service_unavailable",
        text="目前無法使用提醒服務。",
        # Not before the page opens: signing in needs the gate too.
        before_press=lambda journey: journey.unbind_gate(),
    ),
    StartRefusalCase(
        code="visit_not_found",
        text="找不到這筆追蹤，請重新載入。",
        # A visit deleted for real leaves no card once the page reloads the
        # list, so only the gate loses it and the card stays to show the text.
        arrange=lambda journey, case: journey.hide_visits_from_gate(),
    ),
    StartRefusalCase(
        code="visit_action_not_allowed",
        text="這筆追蹤的狀態已經變了，請重新載入看最新狀態。",
        visit_day=TODAY,
        now=CUTOFF,
    ),
    StartRefusalCase(
        code="duplicate_visit",
        # The second sentence is the link to the other draft's card.
        text="已經有一筆同一天、同診次、同門診、同看診號碼的叫號追蹤。 前往那一筆叫號追蹤",
        clinic_code="old-code",
        visit_day=TODAY,
        arrange=another_draft_holds_the_clinic,
    ),
    StartRefusalCase(
        code="another_visit_running",
        # The second sentence is the link to the running visit's card.
        text="目前已有一筆追蹤在進行中，請先停止它再開始這一筆。 前往進行中的叫號追蹤",
        arrange=another_visit_is_running,
    ),
    StartRefusalCase(
        code="ineligible_recipients",
        text="通知對象已無法接收 LINE 通知，請重新選擇。",
        arrange=lambda journey, case: journey.deactivate_recipient(),
    ),
    StartRefusalCase(
        code="visit_date_past",
        text="看診日期已過，請選擇今天或之後的日期。",
        visit_day=YESTERDAY,
    ),
    StartRefusalCase(
        code="clinic_not_chosen",
        text="還沒選擇門診，所以沒有開始追蹤。請按「修正草稿」選擇醫師。",
        clinic_code=None,
    ),
    # The clinic schedule's answers.
    StartRefusalCase(
        code="clinic_ambiguous",
        text="院方今天有多個門診符合，系統不猜，不會發 LINE 通知。請重新選擇門診。",
        hospital=full_schedule_registration(
            ClinicMatch(MatchKind.UNAVAILABLE, reason="ambiguous_match")
        ),
    ),
    StartRefusalCase(
        code="doctor_not_scheduled",
        text="所選醫師在那天並沒有看診，請重新選擇醫師或日期。",
        hospital=full_schedule_registration(ClinicMatch(MatchKind.NOT_SCHEDULED)),
    ),
    StartRefusalCase(
        code="clinic_combo_mismatch",
        text="合成醫師甲醫師那天改到早診 09 診，所以沒有開始追蹤。請重新選擇門診。",
        # NTUH's own schedule reading names the doctor from the clinic code.
        hospital=("ntuh-main", HOSPITAL_REGISTRY["ntuh-main"]),
        clinic_code="03/合成醫師甲/角膜",
        arrange=reader_that_answers_moved,
    ),
    StartRefusalCase(
        code="clinic_cancelled_at_start",
        text="此診那天停診，所以沒有開始追蹤。",
        hospital=full_schedule_registration(ClinicMatch(MatchKind.CANCELLED)),
    ),
    StartRefusalCase(
        code="session_not_offered",
        text="臺大公布的門診表上，這個科別這天沒有夜間門診。",
        hospital=full_schedule_registration(ClinicMatch(MatchKind.SESSION_NOT_OFFERED)),
    ),
    StartRefusalCase(
        code="schedule_unavailable",
        text="暫時無法驗證醫師排班（院方頁回應異常），請稍後再試。",
        hospital=full_schedule_registration(
            ClinicMatch(MatchKind.UNAVAILABLE, reason="timeout")
        ),
    ),
    StartRefusalCase(
        code="visit_date_out_of_schedule_window",
        text=(
            f"{SCRIPTED_SCHEDULE_NAME} 目前只公布到 10/11 的門診表。"
            "10/20 的門診表預計 10/13 00:00 公布，公布後系統會自動核對你存的草稿。"
        ),
        hospital=full_schedule_registration(
            ClinicMatch(
                MatchKind.NOT_YET_PUBLISHED,
                schedule_end=date(2026, 10, 11),
                release_time=datetime.fromisoformat("2026-10-13T00:00:00+08:00"),
            )
        ),
        visit_day=UNPUBLISHED_DAY,
    ),
    StartRefusalCase(
        code="schedule_read_unfinished",
        text="門診表還沒讀完，請再按一次檢查並開始。",
        hospital=("ntuh-main", HOSPITAL_REGISTRY["ntuh-main"]),
        # NTUH's own clinic code form: room, doctor and clinic type.
        clinic_code="03/合成醫師甲/角膜",
        arrange=reader_whose_reads_are_too_old,
    ),
    StartRefusalCase(
        code="hospital_reading_stopped",
        text="院方拒絕讀取，已停止讀取這家醫院。請聯絡服務負責人。",
        arrange=hospital_reading_is_stopped(SourceRefused()),
    ),
    StartRefusalCase(
        code="hospital_reading_paused_today",
        text="院方網頁轉到別的網址，今天暫停讀取這家醫院。明天再試。",
        arrange=hospital_reading_is_stopped(
            SourceRefused(Redirect(302, same_host=True, same_path=False))
        ),
    ),
    # The visit-day clinic read of a full-schedule hospital.
    StartRefusalCase(
        code="observation_unavailable",
        text="目前沒有可用的可信院方觀察，維持草稿。",
        hospital=full_schedule_registration(
            read=lambda scope, now: ReadFailed("unavailable", "timeout")
        ),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="observation_stale",
        text="院方觀察已過期，維持草稿。",
        hospital=full_schedule_registration(
            read=lambda scope, now: usable_read(scope, now - timedelta(minutes=3))
        ),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="observation_scope_mismatch",
        text="院方觀察與所選診次不符，維持草稿。",
        hospital=full_schedule_registration(
            read=lambda scope, now: usable_read(replace(scope, clinic_code="B-34"), now)
        ),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="observation_untrusted",
        text="院方資料尚未通過可信度檢查，維持草稿。",
        hospital=full_schedule_registration(
            read=lambda scope, now: replace(
                usable_read(scope, now), trustworthy_current=False
            )
        ),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="observation_invalid",
        text="院方資料無效，維持草稿。",
        hospital=full_schedule_registration(
            read=lambda scope, now: replace(
                usable_read(scope, now), observed_at="not a time"
            )
        ),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="clinic_looks_ended",
        text="此診今天看起來已經看完了，所以沒有開始追蹤。",
        hospital=full_schedule_registration(
            read=lambda scope, now: ReadSkipped("clinic_quiet")
        ),
        visit_day=TODAY,
    ),
    # A hospital that publishes only the current number.
    StartRefusalCase(
        code="start_on_visit_day_only",
        text="這家醫院沒有公布門診表，9/28 看診當天才能開始。",
        hospital=current_number_only_registration(7),
    ),
    StartRefusalCase(
        code="hospital_cannot_find_clinic",
        text="院方目前查不到此診。如果還沒開診，請開診後再試；否則請核對診間代碼。",
        hospital=current_number_only_registration(None),
        visit_day=TODAY,
    ),
    StartRefusalCase(
        code="hospital_page_unreachable",
        text="暫時讀不到院方資料，請稍後再試。",
        hospital=current_number_only_registration(TimeoutError()),
        visit_day=TODAY,
    ),
)
