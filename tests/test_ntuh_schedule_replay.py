"""Replay real NTUH clinic schedule pages through the reader (#205, ADR 0006).

Fixture/mock evidence. The five `schedule_*` pages under
`fixtures/hospitals/ntuh_captures/` are the public `RegDeptSchedule` pages
(`showBlock=A`, `realSubDeptCode=showAll`) of NTUH Main, captured on 2026-11-25
between 10:15 and 10:16 Taipei time, each committed as the hospital served it
below one leading comment that names the capture. The only change is the value of
the page's three anti-forgery token fields, which belong to our request.

Clinic counts, per-day counts and the rows asserted are read off the page, never
copied from the parser's output. On this page one clinic is one card, a
`<button class="doctor-tag ...">`; the page's legend also uses the `doctor-tag`
class on three `<div>`s that are not clinics, so the class string is not the
count. Every count below was taken by hand with `grep -o '<button
class="doctor-tag' <page> | wc -l` and cross-checked by counting the cards under
each day's date column. Nothing here reaches the hospital.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path

import pytest

from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    RosterQuery,
)
from next_is_you.ntuh_reader import (
    parse_clinic_key,
    SCHEDULE_PATH,
    FetchedPage,
    PageRequest,
    schedule_url,
)
from next_is_you.ntuh_clinic_schedule import (
    SCHEDULE_SESSION_TEXT,
    ClinicSchedule,
    ScheduleRow,
)
from reader_alarm_support import streamed
from ntuh_reader_support import gate_with_visit, seed_ntuh_at
from reader_object_support import ScheduleView
from schedule_parse_support import parse_schedule

CAPTURES = Path(__file__).parent / "fixtures" / "hospitals" / "ntuh_captures"
TAIPEI = timezone(timedelta(hours=8))
# The capture day: it resolves the page's `MM/DD` date column.
TODAY = date(2026, 11, 25)
NOW = datetime(2026, 11, 25, 10, 16, tzinfo=TAIPEI)

MORNING = ClinicSession.MORNING
AFTERNOON = ClinicSession.AFTERNOON
EVENING = ClinicSession.EVENING

# Clinics on each page, counted by hand (see the module docstring).
# `grep -o '<div class="doc-name">' <page> | wc -l`, one doctor name per card,
# gives the same numbers. 內科 and 外科部 were over the reader's old 3.5 M
# character cap and refused until #341.
CLINICS_ON_PAGE = {"med": 485, "surg": 251, "orth": 126, "oph": 136, "neur": 115}

# The second count: the cards under each of the page's 11 date columns (the
# page lists weekdays only, 11/25 to 12/9), counted between one
# `<div class="date" style="text-align:center">` and the next. Each sums to the
# page count above.
CLINICS_PER_DAY = {
    "med": (44, 42, 44, 41, 49, 44, 43, 43, 41, 50, 44),
    "surg": (24, 24, 20, 21, 25, 24, 23, 19, 21, 26, 24),
    "orth": (11, 13, 13, 12, 10, 11, 12, 12, 12, 9, 11),
    "oph": (12, 13, 12, 12, 14, 11, 12, 12, 12, 14, 12),
    "neur": (10, 9, 12, 10, 11, 11, 9, 12, 10, 11, 10),
}
PAGE_DAYS = tuple(
    date(2026, month, day)
    for month, day in (
        (11, 25),
        (11, 26),
        (11, 27),
        (11, 30),
        (12, 1),
        (12, 2),
        (12, 3),
        (12, 4),
        (12, 7),
        (12, 8),
        (12, 9),
    )
)


def row(
    month: int,
    day: int,
    session: ClinicSession,
    room: str,
    doctor: str,
    sub_spec: str,
    status: str = "",
) -> ScheduleRow:
    """A card as the page shows it: `doctor | NN 診`, `department | 診別`."""
    department, clinic_type = (part.strip() for part in sub_spec.split("|"))
    return ScheduleRow(
        date(2026, month, day), session, room, doctor, clinic_type, status, department
    )


# Cards read off each page: date column, session header, `doctor | room 診`, the
# status tag in the card's corner (none when blank) and the `.sub-spec` line.
ROWS_ON_PAGE = {
    "orth": (
        # The page's first card.
        row(11, 25, MORNING, "01", "侯君翰", "一般骨科 | 普通門診", "額滿"),
        row(11, 25, MORNING, "02", "張允亮", "手外科 | 手外科"),
        row(11, 25, AFTERNOON, "01", "蔡岳呈", "運動醫學科 | 運動傷害", "停診"),
        row(11, 26, AFTERNOON, "07", "江鴻生", "運動醫學科 | 膝關節障礙", "本科複診"),
        # The page's last card.
        row(12, 9, AFTERNOON, "07", "王廷明", "一般骨科 | 普通門診", "僅存本院初診"),
    ),
    "oph": (
        row(11, 25, MORNING, "04", "楊中美", "視網膜科 | 網膜", "額滿"),
        row(11, 25, AFTERNOON, "03", "王清泓", "青光眼科 | 青光眼", "停診"),
        row(
            11,
            26,
            MORNING,
            "06",
            "侯鈞賀",
            "角膜科 | 屈光矯正手術自費評估門診(近視、老花)",
            "僅存本院初診",
        ),
        # The department name is cut short on the page itself.
        row(
            12,
            4,
            AFTERNOON,
            "01",
            "劉耀臨",
            "成人斜視與屈調.. | 成人斜視與屈調",
            "停診",
        ),
        row(12, 9, AFTERNOON, "09", "總醫師", "一般眼科 | 普通門診", "僅存本院初診"),
    ),
    "neur": (
        row(11, 25, MORNING, "01", "張楊全", "一般神經疾病 | 初診", "額滿"),
        row(11, 25, MORNING, "08", "鄭建興", "腦血管疾病 | 普通門診", "停診"),
        row(12, 4, MORNING, "06", "蘇真真", "神經肌病疾病 | 普通門診", "本科複診"),
        row(12, 9, AFTERNOON, "08", "沈英琪", "一般神經疾病 | 普通門診"),
    ),
}


@cache
def capture(name: str) -> str:
    """A committed capture as served: CRLF kept, the header comment dropped."""
    text = (CAPTURES / name).read_bytes().decode("utf-8")
    header, page = text.split("\r\n", 1)
    assert header.startswith("<!-- Captured 2026-11-25 "), name
    return page


def schedule_page(dept: str) -> str:
    return capture(f"schedule_{dept}_2026-11-25_1015.html")


@cache
def read(dept: str) -> tuple[str, tuple[ScheduleRow, ...]]:
    status, schedule = parse_schedule(schedule_page(dept), TODAY)
    return status, schedule.rows


@pytest.mark.parametrize("dept", sorted(CLINICS_ON_PAGE))
def test_every_offered_page_reads_every_clinic(dept: str) -> None:
    status, rows = read(dept)
    assert status == "ok"
    assert len(rows) == CLINICS_ON_PAGE[dept]
    per_day = Counter(r.visit_date for r in rows)
    assert tuple(per_day[day] for day in PAGE_DAYS) == CLINICS_PER_DAY[dept]
    assert sum(CLINICS_PER_DAY[dept]) == CLINICS_ON_PAGE[dept]


@pytest.mark.parametrize("dept", sorted(ROWS_ON_PAGE))
def test_cards_read_as_the_page_shows_them(dept: str) -> None:
    _, rows = read(dept)
    for expected in ROWS_ON_PAGE[dept]:
        assert expected in rows
    assert rows[0] == ROWS_ON_PAGE[dept][0]


def test_rows_keep_page_order_across_days_and_sessions() -> None:
    _, rows = read("orth")
    assert rows[-1] == ROWS_ON_PAGE["orth"][-1]
    # Dates never go back, and within a day the morning cards come first.
    keys = [(r.visit_date, r.session is AFTERNOON) for r in rows]
    assert keys == sorted(keys)
    # On 11/25 the page lists 6 morning and 5 afternoon cards.
    first_day = Counter(r.session for r in rows if r.visit_date == TODAY)
    assert first_day == {MORNING: 6, AFTERNOON: 5}


def test_status_tags_are_kept_verbatim() -> None:
    # Tags found on cards of the 骨科, 眼科 and 神經部 pages: 額滿, 停診,
    # 僅存本院初診 and 本科複診; 內科 and 外科部 add 代診可續掛 and 本科初診.
    # 颱風停診 is on no card on any of the five pages; the page shows it only
    # in its legend, which is not a clinic.
    found = {r.status for dept in ("orth", "oph", "neur") for r in read(dept)[1]}
    assert found == {"", "額滿", "停診", "僅存本院初診", "本科複診"}
    larger = {r.status for dept in ("med", "surg") for r in read(dept)[1]}
    assert larger - found == {"代診可續掛", "本科初診"}
    assert "颱風停診" in schedule_page("orth")
    # The legend's tags are no clinic; 停診 cards on the 骨科 page: 3.
    _, rows = read("orth")
    assert sum(r.status == "停診" for r in rows) == 3


def test_a_schedule_page_without_cards_is_schema_drift() -> None:
    page = re.sub(
        r'<button class="doctor-tag.*?</button>', "", schedule_page("orth"), flags=re.S
    )
    assert '<button class="doctor-tag' not in page
    assert parse_schedule(page, TODAY) == ("schema_drift", ClinicSchedule())


@pytest.mark.parametrize(
    "name",
    [
        "selector_2026-11-25_1015.html",
        "list_oph_am_2026-11-25_1015.html",
    ],
)
def test_a_page_that_is_not_a_schedule_is_schema_drift(name: str) -> None:
    text = (CAPTURES / name).read_bytes().decode("utf-8")
    assert parse_schedule(text, TODAY) == ("schema_drift", ClinicSchedule())


@pytest.mark.parametrize(
    ("marker", "reason"),
    [("Please complete the CAPTCHA", "challenge"), ("Access Denied", "denied")],
)
def test_challenge_or_denial_wording_counts_only_on_a_page_that_is_not_whole(
    marker: str, reason: str
) -> None:
    # A refusal replaces the schedule; a whole schedule page is the schedule,
    # whatever its text or script says (#341).
    header = '<div class="col-12 sm-table-header">11/25(三), 骨科部</div>'
    page = schedule_page("orth")
    assert header in page
    page = page.replace(header, f"{header}<p>{marker}</p>", 1)
    status, schedule = parse_schedule(page, TODAY)
    assert (status, schedule.rows) == read("orth")
    cut_short = page[: page.index("</html>")]
    assert parse_schedule(cut_short, TODAY) == (reason, ClinicSchedule())


@pytest.mark.asyncio
async def test_refusal_wording_on_a_whole_page_does_not_stop_reading() -> None:
    # Read as a refusal, it would hold the department's reads for the day.
    page = schedule_page("oph").replace("</body>", "<p>403 Forbidden</p></body>", 1)
    picker, _ = reader(page)
    match = await picker.match_clinic(card_query(AFTERNOON, "09/總醫師/普通門診"), NOW)
    assert match.kind is MatchKind.MATCHED


class CaptureSource:
    """Serves a captured schedule page for the reader's schedule GET only."""

    def __init__(self, page: str) -> None:
        self.page = page
        self.requests: list[PageRequest] = []

    async def __call__(self, request: PageRequest) -> FetchedPage:
        self.requests.append(request)
        assert request.method == "GET" and request.url.startswith(SCHEDULE_PATH)
        # The page streams in, as the Workers fetch API gives it.
        return streamed(self.page.encode("utf-8")).response()


