"""One invocation stays within a self-imposed D1 query budget at household sizes.

Fixture/mock evidence. The 50-query budget is this repository's own regression
guard, not Cloudflare's Free plan limit. A live Free plan account measured 1,000
D1 queries per invocation, for the JS Worker, the Python Worker, and separately
for each Durable Object invocation (#278,
`research/d1-free-plan-query-limit-2026-11-28.md`). The budget stays well under
that so a change that adds queries per tick shows up here long before the
platform could refuse one. Raise it only on purpose, not to follow Cloudflare.

The D1 double counts the way the D1 limits page says: each query is one, and
one `db.batch()` call is one whatever it holds. It refuses every query after
the budget within an invocation.

Each call to the send gate under `CountingD1.invoke` stands for one Durable
Object invocation, an alarm or an RPC, with its own count. The gate runs as a
live environment does, with only its reader and LINE replaced, so no query of
the local rehearsal's own controls is counted.

Larger households than the ones here still fit the budget in one tick (#278).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable

import pytest

from counting_d1_support import CountingD1 as LimitedD1
from next_is_you import hospital_registry
from next_is_you.attention_reason_writes import Guard
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import (
    ClinicSession,
    MovedTo,
    NumberStatus,
    QueueObservation,
    ReadFailed,
)
from next_is_you.hospital_registry import ReaderDeps
from next_is_you.line_messaging import LinePushHttpResponse
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.send_gate import SystemSendGate
from scripted_reader_support import ScriptedReaderNamespace
from send_gate_support import LocalContext, LocalDurableStorage
from start_refusal_cases import TOMORROW, full_schedule_registration

# Self-imposed regression budget. The measured Workers Free limit is 1,000 (#278).
QUERY_BUDGET_PER_INVOCATION = 50

DAY = date(2026, 9, 27)
NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)
# 14:00 in Taipei, when the daily recheck runs.
RECHECK_AT = datetime(2026, 9, 27, 6, 0, tzinfo=timezone.utc)


class CountingD1(LimitedD1):
    """The local database, refusing queries past this repository's own budget."""

    def __init__(self) -> None:
        super().__init__(QUERY_BUDGET_PER_INVOCATION)


class ScriptedReader:
    """One clinic's called number, or no usable read. It never queries D1.

    Patient 85 is checked in with 12 people ahead, so a usable read owes the first
    checked-in reminder.
    """

    def __init__(self, current: int | None) -> None:
        self.current = current
        self.moved_to: MovedTo | None = None

    async def observe(self, scope, now):
        if self.moved_to is not None:
            return ReadFailed(
                "unavailable",
                "card_not_found",
                card_absent=True,
                moved_to=self.moved_to,
            )
        if self.current is None:
            return None
        return QueueObservation(
            scope=scope,
            observed_at=now.isoformat(),
            current_number=self.current,
            trustworthy_current=True,
            called_in_session=True,
            numbers=tuple(
                NumberStatus(number, "checked_in") for number in range(73, 86)
            ),
        )


class ScriptedLine:
    """LINE's answers, and one action to take while the first request is open."""

    def __init__(self) -> None:
        self.status = 200
        self.requests = 0
        self.quota_reads = 0
        self.during_first: Callable[[], Awaitable[None]] | None = None

    async def get(self, url: str, *, headers: dict[str, str]):
        self.quota_reads += 1
        answer = (
            '{"totalUsage":0}'
            if url.endswith("/consumption")
            else ('{"type":"limited","value":200}')
        )
        return LinePushHttpResponse(status_code=200, body=answer)

    async def post(self, url: str, *, headers: dict[str, str], body: str):
        self.requests += 1
        if self.during_first is not None:
            action, self.during_first = self.during_first, None
            await action()
        return LinePushHttpResponse(status_code=self.status, request_id="fixture")


class OwnAccount:
    async def basic_id(self, channel_access_token: str) -> str:
        return "@111aaaaa"


class Household:
    """One running visit, number 85, told to this many recipients."""

    def __init__(self, database: CountingD1, current: int | None) -> None:
        self.database = database
        self.reader = ScriptedReader(current)
        self.line = ScriptedLine()
        self.gate = SystemSendGate(
            LocalContext(LocalDurableStorage()),
            {
                "DB": database,
                "NIY_ENVIRONMENT": "staging",
                "NIY_LIVE": "true",
                "LINE_BOT_BASIC_ID": "@111aaaaa",
                "LINE_CHANNEL_ACCESS_TOKEN": "fixture-token",
            },
        )
        self.gate.hospital_reader_override = self.reader
        self.gate.line_transport = self.line
        self.gate.line_bot_info = OwnAccount()

    async def tick(self, minute: int = 0) -> dict[str, Any]:
        when = f"2026-09-27T13:{minute:02d}:00Z"
        return await self.database.invoke(self.gate.alarm_tick(when))

    def column(self, sql: str) -> list[Any]:
        return [row[0] for row in self.database.connection.execute(sql)]

    async def assert_still_sending(self) -> None:
        result = await self.tick(30)
        assert result["held"] is False, result
        assert await self.gate.send_interruption_rpc() == ""


