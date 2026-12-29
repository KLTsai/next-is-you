"""Issue #544: the organizer is told what the visit day's card list shows.

Fixture/mock evidence: the scheduled tick runs through the send gate, the real
registry, the NTUH reader and a fake hospital transport and LINE, over the
committed list captures (ADR 0006). Where a capture holds no such page, the
cards are the capture's own with one repeated or left out. No request leaves the
test process, and none of it is evidence about the real hospital.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta

import pytest

from ntuh_captures_support import cards
from ntuh_reader_support import gate_with_visit, seed_ntuh_at
from ntuh_reads import DetailRead, ListRead, ListRow, listing
from send_gate_support import accept_database_edits
from organizer_notice_support import ORGANIZER, ORIGIN, width
from visit_day_support import SwitchableSource, at

from next_is_you.attention_reason_writes import visit_exists
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSession, MatchQuery
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.visit_view import organizer_visit_view

# This module serves NTUH reader values (#205).
pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("serve_reader_values")]

DAY = date(2026, 11, 25)

MISSING = AttentionReason("clinic_card_missing")
SEVERAL = AttentionReason("clinic_cards_ambiguous")
SUBSTITUTE = AttentionReason("clinic_substitute_doctor")

MORNING_LIST = "list_oph_am_2026-11-25_1015.html"
# Its `06 診` card is `住院醫師(代)`.
SUBSTITUTE_LIST = "list_oph_am_2026-11-20_1130.html"
# Its one `總醫師` card is in room 09.
AFTERNOON_LIST = "list_oph_pm_before_open_2026-11-25_1245.html"


def captured(name: str) -> ListRead:
    return listing(*cards(name))


def first_card(name: str = MORNING_LIST):
    return cards(name)[0]


# Stored as a schedule-picked visit is: the schedule's 診別, not the card's type.
BOOKED = f"{first_card().room}/{first_card().doctor}/角膜"
# No card of any capture is in room 99.
NOT_LISTED = "99/合成醫師甲/角膜"
IN_SUBSTITUTED_ROOM = "06/合成醫師甲/普通門診"
(SUBSTITUTE_CARD,) = (c for c in cards(SUBSTITUTE_LIST) if c.room == "06 診")


def twice(name: str = MORNING_LIST) -> ListRead:
    """The capture's list with its first card listed again under another type."""
    return listing(*cards(name), replace(first_card(name), clinic_type="合成門診"))


class Day:
    """One running visit on `DAY`, its organizer and its family recipient."""

    def __init__(self, database, gate, source) -> None:
        self.database, self.gate, self.source = database, gate, source
        self.visits = VisitRepository(CloudflareD1Store(database))

    @classmethod
    async def running(
        cls, page, clinic_code: str = BOOKED, session: str = "morning"
    ) -> "Day":
        source = SwitchableSource(page)
        database, gate = await gate_with_visit(source)
        gate.env["ORGANIZER_LINE_SUBJECTS"] = ORGANIZER
        gate.env["LINE_LOGIN_REDIRECT_URI"] = f"{ORIGIN}/auth/line/callback"
        noon_before = at(DAY - timedelta(days=1), 12)
        await gate.organizer_signed_in(ORGANIZER, noon_before.isoformat(), "friend")
        await seed_ntuh_at(
            database,
            gate,
            "v",
            DAY,
            clinic_code=clinic_code,
            session=session,
            patient=250,
        )
        day = cls(database, gate, source)
        # Started before its day, so nothing but the visit-day reads finds a card.
        assert await day.visits.lifecycle.start("v", noon_before)
        await accept_database_edits(gate)
        return day

    async def tick(self, hour: int, minute: int = 0) -> None:
        await self.gate.scheduled_tick(at(DAY, hour, minute).isoformat())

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