def reader(page: str) -> tuple[ScheduleView, CaptureSource]:
    """The reader object's schedule operations over a captured page (#418)."""
    source = CaptureSource(page)
    return ScheduleView(source), source


@pytest.mark.asyncio
async def test_the_picker_offers_every_running_clinic_of_a_real_page() -> None:
    picker, source = reader(schedule_page("oph"))
    roster = await picker.list_clinics(
        RosterQuery("ntuh-main", "OPH", date(2026, 11, 26)), NOW
    )
    assert [r.url for r in source.requests] == [schedule_url("OPH")]
    assert roster.available
    # 11/26 on the 眼科 page: 13 cards, one of them 停診 (王清泓, 03 診, 下午).
    assert len(roster.clinics) == 12
    assert ("03", "王清泓") not in {(c.room, c.doctor) for c in roster.clinics}
    assert any(
        (c.room, c.doctor, c.session) == ("06", "侯鈞賀", MORNING)
        for c in roster.clinics
    )


# 內科 and 外科部 were over the reader's old size cap and refused as unreadable;
# since #341 the streamed read reads them whole. The reader serves 眼科 only
# today, so the department gate is not involved: the reader is driven directly.
LARGE_PAGES = {
    # A card on each page, read off the page.
    "med": ("MED", row(11, 26, MORNING, "01", "吳卓鍇", "心臟血管科 | 普通門診")),
    "surg": ("SURG", row(11, 26, MORNING, "03", "林孟暐", "胸腔外科 | 胸腔外科")),
}


