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
from next_is_you.refusal_catalog import START_REFUSAL_CODES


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
    # A draft's clinic code the hospital reader cannot parse (#149).
    CLINIC_CODE_UNREADABLE = "clinic_code_unreadable"
    # Captain-only refusals (#238).
    NOT_CAPTAIN = "not_captain"
    CAPTAIN_NOT_CONFIGURED = "captain_not_configured"
    # A binding the route needs is missing, so the service cannot answer.
    SERVICE_UNAVAILABLE = "service_unavailable"
    VISIT_NOT_FOUND = "visit_not_found"
    # Removal from the recipient list: the person signs in as an organizer now.
    ORGANIZER_NOT_REMOVABLE = "organizer_not_removable"
    # Removal would end a running visit the organizer has not confirmed; the
    # answer lists every such visit.
    REMOVAL_NEEDS_CONFIRMATION = "removal_needs_confirmation"
    # Taking someone off a visit: a running one keeps a recipient who may
    # receive, and a stopping one keeps its recipients.
    LAST_REACHABLE_RECIPIENT = "last_reachable_recipient"
    VISIT_STOPPING = "visit_stopping"
    # Another draft or running visit follows the same appointment (#151). The
    # answer names it in `visit_id`. Create, draft edit and Start return it.
    DUPLICATE_VISIT = "duplicate_visit"
    # The visit's state no longer allows this action: Start, Stop, correction,
    # draft edit (and recipient removal, #430), or the visit changed since the
    # organizer saw it (#151). Reload to see the current state.
    VISIT_ACTION_NOT_ALLOWED = "visit_action_not_allowed"
    # The captain asked to resume sending but the interruption is still in force.
    SEND_RESUME_REFUSED = "send_resume_refused"
    # The pre-live read (#426): the environment cannot run one (it is live, or a
    # local rehearsal without the real reader), or one is still running.
    PRE_LIVE_READ_UNAVAILABLE = "pre_live_read_unavailable"
    PRE_LIVE_READ_RUNNING = "pre_live_read_running"


REQUEST_ERROR_STATUSES = MappingProxyType(
    {
        RequestError.LOGIN_NOT_CONFIGURED: 503,
        RequestError.SESSION_EXPIRED: 401,
        RequestError.NOT_AN_ORGANIZER: 403,
        RequestError.PAGE_EXPIRED: 403,
        RequestError.NOT_AN_ACTIVE_RECIPIENT: 403,
        RequestError.INVALID_REQUEST: 400,
        RequestError.HOSPITAL_UNSUPPORTED: 400,
        RequestError.CLINIC_CODE_UNREADABLE: 400,
        RequestError.NOT_CAPTAIN: 403,
        RequestError.CAPTAIN_NOT_CONFIGURED: 403,
        RequestError.SERVICE_UNAVAILABLE: 503,
        RequestError.VISIT_NOT_FOUND: 404,
        RequestError.ORGANIZER_NOT_REMOVABLE: 409,
        RequestError.REMOVAL_NEEDS_CONFIRMATION: 409,
        RequestError.LAST_REACHABLE_RECIPIENT: 409,
        RequestError.VISIT_STOPPING: 409,
        RequestError.DUPLICATE_VISIT: 409,
        RequestError.VISIT_ACTION_NOT_ALLOWED: 409,
        RequestError.SEND_RESUME_REFUSED: 409,
        RequestError.PRE_LIVE_READ_UNAVAILABLE: 409,
        RequestError.PRE_LIVE_READ_RUNNING: 409,
    }
)

# The code each access refusal answers with.
ACCESS_REFUSAL_ERRORS = MappingProxyType(
    {
        Refusal.LOGIN_NOT_CONFIGURED: RequestError.LOGIN_NOT_CONFIGURED,
        Refusal.SIGNED_OUT: RequestError.SESSION_EXPIRED,
        Refusal.NOT_ALLOWED: RequestError.NOT_AN_ORGANIZER,
        Refusal.CSRF_REJECTED: RequestError.PAGE_EXPIRED,
        Refusal.IDENTITY_UNAVAILABLE: RequestError.SERVICE_UNAVAILABLE,
        Refusal.NOT_AN_ACTIVE_RECIPIENT: RequestError.NOT_AN_ACTIVE_RECIPIENT,
    }
)


def status_of(code: str) -> int:
    """The HTTP status of a request error or a Start refusal; unknown codes raise."""
    statuses: Mapping[str, int] = {**START_REFUSAL_CODES, **REQUEST_ERROR_STATUSES}
    return statuses[code]


def is_catalog_code(code: str) -> bool:
    """Whether the code is a Start refusal or a request error."""
    return code in START_REFUSAL_CODES or code in REQUEST_ERROR_STATUSES


def catalog_code(code: str) -> str:
    """The code as a plain string; a code in neither kind raises `ValueError`.

    The send gate answers Start and Stop through this, so a code the catalog
    does not list stops at the gate instead of reaching the organizer unlisted.
    """
    if not is_catalog_code(code):
        raise ValueError(f"{code!r} is not a catalog error code")
    return str(code)


def api_error(code: str, **details: object) -> JSONResponse:
    """The JSON answer for an error code, with its status from the catalog."""
    return JSONResponse(
        {"error": {"code": str(code), **details}}, status_code=status_of(code)
    )


def access_refusal_error(refusal: Refusal) -> JSONResponse:
    return api_error(ACCESS_REFUSAL_ERRORS[refusal])
