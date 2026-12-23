"""The one LINE message to the captain when sending is interrupted (#240).

The paused service module asks for it from its one entry into an interruption.
It is attempted once: a refusal or an unclear answer is reported for the status
endpoint and nothing retries it. It is not part of the send record, so it never
changes the record the interruption distrusts (ADR 0007). It goes out before
the environment is live too, and it is the only message that does (#240).
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any, Awaitable, Callable

from next_is_you.access import AccessConfig, organizer_subjects
from next_is_you.line_messaging import LINE_USER_ID_PATTERN, LinePushClient
from next_is_you.organizer_link import paused_service_link
from next_is_you.paused_service import SendInterruptionReason, env_field

# Answers the LINE client the alert may go out with, or why there is none.
AlertSender = Callable[[], Awaitable[tuple[LinePushClient | None, str | None]]]


class AlertFailure(StrEnum):
    """Why LINE did not take the alert, beyond the captain and sender reasons."""

    CAPTAIN_ID_INVALID = "captain_id_invalid"
    MONTHLY_LIMIT = "monthly_limit_reached"
    REFUSED = "line_refused"
    # A timeout, a 5xx or a broken call: LINE may or may not have taken it.
    UNCONFIRMED = "line_unconfirmed"


def alert_text(reason: SendInterruptionReason, link: str | None) -> str:
    """The alert's whole wording.

    Fixed text and the environment's own organizer page link only, so it can
    hold no patient data.
    """
    text = f"LINE 通知已暫停發送。\n原因：{reason.text}"
    return text if link is None else f"{text}\n{link}"


async def send_captain_alert(
    env: Any, sender: AlertSender, reason: SendInterruptionReason
) -> str | None:
    """Push the alert once. None when LINE accepted it, else why it did not."""
    captain = str(env_field(env, "CAPTAIN_LINE_ID", "") or "").strip()
    config = AccessConfig(
        "",
        organizer_subjects(env_field(env, "ORGANIZER_LINE_SUBJECTS", "")),
        captain,
    )
    if config.captain_unavailable_reason is not None:
        return config.captain_unavailable_reason.value
    if not LINE_USER_ID_PATTERN.fullmatch(captain):
        return AlertFailure.CAPTAIN_ID_INVALID
    line, unavailable = await sender()
    if line is None:
        return unavailable
    # No valid callback means no link; the alert still goes out.
    link = paused_service_link(str(env_field(env, "LINE_LOGIN_REDIRECT_URI", "") or ""))
    result = await line.push_text(
        captain, alert_text(reason, link), retry_key=str(uuid.uuid4())
    )
    if result.accepted:
        return None
    if result.monthly_limit:
        return AlertFailure.MONTHLY_LIMIT
    if result.outcome == "unknown":
        return AlertFailure.UNCONFIRMED
    return AlertFailure.REFUSED