async def household(recipients: int, current: int | None = 82) -> Household:
    database = CountingD1()
    names = [f"r{number}" for number in range(1, recipients + 1)]
    for number, name in enumerate(names, start=1):
        database.connection.execute(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at)
            VALUES (?, ?, 'Synthetic', ?, ?, 1, ?)""",
            (name, f"U{number:032d}", *(NOW.isoformat(),) * 3),
        )
    visits = VisitRepository(CloudflareD1Store(database))
    await visits.create_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=DAY,
        department_code="SYN",
        clinic_code="SYN-1",
        clinic_session="afternoon",
        patient_number=85,
        now=NOW,
    )
    for name in names:
        assert await visits.add_recipient("v1", name, NOW)
    assert await visits.lifecycle.start("v1", NOW)
    return Household(database, current)


@pytest.mark.asyncio
@pytest.mark.parametrize("recipients", [1, 2, 3])
async def test_a_tick_sends_every_checked_in_reminder_within_the_limit(
    recipients: int,
) -> None:
    home = await household(recipients)

    result = await home.tick()

    assert result["accepted"] == recipients
    assert home.column("SELECT outcome FROM outbound_events") == (
        ["accepted"] * recipients
    )
    await home.assert_still_sending()


@pytest.mark.asyncio
@pytest.mark.parametrize("recipients", [1, 2])
async def test_a_tick_sends_every_unavailable_message_within_the_limit(
    recipients: int,
) -> None:
    home = await household(recipients, current=None)
    await home.tick(0)
    await home.tick(1)

    result = await home.tick(2)

    assert result["accepted"] == recipients
    assert home.column("SELECT outcome FROM outbound_events") == (
        ["accepted"] * recipients
    )
    await home.assert_still_sending()


@pytest.mark.asyncio
@pytest.mark.parametrize("recipients", [1, 2, 3])
async def test_a_tick_returns_a_moved_visit_and_tells_each_within_the_limit(
    recipients: int,
) -> None:
    home = await household(recipients)
    home.reader.moved_to = MovedTo("02 診", ClinicSession.AFTERNOON)

    result = await home.tick()

    assert result["accepted"] == recipients
    assert home.line.requests == recipients
    visits = VisitRepository(CloudflareD1Store(home.database))
    assert {row["state"] for row in await visits.organizer_visits()} == {"draft"}
    await home.assert_still_sending()


@pytest.mark.asyncio
async def test_a_tick_retries_one_recipient_within_the_limit() -> None:
    """LINE answers 5xx: the checked-in retry and a new unavailable message both go.

    Failed reads, so neither is cancelled for what a page shows (#294).
    """
    home = await household(1)
    home.line.status = 500
    await home.tick(0)
    home.reader.current = None
    for minute in range(1, 3):
        await home.tick(minute)

    result = await home.tick(3)

    assert result["unknown"] == 2
    home.line.status = 200
    await home.assert_still_sending()


@pytest.mark.asyncio
async def test_a_tick_with_a_stop_pressed_during_a_send_stays_within_the_limit() -> (
    None
):
    home = await household(2)
    pressed: list[str | None] = []

    async def stop() -> None:
        # The Stop is an RPC, so it counts as an invocation of its own.
        pressed.append(
            await home.database.invoke(home.gate.stop_visit("v1", NOW.isoformat()))
        )

    home.line.during_first = stop

    result = await home.tick()

    assert pressed == ["stopping"]
    assert result["accepted"] == 1
    assert home.column("SELECT state FROM visits") == ["ended"]
    await home.assert_still_sending()


@pytest.mark.asyncio
async def test_the_send_record_digest_is_one_query() -> None:
    """Every check and every save computes it, several times for each send."""
    home = await household(2)

    with home.database.invocation() as count:
        await VisitRepository(
            CloudflareD1Store(home.database)
        ).scheduler_ledger_digest()

    assert count.queries == 1


@pytest.mark.asyncio
async def test_rechecking_a_draft_with_nothing_to_report_costs_no_send_record_read(
    monkeypatch,
) -> None:
    """The daily recheck shares one invocation's queries between all drafts (#151)."""

    async def queries_to_recheck(drafts: int) -> int:
        registration = full_schedule_registration()
        monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, *registration)
        reader = registration[1].make_reader(ReaderDeps(storage=None, fetch=None))
        database = CountingD1()
        # A live environment with no running visit: the tick is the recheck.
        home = Household(database, current=None)
        home.gate.hospital_reader_override = None
        home.gate.env["SCHEDULE_READER"] = ScriptedReaderNamespace(reader)
        visits = VisitRepository(CloudflareD1Store(database))
        for number in range(drafts):
            await visits.create_draft(
                visit_id=f"v{number}",
                hospital=registration[0],
                visit_day=TOMORROW,
                department_code="OPH",
                clinic_code="A-12",
                clinic_session="afternoon",
                patient_number=85 + number,
                now=RECHECK_AT,
            )
        with database.invocation() as count:
            await home.gate.scheduled_tick(RECHECK_AT.isoformat())
        return count.queries

    assert await queries_to_recheck(3) - await queries_to_recheck(1) == 4


