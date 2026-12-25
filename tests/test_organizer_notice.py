"""The first organizer notice about a visit's problem (#527).

Fixture/mock evidence: the send gate's ticks on a settable clock over the real
migrations, with the local-test LINE sender. Nothing here is evidence about how
LINE behaves.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from local_d1 import LocalD1
from next_is_you.attention_reason_writes import Guard
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicMatch, ClinicSession, MatchKind, MatchQuery
from next_is_you.organizer_notice import NoticeSettings, line_width, notice_text
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.refusal_catalog import ATTENTION_RULES, ReasonClass
from next_is_you.send_gate import SystemSendGate
from next_is_you.visit_view import organizer_visit_view
from running_visit_support import (
    Gate,
    a_running_visit,
    row,
    send_record,
    session_starts_at_nine,
)
from send_gate_support import LocalContext, accept_database_edits, checked_in
from taipei_time import TAIPEI
from visit_states import add_recipient_account

ROOT = Path(__file__).resolve().parent.parent
ORGANIZER = "U" + "a" * 32
ORIGIN = "https://family.example"
# 2026-11-28 is a Saturday, 11/27 a Friday.
VISIT_DAY = date(2026, 11, 27)
CANCELLED = "clinic_cancelled"


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """A moment of November 2026 in Taipei."""
    return datetime(2026, 11, day, hour, minute, tzinfo=TAIPEI)


NOON = at(25, 12)


class Household:
    """The send gate of an environment whose organizer list holds `organizers`."""

    def __init__(self, *organizers: str) -> None:
        self.database = LocalD1()
        self.gate = SystemSendGate(
            LocalContext(),
            {
                "DB": self.database,
                "NIY006_LOCAL_TEST_MODE": "1",
                "NIY_ENVIRONMENT": "local-test",
                "ORGANIZER_LINE_SUBJECTS": ",".join(organizers or (ORGANIZER,)),
                "LINE_LOGIN_REDIRECT_URI": f"{ORIGIN}/auth/line/callback",
            },
        )
        self.visits = VisitRepository(CloudflareD1Store(self.database))

    async def sign_in(
        self, subject: str = ORGANIZER, check: str = "friend", when: datetime = NOON
    ) -> None:
        await self.gate.organizer_signed_in(subject, when.isoformat(), check)

    async def draft(
        self,
        visit_id: str = "v1",
        *,
        visit_day: date = VISIT_DAY,
        clinic_code: str | None = "07/合成醫師甲/一般",
        department_code: str = "OPH",
        session: str = "morning",
        patient_number: int = 35,
    ) -> None:
        await self.visits.create_draft(
            visit_id=visit_id,
            hospital="ntuh-main",
            visit_day=visit_day,
            department_code=department_code,
            clinic_code=clinic_code,
            clinic_session=session,
            patient_number=patient_number,
            now=NOON,
        )

    async def find(
        self,
        when: datetime,
        code: str = CANCELLED,
        visit_id: str = "v1",
        detail: dict | None = None,
    ) -> None:
        """Mark the visit with a reason, as found at `when`."""
        await self.visits.raise_attention_reason(
            visit_id,
            AttentionReason(code, detail),
            guard=Guard("1", ()),
            now=when,
        )

    async def tick(self, when: datetime) -> dict:
        return await self.gate.scheduled_tick(when.isoformat())

    async def requests(self) -> list[tuple[str, str]]:
        """(LINE ID, text) of every request, oldest first."""
        return [
            (body["to"], body["messages"][0]["text"])
            for body in (
                json.loads(item["body"])
                for item in (await self.gate.test_snapshot())["line_requests"]
            )
        ]


@pytest.mark.asyncio
async def test_the_organizer_gets_one_first_notice_in_the_captains_format() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(NOON)

    await home.tick(NOON)
    await home.tick(NOON + timedelta(minutes=5))

    assert await home.requests() == [
        (
            ORGANIZER,
            "🩺 需要處理｜11/27（五）\n"
            "台大眼科・上午 07診・35 號\n"
            "院方公告此診停診，\n"
            "請改約其他日期。\n"
            "https://family.example/",
        )
    ]


SECOND = "U" + "b" * 32
FAMILY = "U" + "f" * 32
MOVED = {"room": "09", "session": "afternoon"}
# Every reason that exists today and is sent, with what it is raised with.
SENT_REASONS = [
    ("clinic_not_scheduled", None),
    ("clinic_cancelled", None),
    ("doctor_moved", MOVED),
    ("clinic_to_be_chosen", None),
]


def test_every_reason_the_catalog_would_send_is_covered_here() -> None:
    """A new reason needs a notice text before a tick meets it."""
    assert {code for code, _ in SENT_REASONS} == {
        str(code)
        for code, rule in ATTENTION_RULES.items()
        if rule.reason_class is not ReasonClass.DELIVERY_PROBLEM
    }


async def start(home: Household, visit_id: str = "v1", *, also: tuple = ()) -> None:
    """Start the visit for a family member who is no organizer, and `also`."""
    store = CloudflareD1Store(home.database)
    await add_recipient_account(store, "family")
    home.database.connection.execute(
        "UPDATE recipients SET line_subject = ? WHERE id = 'family'", (FAMILY,)
    )
    for recipient_id in ("family", *also):
        assert await home.visits.add_recipient(visit_id, recipient_id, NOON)
    assert await home.visits.lifecycle.start(visit_id, NOON)
    await accept_database_edits(home.gate)


async def organizer_record(home: Household) -> str:
    """The recipient id of the one organizer."""
    (record,) = [
        item for item in await home.visits.eligible_recipients() if item["is_organizer"]
    ]
    return str(record["id"])


def stored(home: Household) -> list[dict]:
    """The stored messages, oldest first."""
    return send_record(home.database.connection)


async def to(home: Household, subject: str) -> list[str]:
    return [text for who, text in await home.requests() if who == subject]


async def card(home: Household, visit_id: str = "v1") -> dict:
    """The visit as the organizer's page receives it."""
    (item,) = [
        item
        for item in organizer_visit_view(
            await home.visits.organizer_visits(),
            await home.visits.attention_reasons(),
        )
        if item["id"] == visit_id
    ]
    return item