@pytest.mark.parametrize(
    "page, clinic_code, reason",
    (
        (captured(MORNING_LIST), NOT_LISTED, MISSING),
        (twice(), BOOKED, SEVERAL),
        (captured(SUBSTITUTE_LIST), IN_SUBSTITUTED_ROOM, SUBSTITUTE),
    ),
    ids=("card not found", "several cards match", "substitute doctor"),
)
async def test_the_visit_day_read_raises_its_reason_and_the_visit_keeps_running(
    page: ListRead, clinic_code: str, reason: AttentionReason
) -> None:
    day = await Day.running(page, clinic_code)

    await day.tick(7, 59)
    assert await day.reasons() == ()
    await day.tick(8, 0)

    assert await day.reasons() == (reason,)
    assert await day.state() == "active"


async def test_the_capture_as_it_is_raises_nothing() -> None:
    day = await Day.running(captured(MORNING_LIST))

    await day.tick(8, 0)

    assert await day.reasons() == ()


@pytest.mark.parametrize(
    "page",
    (
        listing(status="schema_drift"),
        listing(),
    ),
    ids=("the list cannot be read", "the list shows no card"),
)
async def test_a_failed_or_empty_list_raises_nothing(page: ListRead) -> None:
    day = await Day.running(page, NOT_LISTED)

    await day.tick(8, 0)
    await day.tick(9, 0)

    assert await day.reasons() == ()


async def test_a_role_titles_card_is_not_found_beside_one_of_the_same_title() -> None:
    assert [c.room for c in cards(AFTERNOON_LIST) if c.doctor == "總醫師"] == ["09 診"]
    day = await Day.running(captured(AFTERNOON_LIST), "99/總醫師/普通門診", "afternoon")

    await day.tick(12, 30)

    assert await day.reasons() == (MISSING,)


async def test_card_not_found_clears_when_the_card_appears() -> None:
    day = await Day.running(listing(*cards(MORNING_LIST)[1:]))
    await day.tick(8, 0)
    assert await day.reasons() == (MISSING,)

    day.source.page = captured(MORNING_LIST)
    await day.tick(8, 30)

    assert await day.reasons() == ()


async def test_several_cards_clear_when_one_is_left() -> None:
    day = await Day.running(twice())
    await day.tick(8, 0)
    assert await day.reasons() == (SEVERAL,)

    day.source.page = captured(MORNING_LIST)
    await day.tick(8, 30)

    assert await day.reasons() == ()


@pytest.mark.parametrize(
    "card, clinic_code, raised",
    (
        (first_card(), BOOKED, ()),
        (SUBSTITUTE_CARD, IN_SUBSTITUTED_ROOM, (SUBSTITUTE,)),
    ),
    ids=("the booked doctor's card", "a substitute's card"),
)
@pytest.mark.parametrize("unreadable", ("detail page", "list card"))
async def test_one_card_counts_when_its_number_cannot_be_read(
    card: ListRow,
    clinic_code: str,
    raised: tuple[AttentionReason, ...],
    unreadable: str,
) -> None:
    day = await Day.running(
        listing(card, replace(card, clinic_type="合成門診")), clinic_code
    )
    await day.tick(8, 0)
    assert await day.reasons() == (SEVERAL,)

    if unreadable == "detail page":
        day.source.links = True
        day.source.details = [DetailRead("invalid", None)]
        day.source.page = listing(card)
    else:
        day.source.page = listing(replace(card, current="0"))
    await day.tick(8, 30)

    assert (await day.card())["source_read"]["reason"] == "invalid_data"
    assert await day.reasons() == raised


async def test_card_not_found_and_several_cards_replace_each_other() -> None:
    day = await Day.running(twice())
    await day.tick(8, 0)

    day.source.page = listing(*cards(MORNING_LIST)[1:])
    await day.tick(8, 30)
    assert await day.reasons() == (MISSING,)

    day.source.page = twice()
    await day.tick(9, 0)
    assert await day.reasons() == (SEVERAL,)


