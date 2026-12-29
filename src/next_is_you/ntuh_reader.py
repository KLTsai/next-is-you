"""NTU Hospital main campus ophthalmology reader for Start and scheduled checks.

The source is the official public registration progress list for branch T0,
read the way the site's own page reads it: a GET of the selector page for an
anti-forgery token and its cookies, then a POST to `DeptLightTable` carrying
the department and the session. The POST answers with an HTML fragment of
clinic cards holding room, doctor, clinic type and the current light.

The request contract and the fragment's markup were captured on 2026-10-29
(`research/private/source-evidence/ntuh-oph-clinic-end-2026-10-29.md`). The
same evidence shows the list is that session's schedule rather than the set of
clinics consulting right now, so row presence says a clinic is scheduled and
nothing more, and the current light is the number most recently called rather
than a queue position. The department and the session are request parameters, and the hospital
registry, not this module, declares which departments are offered (#180, #183).

The fragment's "Last updated" text is render time, so it is never read.
Freshness is the time this reader fetched the page; it is never taken from the
page. Once the clinic's card is found, its detail-page link (`ServiceIDSE`) is
kept for that day only and later reads are that page (`ntuh_detail.py`, #163).
The list is read again every 30 minutes until the clinic calls, and whenever the
link stops leading to the clinic's page. A read that finds the card reads the page
it links to in the same read, and a card's number is used only when no page can
be read (#250). Scheduled
reads begin one hour before the session's published start (#181).

Live hospital behavior is unverified. Tests drive this module with fixture
pages and an injected fetcher and never contact the hospital.
Each clinic keeps its own transient read state; cross-clinic sharing is outside
this ticket and may be considered as a future optimization.
"""

from __future__ import annotations

import asyncio
import functools
import json
import math
import re
from contextlib import aclosing
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from time import monotonic
from typing import (
    Any,
    AsyncGenerator,
    Awaitable,
    Callable,
    Coroutine,
    Mapping,
    ParamSpec,
    Protocol,
    TypeVar,
)
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from next_is_you.clinic_memory import ClinicMemory, PageFacts
from next_is_you.domain import (
    SESSION_NAMES,
    ClinicOption,
    ExpectedCall,
    NumberStatus,
    clinic_label,
    ClinicMatch,
    ClinicRoster,
    ClinicScope,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    Redirect,
    RefusedRead,
    SourceRefused,
    RosterQuery,
    SESSIONS_REFUSED_WHEN_UNLISTED,
    proven_highest_called,
)
from next_is_you.ntuh_detail import (
    MAX_NUMBER_DIGITS,
    ProgressObservation,
    parse_detail_page,
)
from next_is_you.page_markers import REFUSING_STATUSES, page_status
from next_is_you.ntuh_clinic_schedule import ClinicSchedule, ScheduleRow
from next_is_you.read_verdict import FRESH_MAX_AGE
from next_is_you.refusal_catalog import PreLiveReadOutcome
from next_is_you.storage import TAIPEI

# Both hosts serve the same application; this one is what the owner opens and
# what the organizer progress link already points at. The reader stays behind
# NTUH_READER_ENABLED. Trust means a fresh, exact source read, not verified
# accuracy against the room's physical indicator.
WEBREG_BASE = "https://registration.ntuh.gov.tw/WebReg/WebReg"
SELECTOR_PATH = f"{WEBREG_BASE}/ClinicCurrentLightNo"
LIGHT_TABLE_URL = f"{WEBREG_BASE}/DeptLightTable"
DETAIL_PATH = f"{WEBREG_BASE}/ClinicCurrentLightNoDetail"
SCHEDULE_PATH = f"{WEBREG_BASE}/RegDeptSchedule"
# How a failed request is named in the Worker log.
_REQUEST_KINDS = {
    SELECTOR_PATH: "selector",
    LIGHT_TABLE_URL: "list",
    DETAIL_PATH: "detail_page",
    SCHEDULE_PATH: "schedule_page",
}
HOSPITAL_ID = "ntuh-main"
BRANCH_CODE = "T0"
# RegDeptSchedule publishes the next two weekdays-filled calendar weeks; dates
# past this cap are not reachable until they enter the window and are reported
# as `visit_date_out_of_schedule_window` for the picker to degrade gracefully.
SCHEDULE_LOOKAHEAD_DAYS = 14
# The site negotiates its language, and the rendering decides whether rows read
# "11 診 / 合成醫師丙" or "Room 11 / ...". The owner enters the clinic from a
# Traditional Chinese registration slip, so the reader pins that rendering.
UI_LANGUAGE = "zh-TW"
LANGUAGE_COOKIE = "Localization.CurrentUICulture"
# `DropDownAMPM` option values on the selector page.
AMPM_CODES = {
    ClinicSession.MORNING: "1",
    ClinicSession.AFTERNOON: "2",
    ClinicSession.EVENING: "3",
}
# The session's published start, Taipei time (#144). A card missing before it is
# not yet an unusable read, and scheduled reads begin an hour before it. NTUH
# publishes no evening start the reader can read, so 18:00 stands in for it until a
# source gives one.
PUBLISHED_SESSION_START = {
    ClinicSession.MORNING: time(9, 0),
    ClinicSession.AFTERNOON: time(13, 30),
    ClinicSession.EVENING: time(18, 0),
}
# Scheduled reads of a clinic begin this long before its published start (captain,
# 2026-11-22, #181). Start on the visit day reads whatever the hour, because it
# must confirm the clinic.
SCHEDULED_READ_LEAD = timedelta(hours=1)
# One read per source every 2 to 3 minutes while the clinic is calling, and, from
# the moment the card's detail page is found, every 2 minutes (#163). The
# one-minute cron only offers the reader a chance to read; the reader skips
# ticks inside the interval.
MIN_READ_INTERVAL = timedelta(minutes=2)
# Before the clinic has called anyone, reads only have to notice that it has
# started, so they are sparse.
PRE_ACTIVE_READ_INTERVAL = timedelta(minutes=5)
# Until the clinic calls, the list is read again this often, so a cancelled clinic
# or a substitute doctor is still noticed (captain, 2026-11-22). A link that did
# not lead to the clinic's page is not tried again sooner either.
LIST_RECHECK_INTERVAL = timedelta(minutes=30)
# Duplicate reads of the same clinic in one tick reuse the same result.
SAME_READ_WINDOW = timedelta(seconds=30)
RETRY_BACKOFF = (timedelta(minutes=1), timedelta(minutes=2), timedelta(minutes=4))
RETRY_AFTER_CAP = timedelta(minutes=10)
REQUEST_TIMEOUT_SECONDS = 10
MAX_BODY_CHARS = 2_000_000
STATE_KEY = "ntuh_reader_state"
USER_AGENT = "next-is-you/1.0 (family-internal, non-commercial; one read per 2-3 min)"

# Clinic card classes in the `DeptLightTable` fragment.
_ROW_CLASSES = {
    "room-number": "room",
    "clinic-doc-name": "doctor",
    "clinic-type": "clinic_type",
    "number": "current",
    "according-to-order": "check_in_order",
}
_REQUIRED_ROW_FIELDS = ("room", "doctor", "clinic_type", "current")
_VOID_ELEMENTS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)
_TOKEN_FIELD = "__RequestVerificationToken"
_TRANSIENT_STATUSES = {408, 429}
_DENIED_STATUSES = {401, 403, 451}

# A doctor-tag whose status marker is one of these means the clinic will not
# run on that day. Other markers (`額滿`, `已逾當日掛號時間`, `代診不續掛`,
# `代診可續掛`, `僅存本院初診`, `本院初診`, `本科初診`, `本科複診`,
# `18:00開放`) only restrict REGISTRATION; a patient who already has a number
# still has a clinic, so the roster keeps those rows.
_SCHEDULE_CANCELLED_STATUSES = frozenset(("停診", "颱風停診"))


@dataclass(frozen=True, slots=True)
class PageRequest:
    url: str
    method: str = "GET"
    headers: tuple[tuple[str, str], ...] = ()
    body: str | None = None
    # Ask for the body as a stream of bytes (`FetchedPage.stream`), never as text.
    stream: bool = False


@dataclass(frozen=True, slots=True)
class FetchedPage:
    status: int
    body: str
    retry_after: int | None = None
    # `name=value` pairs taken from the response's Set-Cookie headers.
    cookies: tuple[str, ...] = ()
    # The body's bytes as they arrive, for a request that asked to stream. A
    # source that has the whole body already may give `body` instead.
    stream: AsyncGenerator[bytes, None] | None = None
    # The response's `Content-Encoding`, as the source said it. The runtime
    # decodes the body before the stream gives it, so this says what crossed the
    # wire, not what the stream's bytes are.
    encoding: str | None = None
    # The response's `Location`, read only to say where a redirect points.
    location: str | None = None