@pytest.mark.asyncio
@pytest.mark.parametrize("running", [False, True], ids=["draft", "running"])
@pytest.mark.parametrize(("code", "detail"), SENT_REASONS)
async def test_each_organizer_gets_one_notice_of_each_reason_for_the_visits_life(
    code: str, detail: dict | None, running: bool
) -> None:
    home = Household(ORGANIZER, SECOND)
    await home.sign_in(ORGANIZER)
    await home.sign_in(SECOND)
    await home.draft()
    if running:
        await start(home)
    await home.find(NOON, code, detail=detail)
    await home.tick(NOON)

    # It clears, and later comes back.
    await home.visits.clear_attention_reasons(
        "v1", (ReasonClass.CONFIRMED_MISMATCH, ReasonClass.DRAFT_ONLY)
    )
    await home.tick(NOON + timedelta(minutes=5))
    await home.find(NOON + timedelta(minutes=10), code, detail=detail)
    await home.tick(NOON + timedelta(minutes=10))

    assert len(await to(home, ORGANIZER)) == 1
    assert len(await to(home, SECOND)) == 1


@pytest.mark.asyncio
async def test_an_organizer_off_the_visit_gets_the_notice_and_no_reminder() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await start(home)
    await home.find(NOON)
    assert await home.gate.set_test_observation(30, progress=checked_in(5, patient=35))

    await home.tick(at(27, 9, 30))

    assert [text.splitlines()[0] for text in await to(home, ORGANIZER)] == [
        "🩺 需要處理｜11/27（五）"
    ]
    assert await to(home, FAMILY) != []
    assert not any("需要處理" in text for text in await to(home, FAMILY))
    organizer = await organizer_record(home)
    assert [
        item["event_kind"] for item in stored(home) if item["recipient_id"] == organizer
    ] == ["first_notice"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "why", ["not_friend", "never_verified", "withdrawn", "off_list"]
)
async def test_an_organizer_who_cannot_be_sent_to_reads_it_on_the_page_only(
    why: str,
) -> None:
    home = Household(ORGANIZER if why != "off_list" else SECOND)
    if why == "not_friend":
        await home.sign_in(check="not_friend")
    elif why == "never_verified":
        await home.sign_in(check="unknown")
    else:
        await home.sign_in()
    if why == "withdrawn":
        assert await home.gate.withdraw_recipient(await organizer_record(home))
    await home.draft()
    await home.find(NOON)

    await home.tick(NOON)

    assert await home.requests() == []
    assert stored(home) == []
    assert [reason["code"] for reason in (await card(home))["attention_reasons"]] == [
        CANCELLED
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [CANCELLED, "clinic_to_be_chosen"])
async def test_a_reason_found_at_2300_is_sent_at_0730(code: str) -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(at(25, 23), code)

    await home.tick(at(25, 23))
    await home.tick(at(26, 7, 29))
    assert await home.requests() == []
    assert stored(home) == []

    await home.tick(at(26, 7, 30))
    assert len(await home.requests()) == 1


