"""The reader's clinic matching operation (fixture/mock evidence).

Shared code asks the reader whether a stored draft matches the hospital's clinic
schedule and branches only on the answer.
"""

from __future__ import annotations

import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from next_is_you.domain import (
    ClinicMatch,
    ClinicRoster,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    RosterQuery,
)
from ntuh_captures_support import capture
from ntuh_reads import schedule, slot
from ntuh_reader_support import (
    FakeSource,
    SCHEDULE_FIRST_VISIT,
    SCHEDULE_FIXTURE,
    schedule_view,
)

# This module serves NTUH reader values (#205).
pytestmark = pytest.mark.usefixtures("serve_reader_values")

TAIPEI = timezone(timedelta(hours=8))
TODAY_EVE = datetime(2026, 11, 9, 14, 0, tzinfo=TAIPEI)
# When the committed clinic schedules were captured.
CAPTURE_NOW = datetime(2026, 11, 25, 10, 15, tzinfo=TAIPEI)


def query(code: str, session=ClinicSession.MORNING, day=SCHEDULE_FIRST_VISIT):
    return MatchQuery("ntuh-main", "OPH", day, session, code)


@pytest.mark.asyncio
async def test_matches_on_session_room_doctor_and_returns_canonical_code() -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query("03/合成醫師甲/別的診別"), TODAY_EVE
    )
    assert match == ClinicMatch(MatchKind.MATCHED, "03/合成醫師甲/角膜")


@pytest.mark.asyncio
async def test_normalises_room_and_doctor_before_comparing() -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query(" 03 /合成 醫師甲/x"), TODAY_EVE
    )
    assert match.kind is MatchKind.MATCHED


@pytest.mark.asyncio
async def test_the_doctors_other_session_is_not_a_match_but_moved() -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query("03/合成醫師甲/角膜", ClinicSession.AFTERNOON), TODAY_EVE
    )
    assert match == ClinicMatch(
        MatchKind.MOVED, moved_to=MovedTo("03", ClinicSession.MORNING)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["07/合成醫師丙/教學門診"])
async def test_a_cancelled_row_is_cancelled_by_the_hospital(code: str) -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query(code), TODAY_EVE
    )
    assert match.kind is MatchKind.CANCELLED


@pytest.mark.asyncio
async def test_typhoon_cancellation_is_cancelled_too() -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query("06/合成醫師己/x", day=SCHEDULE_FIRST_VISIT + timedelta(days=1)),
        TODAY_EVE,
    )
    assert match.kind is MatchKind.CANCELLED


@pytest.mark.asyncio
async def test_a_date_past_the_schedule_is_not_yet_published_without_a_request() -> (
    None
):
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    match = await schedule_view(source).match_clinic(
        query("03/合成醫師甲/角膜", day=TODAY_EVE.date() + timedelta(days=20)),
        TODAY_EVE,
    )
    assert match.kind is MatchKind.NOT_YET_PUBLISHED
    assert source.requests == []


@pytest.mark.asyncio
async def test_a_source_failure_is_unavailable_with_its_reason() -> None:
    # The schedule page did not read as a schedule.
    unreadable = schedule(status="schema_drift")
    match = await schedule_view(FakeSource(schedule=unreadable)).match_clinic(
        query("03/合成醫師甲/角膜"), TODAY_EVE
    )
    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="schema_drift")


@pytest.mark.asyncio
async def test_an_unparseable_clinic_code_is_unavailable_invalid_data() -> None:
    match = await schedule_view(FakeSource(schedule=SCHEDULE_FIXTURE)).match_clinic(
        query("not-a-clinic-code"), TODAY_EVE
    )
    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="invalid_data")


@pytest.mark.asyncio
async def test_matching_many_drafts_of_one_day_costs_the_hospital_one_request() -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    ntuh = schedule_view(source)
    for code in ("03/合成醫師甲/角膜", "99/陌生醫師/角膜", "07/合成醫師丙/x"):
        await ntuh.match_clinic(query(code), TODAY_EVE)
    assert len(source.requests) == 1


def test_shared_modules_do_not_know_ntuh_clinic_rules() -> None:
    src = Path(__file__).parent.parent / "src" / "next_is_you"
    for name in ("send_gate.py", "scheduler.py"):
        tree = ast.parse((src / name).read_text(encoding="utf-8"))
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module == "next_is_you.ntuh_reader"
            for alias in node.names
        }
        assert imported <= {"WorkersFetcher"}, (name, imported)
        text = (src / name).read_text(encoding="utf-8")
        assert "停診" not in text, name


