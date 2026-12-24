"""A visit's attention reasons, through `VisitRepository` (#394).

Fixture/mock evidence: LocalD1 with every migration applied, no network. Reasons
are read back only through `attention_reasons()`. A reason no code raises yet
(such as `line_monthly_limit`, #137) is written straight into the table.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

import pytest

from local_d1 import LocalStore
from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.refusal_catalog import ReasonClass
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicSession, MatchQuery
from next_is_you.persistence import VisitRepository

NOW = datetime(2026, 11, 25, 2, 0, tzinfo=timezone.utc)


async def a_draft(repository: VisitRepository, visit_id: str = "v1") -> None:
    await repository.create_draft(
        visit_id=visit_id,
        hospital="ntuh-main",
        visit_day=date(2026, 11, 27),
        department_code="OPH",
        clinic_code="11/總醫師/普通門診",
        clinic_session="morning",
        patient_number=42 if visit_id == "v1" else 43,
        now=NOW,
    )


async def a_repository() -> tuple[LocalStore, VisitRepository]:
    store = LocalStore()
    for recipient_id in ("r1", "r2"):
        store.connection.execute(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, created_at)
            VALUES (?, ?, 'Synthetic', '2026-11-25T00:00:00Z',
            '2026-11-25T00:00:00Z', '2026-11-25T00:00:00Z')""",
            (recipient_id, f"line-{recipient_id}"),
        )
    repository = VisitRepository(store)
    await a_draft(repository)
    assert await repository.add_recipient("v1", "r1", NOW)
    return store, repository


def a_stored_reason(
    store: LocalStore,
    code: str,
    detail: str | None = None,
    *,
    visit_id: str = "v1",
    found_at: str = "2026-11-25T02:00:00Z",
) -> None:
    store.connection.execute(
        """INSERT INTO visit_attention_reasons (visit_id, reason, detail, found_at)
        VALUES (?, ?, ?, ?)""",
        (visit_id, code, detail, found_at),
    )


# The setup `a_draft` saved.
SAVED = {
    "hospital": "ntuh-main",
    "visit_day": date(2026, 11, 27),
    "department_code": "OPH",
    "clinic_code": "11/總醫師/普通門診",
    "clinic_session": "morning",
    "patient_number": 42,
}
OTHER_CLINIC = {"clinic_code": "09/總醫師/普通門診"}
# What a recheck of the saved draft asked the hospital about.
READ = MatchQuery(
    hospital="ntuh-main",
    department_code="OPH",
    visit_date=date(2026, 11, 27),
    session=ClinicSession.MORNING,
    clinic_code="11/總醫師/普通門診",
)


async def edit(repository: VisitRepository, recipient_ids=("r1",), **changes) -> bool:
    """Save the draft with `changes`, by default to another room."""
    return await repository.update_draft(
        visit_id="v1",
        recipient_ids=recipient_ids,
        now=NOW,
        **{**SAVED, **(changes or OTHER_CLINIC)},
    )


@pytest.mark.asyncio
async def test_a_visit_with_no_reason_is_not_listed() -> None:
    _, repository = await a_repository()

    assert await repository.attention_reasons() == {}


@pytest.mark.asyncio
async def test_every_visit_s_reasons_are_read_with_their_details() -> None:
    store, repository = await a_repository()
    await a_draft(repository, "v2")
    a_stored_reason(store, "doctor_moved", '{"room":"09","session":"afternoon"}')
    a_stored_reason(store, "clinic_cancelled", visit_id="v2")

    assert await repository.attention_reasons() == {
        "v1": (
            AttentionReason("doctor_moved", {"room": "09", "session": "afternoon"}),
        ),
        "v2": (AttentionReason("clinic_cancelled"),),
    }


@pytest.mark.asyncio
async def test_codes_outside_the_catalog_sort_by_when_found_then_by_code() -> None:
    store, repository = await a_repository()
    a_stored_reason(store, "zz_later", found_at="2026-11-25T03:00:00Z")
    a_stored_reason(store, "bb_same_time", found_at="2026-11-25T01:00:00Z")
    a_stored_reason(store, "aa_same_time", found_at="2026-11-25T01:00:00Z")

    reasons = await repository.attention_reasons()

    assert [reason.code for reason in reasons["v1"]] == [
        "aa_same_time",
        "bb_same_time",
        "zz_later",
    ]


