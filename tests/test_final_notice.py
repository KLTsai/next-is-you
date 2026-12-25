"""The final organizer notice and the month's LINE messages (#528).

Fixture/mock evidence: the send gate's ticks on a settable clock over the real
migrations, with the local-test LINE sender. Nothing here is evidence about how
LINE behaves.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from next_is_you.organizer_notice import notice_text
from next_is_you.refusal_catalog import ReasonClass
from next_is_you.reminder_decision import FINAL_NOTICE
from organizer_notice_support import (
    NOON,
    ORGANIZER,
    SECOND,
    MOVED,
    Household,
    at,
    card,
    queue_without_sending,
    stored,
    width,
)

# The visit day is Friday 11/27; its eve is 11/26.


async def told(home: Household, *, session: str = "morning") -> None:
    """A reachable organizer and a draft."""
    await home.sign_in()
    await home.draft(session=session)


async def headings(home: Household) -> list[str]:
    return [text.splitlines()[0][0] for _, text in await home.requests()]


@pytest.mark.asyncio
async def test_an_unresolved_reason_gets_its_final_notice_at_2000_on_the_eve() -> None:
    home = Household()
    await told(home)
    await home.find(NOON)
    await home.tick(NOON)

    await home.tick(at(26, 19, 59))
    assert await headings(home) == ["🩺"]
    await home.tick(at(26, 20))
    await home.tick(at(26, 20, 5))
    await home.tick(at(27, 8))

    first, final = await home.requests()
    assert final == (
        ORGANIZER,
        "⏳ 還沒處理｜11/27（五）\n"
        "台大眼科・上午 07診・35 號\n"
        "院方公告此診停診，\n"
        "請改約其他日期。\n"
        "https://family.example/",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("session", "found", "final"),
    [
        ("morning", at(26, 20, 30), (8, 0)),
        ("afternoon", at(26, 20, 30), (12, 30)),
        ("evening", at(26, 20, 30), (17, 0)),
        # Found on the visit day, so held to 07:30.
        ("afternoon", at(27, 0, 30), (12, 30)),
        ("evening", at(27, 0, 30), (17, 0)),
    ],
)
async def test_a_reason_first_told_after_2000_on_the_eve_has_the_60_minute_time(
    session: str, found, final: tuple[int, int]
) -> None:
    home = Household()
    await told(home, session=session)
    await home.find(found, "clinic_to_be_chosen")
    await home.tick(found)
    await home.tick(at(27, 7, 30))

    await home.tick(at(27, *final) - timedelta(minutes=1))
    assert await headings(home) == ["🩺"]
    await home.tick(at(27, *final))

    assert await headings(home) == ["🩺", "⏳"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        (at(26, 18), ["🩺", "⏳"]),
        # Less than 2 hours before 20:00: no final, then or the next morning.
        (at(26, 18, 1), ["🩺"]),
        (at(26, 19, 59), ["🩺"]),
        # Exactly 20:00 is no longer ahead: the 60-minute time, 12:30.
        (at(26, 20), ["🩺", "⏳"]),
        # Less than 2 hours before 12:30.
        (at(27, 10, 31), ["🩺"]),
    ],
)
async def test_a_first_notice_less_than_2_hours_before_the_final_time_means_no_final(
    sent, expected: list[str]
) -> None:
    home = Household()
    await told(home, session="afternoon")
    await home.find(sent)
    await home.tick(sent)

    for when in (at(26, 20), at(26, 20, 5), at(27, 12, 30), at(27, 13)):
        if when > sent:
            await home.tick(when)

    assert await headings(home) == expected


@pytest.mark.asyncio
async def test_a_first_notice_held_to_0730_leaves_no_final_at_0800() -> None:
    home = Household()
    await told(home)
    await home.find(at(26, 23), "clinic_to_be_chosen")
    await home.tick(at(26, 23))

    for when in (at(27, 7, 30), at(27, 8), at(27, 8, 30)):
        await home.tick(when)

    assert await headings(home) == ["🩺"]


async def quota(home: Household, value: int | str, used: int = 0) -> None:
    """LINE's answer: a monthly quota and its consumption, "none" or "failed"."""
    assert await home.gate.set_test_line_quota(value, used)


