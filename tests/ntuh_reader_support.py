"""The scripted NTUH source, the invented clinic list and the gate wiring around them, shared by the NTUH reader and visit tests."""

from __future__ import annotations

import asyncio
from functools import partial
from collections.abc import AsyncIterator, Callable, Iterable
from typing import Any
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl
from ntuh_captures_support import CAPTURES
from local_d1 import LocalD1
from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
)
from next_is_you.ntuh_reader import (
    DETAIL_PATH,
    LIGHT_TABLE_URL,
    SCHEDULE_PATH,
    FetchedPage,
    NtuhProgressReader,
    PageRequest,
)
from next_is_you.persistence import CloudflareD1Store, Statement, VisitRepository
from next_is_you.reminder_decision import ReminderDecision, ReminderMemory
from ntuh_reads import (
    ListRead,
    ScheduleRead,
    schedule_page,
    card,
    listing,
    progress,
    schedule,
    served,
    slot,
)
from send_gate_support import LocalContext, LocalDurableStorage
from next_is_you.schedule_reader_client import BINDING, ReaderWorkerSchedule
from next_is_you.schedule_wire import DONE, FOR_PICKER
from next_is_you.send_gate import SystemSendGate


# A morning-or-afternoon list of an invented ophthalmology department, as the
# reader returns it. `11 診/合成醫師丙/醫師約診` shows light 025.
PAGE = listing(
    card("07 診", "合成醫師甲", "普通門診", "012", service_id="8000007"),
    card("08 診", "合成醫師乙", "普通門診", "", service_id="8000008"),
    card("11 診", "合成醫師丙", "醫師約診", "025", service_id="8000011"),
    card("11 診", "合成醫師丁", "普通門診", "041", service_id="8000012"),
    card(
        "99 診",
        "合成醫師戊",
        "檢查門診",
        "",
        check_in_order="依報到順序",
        service_id="8000099",
    ),
)


# The real clinic selector page, its anti-forgery token value replaced by a
# placeholder (#205).
SELECTOR = (CAPTURES / "selector_2026-11-25_1015.html").read_text(encoding="utf-8")


_MORNING, _AFTERNOON = ClinicSession.MORNING, ClinicSession.AFTERNOON
_NOV_10, _NOV_11 = datetime(2026, 11, 10).date(), datetime(2026, 11, 11).date()
# An invented ophthalmology schedule for 11/10 and 11/11, as the reader returns it.
SCHEDULE_FIXTURE = schedule(
    slot(_NOV_10, _MORNING, "03", "合成醫師甲", "角膜", "", "一般眼科"),
    slot(_NOV_10, _MORNING, "05", "合成醫師乙", "網膜", "額滿", "一般眼科"),
    slot(_NOV_10, _MORNING, "07", "合成醫師丙", "教學門診", "停診", "一般眼科"),
    slot(_NOV_10, _AFTERNOON, "11", "合成醫師丁", "青光眼", "", "一般眼科"),
    slot(_NOV_11, _MORNING, "03", "合成醫師戊", "葡萄膜炎", "", "一般眼科"),
    slot(_NOV_11, _MORNING, "06", "合成醫師己", "眼整型", "颱風停診", "一般眼科"),
)


DAY = datetime(2026, 10, 22).date()
SCHEDULE_FIRST_VISIT = datetime(2026, 11, 10).date()


SCHEDULE_SECOND_VISIT = datetime(2026, 11, 11).date()
CLINIC = "11診/合成醫師丙/醫師約診"


CHECK_IN_ORDER_CLINIC = "99診/合成醫師戊/檢查門診"


