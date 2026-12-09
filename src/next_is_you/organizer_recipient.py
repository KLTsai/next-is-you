"""The organizer's own recipient record, made at sign-in (#257).

Every organizer is also a recipient. Signing in as one records whether they are
a friend of the environment's official account, and never refuses the sign-in:
a record whose friendship is missing simply cannot be sent to.
"""

from __future__ import annotations

import json
from datetime import datetime

from next_is_you.line_messaging import LineFriendshipClient
from next_is_you.recipient_lifecycle import RecipientLifecycle


async def record_organizer_sign_in(
    recipients: RecipientLifecycle,
    friendship: LineFriendshipClient | None,
    *,
    line_subject: str,
    user_access_token: str,
    now: datetime,
) -> bool:
    """Create or update the organizer's recipient record; true when they are a friend.

    A missing client, a check that raised and an answer that said nothing all
    leave the record without a friendship result, and each is logged so a
    persistent LINE problem shows up. Neither the LINE ID nor the token is logged.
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
    await recipients.organizer_signed_in(line_subject, now, now if is_friend else None)
    return is_friend is True


def _log(reason: str, **details: str) -> None:
    print(
        json.dumps(
            {"event": "organizer_friendship_unverified", "reason": reason, **details}
        )
    )