@pytest.mark.asyncio
async def test_a_reason_found_at_2159_is_sent_at_once() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(at(25, 21, 59))

    await home.tick(at(25, 21, 59))

    assert len(await home.requests()) == 1


@pytest.mark.asyncio
async def test_a_clinic_to_be_chosen_found_on_the_visit_morning_waits_for_0730() -> (
    None
):
    home = Household()
    await home.sign_in()
    await home.draft(clinic_code=None)
    await home.find(at(27, 6), "clinic_to_be_chosen")

    await home.tick(at(27, 6))
    assert await home.requests() == []
    await home.tick(at(27, 7, 30))

    assert len(await home.requests()) == 1


@pytest.mark.asyncio
async def test_a_cancellation_the_visit_day_check_finds_at_0700_is_sent_at_0700(
    monkeypatch,
) -> None:
    home = Gate(monkeypatch)
    session_starts_at_nine(monkeypatch)
    home.gate.env["ORGANIZER_LINE_SUBJECTS"] = ORGANIZER
    await home.gate.organizer_signed_in(ORGANIZER, at(25, 12).isoformat(), "friend")
    await a_running_visit(home.database, session="morning", visit_day=VISIT_DAY)
    await accept_database_edits(home.gate)
    home.schedule.answer = ClinicMatch(MatchKind.CANCELLED)

    await home.tick(at(27, 7))

    (request,) = await home.line_requests()
    assert "院方公告此診停診，" in request["body"]
    assert request["body"].count(ORGANIZER) == 1
    assert row(home.database)["state"] == "draft"


@pytest.mark.asyncio
async def test_nothing_is_queued_while_sending_is_interrupted_and_resume_catches_up() -> (
    None
):
    home = Household()
    await home.sign_in()
    await home.draft()
    assert await home.gate.hold_for_reconciliation()
    await home.find(NOON)

    await home.tick(NOON)
    assert stored(home) == []

    assert await home.gate.resume_after_reconciliation(True)
    await home.tick(at(25, 22, 30))
    assert stored(home) == []
    await home.tick(at(26, 7, 30))

    assert len(await home.requests()) == 1


async def queue_without_sending(home: Household, when: datetime) -> None:
    """A tick cut short after its commit: the notice is stored and not requested."""
    queued = await home.visits.notices.queue(
        when,
        NoticeSettings(frozenset((ORGANIZER,)), f"{ORIGIN}/"),
        monthly_limit=False,
    )
    assert queued.created
    await accept_database_edits(home.gate)


def outcomes(home: Household) -> list[tuple]:
    return [
        (item["visit_id"], item["outcome"], item["cancel_cause"], item["cancelled_at"])
        for item in stored(home)
    ]


@pytest.mark.asyncio
async def test_a_queued_notice_of_a_corrected_draft_is_cancelled_and_never_requested() -> (
    None
):
    home = Household()
    await home.sign_in()
    await home.draft("v1")
    await home.draft("v2", patient_number=36)
    await home.find(NOON, visit_id="v1")
    await home.find(NOON, visit_id="v2")
    await queue_without_sending(home, NOON)

    assert await home.visits.correct_clinic(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=VISIT_DAY,
        department_code="OPH",
        clinic_code="09/合成醫師乙/一般",
        clinic_session="morning",
        patient_number=35,
        doctor_code=None,
        room_code=None,
    )
    await home.tick(NOON + timedelta(minutes=5))

    (text,) = await to(home, ORGANIZER)
    assert "36 號" in text
    assert sorted(outcomes(home)) == [
        ("v1", "cancelled", "read_no_longer_supports", "2026-11-25T04:05:00Z"),
        ("v2", "accepted", None, None),
    ]


@pytest.mark.asyncio
async def test_a_notice_still_being_retried_stops_once_the_reason_is_gone() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(NOON)
    await home.gate.set_test_line_mode("unknown")
    await home.tick(NOON)

    await home.visits.clear_attention_reasons("v1", (ReasonClass.CONFIRMED_MISMATCH,))
    await home.tick(NOON + timedelta(minutes=5))

    assert len(await home.requests()) == 1
    assert [item[1:3] for item in outcomes(home)] == [
        ("cancelled", "read_no_longer_supports")
    ]


