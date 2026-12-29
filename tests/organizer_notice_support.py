"""A household over the send gate, for the organizer notice tests (#527, #528)."""

from __future__ import annotations

import json
import math
from datetime import date, datetime

from local_d1 import LocalD1
from next_is_you.attention_reason_writes import Guard
from next_is_you.attention_reasons import AttentionReason
from next_is_you.organizer_notice import NoticeSettings
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from next_is_you.visit_view import organizer_visit_view
from send_gate_support import LocalContext, accept_database_edits
from taipei_time import TAIPEI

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


SECOND = "U" + "b" * 32


FAMILY = "U" + "f" * 32


MOVED = {"room": "09", "session": "afternoon"}


# Every reason that exists today and is sent, with what it is raised with.
SENT_REASONS = [
    ("clinic_not_scheduled", None),
    ("clinic_cancelled", None),
    ("doctor_moved", MOVED),
    ("clinic_to_be_chosen", None),
    ("clinic_cards_ambiguous", None),
    ("clinic_card_missing", None),
    ("clinic_substitute_doctor", None),
]


async def stored(home: Household) -> list[dict]:
    """The stored messages as the send gate lists them, oldest first."""
    return (await home.gate.test_snapshot())["events"]


def width(line: str) -> float:
    """A line's width as the captain counts it: a half for each ASCII character."""
    return sum(0.5 if char.isascii() else 1 for char in line)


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


async def unlimited() -> float:
    return math.inf


async def queue_without_sending(home: Household, when: datetime) -> None:
    """A tick cut short after its commit: the notice is stored and not requested."""
    queued = await home.visits.organizer_notices.queue(
        when,
        NoticeSettings(frozenset((ORGANIZER,)), f"{ORIGIN}/"),
        monthly_limit=False,
        remaining_messages=unlimited,
    )
    assert queued.created
    await accept_database_edits(home.gate)