def add_organizers(home: Household, count: int) -> None:
    """Organizers who are on no visit, and this environment's list of them."""
    subjects = [f"U{number:032d}" for number in range(101, 101 + count)]
    for number, subject in enumerate(subjects):
        home.database.connection.execute(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at, is_organizer)
            VALUES (?, ?, '', ?, ?, 1, ?, 1)""",
            (f"o{number}", subject, *(NOW.isoformat(),) * 3),
        )
    home.gate.env["ORGANIZER_LINE_SUBJECTS"] = ",".join(subjects)


async def cancelled_drafts(database: CountingD1, count: int) -> None:
    visits = VisitRepository(CloudflareD1Store(database))
    for number in range(count):
        await visits.create_draft(
            visit_id=f"d{number}",
            hospital="ntuh-main",
            visit_day=date(2026, 9, 29),
            department_code="SYN",
            clinic_code="SYN-1",
            clinic_session="afternoon",
            patient_number=10 + number,
            now=NOW,
        )
        await visits.raise_attention_reason(
            f"d{number}",
            AttentionReason("clinic_cancelled"),
            guard=Guard("1", ()),
            now=NOW,
        )


@pytest.mark.asyncio
async def test_many_organizer_notices_are_sent_over_ticks_within_the_limit() -> None:
    """Three drafts and two organizers: six notices, three requests a tick."""
    database = CountingD1()
    home = Household(database, current=None)
    add_organizers(home, 2)
    await cancelled_drafts(database, 3)

    first = await home.tick(0)
    second = await home.tick(5)

    assert (first["accepted"], second["accepted"]) == (3, 3)
    # One read for the six notices of the first tick, none for the later ones,
    # and every LINE request of that tick well inside the 50 subrequests.
    assert home.line.quota_reads == 2
    assert home.line.requests == 6
    assert (await home.tick(10))["requests_started"] == 0
    await home.assert_still_sending()


@pytest.mark.asyncio
async def test_notices_wait_for_the_room_a_reminder_leaves_within_the_limit() -> None:
    """A running visit's reminder is never held back by the organizers' notices."""
    home = await household(1)
    add_organizers(home, 3)
    await cancelled_drafts(home.database, 1)

    first = await home.tick(0)
    second = await home.tick(1)

    # The reminder and one notice, then the two notices still waiting.
    assert (first["accepted"], second["accepted"]) == (2, 2)
    assert (await home.tick(2))["requests_started"] == 0
    await home.assert_still_sending()


@pytest.mark.asyncio
async def test_final_notices_and_their_quota_read_stay_within_the_limit() -> None:
    """Three drafts and two organizers, past the eve's 20:00: six final notices."""
    database = CountingD1()
    home = Household(database, current=None)
    add_organizers(home, 2)
    await cancelled_drafts(database, 3)
    await home.tick(0)
    await home.tick(5)
    reads, pushes = home.line.quota_reads, home.line.requests

    # 20:00 in Taipei on 9/28, the eve of the drafts' day.
    first = await database.invoke(home.gate.alarm_tick("2026-09-28T12:00:00Z"))
    subrequests = home.line.quota_reads - reads + home.line.requests - pushes
    second = await database.invoke(home.gate.alarm_tick("2026-09-28T12:05:00Z"))

    assert (first["events_created"], first["accepted"]) == (6, 3)
    assert (second["events_created"], second["accepted"]) == (0, 3)
    assert subrequests == 5
