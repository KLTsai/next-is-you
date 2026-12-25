"""The recipient lifecycle: each transition, and that a write from the wrong state writes nothing (#239)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from local_d1 import LocalStore
from next_is_you.identity import IdentityRepository, hash_invitation
from next_is_you.recipient_lifecycle import (
    PENDING_INVITEE_LIMIT,
    FriendshipCheck,
    OwnRecordProblem,
    may_receive,
)

T0 = datetime(2026, 9, 27, 9, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 9, 27, 9, 5, tzinfo=timezone.utc)
SUBJECT = "line-recipient"


async def _invite(identity: IdentityRepository) -> str:
    invitation = await identity.create_invitation("line-organizer", "媽媽", T0)
    return hash_invitation(invitation.token)


async def _pending(identity: IdentityRepository) -> None:
    assert await identity.recipients.accept_invitation(
        token_hash=await _invite(identity),
        line_subject=SUBJECT,
        now=T0,
        friendship_checked_at=T0,
    )


async def _recipient(identity: IdentityRepository) -> str:
    await _pending(identity)
    assert await identity.recipients.opt_in(SUBJECT, T1)
    recipient_id = await identity.recipient_id(SUBJECT)
    assert recipient_id
    return recipient_id


@pytest.mark.asyncio
async def test_accepting_an_invitation_makes_a_pending_invitee_who_may_not_receive() -> (
    None
):
    identity = IdentityRepository(LocalStore())
    await _pending(identity)

    assert await identity.recipient_is_pending(SUBJECT)
    assert not await identity.recipient_is_active(SUBJECT)
    assert await identity.recipient_display_name(SUBJECT) == "媽媽"


@pytest.mark.asyncio
async def test_a_recipient_or_withdrawal_refuses_a_new_invitation_but_a_pending_invitee_takes_it() -> (
    None
):
    identity = IdentityRepository(LocalStore())
    await _pending(identity)
    second = await identity.create_invitation("line-organizer", "外婆", T1)
    assert await identity.recipients.accept_invitation(
        token_hash=hash_invitation(second.token),
        line_subject=SUBJECT,
        now=T1,
        friendship_checked_at=T1,
    )
    assert await identity.recipient_display_name(SUBJECT) == "外婆"

    assert await identity.recipients.opt_in(SUBJECT, T1)
    third = await identity.create_invitation("line-organizer", "阿姨", T1)
    assert not await identity.recipients.accept_invitation(
        token_hash=hash_invitation(third.token),
        line_subject=SUBJECT,
        now=T1,
        friendship_checked_at=T1,
    )
    assert await identity.recipient_display_name(SUBJECT) == "外婆"
    assert await identity.invitation_is_valid(third.token, T1)


@pytest.mark.asyncio
async def test_a_lost_friendship_stops_a_pending_invitee_from_opting_in() -> None:
    identity = IdentityRepository(LocalStore())
    await _pending(identity)

    assert not await identity.recipients.confirm_friendship(SUBJECT, T1, False)
    assert not await identity.recipients.opt_in(SUBJECT, T1)
    assert await identity.recipients.confirm_friendship(SUBJECT, T1, True)
    assert await identity.recipients.opt_in(SUBJECT, T1)
    assert await identity.recipient_is_active(SUBJECT)


@pytest.mark.asyncio
async def test_opting_in_twice_changes_nothing_the_second_time() -> None:
    identity = IdentityRepository(LocalStore())
    await _recipient(identity)

    assert not await identity.recipients.opt_in(
        SUBJECT, datetime(2026, 9, 28, tzinfo=timezone.utc)
    )


@pytest.mark.asyncio
async def test_friendship_confirmation_from_the_wrong_state_writes_nothing() -> None:
    identity = IdentityRepository(LocalStore())
    assert not await identity.recipients.confirm_friendship("nobody", T1, True)
    await _recipient(identity)

    assert not await identity.recipients.confirm_friendship(SUBJECT, T1, False)
    assert await identity.recipient_is_active(SUBJECT)


@pytest.mark.asyncio
async def test_withdrawing_erases_the_recipient_and_a_second_withdrawal_does_nothing() -> (
    None
):
    identity = IdentityRepository(LocalStore())
    recipient_id = await _recipient(identity)

    assert await identity.recipients.withdraw(recipient_id)
    assert await identity.recipient_id(SUBJECT) is None
    assert not await identity.recipients.withdraw(recipient_id)


@pytest.mark.asyncio
async def test_a_pending_invitee_cannot_be_withdrawn_and_is_erased_after_the_limit() -> (
    None
):
    identity = IdentityRepository(LocalStore())
    await _pending(identity)
    pending_id = await identity.recipient_id(SUBJECT)
    assert pending_id

    assert not await identity.recipients.withdraw(pending_id)
    assert await identity.recipients.erase_lapsed_pending_invitees(T0) == 0
    assert await identity.recipient_is_pending(SUBJECT)
    assert (
        await identity.recipients.erase_lapsed_pending_invitees(
            T0 + PENDING_INVITEE_LIMIT
        )
        == 1
    )
    assert await identity.recipient_id(SUBJECT) is None


@pytest.mark.asyncio
async def test_a_recipient_is_never_erased_as_a_lapsed_pending_invitee() -> None:
    identity = IdentityRepository(LocalStore())
    await _recipient(identity)

    assert (
        await identity.recipients.erase_lapsed_pending_invitees(
            T1 + PENDING_INVITEE_LIMIT * 10
        )
        == 0
    )
    assert await identity.recipient_is_active(SUBJECT)


def test_may_receive_names_the_three_columns_once_for_any_table_alias() -> None:
    assert may_receive("r") == (
        "r.active = 1 AND r.consented_at IS NOT NULL "
        "AND r.friendship_checked_at IS NOT NULL"
    )


@pytest.mark.asyncio
async def test_a_withdrawn_recipient_cannot_opt_back_in_and_is_erased_by_the_next_sweep() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    recipient_id = await _recipient(identity)
    # A withdrawal whose erase was held back by a send in flight.
    store.connection.execute("UPDATE recipients SET active = 0")

    assert not await identity.recipients.opt_in(SUBJECT, T1)
    assert not await identity.recipient_is_active(SUBJECT)
    assert await identity.recipient_id(SUBJECT) == recipient_id
    assert (
        await identity.recipients.erase_lapsed_pending_invitees(
            T1 + PENDING_INVITEE_LIMIT
        )
        == 0
    )
    assert await identity.recipients.erase_settled_withdrawals() == 1
    assert await identity.recipient_id(SUBJECT) is None


@pytest.mark.asyncio
async def test_erasing_settled_withdrawals_leaves_pending_invitees_and_recipients() -> (
    None
):
    identity = IdentityRepository(LocalStore())
    await _pending(identity)

    assert await identity.recipients.erase_settled_withdrawals() == 0
    assert await identity.recipient_is_pending(SUBJECT)
    await identity.recipients.opt_in(SUBJECT, T1)
    assert await identity.recipients.erase_settled_withdrawals() == 0
    assert await identity.recipient_is_active(SUBJECT)


ORGANIZER = "line-organizer"


def _organizer_row(store: LocalStore, subject: str = ORGANIZER):
    return store.connection.execute(
        "SELECT * FROM recipients WHERE line_subject = ?", (subject,)
    ).fetchone()


@pytest.mark.asyncio
async def test_an_organizer_first_sign_in_creates_an_agreed_recipient_with_the_friendship_result() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(ORGANIZER, T0, FriendshipCheck.FRIEND)

    row = _organizer_row(store)
    assert row["active"] == 1
    assert row["is_organizer"] == 1
    assert row["consented_at"] is not None
    assert row["friendship_checked_at"] is not None
    assert row["display_name"] == ""
    assert await identity.recipient_is_active(ORGANIZER)


@pytest.mark.asyncio
async def test_a_later_organizer_sign_in_updates_the_friendship_result() -> None:
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(ORGANIZER, T0, FriendshipCheck.FRIEND)
    first_id = _organizer_row(store)["id"]

    await identity.recipients.organizer_signed_in(
        ORGANIZER, T1, FriendshipCheck.NOT_FRIEND
    )
    row = _organizer_row(store)
    assert row["id"] == first_id
    assert row["friendship_checked_at"] is None
    assert not await identity.recipient_is_active(ORGANIZER)

    await identity.recipients.organizer_signed_in(ORGANIZER, T1, FriendshipCheck.FRIEND)
    assert await identity.recipient_is_active(ORGANIZER)


@pytest.mark.asyncio
async def test_an_organizer_who_is_not_a_friend_gets_a_record_that_cannot_be_sent_to() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(
        ORGANIZER, T0, FriendshipCheck.NOT_FRIEND
    )

    row = _organizer_row(store)
    assert row["is_organizer"] == 1
    assert row["friendship_checked_at"] is None
    assert not await identity.recipient_is_active(ORGANIZER)


@pytest.mark.asyncio
async def test_an_organizer_who_withdrew_stays_withdrawn_after_later_sign_ins() -> None:
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(ORGANIZER, T0, FriendshipCheck.FRIEND)
    assert await identity.recipients.withdraw(_organizer_row(store)["id"])
    assert _organizer_row(store) is None

    await identity.recipients.organizer_signed_in(ORGANIZER, T1, FriendshipCheck.FRIEND)

    assert _organizer_row(store) is None
    assert not await identity.recipient_is_active(ORGANIZER)


@pytest.mark.asyncio
async def test_an_organizer_withdrawal_with_a_send_in_flight_is_not_undone_by_sign_in() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(ORGANIZER, T0, FriendshipCheck.FRIEND)
    recipient_id = _organizer_row(store)["id"]
    store.connection.execute("PRAGMA foreign_keys = OFF")
    store.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind,"
        " retry_key, payload_json, outcome, created_at)"
        " VALUES ('e1', 'v1', ?, 'getting_close', 'k1', '{}', 'in_flight',"
        " '2026-09-27T09:00:00Z')",
        (recipient_id,),
    )
    assert await identity.recipients.withdraw(recipient_id)

    await identity.recipients.organizer_signed_in(ORGANIZER, T1, FriendshipCheck.FRIEND)

    row = _organizer_row(store)
    assert row["active"] == 0
    assert not await identity.recipient_is_active(ORGANIZER)


@pytest.mark.asyncio
async def test_an_organizer_put_back_while_a_send_is_in_flight_gets_a_new_record_later() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    await identity.recipients.organizer_signed_in(ORGANIZER, T0, FriendshipCheck.FRIEND)
    recipient_id = _organizer_row(store)["id"]
    store.connection.execute("PRAGMA foreign_keys = OFF")
    store.connection.execute(
        "INSERT INTO outbound_events (id, visit_id, recipient_id, event_kind,"
        " retry_key, payload_json, outcome, created_at)"
        " VALUES ('e1', 'v1', ?, 'getting_close', 'k1', '{}', 'in_flight',"
        " '2026-09-27T09:00:00Z')",
        (recipient_id,),
    )
    assert await identity.recipients.withdraw(recipient_id)
    await identity.recipients.put_back_organizer(ORGANIZER)

    # The old row, and its visits, is not revived while it waits to be erased.
    await identity.recipients.organizer_signed_in(
        ORGANIZER, T1, FriendshipCheck.UNKNOWN
    )
    assert not await identity.recipient_is_active(ORGANIZER)
    assert (
        await identity.recipients.own_record_problem(ORGANIZER)
        is OwnRecordProblem.NEVER_VERIFIED
    )

    store.connection.execute("UPDATE outbound_events SET outcome = 'accepted'")
    await identity.recipients.erase_settled_withdrawals()
    await identity.recipients.organizer_signed_in(ORGANIZER, T1, FriendshipCheck.FRIEND)

    assert await identity.recipient_is_active(ORGANIZER)
    assert _organizer_row(store)["id"] != recipient_id


@pytest.mark.asyncio
async def test_withdrawing_a_family_member_keeps_no_trace_of_their_line_id() -> None:
    store = LocalStore()
    identity = IdentityRepository(store)
    recipient_id = await _recipient(identity)
    assert await identity.recipients.withdraw(recipient_id)

    assert (
        store.connection.execute("SELECT * FROM withdrawn_organizers").fetchall() == []
    )


@pytest.mark.asyncio
async def test_an_organizer_pending_from_an_invitation_becomes_the_organizer_recipient() -> (
    None
):
    store = LocalStore()
    identity = IdentityRepository(store)
    assert await identity.recipients.accept_invitation(
        token_hash=await _invite(identity),
        line_subject=ORGANIZER,
        now=T0,
        friendship_checked_at=T0,
    )
    await identity.recipients.organizer_signed_in(ORGANIZER, T1, FriendshipCheck.FRIEND)

    row = _organizer_row(store)
    assert row["is_organizer"] == 1
    assert row["active"] == 1
    assert row["consented_at"] is not None