def found_at(store: LocalStore) -> list[str]:
    """When each stored reason was found; no caller reads it back yet."""
    return [
        row["found_at"]
        for row in store.connection.execute(
            "SELECT found_at FROM visit_attention_reasons ORDER BY reason"
        )
    ]


LATER = datetime(2026, 11, 26, 2, 0, tzinfo=timezone.utc)


def moved(room: str) -> AttentionReason:
    return AttentionReason("doctor_moved", {"room": room, "session": "afternoon"})


@pytest.mark.asyncio
async def test_a_second_confirmed_mismatch_replaces_the_first() -> None:
    store, repository = await a_repository()
    a_stored_reason(store, "line_monthly_limit")

    await repository.raise_attention_reason(
        "v1",
        AttentionReason("clinic_cancelled"),
        guard=still_the_draft_of("v1", READ),
        now=NOW,
    )
    await repository.raise_attention_reason(
        "v1", moved("09"), guard=still_the_draft_of("v1", READ), now=LATER
    )

    assert await repository.attention_reasons() == {
        "v1": (moved("09"), AttentionReason("line_monthly_limit"))
    }


@pytest.mark.asyncio
async def test_the_same_answer_again_keeps_when_it_was_found() -> None:
    store, repository = await a_repository()

    await repository.raise_attention_reason(
        "v1", moved("09"), guard=still_the_draft_of("v1", READ), now=NOW
    )
    await repository.raise_attention_reason(
        "v1", moved("09"), guard=still_the_draft_of("v1", READ), now=LATER
    )

    assert found_at(store) == ["2026-11-25T02:00:00Z"]


@pytest.mark.asyncio
async def test_a_new_detail_replaces_the_reason_and_is_found_anew() -> None:
    store, repository = await a_repository()

    await repository.raise_attention_reason(
        "v1", moved("09"), guard=still_the_draft_of("v1", READ), now=NOW
    )
    await repository.raise_attention_reason(
        "v1", moved("11"), guard=still_the_draft_of("v1", READ), now=LATER
    )

    assert await repository.attention_reasons() == {"v1": (moved("11"),)}
    assert found_at(store) == ["2026-11-26T02:00:00Z"]


@pytest.mark.asyncio
async def test_reasons_are_read_in_display_order_whenever_they_were_found() -> None:
    store, repository = await a_repository()
    for code, when in (
        ("doctor_moved", "2026-11-25T01:00:00Z"),
        ("line_monthly_limit", "2026-11-25T00:00:00Z"),
        ("clinic_cancelled", "2026-11-25T02:00:00Z"),
        ("clinic_not_scheduled", "2026-11-25T03:00:00Z"),
    ):
        a_stored_reason(store, code, found_at=when)

    reasons = await repository.attention_reasons()

    assert [reason.code for reason in reasons["v1"]] == [
        "clinic_not_scheduled",
        "clinic_cancelled",
        "doctor_moved",
        "line_monthly_limit",
    ]


@pytest.mark.asyncio
async def test_a_code_outside_the_catalog_cannot_be_raised() -> None:
    _, repository = await a_repository()

    with pytest.raises(ValueError):
        await repository.raise_attention_reason(
            "v1",
            AttentionReason("card_not_found"),
            guard=still_the_draft_of("v1", READ),
            now=NOW,
        )

    assert await repository.attention_reasons() == {}