def taipei(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(
        2026, 10, 22, hour, minute, second, tzinfo=timezone(timedelta(hours=8))
    )


def scope(
    clinic_code: str = CLINIC,
    *,
    session: ClinicSession = ClinicSession.AFTERNOON,
    department: str = "OPH",
    hospital: str = "ntuh-main",
) -> ClinicScope:
    return ClinicScope(hospital, DAY, department, clinic_code, session)


def page_with(current: str) -> ListRead:
    """`PAGE` with `current` as the light of the `11 診/合成醫師丙` card."""
    return listing(
        *(
            replace(row, current=current) if row.current == "025" else row
            for row in PAGE.rows
        )
    )


class StreamedPage:
    """A 200 response whose body streams in, as the Workers fetch API gives it.

    `chunks` makes the body's chunks afresh for each request; `delay` is the
    wait before each chunk.
    """

    def __init__(self, chunks: Callable[[], Iterable[bytes]], *, delay: float = 0):
        self.chunks, self.delay = chunks, delay
        self.chunks_sent = 0

    def response(self) -> FetchedPage:
        return FetchedPage(200, "", stream=self._stream())

    async def _stream(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks():
            if self.delay:
                await asyncio.sleep(self.delay)
            self.chunks_sent += 1
            yield chunk


def _page(item) -> FetchedPage:
    """A response: an exception is raised, a reader value is `served`."""
    if isinstance(item, Exception):
        raise item
    if isinstance(item, StreamedPage):
        return item.response()
    if isinstance(item, FetchedPage):
        return item
    return FetchedPage(200, item if isinstance(item, str) else served(item))


def _schedule_response(item) -> FetchedPage:
    """A scripted schedule is served as the page the reader object scans in steps."""
    if isinstance(item, ScheduleRead):
        data = schedule_page(item)
    elif isinstance(item, str):
        # A committed capture.
        data = item.encode("utf-8")
    else:
        return _page(item)
    size = 65_536
    return StreamedPage(
        lambda: (data[i : i + size] for i in range(0, len(data), size))
    ).response()


class FakeSource:
    """Scripted source.

    One read is the session list (a GET of the selector page, then a POST for the
    clinic cards) until the card is found, then one GET of the card's detail page.
    The script holds one entry per read, a session list (`ListRead`). A detail
    read returns the card in its entry as the detail page (its number as the light
    and the highest called), which keeps list and detail in step; `details`
    scripts the detail reads on their own, and a test about the two disagreeing
    uses `TwoPageSource`. An exception instance is raised, and a `FetchedPage` or
    string is served as is. `links=False`, the default, drops the cards' detail
    links, so a card is read from the list alone as when its page cannot be read;
    `links=True` keeps them. A GET of the dept-wide schedule page returns
    `schedule`, when it is set; a `StreamedPage` streams its body.
    """

    SESSION_COOKIES = ("ASP.NET_SessionId=synthetic", "__RequestVerificationToken_X=t")

    def __init__(
        self, *script, selector=SELECTOR, schedule=None, details=None, links=False
    ) -> None:
        self.script = list(script)
        self.selector = selector
        self.schedule = schedule
        self.details = list(details) if details is not None else None
        self.links = links
        self.requests: list[PageRequest] = []
        self.reads: list[str] = []

    @property
    def urls(self) -> list[str]:
        """One entry per read: a list POST, or a detail GET."""
        return list(self.reads)

    @property
    def detail_requests(self) -> list[PageRequest]:
        return [r for r in self.requests if r.url.startswith(DETAIL_PATH)]

    def last_body(self) -> dict[str, str]:
        posts = [r for r in self.requests if r.method == "POST"]
        return dict(parse_qsl(posts[-1].body or "", keep_blank_values=True))

    def headers_of(self, request: PageRequest) -> dict[str, str]:
        return dict(request.headers)

    def _next(self):
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]

    async def __call__(self, request: PageRequest) -> FetchedPage:
        self.requests.append(request)
        if request.url.startswith(DETAIL_PATH):
            return self._detail(request)
        if request.method == "GET":
            if request.url.startswith(SCHEDULE_PATH) and self.schedule is not None:
                return _schedule_response(self.schedule)
            page = _page(self.selector)
            return replace(page, cookies=self.SESSION_COOKIES)
        self.reads.append(LIGHT_TABLE_URL)
        item = self._next()
        if not self.links and isinstance(item, ListRead):
            item = listing(
                *(replace(row, service_id="") for row in item.rows), status=item.status
            )
        return _page(item)

    def _detail(self, request: PageRequest) -> FetchedPage:
        self.reads.append(DETAIL_PATH)
        if self.details is not None:
            item = self.details.pop(0) if len(self.details) > 1 else self.details[0]
            return _page(item)
        item = self._next()
        if not isinstance(item, ListRead) or item.status != "ok":
            return _page(item)
        service_id = parse_qsl(request.url.split("?", 1)[1])[0][1]
        row = next((r for r in item.rows if r.service_id == service_id), None)
        assert row is not None, f"no card links to {service_id}"
        number = int(row.current) if row.current.isdigit() else None
        return _page(
            progress(
                room=f"合成科 {row.room}",
                doctor=row.doctor,
                current=number or None,
                highest=number or None,
                check_in_order=bool(row.check_in_order),
            )
        )


class TwoPageSource:
    """A source whose session list and detail page are set independently.

    `listed` and `detail` may be a page, a `FetchedPage` or an exception to raise;
    `delay` makes every request take that long; `hold` keeps every request
    waiting until it is set.
    """

    def __init__(
        self, listed, detail, *, delay: float = 0, hold: asyncio.Event | None = None
    ) -> None:
        self.listed, self.detail, self.delay = listed, detail, delay
        self.hold = hold
        self.requests: list[PageRequest] = []

    @property
    def list_posts(self) -> int:
        return sum(request.method == "POST" for request in self.requests)

    @property
    def detail_urls(self) -> list[str]:
        return [r.url for r in self.requests if r.url.startswith(DETAIL_PATH)]

    async def __call__(self, request: PageRequest) -> FetchedPage:
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.hold is not None:
            await self.hold.wait()
        if request.url.startswith(DETAIL_PATH):
            return _page(self.detail)
        if request.method == "POST":
            return _page(self.listed)
        return replace(_page(SELECTOR), cookies=FakeSource.SESSION_COOKIES)


def reader(source, state: LocalDurableStorage | None = None):
    return NtuhProgressReader(state or LocalDurableStorage(), source)


def schedule_view(source):
    """The schedule operations of a hospital's reader object, over `source` (#418)."""
    from reader_object_support import ScheduleView

    return ScheduleView(source)


class DrivenSendGate(SystemSendGate):
    """A send gate whose organizer page steps the schedule read for the test (#418).

    Where the reader object is bound, Start and the clinic picker read no page
    themselves: they answer with the page to step. This gate does what the
    organizer page does, one step request after another through the reader's
    client, then asks again with the read's end, so a test asks for a result as
    before and gets the one a deployed environment gives.
    """

    async def start_visit(
        self,
        visit_id: str,
        now: str | None = None,
        schedule_read: str = "",
        version: int | None = None,
    ) -> dict[str, Any]:
        answer = await super().start_visit(visit_id, now, schedule_read, version)
        if "schedule_read" in answer and not schedule_read:
            await self._step_read(answer["schedule_read"], now)
            return await super().start_visit(visit_id, now, "done", version)
        return answer

    async def list_clinics(
        self,
        hospital: str,
        department_code: str,
        visit_date: str,
        now: str,
        schedule_read: str = "",
        since: str = "",
    ) -> dict[str, Any]:
        answer = await super().list_clinics(
            hospital, department_code, visit_date, now, schedule_read, since
        )
        if "schedule_read" in answer and not schedule_read:
            await self._step_read(answer["schedule_read"], now)
            return await super().list_clinics(
                hospital,
                department_code,
                visit_date,
                now,
                "done",
                answer["schedule_read"]["since"],
            )
        return answer

    async def scheduled_tick(self, now: str | None = None) -> dict[str, Any]:
        if now is not None and BINDING in self.env:
            self.env[BINDING].clock.now = datetime.fromisoformat(now)
        return await super().scheduled_tick(now)

    async def read_in_the_background(self) -> int:
        """The reader object's own alarm steps the daily recheck's read to its end."""
        from reader_alarm_support import fire_alarms

        binding = self.env[BINDING]
        return await fire_alarms(binding.worker, binding.storage, binding.clock)

    async def _step_read(self, target: dict[str, Any], now: str | None) -> None:
        namespace = self.env[BINDING]
        namespace.worker.clock.now = datetime.fromisoformat(str(now))
        client = ReaderWorkerSchedule(namespace)
        for _ in range(200):
            step = await client.advance(
                target["hospital"],
                target["department_code"],
                partial(self.may_read_hospital, target["hospital"]),
                target["since"],
                target.get("for") == FOR_PICKER,
            )
            if step == DONE:
                return
        raise AssertionError("the read does not end")


class _SourceProxy:
    """The reader object's transport: whatever the gate's source is at the time."""

    def __init__(self, gate: SystemSendGate) -> None:
        self._gate = gate

    async def __call__(self, request: PageRequest) -> FetchedPage:
        return await self._gate.ntuh_fetcher(request)


class ReaderBinding:
    """`SCHEDULE_READER`: one real reader object, on a clock the gate's calls set."""

    def __init__(self, gate: SystemSendGate) -> None:
        from reader_alarm_support import CAPTURE_NOW, FakeClock, stepped
        from next_is_you.schedule_reader_worker import ClinicScheduleReader

        self.storage = LocalDurableStorage()
        self.clock = FakeClock(CAPTURE_NOW)
        self.worker = stepped(
            ClinicScheduleReader(LocalContext(self.storage), {}), self.clock
        )
        self.worker.fetcher = _SourceProxy(gate)

    def getByName(self, name: str) -> Any:
        return self.worker


def driven_gate(context: Any, env: dict[str, Any]) -> DrivenSendGate:
    """A gate that reads the clinic schedule through a reader object bound to it."""
    gate = DrivenSendGate(context, env)
    gate.env[BINDING] = ReaderBinding(gate)
    return gate


async def gate_with_visit(
    source: FakeSource, *, enabled: bool = True, driven: bool = True
):
    """A gate over `source` and its database.

    `driven` binds a reader object and steps the schedule read for each call, as
    the organizer page does. A test that steps the read itself binds its own.
    """
    database = LocalD1()
    env = {
        "DB": database,
        "NIY006_LOCAL_TEST_MODE": "1",
        "NIY_ENVIRONMENT": "local-test",
    }
    if enabled:
        env["NTUH_READER_ENABLED"] = "1"
    if not driven:
        gate = SystemSendGate(LocalContext(LocalDurableStorage()), env)
        gate.ntuh_fetcher = source
        return database, gate
    gate = DrivenSendGate(LocalContext(LocalDurableStorage()), env)
    gate.ntuh_fetcher = source
    # The clinic schedule is read by a reader object, as in a deployed environment.
    gate.env[BINDING] = ReaderBinding(gate)
    return database, gate


def counts(database: LocalD1, visit_id: str) -> tuple[str, str, int]:
    row = database.connection.execute(
        "SELECT latest_source_read_status, latest_source_read_reason,"
        " consecutive_unusable_reads FROM visits WHERE id = ?",
        (visit_id,),
    ).fetchone()
    return tuple(row)


async def seed_ntuh(database: LocalD1, gate, visit_id: str, patient: int = 28):
    now = taipei(14, 0)
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT OR IGNORE INTO recipients (id, line_subject, display_name,
            consented_at, friendship_checked_at, active, created_at) VALUES
            ('r1', 'U' || lower(hex(zeroblob(16))), 'Synthetic one', ?, ?, 1, ?)""",
            (now.isoformat(),) * 3,
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=DAY,
        department_code="OPH",
        clinic_code=CLINIC,
        clinic_session="afternoon",
        patient_number=patient,
        now=now,
    )
    assert await repository.add_recipient(visit_id, "r1", now)
    return repository


async def seed_ntuh_at(
    database: LocalD1,
    gate,
    visit_id: str,
    visit_day,
    clinic_code: str = CLINIC,
    session: str = "afternoon",
    patient: int = 28,
):
    now = taipei(14, 0)
    store = CloudflareD1Store(database)
    await store.execute(
        Statement(
            """INSERT OR IGNORE INTO recipients (id, line_subject, display_name,
            consented_at, friendship_checked_at, active, created_at) VALUES
            ('r1', 'U' || lower(hex(zeroblob(16))), 'Synthetic one', ?, ?, 1, ?)""",
            (now.isoformat(),) * 3,
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=visit_day,
        department_code="OPH",
        clinic_code=clinic_code,
        clinic_session=session,
        patient_number=patient,
        now=now,
    )
    assert await repository.add_recipient(visit_id, "r1", now)
    return repository


PREFLIGHT_SIM_SOURCE_DATE = datetime(2026, 11, 9).date()


def preflight_now() -> datetime:
    return datetime(
        PREFLIGHT_SIM_SOURCE_DATE.year,
        PREFLIGHT_SIM_SOURCE_DATE.month,
        PREFLIGHT_SIM_SOURCE_DATE.day,
        14,
        0,
        tzinfo=timezone(timedelta(hours=8)),
    )


async def active_visit(database, gate, visit_id="d1", patient=28):
    repository = await seed_ntuh(database, gate, visit_id, patient)
    assert await repository.lifecycle.start(visit_id, taipei(14, 59))
    # What Start stores for a read that showed 25 as the highest called.
    await repository.commit_reminders(
        visit_id,
        ReminderDecision((), ReminderMemory(), 25),
        observed_at=taipei(14, 59),
        now=taipei(14, 59),
    )
    assert await repository.set_source_read(visit_id, "usable", "none")


# The schedule fixture covers 11/10 and 11/11; the simulated today is the day
# before so both are future dates inside the lookahead window.
SCHEDULE_SIM_TODAY = datetime(2026, 11, 9).date()


def schedule_sim_now() -> datetime:
    """A Taipei `now` whose date is the day before the schedule fixture starts."""
    return datetime(
        SCHEDULE_SIM_TODAY.year,
        SCHEDULE_SIM_TODAY.month,
        SCHEDULE_SIM_TODAY.day,
        14,
        0,
        tzinfo=timezone(timedelta(hours=8)),
    )