Fetcher = Callable[[PageRequest], Awaitable[FetchedPage]]


class ReaderState(Protocol):
    async def get(self, key: str) -> Any: ...

    async def put(self, key: str, value: Any) -> None: ...


@dataclass(frozen=True, slots=True)
class ClinicKey:
    room: str
    doctor: str
    clinic_type: str


@dataclass(frozen=True, slots=True)
class ListRow:
    room: str
    doctor: str
    clinic_type: str
    current: str
    # Non-empty when the card says the clinic calls by check-in order, in which
    # case the light is the number being seen and says nothing of position.
    check_in_order: str = ""
    # `ServiceIDSE` of the card's detail-page link: one per card per day. Kept
    # only in the reader's transient state for that day, never in the database.
    service_id: str = ""


def _details(*pairs: tuple[str, str]) -> tuple[tuple[str, str], ...]:
    """Keep the published fields, in order; an unpublished one is left out."""
    return tuple((name, value.strip()) for name, value in pairs if value.strip())


def parse_clinic_key(clinic_code: str) -> ClinicKey | None:
    """Read `room/doctor/clinic type`, for example `11/Hsiao-Sang Chu/Dr. Appt.`.

    The clinic type is everything after the second slash: 內科 publishes
    `風濕病/關節炎`. It may be empty, as on a card with a blank type; room and
    doctor may not.
    """
    parts = [part.strip() for part in clinic_code.split("/", 2)]
    if len(parts) != 3 or not all(parts[:2]):
        return None
    return ClinicKey(*parts)


def clinic_doctor(clinic_code: str) -> str | None:
    """The doctor a clinic code names, or `None` when this reader cannot parse it."""
    key = parse_clinic_key(clinic_code)
    return key.doctor if key else None


def clinic_room_label(clinic_code: str) -> str | None:
    """The room as a family reads it on the slip, `07診`, from `room/doctor/type`."""
    key = parse_clinic_key(clinic_code)
    if key is None:
        return None
    room = key.room.replace(" ", "").removesuffix("診")
    return f"{room}診" if room else None


def clinic_picker_name(clinic_code: str) -> str | None:
    """The room and doctor as the clinic picker joins them, from `room/doctor/type`.

    The session is left out: the organizer's page names it separately.
    """
    key = parse_clinic_key(clinic_code)
    return clinic_label(key.room, key.doctor, "") if key else None


def selector_page_url() -> str:
    """The page whose GET carries the anti-forgery token and the session cookies."""
    return f"{SELECTOR_PATH}?{urlencode({'vHospCode': BRANCH_CODE})}"


def schedule_url(department_code: str) -> str:
    """The dept-wide schedule for the active 14-day window, Traditional Chinese."""
    return f"{SCHEDULE_PATH}?{
        urlencode(
            {
                'vhospCode': BRANCH_CODE,
                'showBlock': 'A',
                'vDeptCode': department_code,
                'realSubDeptCode': 'showAll',
            }
        )
    }"


class _LightTableCollector(HTMLParser):
    """Collect the fragment's clinic cards, each an `open-link` anchor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, str]] = []
        self.text: list[str] = []
        self._card: dict[str, str] | None = None
        self._card_depth = 0
        self._field: str | None = None
        self._field_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID_ELEMENTS:
            return
        classes = set()
        for name, value in attrs:
            if name == "class" and value:
                classes = set(value.split())
        if self._card is None:
            if tag == "a" and "open-link" in classes:
                self._card = {"service_id": _service_id(dict(attrs).get("href"))}
                self._card_depth = 1
            return
        self._card_depth += 1
        if self._field is not None:
            self._field_depth += 1
            return
        for css, field in _ROW_CLASSES.items():
            if css in classes:
                self._field = field
                self._field_depth = 1
                self._card.setdefault(field, "")
                return

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_ELEMENTS or self._card is None:
            return
        if self._field is not None:
            self._field_depth -= 1
            if self._field_depth == 0:
                self._field = None
        self._card_depth -= 1
        if self._card_depth == 0:
            self.cards.append(self._card)
            self._card = None

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._card is not None and self._field is not None:
            self._card[self._field] = (self._card[self._field] + data).strip()


_SERVICE_ID = re.compile(r"\d{1,12}")


def _service_id(href: str | None) -> str:
    """The `ServiceIDSE` of a card's detail link, or empty when it has none."""
    if not href:
        return ""
    values = parse_qs(urlparse(href).query).get("ServiceIDSE", [])
    return values[0] if len(values) == 1 and _SERVICE_ID.fullmatch(values[0]) else ""


def detail_page_url(service_id: str) -> str:
    return f"{DETAIL_PATH}?{urlencode({'ServiceIDSE': service_id, 'vHospitalCode': BRANCH_CODE})}"


def parse_light_table(html: str) -> tuple[str, list[ListRow]]:
    """Return ("ok", rows) or a page-level failure ("challenge", "denied", "schema")."""
    collector = _LightTableCollector()
    try:
        collector.feed(html)
        collector.close()
    except (ValueError, AssertionError):
        return "schema", []
    marker = page_status(" ".join(collector.text).casefold())
    if marker is not None:
        return marker, []
    if not collector.cards:
        return "schema", []
    rows = []
    for card in collector.cards:
        if any(field not in card for field in _REQUIRED_ROW_FIELDS):
            return "schema", []
        # A card's type may be blank; refusing it would lose the whole list (#465).
        if not all(card[field] for field in ("room", "doctor")):
            return "schema", []
        rows.append(
            ListRow(
                card["room"],
                card["doctor"],
                card["clinic_type"],
                card["current"],
                card.get("check_in_order", ""),
                card.get("service_id", ""),
            )
        )
    return "ok", rows


def _turned_away(html: str) -> bool:
    """Whether a page without what was asked of it is a challenge or a denial."""
    collector = _LightTableCollector()
    collector.feed(html)
    collector.close()
    return page_status(" ".join(collector.text).casefold()) in REFUSING_STATUSES


