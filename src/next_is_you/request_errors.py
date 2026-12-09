"""Request errors: the codes any organizer API call can answer with (#428).

A request error is a refusal that does not belong to one action: the sign-in
has lapsed, the account is not an organizer, the page is out of date. Start
refusals (`refusal_catalog.START_REFUSAL_CODES`) are the codes only Start
returns. No code name appears in two kinds; `tests/test_refusal_catalog.py`
fails when one does, and when a code lacks its frontend text.

The HTTP status of an error code lives here and in the Start refusal map only.
A route asks `api_error` for the answer and never writes a status for a code.
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Mapping

from fastapi.responses import JSONResponse

from next_is_you.access import Refusal
from next_is_you.refusal_catalog import (
    START_REFUSAL_CODES,
    START_REFUSAL_FALLBACK,
)


class RequestError(StrEnum):
    LOGIN_NOT_CONFIGURED = "login_not_configured"
    SESSION_EXPIRED = "session_expired"
    # Signed in with a LINE account that is not on the organizer list.
    NOT_AN_ORGANIZER = "not_an_organizer"
    # The CSRF check failed, for example a tab opened before signing in again.
    PAGE_EXPIRED = "page_expired"
    NOT_AN_ACTIVE_RECIPIENT = "not_an_active_recipient"
    INVALID_REQUEST = "invalid_request"
    HOSPITAL_UNSUPPORTED = "hospital_unsupported"
    # Captain-only refusals (#238).
    NOT_CAPTAIN = "not_captain"
    CAPTAIN_NOT_CONFIGURED = "captain_not_configured"


REQUEST_ERROR_STATUSES = MappingProxyType(
    {
        RequestError.LOGIN_NOT_CONFIGURED: 503,
        RequestError.SESSION_EXPIRED: 401,
        RequestError.NOT_AN_ORGANIZER: 403,
        RequestError.PAGE_EXPIRED: 403,
        RequestError.NOT_AN_ACTIVE_RECIPIENT: 403,
        RequestError.INVALID_REQUEST: 400,
        RequestError.HOSPITAL_UNSUPPORTED: 400,
        RequestError.NOT_CAPTAIN: 403,
        RequestError.CAPTAIN_NOT_CONFIGURED: 403,
    }
)

# The code each access refusal answers with. `service_unavailable` is still a
# Start refusal code until #429 moves it here.
ACCESS_REFUSAL_ERRORS = MappingProxyType(
    {
        Refusal.LOGIN_NOT_CONFIGURED: RequestError.LOGIN_NOT_CONFIGURED,
        Refusal.SIGNED_OUT: RequestError.SESSION_EXPIRED,
        Refusal.NOT_ALLOWED: RequestError.NOT_AN_ORGANIZER,
        Refusal.CSRF_REJECTED: RequestError.PAGE_EXPIRED,
        Refusal.IDENTITY_UNAVAILABLE: START_REFUSAL_FALLBACK,
        Refusal.NOT_AN_ACTIVE_RECIPIENT: RequestError.NOT_AN_ACTIVE_RECIPIENT,
    }
)


def status_of(code: str) -> int:
    """The HTTP status of a request error or a Start refusal; unknown codes raise."""
    statuses: Mapping[str, int] = {**START_REFUSAL_CODES, **REQUEST_ERROR_STATUSES}
    return statuses[code]


def api_error(code: str, **details: str) -> JSONResponse:
    """The JSON answer for an error code, with its status from the catalog."""
    return JSONResponse(
        {"error": {"code": str(code), **details}}, status_code=status_of(code)
    )


def access_refusal_error(refusal: Refusal) -> JSONResponse:
    return api_error(ACCESS_REFUSAL_ERRORS[refusal])