class _FailsOnce:
    """Fails the first request, then behaves like the wrapped source."""

    def __init__(self, inner: FakeSource) -> None:
        self.inner = inner
        self.failed = False

    async def __call__(self, request):
        if not self.failed:
            self.failed = True
            raise RuntimeError("synthetic transport failure")
        return await self.inner(request)


@pytest.mark.asyncio
async def test_a_failed_schedule_read_is_not_remembered() -> None:
    ntuh = schedule_view(_FailsOnce(FakeSource(schedule=SCHEDULE_FIXTURE)))
    first = await ntuh.match_clinic(query("03/合成醫師甲/角膜"), TODAY_EVE)
    assert first.kind is MatchKind.UNAVAILABLE
    # A later match must read again, not replay the failure.
    second = await ntuh.match_clinic(
        query("03/合成醫師甲/角膜"), TODAY_EVE + timedelta(seconds=1)
    )
    assert second.kind is MatchKind.MATCHED


@pytest.mark.asyncio
async def test_an_unparseable_clinic_code_is_invalid_without_a_request() -> None:
    # Ticket #98 review: a code that cannot name a clinic is a permanent
    # condition, so it is reported as invalid_data and never costs a hospital
    # request (the old Start read first and only then said observation_invalid).
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    match = await schedule_view(source).match_clinic(
        query("not-a-clinic-code"), TODAY_EVE
    )
    assert match == ClinicMatch(MatchKind.UNAVAILABLE, reason="invalid_data")
    assert source.requests == []


# 總醫師, 主治醫師 and 住院醫師 are role titles: the same words on another card may
# be a different person, so such a draft never answers moved (captain,
# 2026-12-08; research/ntuh-chief-resident-role-2026-12-08.md).
ROLE_TITLES = ("總醫師", "主治醫師", "住院醫師")


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ROLE_TITLES)
@pytest.mark.parametrize("mark", ["", "(代)", "（代）", " (代)"])
async def test_a_role_title_listed_elsewhere_that_day_is_not_scheduled(
    title: str, mark: str
) -> None:
    listed = schedule(
        slot(SCHEDULE_FIRST_VISIT, ClinicSession.AFTERNOON, "09", title + mark)
    )
    match = await schedule_view(FakeSource(schedule=listed)).match_clinic(
        query(f"11/{title}{mark}/普通門診"), TODAY_EVE
    )
    assert match == ClinicMatch(MatchKind.NOT_SCHEDULED)


@pytest.mark.asyncio
async def test_a_doctor_whose_name_only_contains_a_title_can_have_moved() -> None:
    listed = schedule(
        slot(SCHEDULE_FIRST_VISIT, ClinicSession.AFTERNOON, "09", "合成總醫師甲")
    )
    match = await schedule_view(FakeSource(schedule=listed)).match_clinic(
        query("11/合成總醫師甲/普通門診"), TODAY_EVE
    )
    assert match == ClinicMatch(
        MatchKind.MOVED, moved_to=MovedTo("09", ClinicSession.AFTERNOON)
    )


@pytest.mark.asyncio
async def test_the_captured_chief_resident_clinic_is_not_moved_to_another_room() -> (
    None
):
    """Replay: on 11/27 眼科 lists 總醫師 only in room 09 that afternoon."""
    source = FakeSource(schedule=capture("schedule_oph_2026-11-25_1015.html"))
    match = await schedule_view(source).match_clinic(
        query("11/總醫師/普通門診", day=date(2026, 11, 27)), CAPTURE_NOW
    )
    assert match == ClinicMatch(MatchKind.NOT_SCHEDULED)


@pytest.mark.asyncio
async def test_a_captured_cancelled_chief_resident_clinic_is_cancelled() -> None:
    """Replay: 神經科 stops 總醫師's room 07 on 12/3 and lists the title elsewhere."""
    source = FakeSource(schedule=capture("schedule_neur_2026-11-25_1015.html"))
    match = await schedule_view(source).match_clinic(
        MatchQuery(
            "ntuh-main",
            "NEUR",
            date(2026, 12, 3),
            ClinicSession.AFTERNOON,
            "07/總醫師/普通門診",
        ),
        CAPTURE_NOW,
    )
    assert match == ClinicMatch(MatchKind.CANCELLED)


@pytest.mark.asyncio
async def test_a_captured_day_with_no_clinic_asks_to_check_the_date() -> None:
    """Replay: 眼科 lists no clinic on Sunday 11/29."""
    source = FakeSource(schedule=capture("schedule_oph_2026-11-25_1015.html"))
    roster = await schedule_view(source).list_clinics(
        RosterQuery("ntuh-main", "OPH", date(2026, 11, 29)), CAPTURE_NOW
    )
    assert roster == ClinicRoster(False, (), "no_clinic_listed")
