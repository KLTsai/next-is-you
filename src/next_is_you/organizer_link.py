"""The link into the organizer page with the paused-service panel open (#240, #425).

A captain alert carries it, the sign-in keeps it across LINE Login, and the
organizer page reads it (#160). Its page and parameter are fixed here: no request
can choose where the link or the sign-in leads.
"""

from __future__ import annotations

from urllib.parse import urlsplit

# The organizer page's `panel` parameter, and its one value.
PANEL_PARAMETER = "panel"
# Asks the sign-in to let the person choose another LINE account.
SWITCH_ACCOUNT_PARAMETER = "switch"
PAUSED_SERVICE_PANEL = "paused-service"
PAUSED_SERVICE_PAGE = f"/?{PANEL_PARAMETER}={PAUSED_SERVICE_PANEL}"


def callback_origin(redirect_uri: str) -> str | None:
    """The origin of a valid LINE Login callback, or None.

    It is each environment's base URL, so no other setting holds one.
    """
    try:
        callback = urlsplit(redirect_uri)
        valid = (
            callback.scheme == "https"
            and callback.hostname is not None
            and callback.username is None
            and callback.password is None
            and callback.path == "/auth/line/callback"
            and not callback.query
            and not callback.fragment
            and (callback.port is None or callback.port > 0)
        )
    except ValueError:
        return None
    return f"{callback.scheme}://{callback.netloc}" if valid else None


def paused_service_link(redirect_uri: str) -> str | None:
    """This environment's organizer page with the panel open, or None."""
    origin = callback_origin(redirect_uri)
    return None if origin is None else origin + PAUSED_SERVICE_PAGE
