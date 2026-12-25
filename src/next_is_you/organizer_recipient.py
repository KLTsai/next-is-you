"""The organizer's own recipient record, made at sign-in (#257).

Every organizer is also a recipient. Signing in as one records whether they are
a friend of the environment's official account, and never refuses the sign-in:
a record whose friendship is missing simply cannot be sent to. A check with no
answer keeps the last verified friendship (#488).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

from next_is_you.line_messaging import LineFriendshipClient
from next_is_you.recipient_lifecycle import FriendshipCheck, RecipientLifecycle
from next_is_you.storage import iso_utc


def organizer_key(line_subject: str, secret: str) -> str:
    """Names an organizer to the page, which is never given a LINE ID."""
    message = f"organizer:{line_subject}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()[:32]


async def withdrawn_organizer_list(
    recipients: RecipientLifecycle,
    *,
    captain: str,
    organizers: frozenset[str],
    secret: str,
) -> list[dict[str, Any]]:
    """Who the captain may put back: organizers still allowed to sign in."""
    return [
        {"key": organizer_key(subject, secret), "is_self": subject == captain}
        for subject in await recipients.withdrawn_organizers()
        if subject in organizers
    ]


async def put_back(recipients: RecipientLifecycle, key: str, secret: str) -> None:
    """Put back the organizer `key` names; nothing to do when already back."""
    for subject in await recipients.withdrawn_organizers():
        if organizer_key(subject, secret) == key:
            await recipients.put_back_organizer(subject)


async def record_organizer_sign_in(
    gate: Any | None,
    friendship: LineFriendshipClient | None,
    *,
    line_subject: str,
    user_access_token: str,
    now: datetime,
) -> bool:
    """Create or update the organizer's recipient record; true when they are a friend.

    A missing client, a check that raised and an answer that said nothing all
    keep the record's last friendship result, and each is logged so a
    persistent LINE problem shows up. The write goes through the send gate, whose
    lock keeps it from changing the send record unseen (#434); a failed write is
    logged the same way and never refuses the sign-in.
    Neither the LINE ID nor the token is logged.
    """
    is_friend: bool | None = None
    if friendship is None:
        _log("no_friendship_client")
    else:
        try:
            is_friend = (await friendship.check_friendship(user_access_token)).is_friend
        except Exception as error:
            _log("check_failed", error=type(error).__name__)
        else:
            if is_friend is None:
                _log("check_inconclusive")
    check = (
        FriendshipCheck.UNKNOWN
        if is_friend is None
        else FriendshipCheck.FRIEND
        if is_friend
        else FriendshipCheck.NOT_FRIEND
    )
    if gate is None:
        _log("no_send_gate")
        return is_friend is True
    try:
        await gate.organizer_signed_in(line_subject, iso_utc(now), check.value)
    except Exception as error:
        _log("record_failed", error=type(error).__name__)
    return is_friend is True


def _log(reason: str, **details: str) -> None:
    print(
        json.dumps(
            {"event": "organizer_friendship_unverified", "reason": reason, **details}
        )
    )