async def test_an_acknowledged_substitute_stays_cleared() -> None:
    day = await Day.running(captured(SUBSTITUTE_LIST), IN_SUBSTITUTED_ROOM)
    await day.tick(8, 0)
    assert (await day.card())["attention_reasons"] == [
        {
            "code": "clinic_substitute_doctor",
            "detail": None,
            "actions": ["acknowledge"],
        }
    ]
    version = (await day.card())["version"]

    await day.visits.acknowledge_attention_reason("v", SUBSTITUTE)
    await accept_database_edits(day.gate)
    assert (await day.card())["version"] == version + 1
    # The card still names a substitute on every later read.
    for minute in (5, 10, 15):
        await day.tick(8, minute)

    assert await day.reasons() == ()
    assert (await day.card())["version"] == version + 1


async def test_the_substitute_reason_clears_when_the_visit_ends() -> None:
    day = await Day.running(captured(SUBSTITUTE_LIST), IN_SUBSTITUTED_ROOM)
    await day.tick(8, 0)
    assert await day.reasons() == (SUBSTITUTE,)

    await day.visits.lifecycle.end_day_over_visits(at(DAY, 23, 59))

    assert await day.reasons() == ()


async def test_a_return_to_draft_takes_the_visit_day_reasons_with_it() -> None:
    day = await Day.running(captured(MORNING_LIST), NOT_LISTED)
    await day.tick(8, 0)
    await day.visits.return_to_draft(
        "v",
        MatchQuery("ntuh-main", "OPH", DAY, ClinicSession.MORNING, NOT_LISTED),
        AttentionReason("clinic_cancelled"),
        at(DAY, 8, 30),
    )

    assert await day.reasons() == (AttentionReason("clinic_cancelled"),)


@pytest.mark.parametrize(
    "page, clinic_code, lines",
    (
        (
            captured(MORNING_LIST),
            NOT_LISTED,
            ["今天院方名單上找不到此診，", "請向診間確認"],
        ),
        (
            twice(),
            BOOKED,
            ["今天有多個門診符合，", "系統不猜，", "不會發進度通知"],
        ),
        (
            captured(SUBSTITUTE_LIST),
            IN_SUBSTITUTED_ROOM,
            ["今天由其他醫師代診，", "追蹤照常，", "請確認是否仍要前往"],
        ),
    ),
    ids=("card not found", "several cards match", "substitute doctor"),
)
async def test_the_first_notice_goes_at_once_and_alone(
    page: ListRead, clinic_code: str, lines: list[str]
) -> None:
    day = await Day.running(page, clinic_code)

    await day.tick(8, 0)

    (text,) = await day.notices()
    heading, *rest, url = text.split("\n")
    assert heading == "🩺 需要處理｜11/25（三）"
    assert rest[-len(lines) :] == lines
    assert all(width(line) <= 13 for line in (heading, *rest))
    assert url == f"{ORIGIN}/"

    # Visit-day reads begin at the final notice's time, so #528's rule leaves
    # none to send (captain, 2026-12-29).
    for hour, minute in ((8, 30), (8, 59), (9, 0), (9, 30)):
        await day.tick(hour, minute)

    assert await day.notices_stored() == ["first_notice"]


async def test_the_family_gets_nothing_for_a_substitute() -> None:
    day = await Day.running(captured(SUBSTITUTE_LIST), IN_SUBSTITUTED_ROOM)

    for hour, minute in ((8, 0), (9, 0), (9, 30)):
        await day.tick(hour, minute)

    assert {to for to, _ in await day.requests()} == {ORGANIZER}


@pytest.mark.parametrize("reason", ("clinic_card_missing", "clinic_cards_ambiguous"))
async def test_a_problem_to_act_on_first_told_earlier_gets_its_final_notice(
    reason: str,
) -> None:
    # No read finds one this early: this is #528's rule over the stored reason.
    day = await Day.running(captured(MORNING_LIST))
    await day.visits.raise_attention_reason(
        "v",
        AttentionReason(reason),
        guard=visit_exists("v"),
        now=at(DAY - timedelta(days=1), 12),
    )
    await accept_database_edits(day.gate)
    day.source.page = listing(status="schema_drift")

    await day.gate.scheduled_tick(at(DAY - timedelta(days=1), 12).isoformat())
    await day.gate.scheduled_tick(at(DAY - timedelta(days=1), 20).isoformat())

    assert await day.notices_stored() == [
        "first_notice",
        "final_notice",
    ]