class _TokenCollector(HTMLParser):
    """Read the first anti-forgery token the selector page renders."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.token: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "input" or self.token is not None:
            return
        values = dict(attrs)
        if values.get("name") == _TOKEN_FIELD and values.get("value"):
            self.token = values["value"]


def parse_request_token(html: str) -> str | None:
    collector = _TokenCollector()
    try:
        collector.feed(html)
        collector.close()
    except (ValueError, AssertionError):
        return None
    return collector.token


def _norm(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def _room_norm(text: str) -> str:
    """A room without its 診 suffix: the schedule writes `03`, the card `03 診`."""
    return _norm(text).removesuffix("診")


def _matches(row: ListRow, key: ClinicKey) -> bool:
    return (
        _room_norm(row.room) == _room_norm(key.room)
        and _norm(row.doctor) == _norm(key.doctor)
        and _norm(row.clinic_type) == _norm(key.clinic_type)
    )


_SUBSTITUTE_MARKS = ("(代)", "（代）")


def _is_substitute(row: ListRow | ScheduleRow | ClinicKey) -> bool:
    doctor = "".join(row.doctor.split())
    return any(mark in doctor for mark in _SUBSTITUTE_MARKS)


# Doctor texts that name a role, not a person: whoever holds it that day takes
# the clinic, so the same words on another card say nothing of a move (captain,
# 2026-12-08; research/ntuh-chief-resident-role-2026-12-08.md).
_ROLE_TITLES = frozenset(("總醫師", "主治醫師", "住院醫師"))


def _is_role_title(doctor: str) -> bool:
    name = "".join(doctor.split())
    for mark in _SUBSTITUTE_MARKS:
        name = name.partition(mark)[0]
    return name in _ROLE_TITLES


def _identify(rows: list[ListRow], key: ClinicKey) -> tuple[list[ListRow], bool]:
    """The visit-day cards that are the visit's clinic, in one session's list.

    A visit picked from the clinic schedule stores the schedule's 診別, which
    shares almost no vocabulary with the card's clinic type, so identity is the
    room and the doctor. A card that also agrees on the clinic type wins, so a
    doctor with two cards in one room is told apart when the visit names one.
    With the booked doctor absent, a substitute card (`(代)`) in the same room
    stands in for the visit and is reported as such.

    Returns the matching cards and whether they are substitute cards. More than
    one card means the answer is ambiguous; none means the card was not found.
    """
    exact = [row for row in rows if _matches(row, key)]
    if exact:
        return exact, False
    in_room = [row for row in rows if _room_norm(row.room) == _room_norm(key.room)]
    booked = [row for row in in_room if _norm(row.doctor) == _norm(key.doctor)]
    if booked:
        return booked, False
    return [row for row in in_room if _is_substitute(row)], True


def _moved_to(
    rows: list[ListRow], key: ClinicKey, session: ClinicSession
) -> MovedTo | None:
    """Where the visit's doctor moved, by one session's cards, or None.

    Said only when certain (#545): the visit's card is gone, the doctor's exact
    name is on exactly one card, that card is no substitute's, and the name is
    not a role title.
    """
    if _is_role_title(key.doctor) or _identify(rows, key)[0]:
        return None
    named = [row for row in rows if _norm(row.doctor) == _norm(key.doctor)]
    if len(named) != 1 or _is_substitute(named[0]):
        return None
    return MovedTo(named[0].room, session)


def _unpublished_window(today: date, visit_date: date) -> tuple[date, datetime]:
    """NTUH's stated rule for a day it has not published: (end date, release time).

    The clinic schedule ends 14 days after today, and a day opens at 00:00 Taipei
    14 days before it. One place, so the setup form and Start refusal agree.
    """
    lookahead = timedelta(days=SCHEDULE_LOOKAHEAD_DAYS)
    return today + lookahead, datetime.combine(
        visit_date - lookahead, time(0, 0), tzinfo=TAIPEI
    )


def _listed_sessions(
    schedule: ClinicSchedule, visit_date: date
) -> frozenset[ClinicSession] | None:
    """The sessions the schedule lists on `visit_date`; `None` if it lists none.

    A card that did not read still lists its session.
    """
    sessions = frozenset(
        row.session for row in schedule.rows if row.visit_date == visit_date
    ) | frozenset(s for day, s in schedule.unreadable if day == visit_date)
    return sessions or None


_Args = ParamSpec("_Args")
_Answer = TypeVar("_Answer")


def _answering_refusals(
    read: Callable[_Args, Coroutine[Any, Any, _Answer]],
) -> Callable[_Args, Coroutine[Any, Any, _Answer | SourceRefused]]:
    """Answer a read a page refused, at any depth, with that refusal."""

    @functools.wraps(read)
    async def answer(
        *args: _Args.args, **kwargs: _Args.kwargs
    ) -> _Answer | SourceRefused:
        try:
            return await read(*args, **kwargs)
        except RefusedRead as refusal:
            return refusal.refused

    return answer


class NtuhProgressReader:
    """Reads the official progress list under the owner-approved cadence."""

    def __init__(
        self,
        state: ReaderState,
        fetch: Fetcher,
        stored_schedule: Callable[[], tuple[str, ClinicSchedule]] | None = None,
    ) -> None:
        self._state = state
        self._fetch = fetch
        # A complete read already stored (#366): the schedule answers from it.
        # This reader fetches no schedule page, so one without it answers only
        # the progress reads and the visit-day light table (#418).
        self._stored_schedule = stored_schedule

    async def observe(
        self, scope: ClinicScope, now: datetime
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused:
        return await self._read(scope, now, for_start=False)

    async def observe_for_start(
        self, scope: ClinicScope, now: datetime
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused:
        return await self._read(scope, now, for_start=True)

    @_answering_refusals
    async def read_first_linked_detail(
        self, department_code: str, session: ClinicSession
    ) -> PreLiveReadOutcome | SourceRefused:
        """The pre-live read's three pages, the way a running visit's read asks (#426).

        The selector page, the session's list, then the detail page of the first
        card that links to one. It belongs to no visit, so it reads and keeps no
        reader state and no clinic.
        """
        status, rows = await self._session_rows(department_code, session)
        if status != "ok":
            return PreLiveReadOutcome.FAILED
        row = next((row for row in rows if row.service_id), None)
        if row is None:
            return PreLiveReadOutcome.NO_DETAIL_LINK
        detail = await self._read_detail_page(
            row.service_id, ClinicKey(row.room, row.doctor, row.clinic_type)
        )
        if detail.get("blocked"):
            return _refusal_of(detail)
        if "failure" in detail:
            return PreLiveReadOutcome.FAILED
        return PreLiveReadOutcome.READ

    @_answering_refusals
    async def list_clinics(
        self, query: RosterQuery, now: datetime
    ) -> ClinicRoster | SourceRefused:
        """List the department's clinics for the setup picker.

        Dispatches on `visit_date`: today reads the live light-table (one POST
        per session), a date in `[today+1, today+14]` reads the 14-day
        dept-wide `RegDeptSchedule` (one GET for the whole window, filtered to
        the requested date), a date past `today+14` returns
        `visit_date_out_of_schedule_window`, and a date before today returns
        `visit_date_past`. A read that is not complete makes the whole roster
        unavailable, so the draft is saved with its clinic to be chosen (#150). When a schedule
        card of that day does not read, the picker offers the readable clinics
        with `incomplete=True`, since a doctor may be missing from the list.
        """
        if query.hospital != HOSPITAL_ID:
            return ClinicRoster(False, (), "scope_mismatch")
        today = now.astimezone(TAIPEI).date()
        if query.visit_date < today:
            return ClinicRoster(False, (), "visit_date_past")
        days_ahead = (query.visit_date - today).days
        if days_ahead == 0:
            return await self._list_today_roster(query.department_code)
        if days_ahead > SCHEDULE_LOOKAHEAD_DAYS:
            # NTUH states its rule: schedule from midnight 14 days before
            # consultation, so a day opens at 00:00 Taipei 14 days earlier.
            schedule_end, release_time = _unpublished_window(today, query.visit_date)
            return ClinicRoster(
                False,
                (),
                "visit_date_out_of_schedule_window",
                schedule_end=schedule_end,
                release_time=release_time,
            )
        return await self._list_future_schedule(query, today, now)

    async def _future_schedule(self) -> tuple[str, ClinicSchedule]:
        """The department's stored schedule read, or the status the read failed with.

        A read the source refused or redirected raises `RefusedRead`.
        """
        if self._stored_schedule is None:
            raise RuntimeError("this reader holds no stored schedule read")
        return self._stored_schedule()

    @_answering_refusals
    async def offered_sessions(
        self, query: RosterQuery, now: datetime
    ) -> frozenset[ClinicSession] | SourceRefused | None:
        """The sessions NTUH's published schedule lists for the department and date.

        Cancelled rows count: the schedule lists the clinic. `None` when the
        schedule cannot say: the date is outside the 14 days it covers, the read
        failed, or it lists no clinic at all that day.
        """
        if query.hospital != HOSPITAL_ID:
            return None
        today = now.astimezone(TAIPEI).date()
        if not 0 <= (query.visit_date - today).days <= SCHEDULE_LOOKAHEAD_DAYS:
            return None
        status, schedule = await self._future_schedule()
        return _listed_sessions(schedule, query.visit_date) if status == "ok" else None

    @_answering_refusals
    async def match_clinic(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        """Decide whether a stored draft is on NTUH's clinic schedule.

        Matches on (session, room, doctor) and ignores the clinic type, because
        the schedule's 診別 and the light table's clinic type use different
        vocabularies. A matched answer carries the canonical clinic code of the
        row found, so a same-day draft can be updated to what monitoring reads.
        A row marked `停診` or `颱風停診` answers as cancelled by the hospital. On
        a future day, a clinic not on the clinic schedule whose doctor is on
        exactly one running row of that day answers as moved, with that room and
        session, unless the draft's doctor is a role title.
        """
        return await self._match_schedule(query, now, today_from_rows=False)

    @_answering_refusals
    async def match_today(
        self, query: MatchQuery, now: datetime
    ) -> ClinicMatch | SourceRefused:
        """`match_clinic` for today, answered by the clinic schedule's rows (#484).

        The light table never says a clinic was cancelled or moved. As on the
        light table, a substitute card in the visit's room stands in for the
        visit, unless the visit's own clinic is marked cancelled. A visit that
        itself names a substitute card, picked from the live cards, is matched by
        its room: the rows may name the booked doctor instead.
        """
        return await self._match_schedule(query, now, today_from_rows=True)

    @_answering_refusals
    async def match_live_list(self, query: MatchQuery) -> ClinicMatch | SourceRefused:
        """Whether today's live list shows the visit's card, as Start would find it (#525).

        The clinic schedule leaves some clinics out, so its "not scheduled" is
        not enough on the day. A list that cannot be read, or lists no card for
        the session, cannot say. Several cards that fit still show the clinic
        runs, so they match, though Start would call them ambiguous.
        """
        key = parse_clinic_key(query.clinic_code)
        if query.hospital != HOSPITAL_ID or key is None:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="invalid_data")
        status, rows = await self._fetch_session_rows(
            query.department_code, query.session
        )
        if status != "ok" or not rows:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
        if _identify(rows, key)[0]:
            return ClinicMatch(MatchKind.MATCHED, query.clinic_code)
        return ClinicMatch(MatchKind.NOT_SCHEDULED)

    async def _match_schedule(
        self, query: MatchQuery, now: datetime, *, today_from_rows: bool
    ) -> ClinicMatch | SourceRefused:
        if query.hospital != HOSPITAL_ID:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="scope_mismatch")
        today = now.astimezone(TAIPEI).date()
        if query.visit_date < today:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="visit_date_past")
        days_ahead = (query.visit_date - today).days
        if days_ahead > SCHEDULE_LOOKAHEAD_DAYS:
            schedule_end, release_time = _unpublished_window(today, query.visit_date)
            return ClinicMatch(
                MatchKind.NOT_YET_PUBLISHED,
                schedule_end=schedule_end,
                release_time=release_time,
            )
        key = parse_clinic_key(query.clinic_code)
        if key is None:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="invalid_data")
        # One schedule read answers both "is the session offered" and, on a
        # future day, "is the clinic on it". Today's clinic is matched on the
        # live light table below, and only an evening session can be refused as
        # unlisted, so a visit-day morning or afternoon Start asks the schedule
        # nothing. A failed schedule read on the visit day only skips the
        # session check.
        status, schedule = "ok", ClinicSchedule()
        light_table = days_ahead == 0 and not today_from_rows
        if not light_table or query.session in SESSIONS_REFUSED_WHEN_UNLISTED:
            status, schedule = await self._future_schedule()
        offered = (
            _listed_sessions(schedule, query.visit_date) if status == "ok" else None
        )
        if (
            offered is not None
            and query.session in SESSIONS_REFUSED_WHEN_UNLISTED
            and query.session not in offered
        ):
            return ClinicMatch(MatchKind.SESSION_NOT_OFFERED)

        def same_clinic(session: ClinicSession, room: str, doctor: str) -> bool:
            return (
                session == query.session
                and _room_norm(room) == _room_norm(key.room)
                and _norm(doctor) == _norm(key.doctor)
            )

        if light_table:
            roster = await self._list_today_roster(query.department_code)
            if not roster.available:
                return ClinicMatch(MatchKind.UNAVAILABLE, reason=roster.reason)
            # The same identification the visit-day read uses, so Start and the
            # scheduled read can never disagree about which card is the visit's.
            listed = [
                ListRow(o.room, o.doctor, o.clinic_type, "")
                for o in roster.clinics
                if o.session == query.session
            ]
            cards, substitute = _identify(listed, key)
            if not cards:
                moved = _moved_to(listed, key, query.session)
                if moved is not None:
                    return ClinicMatch(MatchKind.MOVED, moved_to=moved)
                return ClinicMatch(MatchKind.NOT_SCHEDULED)
            if len(cards) > 1:
                return ClinicMatch(MatchKind.UNAVAILABLE, reason="ambiguous_match")
            if substitute:
                # The booked doctor stays on the visit; only the card differs.
                return ClinicMatch(
                    MatchKind.MATCHED, query.clinic_code, substitute_doctor=True
                )
            card = cards[0]
            return ClinicMatch(
                MatchKind.MATCHED, f"{card.room}/{card.doctor}/{card.clinic_type}"
            )

        if status != "ok":
            return ClinicMatch(MatchKind.UNAVAILABLE, reason=status)
        day_rows = [r for r in schedule.rows if r.visit_date == query.visit_date]
        live = [r for r in day_rows if r.status not in _SCHEDULE_CANCELLED_STATUSES]
        found_row = next(
            (r for r in live if same_clinic(r.session, r.room, r.doctor)), None
        )
        if found_row is not None:
            return ClinicMatch(
                MatchKind.MATCHED,
                f"{found_row.room}/{found_row.doctor}/{found_row.clinic_type}",
            )
        if any(
            same_clinic(r.session, r.room, r.doctor)
            for r in day_rows
            if r.status in _SCHEDULE_CANCELLED_STATUSES
        ):
            return ClinicMatch(MatchKind.CANCELLED)

        def in_room(r: ScheduleRow) -> bool:
            return r.session == query.session and _room_norm(r.room) == _room_norm(
                key.room
            )

        names_substitute = days_ahead == 0 and _is_substitute(key)
        if days_ahead == 0 and any(
            in_room(r) and (names_substitute or _is_substitute(r)) for r in live
        ):
            return ClinicMatch(
                MatchKind.MATCHED, query.clinic_code, substitute_doctor=True
            )
        if (query.visit_date, query.session) in schedule.unreadable:
            # The clinic may be on a card of that session that did not read.
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="schema_drift")
        if names_substitute and any(in_room(r) for r in day_rows):
            # Nothing runs in the room: every card there is marked cancelled.
            return ClinicMatch(MatchKind.CANCELLED)
        if not live:
            return ClinicMatch(MatchKind.UNAVAILABLE, reason="no_observation")
        # Moved is said only when certain: a card of the day that did not read
        # could be a second one of this doctor's.
        elsewhere = [r for r in live if _norm(r.doctor) == _norm(key.doctor)]
        whole_day = all(day != query.visit_date for day, _ in schedule.unreadable)
        if whole_day and len(elsewhere) == 1 and not _is_role_title(key.doctor):
            return ClinicMatch(
                MatchKind.MOVED,
                moved_to=MovedTo(elsewhere[0].room, elsewhere[0].session),
            )
        return ClinicMatch(MatchKind.NOT_SCHEDULED)

    async def _list_today_roster(self, department_code: str) -> ClinicRoster:
        """Today's roster, merged across all three sessions from the light table."""
        options: list[ClinicOption] = []
        for session in AMPM_CODES:
            status, rows = await self._fetch_session_rows(department_code, session)
            if status != "ok":
                return ClinicRoster(False, (), status)
            options.extend(
                ClinicOption(
                    session=session,
                    room=row.room,
                    doctor=row.doctor,
                    clinic_type=row.clinic_type,
                    clinic_code=f"{row.room}/{row.doctor}/{row.clinic_type}",
                    label=clinic_label(row.room, row.doctor, SESSION_NAMES[session]),
                    details=_details(
                        ("診間", row.room),
                        ("醫師", row.doctor),
                        ("診別", row.clinic_type),
                        ("時段", SESSION_NAMES[session]),
                    ),
                )
                for row in rows
            )
        return ClinicRoster(True, tuple(options), "ok")

    async def _list_future_schedule(
        self, query: RosterQuery, today: date, now: datetime
    ) -> ClinicRoster:
        """A future date inside the 14-day window, filtered from the schedule.

        Cancelled rows (`停診`, `颱風停診`) are dropped; other status markers
        (`額滿`, `已逾當日掛號時間`, 代診-related and restricted-registration
        markers) only limit new registration and leave the clinic running, so
        a holder of an existing number still has a clinic and the row stays.
        """
        status, schedule = await self._future_schedule()
        if status != "ok":
            return ClinicRoster(False, (), status)
        matching = [
            row
            for row in schedule.rows
            if row.visit_date == query.visit_date
            and row.status not in _SCHEDULE_CANCELLED_STATUSES
        ]
        incomplete = any(day == query.visit_date for day, _ in schedule.unreadable)
        if not matching:
            # A complete day with no running clinic is not a failed read: the
            # setup form asks to check the date instead (#150).
            return ClinicRoster(
                False, (), "schema_drift" if incomplete else "no_clinic_listed"
            )
        options = tuple(
            ClinicOption(
                session=row.session,
                room=row.room,
                doctor=row.doctor,
                clinic_type=row.clinic_type,
                clinic_code=f"{row.room}/{row.doctor}/{row.clinic_type}",
                label=clinic_label(row.room, row.doctor, SESSION_NAMES[row.session]),
                details=_details(
                    ("診間", row.room),
                    ("醫師", row.doctor),
                    ("科別", row.department),
                    ("診別", row.clinic_type),
                    ("時段", SESSION_NAMES[row.session]),
                    ("狀態", row.status),
                ),
            )
            for row in matching
        )
        return ClinicRoster(True, options, "ok", incomplete=incomplete)

    async def _fetch_session_rows(
        self, department_code: str, session: ClinicSession
    ) -> tuple[str, list[ListRow]]:
        """A department+session's full card list, under one request budget."""
        try:
            return await asyncio.wait_for(
                self._session_rows(department_code, session), REQUEST_TIMEOUT_SECONDS
            )
        except RefusedRead:
            raise
        except TimeoutError:
            return "timeout", []
        except Exception:
            return "no_observation", []

    async def _session_rows(
        self, department_code: str, session: ClinicSession
    ) -> tuple[str, list[ListRow]]:
        selector = await self._fetch(
            PageRequest(
                selector_page_url(),
                headers=_headers({"Cookie": f"{LANGUAGE_COOKIE}={UI_LANGUAGE}"}),
            )
        )
        failure = _transport_failure(selector, selector_page_url())
        _raise_if_refused(failure)
        if failure is not None:
            return failure["failure"][1], []
        token = parse_request_token(selector.body)
        if token is None:
            if _turned_away(selector.body):
                raise RefusedRead(SourceRefused())
            return "schema_drift", []
        page = await self._fetch(
            PageRequest(
                LIGHT_TABLE_URL,
                method="POST",
                headers=_headers(
                    {
                        "Content-Type": (
                            "application/x-www-form-urlencoded; charset=UTF-8"
                        ),
                        "X-Requested-With": "XMLHttpRequest",
                        "Referer": selector_page_url(),
                        "Cookie": _cookie_header(selector.cookies),
                    }
                ),
                body=urlencode(
                    {
                        _TOKEN_FIELD: token,
                        "vHospitalCode": BRANCH_CODE,
                        "DeptCode": department_code,
                        "RegionCode": "",
                        "AmpmCode": AMPM_CODES[session],
                    }
                ),
            )
        )
        failure = _transport_failure(page, LIGHT_TABLE_URL)
        _raise_if_refused(failure)
        if failure is not None:
            return failure["failure"][1], []
        status, rows = parse_light_table(page.body)
        if status in REFUSING_STATUSES:
            raise RefusedRead(SourceRefused())
        return status, rows

    async def _read(
        self, scope: ClinicScope, now: datetime, *, for_start: bool
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused:
        key = parse_clinic_key(scope.clinic_code)
        if (
            scope.hospital != HOSPITAL_ID
            or scope.session not in AMPM_CODES
            or key is None
        ):
            return ReadFailed("scope_mismatch", "scope_mismatch")

        # Reads happen on the day the organizer entered, and the scheduler's 23:59
        # Taipei cutoff closes the visit from above.
        if now.astimezone(TAIPEI).date() != scope.visit_date:
            return ReadSkipped("clinic_not_started")
        if not for_start and now < published_start(scope) - SCHEDULED_READ_LEAD:
            return ReadSkipped("not_due")

        source = f"{BRANCH_CODE}|{scope.department_code}|{scope.session}"
        day = scope.visit_date.isoformat()
        clinic_id = json.dumps(
            [_norm(key.room), _norm(key.doctor), _norm(key.clinic_type)],
            separators=(",", ":"),
        )
        entry_key = f"{source}|clinic|{clinic_id}|{day}"
        states = await self._load()
        entry = states.setdefault(entry_key, {})
        if ClinicMemory(entry).quiet:
            # Said again on every later read, so a visit whose end was not stored
            # still ends.
            return ReadSkipped("clinic_quiet")

        read_at = _parse(entry.get("read_at"))
        age = now - read_at if read_at is not None else None
        result = entry.get("result")
        # Start may reuse a recent good read for this clinic, never a failure.
        reuse = (
            result is not None
            and age is not None
            and timedelta(0) <= age
            and (
                age < SAME_READ_WINDOW
                or (for_start and age <= FRESH_MAX_AGE and "failure" not in result)
            )
        )
        if not reuse:
            due = _parse(entry.get("due_at"))
            if due is not None and now < due:
                if not for_start:
                    return ReadSkipped("not_due")
                return _failure(entry.get("result")) or ReadFailed(
                    "unavailable", "no_observation"
                )
            result = await self._fetch_result(key, scope, entry, now)
            if result.get("blocked"):
                # A refusal is the paused service module's to remember, not ours.
                return _refusal_of(result)
            self._record(entry, result, now)
            if "detail" not in result:
                ClinicMemory(entry).page_unread()
            read_at = now
        assert read_at is not None and result is not None
        try:
            outcome = self._outcome(
                entry,
                scope,
                now,
                read_at,
                result,
                fetched=not reuse,
                for_start=for_start,
            )
            if isinstance(outcome, ReadFailed) and "card" in result:
                outcome = replace(
                    outcome, card_found=True, substitute_doctor=result["card"]
                )
            if for_start and ClinicMemory(entry).quiet:
                # Nothing is started on a clinic this very read found ended.
                return ReadSkipped("clinic_quiet")
            return outcome
        finally:
            # One save per read, made even if the outcome cannot be worked out, so
            # the cadence always advances.
            if not reuse:
                await self._save(states, scope.visit_date)

    def _outcome(
        self,
        entry: dict[str, Any],
        scope: ClinicScope,
        now: datetime,
        read_at: datetime,
        result: dict[str, Any],
        *,
        fetched: bool,
        for_start: bool,
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused:
        failure = _failure(result)
        if failure is not None:
            return failure
        if "detail" in result:
            return self._detail_outcome(
                entry, scope, read_at, result["detail"], fetched=fetched
            )
        rows = [ListRow(*row) for row in result["rows"]]
        if not rows:
            # Once the clinic has called, a missing card is a blank list read: an
            # unusable read, which never says the clinic ended. Before that, a
            # card that is not listed is a finding.
            if ClinicMemory(entry).called:
                return ReadFailed("unavailable", "empty_result")
            # Before the session's published start the finding is recorded but
            # is not an unusable read, so nobody is messaged for it.
            # A list that shows no card at all says nothing of this clinic.
            absent = bool(result.get("listed"))
            room = result.get("moved_to") if absent else None
            moved = None if room is None else MovedTo(room, scope.session)
            if not for_start and now < published_start(scope):
                return ReadSkipped(
                    "card_not_listed", card_absent=absent, moved_to=moved
                )
            return ReadFailed(
                "unavailable", "card_not_found", card_absent=absent, moved_to=moved
            )
        if len(rows) > 1:
            return ReadFailed("invalid", "ambiguous_match")
        return self._card_outcome(
            entry,
            scope,
            now,
            read_at,
            rows[0],
            substitute=bool(result.get("substitute")),
            fetched=fetched,
        )

    def _card_outcome(
        self,
        entry: dict[str, Any],
        scope: ClinicScope,
        now: datetime,
        read_at: datetime,
        card: ListRow,
        *,
        substitute: bool,
        fetched: bool,
    ) -> QueueObservation | ReadSkipped | ReadFailed | SourceRefused:
        """What the list card says: its number, or that it shows none.

        Only a card with no readable detail page is read this way: while the
        page can be read, its number says nothing of the clinic (#250).
        """
        text = card.current.strip()
        memory = ClinicMemory(entry)
        progress = QueueObservation(
            scope=scope,
            observed_at=read_at.isoformat(),
            current_number=None,
            substitute_doctor=substitute,
            check_in_order=bool(card.check_in_order),
            called_in_session=memory.called,
            before_published_start=read_at < published_start(scope),
        )
        if card.check_in_order:
            return ReadSkipped(
                "check_in_order" if memory.called else "clinic_not_started",
                substitute_doctor=substitute,
                progress=progress,
            )
        if not text:
            if memory.called:
                return ReadFailed("unavailable", "empty_result")
            # A clinic that has never shown a number today has not started, and
            # that is not a failed read.
            return ReadSkipped(
                "clinic_not_started", substitute_doctor=substitute, progress=progress
            )
        number = _positive_number(text)
        if number is None:
            return ReadFailed("invalid", "invalid_data")
        if fetched:
            # A called number opens the watch.
            memory.mark_called()
            entry["due_at"] = (now + MIN_READ_INTERVAL).isoformat()
        # With no detail page to read, the card is the session's own list, so a
        # number on it says the clinic has called in this session.
        progress = replace(progress, current_number=number, called_in_session=True)
        # This validates the read and requested scope, not the physical room
        # light. Department/session are not labeled in source rows.
        return replace(progress, trustworthy_current=True)

    async def _fetch_result(
        self, key: ClinicKey, scope: ClinicScope, entry: dict[str, Any], now: datetime
    ) -> dict[str, Any]:
        """One read: the clinic's detail page, or the session's list.

        The list is read until the clinic's card is found, every 30 minutes until
        the clinic calls, and when the card's link no longer leads to the clinic's
        page. Each page has its own budget.
        """
        linked = bool(entry.get("service_id"))
        if linked and not self._list_is_due(entry, now):
            detail = await self._linked_page(entry, key)
            if not detail.get("bad_link"):
                return detail
            self._drop_link(entry, detail, now)
            linked = False
        listed = await _within_budget(self._read_light_table(key, scope))
        if "failure" not in listed:
            self._note_card(entry, listed, now)
            # Kept with whichever page answers for this read.
            card = (
                {"card": bool(listed.get("substitute"))}
                if len(listed["rows"]) == 1
                else {}
            )
            listed = {**listed, **card}
            if not entry.get("service_id"):
                return listed
            # The card's link leads to a page that can be read, and its number
            # says nothing of the clinic: the page is read in this same read.
            detail = await self._linked_page(entry, key)
            if not detail.get("bad_link"):
                return {**detail, **card}
            self._drop_link(entry, detail, now)
            return listed
        if not linked or listed.get("blocked") or listed.get("throttled"):
            return listed
        # Only the re-check failed, and the source did not ask to be left alone:
        # the clinic's own page is still readable.
        entry["list_due_at"] = (now + PRE_ACTIVE_READ_INTERVAL).isoformat()
        detail = await self._linked_page(entry, key)
        if not detail.get("bad_link"):
            return detail
        self._drop_link(entry, detail, now)
        return listed

    async def _linked_page(
        self, entry: dict[str, Any], key: ClinicKey
    ) -> dict[str, Any]:
        """The linked detail page, marked `bad_link` when it is no use to the clinic."""
        result = await _within_budget(self._read_detail_page(entry["service_id"], key))
        if result.get("outage") and int(entry.get("failures", 0)) >= 1:
            # A page that fails twice in a row may be gone while the list is fine.
            return {**result, "bad_link": True}
        return result

    @staticmethod
    def _drop_link(
        entry: dict[str, Any], detail: dict[str, Any], now: datetime
    ) -> None:
        print(
            json.dumps(
                {
                    "event": "ntuh_detail_link_unusable",
                    "reason": detail["failure"][1],
                }
            )
        )
        entry["failed_link"] = [entry.pop("service_id"), now.isoformat()]

    @staticmethod
    def _list_is_due(entry: dict[str, Any], now: datetime) -> bool:
        if ClinicMemory(entry).called:
            return False
        due = _parse(entry.get("list_due_at"))
        return due is None or now >= due

    @staticmethod
    def _note_card(
        entry: dict[str, Any], listed: dict[str, Any], now: datetime
    ) -> None:
        """Keep the link of the one card that is the visit's clinic."""
        entry["list_due_at"] = (now + LIST_RECHECK_INTERVAL).isoformat()
        rows = listed["rows"]
        service_id = rows[0][5] if len(rows) == 1 else ""
        rejected, rejected_at = entry.get("failed_link") or ("", None)
        since = _parse(rejected_at)
        if (
            service_id
            and service_id == rejected
            and since is not None
            and now < since + LIST_RECHECK_INTERVAL
        ):
            # The list still links to the page that failed: read the list alone
            # rather than ask for that page again on every read.
            service_id = ""
        if len(rows) == 1:
            entry["substitute"] = bool(listed.get("substitute"))
        if service_id and service_id != entry.get("page_id"):
            # What was learnt from one page says nothing about another.
            ClinicMemory(entry).forget_page()
            entry.pop("baseline", None)
        if service_id:
            entry["service_id"] = entry["page_id"] = service_id
        else:
            entry.pop("service_id", None)

    async def _read_detail_page(
        self, service_id: str, key: ClinicKey
    ) -> dict[str, Any]:
        """One GET of the clinic's detail page. It needs no token or cookie.

        `bad_link` marks a page that answers but is not this clinic's page.
        """
        url = detail_page_url(service_id)
        page = await self._fetch(
            PageRequest(
                url,
                headers=_headers({"Cookie": f"{LANGUAGE_COOKIE}={UI_LANGUAGE}"}),
            )
        )
        failure = _transport_failure(page, url)
        if failure is not None:
            if failure["failure"][1] == "schema_drift":
                failure["bad_link"] = True
            return failure
        status, progress = parse_detail_page(page.body)
        if status in REFUSING_STATUSES:
            return _failed("unavailable", "access_denied", blocked=True)
        if status == "invalid":
            return _failed("invalid", "invalid_data")
        if status != "ok" or progress is None:
            return {**_failed("invalid", "schema_drift"), "bad_link": True}
        if not _same_room(progress.room, key.room):
            # Doctors are not compared: a substitute's card names no doctor.
            return {**_failed("invalid", "scope_mismatch"), "bad_link": True}
        return {"detail": _progress_to_json(progress)}

    def _detail_outcome(
        self,
        entry: dict[str, Any],
        scope: ClinicScope,
        read_at: datetime,
        detail: dict[str, Any],
        *,
        fetched: bool,
    ) -> QueueObservation | ReadSkipped:
        """Turn the detail page into an observation or a wait that carries its facts.

        A detail page is not cleared after its session, so a number on it does
        not say the clinic has called. The first page read before the clinic
        calls is kept as the frozen baseline; the clinic has called in this
        session once the page shows a value the baseline did not. The list card's
        number is not asked (#250). A value that only disappeared is no call. The
        page's light feeds the current-number fields and the unavailable behaviour.

        A highest called or check-in position that has been no other than the
        baseline's is left from before the session, and a called clinic's
        observation leaves it out. Once the page shows another, the baseline
        forgets its own, which this session may reach again.
        """
        page = _progress_from_json(detail)
        facts = _page_facts(page)
        signature = _call_signature(facts)
        memory = ClinicMemory(entry)
        proves_call = False
        if fetched and not memory.called:
            baseline = entry.setdefault("baseline", signature)
            if any(
                value is not None and value != frozen
                for value, frozen in zip(signature, baseline)
            ):
                proves_call = True
        if fetched and "baseline" in entry:
            entry["baseline"] = [
                frozen if value in (None, frozen) else None
                for value, frozen in zip(signature, entry["baseline"])
            ]
        _, left_highest, left_position = entry.get("baseline") or _NO_BASELINE
        if fetched:
            memory.observe(
                facts,
                read_at,
                proves_call=proves_call,
                carried_over=left_highest,
                carried_over_position=left_position,
            )
        called = memory.called
        substitute = bool(entry.get("substitute"))
        proven_highest = facts.proven_highest_called
        position = page.check_in_position
        labelled_highest = page.highest_called
        # Unlike a proven one, a label has nothing but the frozen values to show
        # it is this session's, so without them it is left out (#487).
        if "baseline" not in entry or labelled_highest == left_highest:
            labelled_highest = None
        if called:
            if page.highest_called == left_highest:
                proven_highest = None
            if position == left_position:
                position = None
        progress = QueueObservation(
            scope=scope,
            observed_at=read_at.isoformat(),
            current_number=page.current_light,
            highest_called_number=proven_highest,
            substitute_doctor=substitute,
            current_flag=page.current_flag,
            labelled_highest_called=labelled_highest,
            check_in_order=page.check_in_order,
            check_in_position=position,
            last_check_in_position=memory.last_check_in_position,
            expected=page.expected,
            numbers=page.numbers,
            called_in_session=called,
            before_published_start=read_at < published_start(scope),
            clinic_quiet=memory.quiet,
            no_change_stretches=memory.no_change_stretches if called else None,
        )
        if not called:
            if page.check_in_order and any(value is not None for value in signature):
                # Its list card shows no number to ask, so nothing says whether the
                # position on the page is this session's.
                progress = replace(progress, called_in_session=None)
            return ReadSkipped(
                "clinic_not_started", substitute_doctor=substitute, progress=progress
            )
        if page.check_in_order:
            # Its light is the number being seen, reported as the current light, but
            # nothing reads it for position: no current-number rule applies.
            return ReadSkipped(
                "check_in_order", substitute_doctor=substitute, progress=progress
            )
        if proven_highest is not None and memory.is_below_top(proven_highest):
            # A highest called the page proves only grows within a session, so a
            # lower one is a later block starting its own numbers on the same page.
            # The raw 已叫最大號 going down proves nothing: outside 眼科 it follows
            # 預計叫號, which is reshuffled.
            return self._unobserved(
                entry, scope, "later_block_opening", progress, fetched=fetched
            )
        if page.current_light is None:
            # Pages go blank for good when a clinic ends; the blank is not a
            # failed read, and ends nothing by itself: only an hour with no change
            # does (`clinic_memory.py`). A clinic that calls again after it is
            # read as any other.
            return ReadSkipped(
                "blank_after_call", substitute_doctor=substitute, progress=progress
            )
        # This validates the read and requested scope, not the physical room light.
        return replace(progress, trustworthy_current=True)

    def _unobserved(
        self,
        entry: dict[str, Any],
        scope: ClinicScope,
        situation: str,
        progress: QueueObservation,
        *,
        fetched: bool,
    ) -> ReadSkipped:
        """A situation no one has observed on NTUH's pages sends nothing (ADR 0003)."""
        if fetched:
            self._record_unobserved(entry, scope, situation)
        return ReadSkipped(
            "unobserved_situation",
            substitute_doctor=progress.substitute_doctor,
            unobserved=situation,
            progress=progress,
        )

    @staticmethod
    def _record_unobserved(
        entry: dict[str, Any], scope: ClinicScope, situation: str
    ) -> None:
        """Log it once per clinic and day, with nothing that names a patient."""
        if not ClinicMemory(entry).record_unobserved(situation):
            return
        print(
            json.dumps(
                {
                    "event": "ntuh_unobserved_situation",
                    "situation": situation,
                    "session": scope.session.value,
                    "date": scope.visit_date.isoformat(),
                }
            )
        )

    async def _read_light_table(
        self, key: ClinicKey, scope: ClinicScope
    ) -> dict[str, Any]:
        selector = await self._fetch(
            PageRequest(
                selector_page_url(),
                headers=_headers({"Cookie": f"{LANGUAGE_COOKIE}={UI_LANGUAGE}"}),
            )
        )
        failure = _transport_failure(selector, selector_page_url())
        if failure is not None:
            return failure
        token = parse_request_token(selector.body)
        if token is None:
            if _turned_away(selector.body):
                return _failed("unavailable", "access_denied", blocked=True)
            return _failed("invalid", "schema_drift")

        page = await self._fetch(
            PageRequest(
                LIGHT_TABLE_URL,
                method="POST",
                headers=_headers(
                    {
                        "Content-Type": (
                            "application/x-www-form-urlencoded; charset=UTF-8"
                        ),
                        "X-Requested-With": "XMLHttpRequest",
                        "Referer": selector_page_url(),
                        "Cookie": _cookie_header(selector.cookies),
                    }
                ),
                body=urlencode(
                    {
                        _TOKEN_FIELD: token,
                        "vHospitalCode": BRANCH_CODE,
                        "DeptCode": scope.department_code,
                        "RegionCode": "",
                        "AmpmCode": AMPM_CODES[scope.session],
                    }
                ),
            )
        )
        failure = _transport_failure(page, LIGHT_TABLE_URL)
        if failure is not None:
            return failure
        status, rows = parse_light_table(page.body)
        if status in REFUSING_STATUSES:
            return _failed("unavailable", "access_denied", blocked=True)
        if status != "ok":
            return _failed("invalid", "schema_drift")
        matched, substitute = _identify(rows, key)
        moved = _moved_to(rows, key, scope.session)
        return {
            "rows": [
                [
                    row.room,
                    row.doctor,
                    row.clinic_type,
                    row.current,
                    row.check_in_order,
                    row.service_id,
                ]
                for row in matched
            ],
            "substitute": substitute,
            "listed": len(rows),
            "moved_to": None if moved is None else moved.room,
        }

    def _record(self, entry: dict[str, Any], result: dict[str, Any], now: datetime):
        entry["read_at"] = now.isoformat()
        entry["result"] = result
        if "failure" not in result:
            entry["failures"] = 0
            # Dense checks are for a clinic that is calling; a clinic that has
            # not started yet is checked sparsely. `_card_outcome` tightens this
            # as soon as a number appears.
            interval = (
                MIN_READ_INTERVAL
                if ClinicMemory(entry).called or entry.get("service_id")
                else PRE_ACTIVE_READ_INTERVAL
            )
            entry["due_at"] = (now + interval).isoformat()
            return
        failures = int(entry.get("failures", 0)) + 1
        entry["failures"] = failures
        delay = RETRY_BACKOFF[min(failures, len(RETRY_BACKOFF)) - 1]
        entry["due_at"] = (now + max(delay, _retry_after(result))).isoformat()

    async def _load(self) -> dict[str, dict[str, Any]]:
        return _decode_states(await self._state.get(STATE_KEY))

    async def _save(self, states: dict[str, dict[str, Any]], today: date) -> None:
        kept = {
            entry_key: entry
            for entry_key, entry in states.items()
            if entry_key.endswith(f"|{today}") and "|clinic|" in entry_key
        }
        await self._state.put(STATE_KEY, json.dumps(kept, separators=(",", ":")))


# A page read after the clinic had called has no frozen values to set aside.
_NO_BASELINE = (None, None, None)


async def forget_reads(storage: ReaderState) -> None:
    """Drop what each clinic's last read said, so the next read asks the hospital."""
    states = _decode_states(await storage.get(STATE_KEY))
    for entry in states.values():
        for key in ("read_at", "result", "due_at"):
            entry.pop(key, None)
    await storage.put(STATE_KEY, json.dumps(states))


async def forget_other_days(storage: ReaderState, today: date) -> None:
    """Drop the stored state of every day but `today`, detail-page links included."""
    raw = await storage.get(STATE_KEY)
    if not raw:
        return
    states = _decode_states(raw)
    kept = {key: entry for key, entry in states.items() if key.endswith(f"|{today}")}
    if len(kept) != len(states) or not states:
        # State that cannot be read as entries of a day is dropped whole.
        encoded = json.dumps(kept, separators=(",", ":"))
        if encoded != raw:
            await storage.put(STATE_KEY, encoded)


def _decode_states(raw: Any) -> dict[str, dict[str, Any]]:
    try:
        loaded = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


async def _within_budget(read: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    """One page under one budget; what it raises becomes a failed read."""
    try:
        return await asyncio.wait_for(read, REQUEST_TIMEOUT_SECONDS)
    except TimeoutError:
        return {**_failed("unavailable", "timeout"), "outage": True}
    except Exception:
        return {**_failed("unavailable", "no_observation"), "outage": True}


def _positive_number(text: str) -> int | None:
    """The number a list card shows, or None for anything else (000 included)."""
    if not text.isascii() or not text.isdigit() or len(text) > MAX_NUMBER_DIGITS:
        return None
    return int(text) or None


def _same_room(page_room: str, room: str) -> bool:
    """The detail page writes the department before the room: `眼科部 11診`."""
    shown, wanted = _room_norm(page_room), _room_norm(room)
    return shown.endswith(wanted) and not shown.removesuffix(wanted)[-1:].isdigit()


def _signature(page: ProgressObservation) -> list[int | None]:
    """The values that move when a clinic calls, in `_NO_BASELINE` order."""
    return _call_signature(_page_facts(page))


def _call_signature(facts: PageFacts) -> list[int | None]:
    """The values whose movement from the frozen state shows a call of this session."""
    return [facts.light, facts.highest_called, facts.check_in_position]


def _page_facts(page: ProgressObservation) -> PageFacts:
    return PageFacts(
        page.current_light,
        page.highest_called,
        page.check_in_position,
        proven_highest_called(page.highest_called, page.numbers),
        flag=page.current_flag,
        expected=page.expected,
        numbers=page.numbers,
    )


def _progress_to_json(progress: ProgressObservation) -> dict[str, Any]:
    return {
        "room": progress.room,
        "doctor": progress.doctor,
        "current_light": progress.current_light,
        "current_flag": progress.current_flag,
        "highest_called": progress.highest_called,
        "check_in_order": progress.check_in_order,
        "check_in_position": progress.check_in_position,
        "expected": [
            [e.number, e.kind, e.check_in_position] for e in progress.expected
        ],
        "numbers": [[n.number, n.state, n.check_in_position] for n in progress.numbers],
    }


def _progress_from_json(data: dict[str, Any]) -> ProgressObservation:
    return ProgressObservation(
        room=data["room"],
        doctor=data["doctor"],
        current_light=data["current_light"],
        current_flag=data["current_flag"],
        highest_called=data["highest_called"],
        check_in_order=data["check_in_order"],
        check_in_position=data["check_in_position"],
        expected=tuple(ExpectedCall(*item) for item in data["expected"]),
        numbers=tuple(NumberStatus(*item) for item in data["numbers"]),
    )


def schedule_page_request(department_code: str) -> PageRequest:
    """The streamed GET of a department's whole schedule page."""
    return PageRequest(
        schedule_url(department_code),
        headers=_headers({"Cookie": f"{LANGUAGE_COOKIE}={UI_LANGUAGE}"}),
        stream=True,
    )


def _headers(extra: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html",
        "Accept-Language": UI_LANGUAGE,
        **extra,
    }
    return tuple(headers.items())


def _cookie_header(cookies: tuple[str, ...]) -> str:
    """Send back the session's own cookies, with the language kept pinned."""
    pairs = [
        cookie for cookie in cookies if not cookie.startswith(f"{LANGUAGE_COOKIE}=")
    ]
    pairs.append(f"{LANGUAGE_COOKIE}={UI_LANGUAGE}")
    return "; ".join(pairs)


def redirect_of(page: FetchedPage, url: str) -> Redirect | None:
    """What to keep of a redirect answer to `url`, or `None` for any other page.

    Only the status and whether the target is on the same host and path: the
    target may carry a link ID, so it is never kept.
    """
    if not 300 <= page.status < 400:
        return None
    if not page.location:
        return Redirect(page.status, False, False)
    asked, target = urlparse(url), urlparse(urljoin(url, page.location))
    return Redirect(
        page.status,
        target.netloc.casefold() == asked.netloc.casefold(),
        target.path == asked.path,
    )


def _transport_failure(
    page: FetchedPage, url: str, *, max_body_chars: int | None = MAX_BODY_CHARS
) -> dict[str, Any] | None:
    """Why a response cannot be read, or `None`. `None` as the limit: no size check."""
    redirect = redirect_of(page, url)
    if page.status in _DENIED_STATUSES or redirect is not None:
        result = _failed("unavailable", "access_denied", blocked=True)
        if redirect is not None:
            result["redirect"] = SourceRefused(redirect).code()
        return result
    if page.status in _TRANSIENT_STATUSES or page.status >= 500:
        result = _failed(
            "unavailable", "timeout" if page.status == 408 else "no_observation"
        )
        result["retry_after"] = page.retry_after
        # A source that asks to be left alone is left alone, on every page.
        if page.status == 429 or page.retry_after:
            result["throttled"] = True
        else:
            result["outage"] = True
        return result
    if page.status != 200 or (
        max_body_chars is not None and len(page.body) > max_body_chars
    ):
        return _failed("invalid", "schema_drift")
    return None


def _failed(status: str, reason: str, *, blocked: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"failure": [status, reason]}
    if blocked:
        result["blocked"] = True
    return result


def _refusal_of(result: Mapping[str, Any]) -> SourceRefused:
    """The refusal a blocked page result stands for."""
    return SourceRefused.from_code(str(result.get("redirect", ""))) or SourceRefused()


def _raise_if_refused(failure: Mapping[str, Any] | None) -> None:
    if failure is not None and failure.get("blocked"):
        raise RefusedRead(_refusal_of(failure))


def _failure(result: dict[str, Any] | None) -> ReadFailed | SourceRefused | None:
    if result is not None and "failure" in result:
        if result.get("blocked"):
            return _refusal_of(result)
        status, reason = result["failure"]
        return ReadFailed(status, reason)
    return None


def _retry_after(result: dict[str, Any]) -> timedelta:
    """How long the source asked to be left alone, within the cap."""
    seconds = result.get("retry_after")
    if not isinstance(seconds, int) or seconds <= 0:
        return timedelta(0)
    return min(timedelta(seconds=seconds), RETRY_AFTER_CAP)


def published_start(scope: ClinicScope) -> datetime:
    return datetime.combine(
        scope.visit_date, PUBLISHED_SESSION_START[scope.session], tzinfo=TAIPEI
    )


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> int | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if value.isdigit():
        return int(value)
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    return max(0, math.ceil((retry_at - reference).total_seconds()))


class WorkersFetcher:
    """One request through the Workers runtime; never follows redirects.

    A request that fails is logged as one `hospital_request_failed` line (#540):
    which request it was, the HTTP status or the error type, and how long it
    took. The URL is never logged, because a detail page's query string carries
    its link ID. Both Workers ask the hospital through here.
    """

    def __init__(
        self,
        send: Fetcher | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._send = send or _send
        self._clock = clock

    async def __call__(self, request: PageRequest) -> FetchedPage:
        started = self._clock()

        def failed(**how: int | str) -> None:
            print(
                json.dumps(
                    {
                        "event": "hospital_request_failed",
                        "request": _request_kind(request.url),
                        **how,
                        "elapsed_ms": round((self._clock() - started) * 1000),
                    }
                )
            )

        try:
            page = await self._send(request)
        except (Exception, asyncio.CancelledError) as error:
            # A read that runs out of its time box is cancelled, not answered.
            failed(error=type(error).__name__)
            raise
        if page.status != 200:
            failed(http_status=page.status)
        if page.stream is not None:
            return replace(page, stream=_logged_stream(page.stream, failed))
        return page


def _request_kind(url: str) -> str:
    return _REQUEST_KINDS.get(url.partition("?")[0], "other")


async def _logged_stream(
    chunks: AsyncGenerator[bytes, None], failed: Callable[..., None]
) -> AsyncGenerator[bytes, None]:
    """A streamed body, logging one that breaks off after the response arrived."""
    async with aclosing(chunks):
        try:
            async for chunk in chunks:
                yield chunk
        except (Exception, asyncio.CancelledError) as error:
            failed(error=type(error).__name__)
            raise


async def _send(request: PageRequest) -> FetchedPage:
    from js import Object, fetch
    from pyodide.ffi import to_js

    options: dict[str, Any] = {
        "method": request.method,
        "redirect": "manual",
        "headers": dict(request.headers),
    }
    if request.body is not None:
        options["body"] = request.body
    response = await fetch(
        request.url, to_js(options, dict_converter=Object.fromEntries)
    )
    return await page_from_response(response, stream=request.stream)


async def page_from_response(response: Any, *, stream: bool) -> FetchedPage:
    """A JavaScript `Response` as a `FetchedPage`; its body streams when asked."""
    retry_after = parse_retry_after(response.headers.get("Retry-After"))
    status = int(response.status)
    encoding = response.headers.get("Content-Encoding")
    location = response.headers.get("Location")
    common: dict[str, Any] = {
        "status": status,
        "retry_after": retry_after,
        "cookies": _set_cookies(response.headers),
        "encoding": str(encoding) if encoding else None,
        "location": str(location) if location else None,
    }
    if stream:
        return FetchedPage(
            body="",
            stream=_response_bytes(response) if status == 200 else None,
            **common,
        )
    return FetchedPage(
        body=str(await response.text()) if status == 200 else "", **common
    )


# Reads into a buffer of this size: the default stream delivers about 4 KB chunks,
# and each chunk costs a Pyodide round trip (#340: 78 ms against 13 ms for 7.9 MB).
READ_BYTES = 65_536


async def _response_bytes(response: Any) -> AsyncGenerator[bytes, None]:
    """A JavaScript response body in reads of up to `READ_BYTES`, cancelled if left unfinished."""
    if response.body is None:
        return
    from js import Object, Uint8Array
    from pyodide.ffi import to_js

    reader = response.body.getReader(
        to_js({"mode": "byob"}, dict_converter=Object.fromEntries)
    )
    buffer = Uint8Array.new(READ_BYTES).buffer
    done = False
    try:
        while not done:
            result = await reader.read(Uint8Array.new(buffer))
            done = bool(result.done)
            if result.value is not None:
                # The read transferred the buffer: the view's buffer is the next one to fill.
                buffer = result.value.buffer
            if not done:
                assert result.value is not None  # a read that is not done has bytes
                yield result.value.to_bytes()
    finally:
        if not done:
            await reader.cancel()


def _set_cookies(headers: Any) -> tuple[str, ...]:
    """Read every Set-Cookie header, keeping only each cookie's name=value."""
    try:
        raw = list(headers.getSetCookie())
    except (AttributeError, TypeError):
        single = headers.get("Set-Cookie")
        raw = [single] if single else []
    return tuple(
        str(value).split(";", 1)[0].strip() for value in raw if str(value).strip()
    )