@pytest.mark.asyncio
async def test_a_notice_unknown_after_five_tries_marks_the_draft_by_role() -> None:
    home = Household()
    await home.sign_in()
    home.database.connection.execute("UPDATE recipients SET display_name = 'Synthetic'")
    await accept_database_edits(home.gate)
    await home.draft()
    await home.find(NOON)
    await home.gate.set_test_line_mode("unknown")

    for minutes in range(0, 35, 5):
        await home.tick(NOON + timedelta(minutes=minutes))

    assert len(await home.requests()) == 5
    assert [item[1] for item in outcomes(home)] == ["failed"]
    assert (await card(home))["attention_reasons"][0] == {
        "code": CANCELLED,
        "detail": None,
    }
    assert {
        "code": "line_may_not_have_delivered",
        "detail": {"recipient": "設定者"},
    } in (await card(home))["attention_reasons"]
    assert (await home.gate.scheduled_tick(at(25, 13).isoformat()))["held"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["line_monthly_limit", "line_may_not_have_delivered"])
async def test_a_delivery_problem_is_never_sent_as_a_notice(code: str) -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    detail = {"recipient_ids": ["organizer"]} if "delivered" in code else None
    await home.find(NOON, code, detail=detail)

    await home.tick(NOON)

    assert await home.requests() == []
    assert stored(home) == []


@pytest.mark.asyncio
async def test_no_notice_is_created_while_the_monthly_limit_is_used_up() -> None:
    home = Household()
    await home.sign_in()
    await home.draft("v1")
    await home.draft("v2", patient_number=36)
    await home.find(NOON, visit_id="v1")
    await home.gate.set_test_line_mode("monthly_limit")
    await home.tick(NOON)
    await home.gate.set_test_line_mode("accepted")

    await home.find(NOON, visit_id="v2")
    await home.tick(NOON + timedelta(minutes=5))

    assert [item[:2] for item in outcomes(home)] == [("v1", "failed")]
    # A new month, a new allowance.
    home.database.connection.execute(
        """UPDATE visits SET visit_date = '2026-12-04',
            draft_expires_at = '2026-12-06T15:59:00Z'"""
    )
    await home.tick(datetime(2026, 12, 1, 12, tzinfo=TAIPEI))
    assert ("v2", "accepted") in [item[:2] for item in outcomes(home)]


@pytest.mark.asyncio
async def test_notices_leave_a_visits_reminders_and_card_counts_as_they_were() -> None:
    async def run(*, problem: bool) -> tuple[list[str], dict]:
        home = Household()
        await home.sign_in()
        await home.draft()
        await start(home, also=(await organizer_record(home),))
        if problem:
            await home.find(NOON)
        for ahead, minute in ((12, 0), (5, 1)):
            assert await home.gate.set_test_observation(
                34 - ahead, progress=checked_in(ahead, patient=35)
            )
            await home.tick(at(27, 9, minute))
        # A tick with no new reminder, so a waiting notice has room.
        await home.tick(at(27, 9, 2))
        reminders = [
            text for text in await to(home, ORGANIZER) if "需要處理" not in text
        ]
        assert len(await to(home, ORGANIZER)) == len(reminders) + problem
        return reminders, (await card(home))["notification"]

    with_notice = await run(problem=True)

    assert with_notice[0]
    assert with_notice == await run(problem=False)


@pytest.mark.asyncio
async def test_an_organizer_taken_off_a_visit_is_not_told_a_second_time() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await start(home, also=(await organizer_record(home),))
    await home.find(NOON)
    await home.tick(NOON)

    await home.gate.remove_visit_recipient("v1", await organizer_record(home))
    await home.tick(NOON + timedelta(minutes=5))

    assert sum("需要處理" in text for text in await to(home, ORGANIZER)) == 1


@pytest.mark.asyncio
async def test_a_return_to_draft_leaves_a_notice_whose_reason_is_still_there() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await start(home)
    # No running visit carries such a reason today; #154 and #155 add them.
    await home.find(NOON, "clinic_to_be_chosen")
    await queue_without_sending(home, NOON)

    query = MatchQuery(
        "ntuh-main", "OPH", VISIT_DAY, ClinicSession.MORNING, "07/合成醫師甲/一般"
    )
    await home.visits.return_to_draft("v1", query, AttentionReason(CANCELLED), NOON)

    assert [item[1] for item in outcomes(home)] == ["pending"]