@pytest.mark.asyncio
async def test_clearing_the_confirmed_mismatch_keeps_other_classes() -> None:
    store, repository = await a_repository()
    await a_draft(repository, "v2")
    a_stored_reason(store, "clinic_cancelled")
    a_stored_reason(store, "line_monthly_limit")
    a_stored_reason(store, "clinic_cancelled", visit_id="v2")

    await repository.clear_attention_reasons("v1", (ReasonClass.CONFIRMED_MISMATCH,))

    assert await repository.attention_reasons() == {
        "v1": (AttentionReason("line_monthly_limit"),),
        "v2": (AttentionReason("clinic_cancelled"),),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"hospital": "another-hospital"},
        {"visit_day": date(2026, 11, 28)},
        {"department_code": "NEUR"},
        OTHER_CLINIC,
        {"clinic_session": "afternoon"},
    ],
    ids=["hospital", "date", "department", "clinic", "session"],
)
async def test_changing_which_clinic_the_visit_is_for_clears_its_reasons(
    change,
) -> None:
    store, repository = await a_repository()
    a_stored_reason(store, "clinic_cancelled")

    assert await edit(repository, **change) is True

    assert await repository.attention_reasons() == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change, recipient_ids",
    [
        (SAVED, ("r1",)),
        (SAVED, ("r1", "r2")),
        ({"patient_number": 43}, ("r1",)),
    ],
    ids=["nothing", "recipients", "patient number"],
)
async def test_saving_the_same_clinic_keeps_the_reasons(change, recipient_ids) -> None:
    """What the hospital said about the clinic is still true (captain, 2026-12-08)."""
    store, repository = await a_repository()
    a_stored_reason(store, "clinic_cancelled")

    assert await edit(repository, recipient_ids, **change) is True

    assert await repository.attention_reasons() == {
        "v1": (AttentionReason("clinic_cancelled"),)
    }


@pytest.mark.asyncio
async def test_a_setup_change_clears_that_visit_s_reasons_about_its_clinic() -> None:
    store, repository = await a_repository()
    await a_draft(repository, "v2")
    a_stored_reason(store, "clinic_cancelled")
    a_stored_reason(store, "line_monthly_limit")
    a_stored_reason(store, "clinic_cancelled", visit_id="v2")

    assert await edit(repository) is True

    # LINE's limit says nothing of the clinic, so it stays (#137).
    assert await repository.attention_reasons() == {
        "v1": (AttentionReason("line_monthly_limit"),),
        "v2": (AttentionReason("clinic_cancelled"),),
    }


@pytest.mark.asyncio
async def test_a_refused_setup_change_clears_nothing() -> None:
    store, repository = await a_repository()
    a_stored_reason(store, "clinic_cancelled")

    assert await edit(repository, recipient_ids=("nobody",)) is False

    assert await repository.attention_reasons() == {
        "v1": (AttentionReason("clinic_cancelled"),)
    }


@pytest.mark.asyncio
async def test_the_setup_change_and_the_clear_are_one_write() -> None:
    """The database refusing the clinic change leaves the reasons as they were."""
    store, repository = await a_repository()
    a_stored_reason(store, "clinic_cancelled")
    store.connection.execute(
        """CREATE TRIGGER refuse_change BEFORE UPDATE ON visits
        BEGIN SELECT RAISE(ABORT, 'refused'); END"""
    )

    with pytest.raises(sqlite3.IntegrityError):
        await edit(repository)

    assert await repository.attention_reasons() == {
        "v1": (AttentionReason("clinic_cancelled"),)
    }


@pytest.mark.asyncio
async def test_an_answer_about_a_clinic_the_draft_no_longer_holds_is_dropped() -> None:
    """The organizer changed the clinic while the recheck was reading the old one."""
    _, repository = await a_repository()
    await repository.raise_attention_reason(
        "v1", moved("09"), guard=still_the_draft_of("v1", READ), now=NOW
    )
    assert await edit(repository) is True

    await repository.raise_attention_reason(
        "v1",
        AttentionReason("clinic_cancelled"),
        guard=still_the_draft_of("v1", READ),
        now=LATER,
    )

    assert await repository.attention_reasons() == {}


@pytest.mark.asyncio
async def test_an_answer_about_a_visit_that_left_draft_is_dropped() -> None:
    store, repository = await a_repository()
    a_stored_reason(store, "doctor_moved", '{"room":"09","session":"afternoon"}')
    store.connection.execute("UPDATE visits SET state = 'active' WHERE id = 'v1'")

    await repository.raise_attention_reason(
        "v1",
        AttentionReason("clinic_cancelled"),
        guard=still_the_draft_of("v1", READ),
        now=LATER,
    )

    assert await repository.attention_reasons() == {"v1": (moved("09"),)}