# 11/26 on each page: 內科 42 cards, 2 of them 停診; 外科部 24 cards, 1 停診.
RUNNING_ON_11_26 = {"med": 40, "surg": 23}


@pytest.mark.asyncio
@pytest.mark.parametrize("dept", sorted(LARGE_PAGES))
async def test_a_large_page_gives_its_whole_roster(dept: str) -> None:
    code, card = LARGE_PAGES[dept]
    picker, source = reader(schedule_page(dept))
    roster = await picker.list_clinics(
        RosterQuery("ntuh-main", code, card.visit_date), NOW
    )
    assert [r.url for r in source.requests] == [schedule_url(code)]
    assert roster.available
    assert len(roster.clinics) == RUNNING_ON_11_26[dept]
    assert (card.room, card.doctor, card.session) in {
        (c.room, c.doctor, c.session) for c in roster.clinics
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("dept", sorted(LARGE_PAGES))
async def test_a_large_page_matches_its_clinic(dept: str) -> None:
    code, card = LARGE_PAGES[dept]
    picker, source = reader(schedule_page(dept))
    match = await picker.match_clinic(
        MatchQuery(
            "ntuh-main",
            code,
            card.visit_date,
            card.session,
            f"{card.room}/{card.doctor}/{card.clinic_type}",
        ),
        NOW,
    )
    assert [r.url for r in source.requests] == [schedule_url(code)]
    assert match == ClinicMatch(
        MatchKind.MATCHED, f"{card.room}/{card.doctor}/{card.clinic_type}"
    )


# No capture has an evening clinic (#183). SYNTHETIC: the real 眼科 page with every
# 下午門診 header relabelled 夜間門診, so each afternoon card of the capture reads
# as an evening card of the same clinic.
def synthetic_evening_page() -> str:
    page = schedule_page("oph")
    assert '<span class="me-2 date">下午門診</span>' in page
    return page.replace(
        '<span class="me-2 date">下午門診</span>',
        '<span class="me-2 date">夜間門診</span>',
    )


def test_a_synthetic_evening_block_reads_as_the_evening_session() -> None:
    status, schedule = parse_schedule(synthetic_evening_page(), TODAY)
    rows = schedule.rows
    assert status == "ok"
    assert not [r for r in rows if r.session == AFTERNOON]
    assert (
        row(12, 4, EVENING, "01", "劉耀臨", "成人斜視與屈調.. | 成人斜視與屈調", "停診")
        in rows
    )


@pytest.mark.asyncio
async def test_the_picker_offers_an_evening_clinic_the_schedule_lists() -> None:
    picker, _ = reader(synthetic_evening_page())
    roster = await picker.list_clinics(
        RosterQuery("ntuh-main", "OPH", date(2026, 12, 9)), NOW
    )
    assert roster.available
    evening = [o for o in roster.clinics if o.session == EVENING]
    assert ("09", "總醫師") in [(o.room, o.doctor) for o in evening]
    assert not [o for o in roster.clinics if o.session == AFTERNOON]


@pytest.mark.asyncio
async def test_an_evening_draft_matches_a_clinic_the_schedule_lists() -> None:
    picker, _ = reader(synthetic_evening_page())
    match = await picker.match_clinic(
        MatchQuery(
            "ntuh-main", "OPH", date(2026, 12, 9), EVENING, "09/總醫師/普通門診"
        ),
        NOW,
    )
    assert match.kind is MatchKind.MATCHED


@pytest.mark.asyncio
async def test_an_evening_draft_is_not_offered_on_a_page_with_no_evening_block() -> (
    None
):
    picker, _ = reader(schedule_page("oph"))
    query = RosterQuery("ntuh-main", "OPH", date(2026, 12, 9))
    assert await picker.offered_sessions(query, NOW) == {MORNING, AFTERNOON}
    match = await picker.match_clinic(
        MatchQuery(
            "ntuh-main", "OPH", date(2026, 12, 9), EVENING, "09/總醫師/普通門診"
        ),
        NOW,
    )
    assert match == ClinicMatch(MatchKind.SESSION_NOT_OFFERED)


# 11/26 on the 眼科 page: the afternoon's five cards, 蔡紫薰's being their only one.
DAY_OF_THE_CARD = date(2026, 11, 26)
AFTERNOON_OF_11_26 = (
    "蔡紫薰 | 01 診",
    "王清泓 | 03 診",
    "郭柏邑 | 06 診",
    "總醫師 | 09 診",
    "黃勁聞 | 13 診",
)


def unreadable(page: str, doc_name: str) -> str:
    """`page` with the doctor and room of `doc_name`'s one card unreadable."""
    card = f'<div class="doc-name">{doc_name}</div>'
    assert page.count(card) == 1, doc_name
    return page.replace(
        card, f'<div class="doc-name">{doc_name.replace("|", "")}</div>'
    )


def afternoon_of_11_26(page: str) -> tuple[int, int]:
    """Where 11/26's afternoon block runs on the 眼科 page."""
    day = page.index('<div class="date" style="text-align:center">11/26')
    start = page.index('<span class="me-2 date">下午門診</span>', day)
    return start, page.index('<div class="date" style="text-align:center">', start)


def card_query(session: ClinicSession, clinic_code: str) -> MatchQuery:
    return MatchQuery("ntuh-main", "OPH", DAY_OF_THE_CARD, session, clinic_code)


@pytest.mark.asyncio
@pytest.mark.parametrize("session_text", ["下午門診", "夜間門診"])
async def test_a_clinic_missing_beside_a_card_that_does_not_read_is_not_unscheduled(
    session_text: str,
) -> None:
    # The clinic may be on that card, so the schedule cannot say (#341): Start
    # answers that the schedule is unavailable, never "not scheduled".
    session = SCHEDULE_SESSION_TEXT[session_text]
    page = unreadable(
        schedule_page("oph").replace("下午門診", session_text), "蔡紫薰 | 01 診"
    )
    picker, _ = reader(page)
    for code in ("01/蔡紫薰/一般眼科", "02/無此醫師/普通門診"):
        assert await picker.match_clinic(card_query(session, code), NOW) == (
            ClinicMatch(MatchKind.UNAVAILABLE, reason="schema_drift")
        ), code


@pytest.mark.asyncio
async def test_a_card_that_does_not_read_leaves_every_other_session_answered() -> None:
    picker, source = reader(unreadable(schedule_page("oph"), "蔡紫薰 | 01 診"))
    beside = await picker.match_clinic(card_query(AFTERNOON, "09/總醫師/普通門診"), NOW)
    assert beside.kind is MatchKind.MATCHED
    morning = await picker.match_clinic(card_query(MORNING, "01/蔡紫薰/普通門診"), NOW)
    assert morning == ClinicMatch(MatchKind.NOT_SCHEDULED)
    assert [r.url for r in source.requests] == [schedule_url("OPH")]


@pytest.mark.asyncio
async def test_the_picker_lists_the_clinics_that_read_and_says_one_did_not() -> None:
    picker, _ = reader(unreadable(schedule_page("oph"), "蔡紫薰 | 01 診"))
    roster = await picker.list_clinics(
        RosterQuery("ntuh-main", "OPH", DAY_OF_THE_CARD), NOW
    )
    assert roster.available and roster.incomplete
    doctors = {(o.session, o.doctor) for o in roster.clinics}
    assert (AFTERNOON, "總醫師") in doctors
    assert (AFTERNOON, "蔡紫薰") not in doctors
    other_day = await picker.list_clinics(
        RosterQuery("ntuh-main", "OPH", date(2026, 11, 27)), NOW
    )
    assert other_day.available and not other_day.incomplete


@pytest.mark.asyncio
async def test_a_session_whose_cards_do_not_read_is_still_offered() -> None:
    # SYNTHETIC: 11/26's afternoon relabelled an evening, every card unreadable.
    page = schedule_page("oph")
    start, end = afternoon_of_11_26(page)
    block = page[start:end].replace("下午門診", "夜間門診")
    for doc_name in AFTERNOON_OF_11_26:
        block = unreadable(block, doc_name)
    picker, _ = reader(page[:start] + block + page[end:])
    query = RosterQuery("ntuh-main", "OPH", DAY_OF_THE_CARD)
    assert await picker.offered_sessions(query, NOW) == {MORNING, EVENING}
    match = await picker.match_clinic(card_query(EVENING, "01/蔡紫薰/一般眼科"), NOW)
    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="schema_drift")