@pytest.mark.asyncio
async def test_a_draft_with_a_notice_expires_without_interrupting_sending() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(NOON)
    await home.tick(NOON)

    deleted = await home.tick(datetime(2026, 11, 30, 12, tzinfo=TAIPEI))
    after = await home.tick(datetime(2026, 11, 30, 12, 5, tzinfo=TAIPEI))

    assert deleted["drafts_deleted"] == 1
    assert after["held"] is False


@pytest.mark.asyncio
async def test_the_module_says_whether_a_notice_was_accepted_by_line() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(NOON)
    assert not await home.visits.notices.was_accepted("v1", CANCELLED)

    await home.gate.set_test_line_mode("unknown")
    await home.tick(NOON)
    assert not await home.visits.notices.was_accepted("v1", CANCELLED)

    await home.gate.set_test_line_mode("accepted")
    await home.tick(NOON + timedelta(minutes=5))

    assert await home.visits.notices.was_accepted("v1", CANCELLED)
    assert not await home.visits.notices.was_accepted("v1", "clinic_to_be_chosen")


def page_text(code: str) -> str:
    """The reason's sentence on the organizer's page."""
    source = (ROOT / "frontend" / "src" / "refusal-texts.js").read_text("utf-8")
    found = re.search(rf'\b{code}: \{{\s*text: "([^"]*)"', source)
    assert found, code
    return found.group(1)


@pytest.mark.parametrize(
    ("code", "detail", "clinic_code", "number", "lines"),
    [
        (
            "clinic_not_scheduled",
            None,
            "07/合成醫師甲/一般",
            35,
            [
                "台大眼科・上午 07診・35 號",
                "院方門診表上，",
                "這天沒有這位醫師的此診",
            ],
        ),
        (
            "clinic_cancelled",
            None,
            "07/合成醫師甲/一般",
            135,
            [
                "台大眼科・上午 07診",
                "135 號",
                "院方公告此診停診，",
                "請改約其他日期。",
            ],
        ),
        (
            "doctor_moved",
            MOVED,
            "07/合成醫師甲/一般",
            35,
            ["台大眼科・上午 07診・35 號", "這位醫師這天改到午診 09 診"],
        ),
        (
            "doctor_moved",
            {"room": "東址12", "session": "afternoon"},
            "07/合成醫師甲/一般",
            35,
            ["台大眼科・上午 07診・35 號", "這位醫師這天改到", "午診 東址12 診"],
        ),
        (
            "clinic_to_be_chosen",
            None,
            None,
            35,
            ["台大眼科・上午・35 號", "門診表已公布，", "請選擇醫師"],
        ),
    ],
)
def test_the_text_fits_the_format_for_every_reason(
    code: str,
    detail: dict | None,
    clinic_code: str | None,
    number: int,
    lines: list[str],
) -> None:
    visit = {
        "hospital": "ntuh-main",
        "visit_date": "2026-11-28",
        "department_code": "OPH",
        "clinic_code": clinic_code,
        "clinic_session": "morning",
        "patient_number": number,
    }

    text = notice_text(code, detail, visit, f"{ORIGIN}/")

    assert text.splitlines() == [
        "🩺 需要處理｜11/28（六）",
        *lines,
        "https://family.example/",
    ]
    assert all(line_width(line) <= 13 for line in text.splitlines()[:-1])
    assert "這一診" not in text


@pytest.mark.parametrize(
    "code",
    ["clinic_not_scheduled", "clinic_cancelled", "clinic_to_be_chosen"],
)
def test_the_reason_lines_are_the_pages_own_text(code: str) -> None:
    visit = {
        "hospital": "ntuh-main",
        "visit_date": "2026-11-28",
        "department_code": "OPH",
        "clinic_code": None,
        "clinic_session": "morning",
        "patient_number": 35,
    }

    reason = "".join(notice_text(code, None, visit, None).splitlines()[2:])

    assert reason.startswith(page_text(code))


@pytest.mark.asyncio
async def test_the_notice_is_stored_with_the_retry_key_it_is_sent_with() -> None:
    home = Household()
    await home.sign_in()
    await home.draft()
    await home.find(NOON)

    await home.gate.alarm_tick(NOON.isoformat())

    snapshot = await home.gate.test_snapshot()
    (event,) = snapshot["events"]
    (request,) = snapshot["line_requests"]
    assert (event["event_kind"], event["outcome"]) == ("first_notice", "accepted")
    assert request["retry_key"] == event["retry_key"]
    assert snapshot["last_request_had_outbox"] is True
