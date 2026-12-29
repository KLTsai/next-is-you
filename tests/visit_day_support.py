"""A source that switches between schedules and the clock helpers the visit-day tests share."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from ntuh_reads import ListRead
from ntuh_reader_support import (
    DrivenSendGate,
    FakeSource,
    ReaderBinding,
    SCHEDULE_FIRST_VISIT,
    gate_with_visit,
    seed_ntuh_at,
)
from organizer_notice_support import ORGANIZER, ORIGIN
from send_gate_support import accept_database_edits

from next_is_you.attention_reasons import AttentionReason
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.schedule_reader_client import BINDING
from next_is_you.visit_view import organizer_visit_view


TAIPEI = timezone(timedelta(hours=8))


class SwitchableSource(FakeSource):
    """A source whose light table changes between reads, whatever the read count."""

    def __init__(self, page: ListRead, **kwargs) -> None:
        super().__init__(page, **kwargs)
        self._page = page

    @property
    def page(self) -> ListRead:
        return self._page

    @page.setter
    def page(self, page: ListRead) -> None:
        self._page = self.script[0] = page


def at(day, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TAIPEI)


# The day-3 Start and the visit-day tick below use the schedule fixture's first
# clinic: a schedule-picked `03/合成醫師甲/角膜` in the morning. The hospital shows
# that clinic on the visit day as the card `03 診 / 合成醫師甲 / 普通門診`, the shape
# captured on 2026-11-20.
MORNING_CLINIC = "03/合成醫師甲/角膜"
VISIT_DAY = SCHEDULE_FIRST_VISIT


async def started_three_days_ahead(source, *, patient: int = 14):
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(
        database,
        gate,
        "v",
        VISIT_DAY,
        clinic_code=MORNING_CLINIC,
        session="morning",
        patient=patient,
    )
    started = await gate.start_visit(
        "v", at(VISIT_DAY - timedelta(days=3), 14).isoformat()
    )
    assert started == {"state": "active"}
    return database, gate


async def tick_every_minute(gate, start: datetime, end: datetime) -> int:
    """Run the one-minute cron from start to end inclusive; return events made."""
    created = 0
    now = start
    while now <= end:
        created += (await gate.scheduled_tick(now.isoformat()))["events_created"]
        now += timedelta(minutes=1)
    return created


# The day and people of the card-list scenarios.
CARD_DAY = date(2026, 11, 25)


class Day:
    """One running visit on `CARD_DAY`, its organizer and its family recipient."""

    def __init__(self, database, gate, source) -> None:
        self.database, self.gate, self.source = database, gate, source
        self.visits = VisitRepository(CloudflareD1Store(database))

    @classmethod
    async def running(cls, page, clinic_code: str, session: str = "morning") -> "Day":
        source = SwitchableSource(page)
        database, gate = await gate_with_visit(source)
        gate.env["ORGANIZER_LINE_SUBJECTS"] = ORGANIZER
        gate.env["LINE_LOGIN_REDIRECT_URI"] = f"{ORIGIN}/auth/line/callback"
        noon_before = at(CARD_DAY - timedelta(days=1), 12)
        await gate.organizer_signed_in(ORGANIZER, noon_before.isoformat(), "friend")
        await seed_ntuh_at(
            database,
            gate,
            "v",
            CARD_DAY,
            clinic_code=clinic_code,
            session=session,
            patient=250,
        )
        day = cls(database, gate, source)
        # Started before its day, so nothing but the visit-day reads finds a card.
        assert await day.visits.lifecycle.start("v", noon_before)
        await accept_database_edits(gate)
        return day

    def restart_object(self) -> None:
        """A new send gate object over the same storage, as after an eviction."""
        gate = DrivenSendGate(self.gate.ctx, self.gate.env)
        gate.ntuh_fetcher = self.source
        gate.env[BINDING] = ReaderBinding(gate)
        self.gate = gate

    async def correct(self, clinic_code: str) -> None:
        """The organizer saves the returned draft with another clinic."""
        assert await self.visits.correct_clinic(
            visit_id="v",
            hospital="ntuh-main",
            visit_day=CARD_DAY,
            department_code="OPH",
            clinic_code=clinic_code,
            clinic_session="morning",
            patient_number=250,
            doctor_code=None,
            room_code=None,
        )
        await accept_database_edits(self.gate)

    async def tick(self, hour: int, minute: int = 0) -> None:
        await self.gate.scheduled_tick(at(CARD_DAY, hour, minute).isoformat())

    async def reasons(self) -> tuple[AttentionReason, ...]:
        return (await self.visits.attention_reasons()).get("v", ())

    async def notices_stored(self) -> list[str]:
        """The kind of every stored organizer notice, oldest first."""
        return [
            event["event_kind"]
            for event in (await self.gate.test_snapshot())["events"]
            if event["event_kind"].endswith("_notice")
        ]

    async def requests(self) -> list[tuple[str, str]]:
        return [
            (body["to"], body["messages"][0]["text"])
            for body in (
                json.loads(item["body"])
                for item in (await self.gate.test_snapshot())["line_requests"]
            )
        ]

    async def notices(self) -> list[str]:
        return [text for to, text in await self.requests() if to == ORGANIZER]

    async def card(self) -> dict:
        (item,) = organizer_visit_view(
            await self.visits.organizer_visits(),
            await self.visits.attention_reasons(),
        )
        return item

    async def state(self) -> str:
        return (await self.card())["state"]