# A draft whose clinic is not on the clinic schedule, while the doctor is (#392).
# Cards read off the 眼科 page. 11/26: 張逖文 has one card (上午, 03 診) and 蔡紫薰 one
# (下午, 01 診). 11/30: 魏以宣 has a 停診 card (上午, 12 診) and a running one
# (下午, 12 診).
def moved(room: str, session: ClinicSession) -> ClinicMatch:
    return ClinicMatch(MatchKind.MOVED, moved_to=MovedTo(room, session))


@pytest.mark.asyncio
async def test_a_doctor_listed_in_another_room_answers_moved_there() -> None:
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(card_query(MORNING, "05/張逖文/網膜"), NOW)
    assert match == moved("03", MORNING)


@pytest.mark.asyncio
async def test_a_doctor_listed_in_another_session_answers_moved_there() -> None:
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(card_query(MORNING, "01/蔡紫薰/普通門診"), NOW)
    assert match == moved("01", AFTERNOON)


@pytest.mark.asyncio
async def test_a_cancelled_card_of_the_doctor_does_not_count_beside_the_running_one() -> (
    None
):
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(
        MatchQuery("ntuh-main", "OPH", date(2026, 11, 30), MORNING, "05/魏以宣/眼整型"),
        NOW,
    )
    assert match == moved("12", AFTERNOON)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "clinic_code",
    [
        # 侯鈞賀 has two cards that morning, 05 診 and 06 診.
        "03/侯鈞賀/成人斜視與屈調",
        # 王清泓's one card that day is 停診 (下午, 03 診).
        "05/王清泓/青光眼",
        # No card of the day names this doctor, though one name begins like it.
        "05/張逖/網膜",
    ],
    ids=["two_rooms", "only_cancelled", "no_card"],
)
async def test_a_doctor_not_on_exactly_one_running_card_is_not_scheduled(
    clinic_code: str,
) -> None:
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(card_query(MORNING, clinic_code), NOW)
    assert match == ClinicMatch(MatchKind.NOT_SCHEDULED)


