"""The recipient lifecycle: a recipient's states and their transitions.

A recipient's state is stored in three columns (`active`, `consented_at`,
`friendship_checked_at`). Every state, and the one condition for "may receive
LINE messages", is defined here; a caller takes a transition or asks `may_receive`
and names no column combination of its own.

- pending invitee: accepted an invitation and may confirm the LINE friendship.
  Not active, no consent.
- recipient: pressed 確認加入 after a friendship check. Active, consented. Only a
  pending invitee can become one.
- withdrawn: a recipient who left. Inactive but still consented, so it can never
  be mistaken for a pending invitee. Kept only while a send to them is in flight.
- organizer recipient: an organizer who signed in. Active and consented without an
  invitation or a confirm step, marked `is_organizer`. A sign-in that LINE
  answers updates the friendship time; one with no answer keeps it (#488). A
  missing time means the record cannot be sent to. Someone who can sign in as an
  organizer is never removed. One removed by an earlier version stays off:
  their LINE ID is in `withdrawn_organizers` and later sign-ins add nothing
  until the captain puts them back (#488).
- erased: the row is gone, for a withdrawn recipient once nothing is in flight
  and for a pending invitee once the sign-in from their invitation has lapsed.

Each transition is one guarded statement that names the state it starts from, so
the database refuses a recipient in the wrong state in the same statement that
would change them. Withdrawal and erasure are one batch, so nothing lands between
them. Whoever withdraws or erases does it inside the send gate's guarded write on
the send record, because a send may be in flight (ADR 0007). Invitation, friendship
and opt-in run outside the gate.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from typing import Sequence

from next_is_you.auth import SESSION_TTL_SECONDS
from next_is_you.storage import SqlStore, Statement, iso_utc

# A pending invitee can press 確認加入 only while the sign-in from that invitation
# lasts, so the row is erased once that sign-in has lapsed (#134).
PENDING_INVITEE_LIMIT = timedelta(seconds=SESSION_TTL_SECONDS)


def may_receive(alias: str = "recipients") -> str:
    """The SQL condition for a recipient who may receive LINE messages."""
    return (
        f"{alias}.active = 1 AND {alias}.consented_at IS NOT NULL "
        f"AND {alias}.friendship_checked_at IS NOT NULL"
    )


class FriendshipCheck(StrEnum):
    """What the latest sign-in heard from LINE about the friendship."""

    FRIEND = "friend"
    NOT_FRIEND = "not_friend"
    # The check failed, timed out or said nothing.
    UNKNOWN = "unknown"


class OwnRecordProblem(StrEnum):
    """What an organizer is told about their own record (#488)."""

    # Messages still arrive, on an earlier verified friendship.
    CHECK_FAILED = "check_failed"
    NOT_FRIEND = "not_friend"
    NEVER_VERIFIED = "never_verified"
    WITHDRAWN = "withdrawn"


# The states a transition starts from.
_PENDING_INVITEE = "active = 0 AND consented_at IS NULL"
_WITHDRAWN = "active = 0 AND consented_at IS NOT NULL"
_PENDING_INVITEE_ROW = "recipients.active = 0 AND recipients.consented_at IS NULL"


class RecipientLifecycle:
    def __init__(self, store: SqlStore) -> None:
        self._store = store

    async def accept_invitation(
        self,
        *,
        token_hash: str,
        line_subject: str,
        now: datetime,
        friendship_checked_at: datetime,
    ) -> bool:
        """Consume an invitation once and make the person a pending invitee.

        Someone still pending from an earlier invitation takes the new one: their
        row gets the new label and a fresh start, so an organizer is never
        blocked from inviting them again (#134). A recipient, or a withdrawal not
        yet erased, still refuses the invitation.
        """
        iso_utc(now)  # Reject naive timestamps before issuing a one-time transition.
        consumed_at = (
            (
                now.astimezone(timezone.utc)
                + timedelta(microseconds=secrets.randbelow(1_000_000))
            )
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )
        recipient_id = secrets.token_urlsafe(18)
        changes = await self._store.batch(
            (
                Statement(
                    f"""UPDATE invitations SET used_at = ? WHERE token_hash = ?
                    AND used_at IS NULL AND expires_at > ?
                    AND NOT EXISTS (
                        SELECT 1 FROM recipients WHERE line_subject = ?
                        AND NOT ({_PENDING_INVITEE})
                    )""",
                    (consumed_at, token_hash, iso_utc(now), line_subject),
                ),
                Statement(
                    f"""INSERT INTO recipients (
                        id, line_subject, display_name, consented_at,
                        friendship_checked_at, active, created_at
                    ) SELECT ?, ?, member_label, NULL, ?, 0, ? FROM invitations
                    WHERE token_hash = ? AND used_at = ?
                    ON CONFLICT (line_subject) DO UPDATE SET
                        display_name = excluded.display_name,
                        friendship_checked_at = excluded.friendship_checked_at,
                        created_at = excluded.created_at
                    WHERE {_PENDING_INVITEE_ROW}""",
                    (
                        recipient_id,
                        line_subject,
                        iso_utc(friendship_checked_at),
                        iso_utc(now),
                        token_hash,
                        consumed_at,
                    ),
                ),
            )
        )
        return changes == [1, 1]

    async def confirm_friendship(
        self, line_subject: str, checked_at: datetime, is_friend: bool
    ) -> bool:
        """Record a friendship check for a pending invitee; true when it passed."""
        changed = await self._store.execute(
            Statement(
                f"""UPDATE recipients SET friendship_checked_at = ?
                WHERE line_subject = ? AND {_PENDING_INVITEE}""",
                (iso_utc(checked_at) if is_friend else None, line_subject),
            )
        )
        return changed == 1 and is_friend

    async def opt_in(self, line_subject: str, now: datetime) -> bool:
        """A pending invitee with a confirmed friendship becomes a recipient.

        A withdrawn recipient is not a pending invitee, so an opt-in can never
        move them back.
        """
        changed = await self._store.execute(
            Statement(
                f"""UPDATE recipients SET active = 1, consented_at = ?
                WHERE line_subject = ? AND {_PENDING_INVITEE}
                AND friendship_checked_at IS NOT NULL""",
                (iso_utc(now), line_subject),
            )
        )
        return changed == 1

    async def organizer_signed_in(
        self,
        line_subject: str,
        now: datetime,
        check: FriendshipCheck,
    ) -> None:
        """An organizer's sign-in creates or updates their recipient record.

        Signing in counts as agreeing. A friend gets `now` as their friendship
        time, "not a friend" clears it, and a check with no answer keeps what
        was there. An organizer in `withdrawn_organizers` stays off until the
        captain puts them back. A withdrawn row still waiting to be erased is left alone, so
        it is never revived with its old visits: a later sign-in adds a new one.
        Someone still pending from an invitation becomes the organizer's record.
        """
        await self._store.execute(
            Statement(
                """INSERT INTO recipients (
                    id, line_subject, display_name, consented_at,
                    friendship_checked_at, active, created_at, is_organizer,
                    friendship_last_check
                ) SELECT ?, ?, '', ?, ?, 1, ?, 1, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM withdrawn_organizers WHERE line_subject = ?
                )
                ON CONFLICT (line_subject) DO UPDATE SET
                    friendship_checked_at = CASE
                        WHEN excluded.friendship_last_check = 'unknown'
                        THEN recipients.friendship_checked_at
                        ELSE excluded.friendship_checked_at
                    END,
                    friendship_last_check = excluded.friendship_last_check,
                    consented_at = COALESCE(recipients.consented_at, excluded.consented_at),
                    active = 1,
                    is_organizer = 1
                WHERE recipients.active = 1 OR recipients.consented_at IS NULL""",
                (
                    secrets.token_urlsafe(18),
                    line_subject,
                    iso_utc(now),
                    iso_utc(now) if check is FriendshipCheck.FRIEND else None,
                    iso_utc(now),
                    check.value,
                    line_subject,
                ),
            )
        )

    async def own_record_problem(self, line_subject: str) -> OwnRecordProblem | None:
        """Why an organizer's own record needs their attention, or None."""
        if line_subject in await self.withdrawn_organizers():
            return OwnRecordProblem.WITHDRAWN
        rows = await self._store.fetch_all(
            Statement(
                f"""SELECT ({may_receive()}) AS reachable, friendship_last_check
                FROM recipients WHERE line_subject = ? AND active = 1""",
                (line_subject,),
            )
        )
        if not rows:
            return OwnRecordProblem.NEVER_VERIFIED
        check = rows[0]["friendship_last_check"]
        if rows[0]["reachable"]:
            if check == FriendshipCheck.UNKNOWN:
                return OwnRecordProblem.CHECK_FAILED
            return None
        if check == FriendshipCheck.NOT_FRIEND:
            return OwnRecordProblem.NOT_FRIEND
        return OwnRecordProblem.NEVER_VERIFIED

    async def withdrawn_organizers(self) -> list[str]:
        """The LINE IDs of organizers taken off the list."""
        rows = await self._store.fetch_all(
            Statement(
                "SELECT line_subject FROM withdrawn_organizers ORDER BY line_subject"
            )
        )
        return [str(row["line_subject"]) for row in rows]

    async def put_back_organizer(self, line_subject: str) -> None:
        """Let the organizer's next sign-in add them again.

        The send record does not cover this table, so no gate write is needed.
        """
        await self._store.execute(
            Statement(
                "DELETE FROM withdrawn_organizers WHERE line_subject = ?",
                (line_subject,),
            )
        )

    async def listed_line_subject(self, recipient_id: str) -> str | None:
        """The LINE ID of the person on the list under this id, if anyone."""
        rows = await self._store.fetch_all(
            Statement(
                "SELECT line_subject FROM recipients WHERE id = ? AND active = 1",
                (recipient_id,),
            )
        )
        return str(rows[0]["line_subject"]) if rows else None

    async def withdraw(self, recipient_id: str, also: Sequence[Statement] = ()) -> bool:
        """A recipient leaves, and is erased in the same batch unless a send is
        in flight. Nothing of them is kept.

        `also` is what has to happen together with it, such as ending the visits
        that nobody could hear from any more.
        """
        changes = await self._store.batch(
            (
                Statement(
                    "UPDATE recipients SET active = 0 WHERE id = ? AND active = 1",
                    (recipient_id,),
                ),
                *also,
                self._erase_settled_withdrawals(),
            )
        )
        return changes[0] == 1

    async def erase_settled_withdrawals(self) -> int:
        """Withdrawn recipients, once no send to them is in flight."""
        return await self._store.execute(self._erase_settled_withdrawals())

    @staticmethod
    def _erase_settled_withdrawals() -> Statement:
        return Statement(
            f"""DELETE FROM recipients
            WHERE {_WITHDRAWN} AND NOT EXISTS (
                SELECT 1 FROM outbound_events
                WHERE recipient_id = recipients.id AND outcome = 'in_flight'
            )"""
        )

    async def erase_lapsed_pending_invitees(self, now: datetime) -> int:
        """Pending invitees whose sign-in lapsed before they pressed 確認加入.

        A pending invitee has never been selected for a visit or sent anything,
        so nothing else waits on the row.
        """
        return await self._store.execute(
            Statement(
                f"""DELETE FROM recipients
                WHERE {_PENDING_INVITEE} AND created_at <= ?""",
                (iso_utc(now - PENDING_INVITEE_LIMIT),),
            )
        )