async def quota_reads(home: Household) -> list[str]:
    return await home.gate.ctx.storage.get("test_line_quota_reads") or []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("value", "used", "enough"),
    [(200, 170, True), (200, 171, False), (500, 171, True), ("none", 0, True)],
)
async def test_what_is_left_is_the_quota_minus_the_consumption(
    value: int | str, used: int, enough: bool
) -> None:
    home = Household()
    await told(home)
    await home.find(NOON)
    await quota(home, value, used)

    await home.tick(NOON)

    assert await headings(home) == (["🩺"] if enough else [])


@pytest.mark.asyncio
@pytest.mark.parametrize(("value", "used"), [(200, 171), ("failed", 0)])
async def test_short_of_messages_the_reason_is_on_the_page_and_the_final_still_goes(
    value: int | str, used: int
) -> None:
    home = Household()
    await told(home)
    await quota(home, value, used)
    await home.find(NOON)

    await home.tick(NOON)
    assert await home.requests() == []
    assert [reason["code"] for reason in (await card(home))["attention_reasons"]] == [
        "clinic_cancelled"
    ]
    await home.tick(at(26, 20))
    await home.tick(at(26, 20, 5))

    assert await headings(home) == ["⏳"]


@pytest.mark.asyncio
async def test_with_nothing_left_not_even_the_final_notice_is_created() -> None:
    home = Household()
    await told(home)
    await quota(home, 200, 200)
    await home.find(NOON)

    await home.tick(NOON)
    await home.tick(at(26, 20))

    assert await home.requests() == []
    assert await stored(home) == []


@pytest.mark.asyncio
async def test_no_first_notice_follows_a_final_notice() -> None:
    home = Household()
    await told(home)
    await quota(home, "failed")
    await home.find(NOON)
    await home.tick(at(26, 20))

    await quota(home, "none")
    await home.tick(at(26, 20, 5))

    assert await headings(home) == ["⏳"]


@pytest.mark.asyncio
async def test_the_quota_is_read_once_a_tick_and_only_to_create_a_notice() -> None:
    home = Household(ORGANIZER, SECOND)
    await home.sign_in(ORGANIZER)
    await home.sign_in(SECOND)
    await home.draft("v1")
    await home.draft("v2", patient_number=36)
    await quota(home, 200, 0)

    await home.tick(NOON)
    assert await quota_reads(home) == []
    await home.find(NOON, visit_id="v1")
    await home.find(NOON, visit_id="v2")
    await home.tick(NOON + timedelta(minutes=5))
    await home.tick(NOON + timedelta(minutes=10))

    assert len(await stored(home)) == 4
    assert await quota_reads(home) == [
        "https://api.line.me/v2/bot/message/quota",
        "https://api.line.me/v2/bot/message/quota/consumption",
    ]


@pytest.mark.asyncio
async def test_a_final_notice_overdue_in_quiet_hours_goes_without_a_first_one() -> None:
    """No tick reads the quota and creates nothing (#528)."""
    home = Household()
    await told(home)
    await quota(home, 200)
    assert await home.gate.hold_for_reconciliation()
    await home.find(NOON)
    await home.tick(at(26, 20))
    assert await home.gate.resume_after_reconciliation(True)

    await home.tick(at(26, 22, 30))
    await home.tick(at(26, 22, 35))
    await home.tick(at(27, 7, 30))

    assert await headings(home) == ["⏳"]
    assert await quota_reads(home) == [
        "https://api.line.me/v2/bot/message/quota",
        "https://api.line.me/v2/bot/message/quota/consumption",
    ]


async def clear(home: Household) -> None:
    await home.visits.clear_attention_reasons(
        "v1", (ReasonClass.CONFIRMED_MISMATCH, ReasonClass.DRAFT_ONLY)
    )