@pytest.mark.asyncio
async def test_a_cancelled_clinic_stays_cancelled_though_the_doctor_runs_another() -> (
    None
):
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(
        MatchQuery("ntuh-main", "OPH", date(2026, 11, 30), MORNING, "12/魏以宣/眼整型"),
        NOW,
    )
    assert match == ClinicMatch(MatchKind.CANCELLED)


@pytest.mark.asyncio
async def test_an_evening_draft_on_a_day_with_no_evening_stays_not_offered() -> None:
    # 蔡紫薰 runs one clinic on 11/26, in the afternoon.
    picker, _ = reader(schedule_page("oph"))
    match = await picker.match_clinic(card_query(EVENING, "01/蔡紫薰/普通門診"), NOW)
    assert match == ClinicMatch(MatchKind.SESSION_NOT_OFFERED)


@pytest.mark.asyncio
async def test_a_card_of_the_day_that_does_not_read_leaves_the_doctor_not_moved() -> (
    None
):
    # The unreadable card (蔡紫薰's, 下午, 01 診) could be a second one of 張逖文's,
    # so one card read is not proof of one card listed.
    picker, _ = reader(unreadable(schedule_page("oph"), "蔡紫薰 | 01 診"))
    match = await picker.match_clinic(card_query(MORNING, "05/張逖文/網膜"), NOW)
    assert match == ClinicMatch(MatchKind.NOT_SCHEDULED)


@pytest.mark.asyncio
async def test_start_on_a_captured_cancelled_card_says_cancelled() -> None:
    """The captured 眼科 page marks 劉耀臨's 12/4 afternoon clinic 停診 (#149).
    Fixture/mock evidence over a real capture."""
    database, gate = await gate_with_visit(CaptureSource(schedule_page("oph")))
    repository = await seed_ntuh_at(
        database,
        gate,
        "v",
        date(2026, 12, 4),
        clinic_code="01/劉耀臨/成人斜視與屈調",
        session="afternoon",
    )

    result = await gate.start_visit("v", NOW.isoformat())

    assert result == {"error": "clinic_cancelled_at_start"}
    visit = await repository.get_visit("v")
    assert visit["state"] == "draft"


@pytest.mark.parametrize("dept", sorted(CLINICS_ON_PAGE))
def test_every_clinic_code_the_picker_builds_from_a_capture_reads_back(
    dept: str,
) -> None:
    """A code offered on the list must be one a draft can be saved with (#149).
    內科 has the 診別 `風濕病/關節炎`, so a 診別 may hold a slash."""
    for row in read(dept)[1]:
        key = parse_clinic_key(f"{row.room}/{row.doctor}/{row.clinic_type}")
        assert key is not None, row
        assert (key.room, key.doctor, key.clinic_type) == (
            row.room,
            row.doctor,
            row.clinic_type,
        )