@pytest.mark.asyncio
async def test_a_resolved_reason_gets_no_final_notice() -> None:
    home = Household()
    await told(home)
    await home.find(NOON)
    await home.tick(NOON)
    await clear(home)

    await home.tick(at(26, 20))

    assert await headings(home) == ["🩺"]


@pytest.mark.asyncio
async def test_a_reason_that_comes_back_gets_its_final_notice_and_never_a_third() -> (
    None
):
    home = Household()
    await told(home)
    await home.find(NOON)
    await home.tick(NOON)
    await clear(home)
    await home.tick(NOON + timedelta(minutes=5))
    await home.find(NOON + timedelta(minutes=10))
    await home.tick(at(26, 20))
    await clear(home)
    await home.find(at(27, 7))

    await home.tick(at(27, 7, 30))
    await home.tick(at(27, 8))

    assert await headings(home) == ["🩺", "⏳"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("resumed", "expected"),
    [
        # Quiet hours do not move a final notice.
        (at(26, 22, 30), ["🩺", "⏳"]),
        (at(27, 8, 59), ["🩺", "⏳"]),
        # The session has started: there is nothing left to act on.
        (at(27, 9), ["🩺"]),
    ],
)
async def test_a_final_notice_due_during_an_interruption_waits_for_resume(
    resumed, expected: list[str]
) -> None:
    home = Household()
    await told(home)
    await home.find(NOON)
    await home.tick(NOON)
    assert await home.gate.hold_for_reconciliation()

    await home.tick(at(26, 20))
    assert len(await stored(home)) == 1

    assert await home.gate.resume_after_reconciliation(True)
    await home.tick(resumed)

    assert await headings(home) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("when", "expected"),
    [(at(27, 8, 59), ["🩺", "⏳"]), (at(27, 9), ["🩺"])],
)
async def test_a_stored_final_notice_is_not_requested_once_the_session_started(
    when, expected: list[str]
) -> None:
    home = Household()
    await told(home)
    await home.find(NOON)
    await home.tick(NOON)
    await queue_without_sending(home, at(27, 8))

    await home.tick(when)

    assert await headings(home) == expected


@pytest.mark.asyncio
async def test_final_notices_go_ahead_of_waiting_first_notices() -> None:
    """A tick requests three notices; the final ones have a deadline."""
    home = Household()
    await home.sign_in()
    for number in range(1, 7):
        await home.draft(f"v{number}", patient_number=number)
    for number in range(1, 4):
        await home.find(NOON, visit_id=f"v{number}")
    await home.tick(NOON)
    for number in range(4, 7):
        await home.find(at(26, 19), visit_id=f"v{number}")
    await queue_without_sending(home, at(26, 19))

    await home.tick(at(26, 20))

    assert await headings(home) == ["🩺"] * 3 + ["⏳"] * 3


@pytest.mark.parametrize(
    ("code", "detail", "reason_lines"),
    [
        (
            "clinic_not_scheduled",
            None,
            ["院方門診表上，", "這天沒有這位醫師的此診"],
        ),
        ("clinic_cancelled", None, ["院方公告此診停診，", "請改約其他日期。"]),
        ("doctor_moved", MOVED, ["這位醫師這天改到午診 09 診"]),
        ("clinic_to_be_chosen", None, ["門診表已公布，", "請選擇醫師"]),
    ],
)
def test_the_final_notice_is_the_first_notices_format_under_its_own_heading(
    code: str, detail: dict | None, reason_lines: list[str]
) -> None:
    visit = {
        "hospital": "ntuh-main",
        "visit_date": "2026-11-28",
        "department_code": "OPH",
        "clinic_code": "07/合成醫師甲/一般",
        "clinic_session": "morning",
        "patient_number": 135,
    }

    text = notice_text(code, detail, visit, "https://family.example/", FINAL_NOTICE)

    assert text.splitlines() == [
        "⏳ 還沒處理｜11/28（六）",
        "台大眼科・上午 07診",
        "135 號",
        *reason_lines,
        "https://family.example/",
    ]
    assert all(width(line) <= 13 for line in text.splitlines()[:-1])
