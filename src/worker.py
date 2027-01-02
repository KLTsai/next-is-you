"""Same-origin application shell and API for local and held Worker runtimes."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.routing import Match

from next_is_you.access import (
    AccessConfig,
    Action,
    Actor,
    ActorKind,
    may_sign_out,
    authorize,
    may_sign_in_as_organizer,
    organizer_subjects,
    session_role,
)
from next_is_you.auth import (
    AuthError,
    CSRF_COOKIE_NAME,
    LOGIN_TRANSACTION_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    csrf_cookie_options,
    issue_login_transaction,
    issue_session,
    login_transaction_cookie_options,
    session_cookie_options,
    verify_login_transaction,
)
from next_is_you.identity import IdentityRepository, hash_invitation
from next_is_you.domain import (
    SourceRefused,
    SESSIONS_REFUSED_WHEN_UNLISTED,
    ClinicSession,
    SourceCapability,
)
from next_is_you.hospital_registry import (
    HOSPITAL_REGISTRY,
    capability_of,
    clinic_name_parts,
    department_name,
    is_readable_clinic_code,
    offers_department,
    pre_live_schedule_target,
    require_registered,
)
from next_is_you.progress_links import progress_link
from next_is_you.pre_live_read import log_step
from next_is_you.refusal_catalog import ATTENTION_RULES, NoticeCode, RefusalCode
from next_is_you.schedule_reader_client import (
    BINDING as SCHEDULE_READER_BINDING,
    ReaderWorkerSchedule,
)
from next_is_you.schedule_wire import FOR_PICKER, FOR_PRE_LIVE
from next_is_you.visit_lifecycle import RecipientRemoval, can_correct
from next_is_you.visit_view import organizer_visit_view
from next_is_you.request_errors import (
    RequestError,
    access_refusal_error,
    api_error,
    is_catalog_code,
)
from next_is_you.login_error_page import (
    FRIENDSHIP_MISSING,
    FRIENDSHIP_UNVERIFIABLE,
    INVITATION_INVALID,
    LoginFailure,
    NOT_MANAGER,
    NOT_VERIFIED,
    ORGANIZER_NOT_FINISHED,
    ORGANIZER_UNAVAILABLE,
    UNAVAILABLE,
    OrganizerLoginFailure,
    login_error_page,
    organizer_login_error_page,
)
from next_is_you.organizer_recipient import (
    put_back,
    record_organizer_sign_in,
    withdrawn_organizer_list,
)
from next_is_you.line_login import (
    LineOAuthClient,
    WorkersLineOAuthClient,
)
from next_is_you.line_messaging import (
    LineFriendshipClient,
    WorkersLineFriendshipClient,
)
from next_is_you.persistence import (
    CloudflareD1Store,
    DuplicateVisit,
    VisitRepository,
)
from next_is_you.storage import iso_utc

from next_is_you.organizer_link import (
    PANEL_PARAMETER,
    PAUSED_SERVICE_PAGE,
    PAUSED_SERVICE_PANEL,
    SWITCH_ACCOUNT_PARAMETER,
    callback_origin,
)
from next_is_you.paused_service import local_test_mode, may_change_send_interruption

# Wrangler discovers the Durable Object class from this imported module export.
from next_is_you.send_gate import SystemSendGate  # noqa: F401

try:
    from workers import asgi
except ModuleNotFoundError as error:
    if error.name != "js":
        raise
    asgi = None

STATIC_ASSET_ROOT = Path(__file__).resolve().parents[1] / "dist"
# The two catch-all routes: they answer whatever no other route does.
CATCH_ALL_PATHS = ("/api/{path:path}", "/{path:path}")


# Local test mode only: `organizer-session` signs in as one of these.
_SYNTHETIC_ORGANIZER = "niy006-synthetic-organizer"
_SYNTHETIC_CAPTAIN = "niy006-synthetic-captain"

LINE_AUTHORIZE_URL = "https://access.line.me/oauth2/v2.1/authorize"


@dataclass(frozen=True, slots=True)
class LineLoginSettings:
    channel_id: str
    channel_secret: str
    redirect_uri: str
    session_secret: str
    organizer_subjects: frozenset[str]
    captain_subject: str = ""

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "LineLoginSettings":
        def text_setting(local_name: str, runtime_name: str) -> str:
            value = values.get(local_name, values.get(runtime_name, ""))
            return value if isinstance(value, str) and value.strip() else ""

        subjects = organizer_subjects(
            values.get("organizer_subjects", values.get("ORGANIZER_LINE_SUBJECTS", ""))
        )
        return cls(
            channel_id=text_setting("line_login_channel_id", "LINE_LOGIN_CHANNEL_ID"),
            channel_secret=text_setting(
                "line_login_channel_secret", "LINE_LOGIN_CHANNEL_SECRET"
            ),
            redirect_uri=text_setting(
                "line_login_redirect_uri", "LINE_LOGIN_REDIRECT_URI"
            ),
            session_secret=text_setting("session_secret", "SESSION_SIGNING_SECRET"),
            organizer_subjects=subjects,
            captain_subject=text_setting("captain_subject", "CAPTAIN_LINE_ID").strip(),
        )

    @property
    def ready(self) -> bool:
        return bool(
            self.channel_id
            and self.channel_secret
            and callback_origin(self.redirect_uri) is not None
            and len(self.session_secret.encode("utf-8")) >= 32
        )

    @property
    def organizer_login_ready(self) -> bool:
        return self.ready and bool(self.organizer_subjects)


# What the captain's page times of a stepped pre-live read (#427), and the
# largest value of each that is kept.
_PRE_LIVE_FIGURES = ("total_ms", "steps", "median_ms", "slowest_ms")
_PRE_LIVE_FIGURE_MAX = 10_000_000


def create_app(
    *,
    settings: LineLoginSettings | Mapping[str, Any] | None = None,
    line_client: LineOAuthClient | None = None,
    friendship_client: LineFriendshipClient | None = None,
    identity_repository: IdentityRepository | None = None,
    visit_repository: VisitRepository | None = None,
    send_gate: Any | None = None,
    clock: Callable[[], int | float] = time.time,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None)
    app.state.line_login_settings = (
        settings
        if isinstance(settings, LineLoginSettings) or settings is None
        else LineLoginSettings.from_mapping(settings)
    )
    app.state.line_oauth_client = line_client or WorkersLineOAuthClient()
    app.state.friendship_client = friendship_client
    app.state.identity_repository = identity_repository
    app.state.visit_repository = visit_repository
    app.state.send_gate = send_gate
    app.state.clock = clock

    @app.get("/api/healthz")
    async def health_check(request: Request) -> dict[str, str]:
        env = request.scope.get("env")
        mode = (
            "local-test"
            if local_test_mode(env)
            else "held-service"
            if env is not None
            else "local-development"
        )
        return {"status": "ok", "mode": mode}

    @app.get("/auth/line")
    async def line_login(request: Request) -> Response:
        config = _login_settings(request)
        now = int(request.app.state.clock())
        invitation = request.query_params.get("invite")
        identity = _identity_repository(request)
        if invitation:
            if not config.ready or identity is None:
                return login_error_page(UNAVAILABLE)
            if not await identity.invitation_is_valid(invitation, _now(request)):
                return login_error_page(INVITATION_INVALID)
            transaction = issue_login_transaction(
                config.session_secret,
                now=now,
                flow="recipient",
                invitation_hash=hash_invitation(invitation),
            )
        else:
            # Only the known panel is kept; anything else asked for is dropped.
            panel = (
                PAUSED_SERVICE_PANEL
                if request.query_params.get(PANEL_PARAMETER) == PAUSED_SERVICE_PANEL
                else None
            )
            if not config.organizer_login_ready:
                return _organizer_login_failed(ORGANIZER_UNAVAILABLE, panel)
            transaction = issue_login_transaction(
                config.session_secret, now=now, panel=panel
            )
        # Both flows ask for the friendship status, which needs the profile scope.
        parameters = {
            "response_type": "code",
            "client_id": config.channel_id,
            "redirect_uri": config.redirect_uri,
            "state": transaction.state,
            "scope": "openid profile",
            "nonce": transaction.nonce,
        }
        if transaction.flow == "organizer":
            # Offers to add the environment's official account as a friend. The
            # organizer is a recipient too (#257), but never refused for it.
            parameters["bot_prompt"] = "normal"
            if request.query_params.get(SWITCH_ACCOUNT_PARAMETER):
                # LINE shows its sign-in screen even to a signed-in browser, so
                # another account can be chosen. This also turns auto login off.
                parameters["prompt"] = "login"
        query = urlencode(parameters)
        response = RedirectResponse(f"{LINE_AUTHORIZE_URL}?{query}", status_code=302)
        response.set_cookie(
            LOGIN_TRANSACTION_COOKIE_NAME,
            transaction.value,
            **login_transaction_cookie_options(max_age=transaction.expires_at - now),
        )
        return response

    @app.get("/auth/line/callback", name="line_login_callback")
    async def line_login_callback(request: Request) -> Response:
        config = _login_settings(request)
        state_cookie = request.cookies.get(LOGIN_TRANSACTION_COOKIE_NAME)
        returned_state = request.query_params.get("state", "")
        code = request.query_params.get("code", "")
        now = int(request.app.state.clock())
        # Read first: it says whose sign-in failed, also when LINE sent an error.
        transaction = None
        if state_cookie:
            try:
                transaction = verify_login_transaction(
                    state_cookie,
                    config.session_secret,
                    returned_state=returned_state,
                    now=now,
                )
            except AuthError:
                pass
        organizer = transaction is not None and transaction.flow == "organizer"
        panel = transaction.panel if transaction is not None else None

        def failed(
            organizer_failure: OrganizerLoginFailure, failure: LoginFailure
        ) -> Response:
            """The error page of whichever flow this was, its transaction spent."""
            response = (
                _organizer_login_failed(organizer_failure, panel)
                if organizer
                else login_error_page(failure)
            )
            _clear_login_cookie(response)
            return response

        if not config.ready:
            return failed(ORGANIZER_UNAVAILABLE, UNAVAILABLE)
        if transaction is None or not code or request.query_params.get("error"):
            return failed(ORGANIZER_NOT_FINISHED, NOT_VERIFIED)

        try:
            identity = await request.app.state.line_oauth_client.verify_login(
                code=code,
                redirect_uri=config.redirect_uri,
                channel_id=config.channel_id,
                channel_secret=config.channel_secret,
                nonce=transaction.nonce,
            )
        except Exception:
            return failed(ORGANIZER_NOT_FINISHED, NOT_VERIFIED)

        if transaction.flow == "recipient":
            repository = _identity_repository(request)
            if repository is None or transaction.invitation_hash is None:
                response = login_error_page(UNAVAILABLE)
                _clear_login_cookie(response)
                return response
            friendship = _friendship_client(request)
            if friendship is None:
                response = login_error_page(FRIENDSHIP_UNVERIFIABLE)
                _clear_login_cookie(response)
                return response
            friendship_result = await friendship.check_friendship(
                identity.user_access_token
            )
            if friendship_result.is_friend is None:
                response = login_error_page(FRIENDSHIP_UNVERIFIABLE)
                _clear_login_cookie(response)
                return response
            if not friendship_result.is_friend:
                response = login_error_page(FRIENDSHIP_MISSING)
                _clear_login_cookie(response)
                return response
            enrolled_at = _now(request)
            accepted = await repository.recipients.accept_invitation(
                token_hash=transaction.invitation_hash,
                line_subject=identity.subject,
                now=enrolled_at,
                friendship_checked_at=enrolled_at,
            )
            if not accepted:
                response = login_error_page(INVITATION_INVALID)
                _clear_login_cookie(response)
                return response
            subject = identity.subject
            role = session_role(ActorKind.RECIPIENT)
            destination = "/recipient/consent"
        else:
            if not may_sign_in_as_organizer(
                identity.subject, _access_config(request, config)
            ):
                response = _organizer_login_failed(
                    NOT_MANAGER, transaction.panel, switch_account=True
                )
                _clear_login_cookie(response)
                return response
            await record_organizer_sign_in(
                _send_gate(request),
                _friendship_client(request),
                line_subject=identity.subject,
                user_access_token=identity.user_access_token,
                now=_now(request),
            )
            subject = identity.subject
            role = session_role(ActorKind.ORGANIZER)
            destination = PAUSED_SERVICE_PAGE if transaction.panel else "/"

        try:
            session = issue_session(subject, role, config.session_secret, now=now)
        except AuthError:
            return failed(ORGANIZER_UNAVAILABLE, UNAVAILABLE)
        response = RedirectResponse(destination, status_code=303)
        response.set_cookie(
            SESSION_COOKIE_NAME,
            session.value,
            **session_cookie_options(max_age=session.expires_at - now),
        )
        response.set_cookie(
            CSRF_COOKIE_NAME,
            session.csrf_token,
            **csrf_cookie_options(max_age=session.expires_at - now),
        )
        _clear_login_cookie(response)
        return response

    @app.post("/auth/logout", status_code=204)
    async def logout(request: Request) -> Response:
        if _from_another_site(request) or not may_sign_out(
            session_secret=_login_settings(request).session_secret,
            session_cookie=request.cookies.get(SESSION_COOKIE_NAME, ""),
            csrf_header=request.headers.get("x-csrf-token"),
            now=int(request.app.state.clock()),
        ):
            return api_error(RequestError.PAGE_EXPIRED)
        response = Response(status_code=204)
        _clear_session_cookies(response)
        return response

    @app.post("/api/organizer/invitations")
    async def create_recipient_invitation(request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        repository = _identity_repository(request)
        if repository is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return api_error(RequestError.INVALID_REQUEST)
        member_label = (
            payload.get("member_label", "") if isinstance(payload, dict) else None
        )
        if not isinstance(member_label, str) or len(member_label.strip()) > 40:
            return api_error(RequestError.INVALID_REQUEST)
        invitation = await repository.create_invitation(
            actor.subject, member_label.strip(), _now(request)
        )
        parsed_redirect = urlsplit(_login_settings(request).redirect_uri)
        origin = f"{parsed_redirect.scheme}://{parsed_redirect.netloc}"
        return JSONResponse(
            {
                "invitation_url": f"{origin}/auth/line?invite={invitation.token}",
                "expires_at": iso_utc(invitation.expires_at),
            },
            status_code=201,
        )

    @app.get("/api/organizer/recipients")
    async def organizer_recipients(request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=False)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        repository = _visit_repository(request)
        identity = _identity_repository(request)
        if repository is None or identity is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        rows = await repository.eligible_recipients()
        organizers = _login_settings(request).organizer_subjects
        withdrawn: list[dict[str, Any]] = []
        if actor.is_captain:
            access = _access_config(request, _login_settings(request))
            withdrawn = await withdrawn_organizer_list(
                identity.recipients,
                captain=actor.subject,
                organizers=access.organizer_subjects,
                secret=access.session_secret,
            )
        return JSONResponse(
            {
                "recipients": [
                    {
                        "id": row["id"],
                        "display_name": row["display_name"],
                        "is_organizer": bool(row["is_organizer"]),
                        "actions": []
                        if row["line_subject"] in organizers
                        else ["remove"],
                    }
                    for row in rows
                ],
                # The signed-in organizer's own record (#488); null when fine.
                "own_record": await identity.recipients.own_record_problem(
                    actor.subject
                ),
                "withdrawn_organizers": withdrawn,
            }
        )

    @app.post("/api/organizer/withdrawn-organizers/{key}/put-back")
    async def put_back_organizer(key: str, request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        identity = _identity_repository(request)
        if identity is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        await put_back(
            identity.recipients, key, _login_settings(request).session_secret
        )
        return Response(status_code=204)

    @app.post("/api/organizer/recipients/{recipient_id}/withdraw")
    async def organizer_withdraw_recipient(
        recipient_id: str, request: Request
    ) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        confirmed = await _confirmed_visit_ids(request)
        if confirmed is None:
            return api_error(RequestError.INVALID_REQUEST)
        identity = _identity_repository(request)
        gate = _send_gate(request)
        if identity is None or gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        subject = await identity.recipients.listed_line_subject(recipient_id)
        if subject in _login_settings(request).organizer_subjects:
            return api_error(RequestError.ORGANIZER_NOT_REMOVABLE)
        # Off the list is done, whether removed now, earlier or never on it.
        if subject is None:
            return JSONResponse({"ended_visit_ids": []})
        outcome = json.loads(
            await gate.withdraw_recipient_rpc(
                json.dumps(
                    {
                        "recipient_id": recipient_id,
                        "confirmed_visit_ids": sorted(confirmed),
                        "now": iso_utc(_now(request)),
                    }
                )
            )
        )
        if "unconfirmed" in outcome:
            return api_error(
                RequestError.REMOVAL_NEEDS_CONFIRMATION,
                visits=[_ended_by_removal(visit) for visit in outcome["unconfirmed"]],
            )
        return JSONResponse(outcome)

    @app.get("/api/organizer/visits")
    async def organizer_visits(request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=False)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        repository = _visit_repository(request)
        if repository is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        gate = _send_gate(request)
        interruption = "" if gate is None else await gate.send_interruption_rpc()
        rows = await repository.organizer_visits()
        attention = await repository.attention_reasons()
        return JSONResponse(
            {
                "visits": organizer_visit_view(rows, attention),
                "is_captain": actor.is_captain,
                # Hospital reading stops join the send interruption with #530.
                "paused_services": _paused_services(interruption, actor),
            }
        )

    @app.get("/api/organizer/hospitals")
    async def organizer_hospitals(request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=False)
        if denied:
            return denied
        return JSONResponse(
            {
                "hospitals": [
                    {
                        "hospital": hospital,
                        "display_name": entry.display_name,
                        "capability": entry.capability.value,
                        "source_url": progress_link(hospital),
                        "clinic_code_labels": list(entry.clinic_code_labels),
                        "sessions": [
                            session.value
                            for session in ClinicSession
                            if session not in SESSIONS_REFUSED_WHEN_UNLISTED
                        ],
                        "departments": [
                            {"code": dept.code, "display_name": dept.display_name}
                            for dept in entry.departments
                        ],
                    }
                    for hospital, entry in HOSPITAL_REGISTRY.items()
                ]
            }
        )

    @app.get("/api/organizer/hospitals/{hospital}/clinics")
    async def organizer_hospital_clinics(hospital: str, request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=False)
        if denied:
            return denied
        department = request.query_params.get("department")
        day = request.query_params.get("date")
        if not department or len(department) > 64 or not day:
            return api_error(RequestError.INVALID_REQUEST)
        try:
            require_registered(hospital)
            date.fromisoformat(day)
        except (ValueError, TypeError):
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        # "done" or "unfinished" from a page that drove the schedule read (#371),
        # with the `since` of the read it was told to step (#344).
        schedule_read = request.query_params.get("schedule_read", "")
        if schedule_read not in ("", "done", "unfinished"):
            return api_error(RequestError.INVALID_REQUEST)
        roster = await gate.list_clinics(
            hospital,
            department,
            day,
            iso_utc(_now(request)),
            schedule_read,
            request.query_params.get("since", ""),
        )
        return JSONResponse(roster)

    @app.post("/api/organizer/visits", status_code=201)
    async def create_organizer_visit(request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        parsed = _draft_input(await _organizer_body(request))
        if isinstance(parsed, Response):
            return parsed
        repository = _visit_repository(request)
        if repository is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        visit_id = str(uuid.uuid4())
        try:
            created = await repository.create_organizer_draft(
                visit_id=visit_id, now=_now(request), **parsed
            )
        except DuplicateVisit as duplicate:
            return api_error(RequestError.DUPLICATE_VISIT, visit_id=duplicate.visit_id)
        except Exception:
            return api_error(RefusalCode.INELIGIBLE_RECIPIENTS)
        if not created:
            return api_error(RefusalCode.INELIGIBLE_RECIPIENTS)
        return JSONResponse({"id": visit_id, "state": "draft"}, status_code=201)

    @app.patch("/api/organizer/visits/{visit_id}")
    async def update_organizer_visit(visit_id: str, request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        body = await _organizer_body(request)
        version = None if body is None else _version(body.get("version"))
        if body is None or version is None:
            return api_error(RequestError.INVALID_REQUEST)
        parsed = _draft_input(
            {key: value for key, value in body.items() if key != "version"}
        )
        if isinstance(parsed, Response):
            return parsed
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        rpc_request = json.dumps(
            {
                "visit_id": visit_id,
                "hospital": parsed["hospital"],
                "visit_day": parsed["visit_day"].isoformat(),
                "department_code": parsed["department_code"],
                "clinic_code": parsed["clinic_code"],
                "clinic_session": parsed["clinic_session"],
                "patient_number": parsed["patient_number"],
                "recipient_ids": list(parsed["recipient_ids"]),
                "now": iso_utc(_now(request)),
                "version": version,
            },
            separators=(",", ":"),
        )
        outcome = json.loads(await gate.update_draft_rpc(rpc_request))
        if "error" in outcome:
            return await _visit_refusal(request, visit_id, outcome)
        return JSONResponse({"id": visit_id, "state": "draft"})

    @app.get("/api/organizer/visits/{visit_id}/correction")
    async def organizer_visit_correction(visit_id: str, request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        repository = _visit_repository(request)
        if repository is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        visit = await repository.get_visit(visit_id)
        if visit is None:
            return api_error(RequestError.VISIT_NOT_FOUND)
        if not can_correct(visit["state"]):
            return api_error(RequestError.VISIT_ACTION_NOT_ALLOWED)
        seen = request.query_params.get("version", "")
        if not seen.isdecimal():
            return api_error(RequestError.INVALID_REQUEST)
        if int(seen) != visit["version"]:
            return await _stale_refusal(repository, visit_id)
        return JSONResponse({"patient_number": int(visit["patient_number"])})

    @app.post("/api/organizer/visits/{visit_id}/start")
    async def start_organizer_visit(visit_id: str, request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        # "done" or "unfinished" from a page that drove the schedule read (#368).
        body = await _organizer_body(request)
        schedule_read = body.get("schedule_read") if body else None
        version = None if body is None else _version(body.get("version"))
        if schedule_read not in (None, "done", "unfinished") or version is None:
            return api_error(RequestError.INVALID_REQUEST)
        result = await gate.start_visit(
            visit_id, iso_utc(_now(request)), schedule_read or "", version
        )
        if "error" in result:
            if "stale" in result or "visit_id" in result:
                return await _visit_refusal(request, visit_id, result)
            code = result["error"]
            if not is_catalog_code(code):
                code = RequestError.SERVICE_UNAVAILABLE
            if code == "visit_date_out_of_schedule_window":
                detail = {
                    key: result[key]
                    for key in ("schedule_end", "release_time")
                    if result.get(key)
                }
                return api_error(code, **detail)
            if code == "clinic_combo_mismatch":
                return api_error(
                    code, **{key: result[key] for key in ("doctor", "room", "session")}
                )
            if code == "start_on_visit_day_only" and "visit_date" in result:
                # Only the visit date rides along: it is what the organizer needs
                # to know when the refusal says "start on the visit day".
                return api_error(code, visit_date=str(result["visit_date"]))
            return api_error(code)
        return JSONResponse(result)

    @app.post("/api/organizer/schedule-read")
    async def step_schedule_read(request: Request) -> Response:
        """One step of a department's clinic schedule read, for a waiting page (#368).

        The step goes to the reader object and not through the send gate, whose
        lock a running visit's tick needs; the gate is asked, without it, only
        before the step that requests the hospital.
        """
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        body = await _organizer_body(request) or {}
        hospital = body.get("hospital")
        department = body.get("department_code")
        since = body.get("since", "")
        # Whose freshness the read follows: Start's, the picker's (#371), or the
        # captain's pre-live read's (#427).
        purpose = body.get("for", "")
        # One check per value: pyright does not narrow through `all()`.
        if (
            not isinstance(hospital, str)
            or not isinstance(department, str)
            or not isinstance(since, str)
            or purpose not in ("", FOR_PICKER, FOR_PRE_LIVE)
        ):
            return api_error(RequestError.INVALID_REQUEST)
        try:
            require_registered(hospital)
        except ValueError:
            return api_error(RequestError.INVALID_REQUEST)
        pre_live = purpose == FOR_PRE_LIVE
        if pre_live:
            # Its department need not be offered, so only the captain may ask.
            if (not_captain := _captain_only_denial(request, actor)) is not None:
                return not_captain
            measured_hospital, measured = pre_live_schedule_target()
            if (hospital, department) != (measured_hospital, measured.code):
                return api_error(RequestError.INVALID_REQUEST)
        elif not offers_department(hospital, department):
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        reader = _binding_value(request.scope.get("env"), SCHEDULE_READER_BINDING)
        if gate is None or reader is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)

        async def may_read_hospital() -> bool:
            return bool(await gate.may_read_hospital(hospital, iso_utc(_now(request))))

        async def record_refusal(refused: SourceRefused) -> None:
            await gate.record_reading_refusal(
                hospital, refused.code(), iso_utc(_now(request))
            )

        if pre_live:
            log_step(department)

        async def may_read_pre_live() -> bool:
            return bool(
                await gate.may_step_pre_live_schedule(since, iso_utc(_now(request)))
            )

        step = await ReaderWorkerSchedule(reader).advance(
            hospital,
            department,
            may_read_pre_live if pre_live else may_read_hospital,
            since,
            purpose == FOR_PICKER,
            pre_live=pre_live,
            on_refused=record_refusal,
        )
        return JSONResponse({"read": step})

    @app.post("/api/organizer/visits/{visit_id}/attention-reasons/{code}/acknowledge")
    async def acknowledge_attention_reason(
        visit_id: str, code: str, request: Request
    ) -> Response:
        """知道了: clear one informational reason, answering those that remain.

        It needs no visit version, since it names one reason, and no send gate:
        reasons and the version are outside the send record. The body may carry
        the `detail` the page showed; when the reason reads otherwise by now,
        nothing is cleared and the answer holds what to show instead.
        """
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        repository = _visit_repository(request)
        if repository is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        if await repository.get_visit(visit_id) is None:
            return api_error(RequestError.VISIT_NOT_FOUND)
        rule = ATTENTION_RULES.get(code)
        if rule is None or not rule.acknowledgeable:
            return api_error(RequestError.VISIT_ACTION_NOT_ALLOWED)
        body = await _organizer_body(request) or {}
        # Read before what is shown: a change in between then clears nothing.
        stored = (await repository.attention_reasons()).get(visit_id, ())
        shown = await _current_reasons(repository, visit_id)
        seen = {"code": code, "detail": body["detail"]} if "detail" in body else None
        # The page sends back what it showed, not the actions that came with it.
        if seen is None or seen in [
            {"code": item["code"], "detail": item["detail"]} for item in shown
        ]:
            for reason in stored:
                if reason.code == code:
                    await repository.acknowledge_attention_reason(visit_id, reason)
            shown = await _current_reasons(repository, visit_id)
        return JSONResponse({"attention_reasons": shown})

    @app.post("/api/organizer/visits/{visit_id}/stop")
    async def stop_organizer_visit(visit_id: str, request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        state = await gate.stop_visit(visit_id, iso_utc(_now(request)))
        return _stop_answer(state)

    @app.post("/api/recipient/opt-in")
    async def opt_in_recipient(request: Request) -> Response:
        actor, denied = await _authorized(
            request, Action.ACT_AS_RECIPIENT, csrf=True, allow_pending=True
        )
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        repository = _identity_repository(request)
        if repository is None:
            return JSONResponse(
                {"detail": "Recipient controls are unavailable"}, status_code=503
            )
        if not await repository.recipients.opt_in(actor.subject, _now(request)):
            return JSONResponse(
                {"detail": "Recipient consent is already set or unavailable"},
                status_code=409,
            )
        return Response(status_code=204)

    @app.delete(
        "/api/organizer/visits/{visit_id}/recipients/{recipient_id}", status_code=204
    )
    async def remove_visit_recipient(
        visit_id: str, recipient_id: str, request: Request
    ) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        outcome = await gate.remove_visit_recipient(
            visit_id, recipient_id, iso_utc(_now(request))
        )
        return _removal_answer(outcome)

    @app.get("/api/organizer/scheduler/status")
    async def scheduler_status(request: Request) -> Response:
        _, denied = await _authorized(request, Action.ORGANIZE, csrf=False)
        if denied:
            return denied
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        reason = _access_config(
            request, _login_settings(request)
        ).captain_unavailable_reason
        return JSONResponse(
            {
                **await gate.scheduler_status(iso_utc(_now(request))),
                "captain_unavailable_reason": reason.value if reason else None,
            }
        )

    @app.post("/api/organizer/scheduler/recovery-hold", status_code=204)
    async def hold_scheduler_for_reconciliation(request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        await gate.hold_for_reconciliation()
        return Response(status_code=204)

    @app.post("/api/organizer/scheduler/resume", status_code=204)
    async def resume_scheduler_after_reconciliation(request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        try:
            body = await request.json()
        except Exception:
            body = None
        if not isinstance(body, Mapping) or body.get("reconciled") is not True:
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        if not await gate.resume_after_reconciliation(True):
            return api_error(RequestError.SEND_RESUME_REFUSED)
        return Response(status_code=204)

    @app.post("/api/organizer/hospitals/{hospital}/reading-stop/clear", status_code=204)
    async def clear_reading_stop(hospital: str, request: Request) -> Response:
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        try:
            require_registered(hospital)
        except ValueError:
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        if not await gate.clear_reading_stop(hospital, iso_utc(_now(request))):
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        return Response(status_code=204)

    @app.post("/api/organizer/pre-live-read")
    async def start_pre_live_read(request: Request) -> Response:
        """The captain's one read of a real detail page before going live (#426)."""
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        body = await _organizer_body(request) or {}
        page = body.get("page", "detail")
        department = body.get("department_code")
        session = body.get("session")
        if page not in ("detail", "schedule") or (
            page == "detail"
            and (not isinstance(department, str) or not isinstance(session, str))
        ):
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        result = (
            await gate.pre_live_schedule_start(iso_utc(_now(request)))
            if page == "schedule"
            else await gate.pre_live_read(department, session, iso_utc(_now(request)))
        )
        if "error" in result:
            return api_error(result["error"])
        return JSONResponse(result)

    @app.post("/api/organizer/pre-live-read/finish")
    async def finish_pre_live_read(request: Request) -> Response:
        """The captain's page ends its stepped schedule read, with its timings (#427)."""
        actor, denied = await _authorized(request, Action.ORGANIZE, csrf=True)
        if denied:
            return denied
        assert actor is not None  # `_authorized` refused nothing
        if (not_captain := _captain_only_denial(request, actor)) is not None:
            return not_captain
        body = await _organizer_body(request) or {}
        since = body.get("since")
        figures = {name: body.get(name) for name in _PRE_LIVE_FIGURES}
        if not isinstance(since, str) or not all(
            type(value) is int and 0 <= value <= _PRE_LIVE_FIGURE_MAX
            for value in figures.values()
        ):
            return api_error(RequestError.INVALID_REQUEST)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        result = await gate.pre_live_schedule_finish(
            since, json.dumps(figures), iso_utc(_now(request))
        )
        if "error" in result:
            return api_error(result["error"])
        return JSONResponse(result)

    @app.post("/__niy006_test/{operation}")
    async def local_scheduler_test_control(
        operation: str, request: Request
    ) -> Response:
        env = request.scope.get("env")
        if not local_test_mode(env):
            return Response(status_code=404)
        gate = _send_gate(request)
        if gate is None:
            return api_error(RequestError.SERVICE_UNAVAILABLE)
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, Mapping):
            return api_error(RequestError.INVALID_REQUEST)
        if operation == "organizer-session":
            settings = _login_settings(request)
            as_captain = body.get("captain") is True
            session = issue_session(
                _SYNTHETIC_CAPTAIN if as_captain else _SYNTHETIC_ORGANIZER,
                session_role(ActorKind.ORGANIZER),
                settings.session_secret,
                now=int(request.app.state.clock()),
            )
            response = JSONResponse({"issued": True})
            response.set_cookie(
                SESSION_COOKIE_NAME,
                session.value,
                **session_cookie_options(
                    max_age=session.expires_at - int(request.app.state.clock())
                ),
            )
            response.set_cookie(
                CSRF_COOKIE_NAME,
                session.csrf_token,
                **csrf_cookie_options(
                    max_age=session.expires_at - int(request.app.state.clock())
                ),
            )
            return response
        if operation == "pending-recipient-session":
            subject = await gate.seed_pending_test_recipient(
                str(body["recipient_id"]), str(body["now"])
            )
            settings = _login_settings(request)
            now = int(request.app.state.clock())
            session = issue_session(
                subject,
                session_role(ActorKind.RECIPIENT),
                settings.session_secret,
                now=now,
            )
            response = JSONResponse({"issued": True})
            response.set_cookie(
                SESSION_COOKIE_NAME,
                session.value,
                **session_cookie_options(max_age=session.expires_at - now),
            )
            response.set_cookie(
                CSRF_COOKIE_NAME,
                session.csrf_token,
                **csrf_cookie_options(max_age=session.expires_at - now),
            )
            return response
        if operation == "seed":
            seeded = await gate.seed_test_visit(
                str(body["visit_id"]),
                str(body["recipient_id"]),
                str(body["visit_day"]),
                int(body["patient_number"]),
                str(body["now"]),
            )
            return JSONResponse({"seeded": seeded}, status_code=201 if seeded else 409)
        if operation == "observation":
            current = body.get("current_number")
            configured = await gate.set_test_observation(
                int(current) if current is not None else None,
                body.get("trustworthy") is True,
                body.get("progress"),
            )
            return JSONResponse(
                {"configured": configured}, status_code=200 if configured else 400
            )
        if operation == "stop":
            state = await gate.stop_visit(str(body["visit_id"]), str(body["now"]))
            return JSONResponse({"state": state})
        if operation == "remove":
            removal = await gate.remove_visit_recipient(
                str(body["visit_id"]),
                str(body["recipient_id"]),
                str(body["now"]),
            )
            return JSONResponse({"removal": removal})
        if operation == "withdraw":
            withdrawn = await gate.withdraw_recipient(
                str(body["recipient_id"]), str(body["now"])
            )
            return JSONResponse({"withdrawn": withdrawn})
        if operation == "hold":
            await gate.hold_for_reconciliation()
            return JSONResponse({"held": True})
        if operation == "line-mode":
            await gate.set_test_line_mode(str(body["mode"]))
            return Response(status_code=204)
        if operation == "wait-request":
            await gate.wait_test_request_started()
            return Response(status_code=204)
        if operation == "release-request":
            await gate.release_test_request()
            return Response(status_code=204)
        if operation == "tick":
            return JSONResponse(await gate.scheduled_tick(str(body["now"])))
        if operation == "alarm":
            # Fires the alarm now instead of waiting for it (ADR 0005).
            return JSONResponse(await gate.alarm_tick())
        if operation == "snapshot":
            return JSONResponse(await gate.test_snapshot())
        if operation == "restore-shaped":
            return JSONResponse({"restored": await gate.restore_test_state()})
        return Response(status_code=404)

    @app.get("/recipient/consent", name="recipient_consent_page")
    async def recipient_consent_page(request: Request) -> Response:
        """Serve the recipient consent landing page built by the UI build."""
        return await _serve_named_asset(request, "recipient-consent.html")

    @app.api_route(CATCH_ALL_PATHS[0], methods=["POST", "PUT", "PATCH", "DELETE"])
    async def unknown_api_route(request: Request) -> Response:
        """404 for a path no route answers, so a removed route is gone.

        A live route called with the wrong method keeps its 405: this catch-all
        takes such a call from the router, so it hands the 405 back.
        """
        allowed: set[str] = set()
        for route in request.app.routes:
            if route.path in CATCH_ALL_PATHS:
                continue
            match, _ = route.matches(request.scope)
            if match is Match.PARTIAL:
                allowed |= getattr(route, "methods", None) or set()
        if allowed:
            return Response(
                status_code=405, headers={"allow": ", ".join(sorted(allowed))}
            )
        return Response(status_code=404)

    @app.get(CATCH_ALL_PATHS[1])
    async def serve_static_asset(path: str, request: Request) -> Response:
        """Proxy non-API requests to Workers Static Assets after the UI build."""
        return await _serve_named_asset(request, path or "index.html")

    return app


async def _serve_named_asset(request: Request, asset_path: str) -> Response:
    env = request.scope.get("env")
    if env is None:
        resolved = (STATIC_ASSET_ROOT / asset_path).resolve()
        if (
            not resolved.is_relative_to(STATIC_ASSET_ROOT.resolve())
            or not resolved.is_file()
        ):
            return Response(status_code=404)
        return FileResponse(resolved)

    asset_response = await env.ASSETS.fetch(f"https://assets.local/{asset_path}")
    return Response(
        content=await asset_response.bytes(),
        status_code=asset_response.status,
        headers=asset_response.headers,
    )


def _from_another_site(request: Request) -> bool:
    """Whether another site's page sent this request.

    Such a form carries no session cookie (SameSite), so a sign-out from it
    would pass as signed out and clear the organizer's cookies.
    """
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site == "cross-site"
    origin = request.headers.get("origin")
    return (
        origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}"
    )


def _organizer_login_failed(
    failure: OrganizerLoginFailure,
    panel: str | None,
    *,
    switch_account: bool = False,
) -> Response:
    """The organizer's failed sign-in page, its retry keeping the asked panel."""
    query = {SWITCH_ACCOUNT_PARAMETER: "1"} if switch_account else {}
    if panel:
        query[PANEL_PARAMETER] = panel
    retry = f"/auth/line?{urlencode(query)}" if query else "/auth/line"
    return organizer_login_error_page(failure, retry)


def _login_settings(request: Request) -> LineLoginSettings:
    configured = request.app.state.line_login_settings
    if configured is not None:
        return configured
    env = request.scope.get("env")
    test_mode = local_test_mode(env)
    values = {
        name: _binding(env, name)
        for name in (
            "LINE_LOGIN_CHANNEL_ID",
            "LINE_LOGIN_CHANNEL_SECRET",
            "LINE_LOGIN_REDIRECT_URI",
            "SESSION_SIGNING_SECRET",
            "ORGANIZER_LINE_SUBJECTS",
            "CAPTAIN_LINE_ID",
        )
    }
    if test_mode and not values["SESSION_SIGNING_SECRET"]:
        values["SESSION_SIGNING_SECRET"] = "niy006-local-synthetic-session-secret-only"
    if test_mode:
        subjects = set(
            part.strip()
            for part in values["ORGANIZER_LINE_SUBJECTS"].split(",")
            if part.strip()
        )
        subjects.update((_SYNTHETIC_ORGANIZER, _SYNTHETIC_CAPTAIN))
        # The synthetic captain stands in only while no real captain is set.
        if not values["CAPTAIN_LINE_ID"]:
            values["CAPTAIN_LINE_ID"] = _SYNTHETIC_CAPTAIN
        values["ORGANIZER_LINE_SUBJECTS"] = ",".join(subjects)
    settings = LineLoginSettings.from_mapping(values)
    if env is not None and not test_mode:
        # Cookies and callback must return to the same HTTPS origin. Do not trust
        # forwarded headers or redirect a misconfigured deployment elsewhere.
        try:
            callback = urlsplit(settings.redirect_uri)
            same_origin = (
                callback.scheme == request.url.scheme == "https"
                and callback.hostname == request.url.hostname
                and (callback.port or 443) == (request.url.port or 443)
            )
        except ValueError:
            same_origin = False
        if not same_origin:
            settings = replace(settings, redirect_uri="")
    return settings


def _ended_by_removal(visit: Mapping[str, Any]) -> dict[str, str]:
    """A visit a removal would end, as the organizer is asked about it."""
    hospital = str(visit["hospital"])
    department = str(visit["department_code"])
    clinic = None if visit["clinic_code"] is None else str(visit["clinic_code"])
    return {
        "visit_id": str(visit["id"]),
        "date": str(visit["visit_date"]),
        "department_name": department_name(hospital, department),
        "room": clinic_name_parts(hospital, department, clinic)[1] or "",
        "reason": "others_cannot_receive" if visit["others"] else "only_recipient",
    }


async def _confirmed_visit_ids(request: Request) -> frozenset[str] | None:
    """The visit ids a removal says were confirmed; None for a malformed body."""
    if not (await request.body()).strip():
        return frozenset()
    body = await _organizer_body(request)
    if body is None:
        return None
    ids = body.get("confirmed_visit_ids", [])
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        return None
    return frozenset(ids)


async def _organizer_body(request: Request) -> Mapping[str, Any] | None:
    try:
        body = await request.json()
    except Exception:
        return None
    return body if isinstance(body, Mapping) else None


def _version(value: Any) -> int | None:
    """The visit version the organizer saw (#151), or None when it is not one."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


async def _visit_refusal(
    request: Request, visit_id: str, outcome: Mapping[str, Any]
) -> JSONResponse:
    """The answer for a save or Start the send gate refused."""
    if "visit_id" in outcome:
        return api_error(outcome["error"], visit_id=outcome["visit_id"])
    repository = _visit_repository(request)
    if "stale" in outcome and repository is not None:
        return await _stale_refusal(repository, visit_id)
    return api_error(outcome["error"])


async def _current_reasons(
    repository: VisitRepository, visit_id: str
) -> list[dict[str, Any]]:
    """One visit's attention reasons, as the visit list shows them."""
    rows = await repository.organizer_visits()
    attention = await repository.attention_reasons()
    for visit in organizer_visit_view(rows, attention):
        if visit["id"] == visit_id:
            return visit["attention_reasons"]
    return []


async def _stale_refusal(repository: VisitRepository, visit_id: str) -> JSONResponse:
    """Refuse an out-of-date visit and say why it needs attention now (#151)."""
    return api_error(
        RequestError.VISIT_ACTION_NOT_ALLOWED,
        attention_reasons=await _current_reasons(repository, visit_id),
    )


def _visit_input(body: Mapping[str, Any]) -> dict[str, Any] | None:
    try:
        if set(body) - {
            "hospital",
            "date",
            "department_code",
            "clinic_code",
            "session",
            "patient_number",
            "recipient_ids",
        }:
            return None
        hospital = require_registered(str(body["hospital"]))
        clinic_session = ClinicSession(str(body["session"])).value
        visit_day = date.fromisoformat(str(body["date"]))
        department_code = _bounded_code(body["department_code"])
        # Null is a clinic to be chosen (#150); the key itself is required.
        clinic_code = (
            None if body["clinic_code"] is None else _bounded_code(body["clinic_code"])
        )
        patient_number = body["patient_number"]
        recipient_ids = body["recipient_ids"]
        if (
            isinstance(patient_number, bool)
            or not isinstance(patient_number, int)
            or patient_number < 1
        ):
            return None
        if (
            not isinstance(recipient_ids, list)
            or not recipient_ids
            or len(recipient_ids) > 50
        ):
            return None
        if any(
            not isinstance(value, str) or not value or len(value) > 128
            for value in recipient_ids
        ):
            return None
        return {
            "hospital": hospital,
            "visit_day": visit_day,
            "department_code": department_code,
            "clinic_code": clinic_code,
            "clinic_session": clinic_session,
            "patient_number": patient_number,
            "recipient_ids": tuple(recipient_ids),
        }
    except (KeyError, TypeError, ValueError):
        return None


def _draft_input(body: Mapping[str, Any] | None) -> dict[str, Any] | Response:
    """Validate a draft body for every path that saves one, or answer the refusal.

    A registered hospital that cannot be monitored is refused on its own code:
    the setup form already disables it, and this keeps a direct API request from
    saving a draft that Start could never accept.
    """
    parsed = _visit_input(body) if body is not None else None
    if parsed is None:
        return api_error(RequestError.INVALID_REQUEST)
    if capability_of(parsed["hospital"]) is SourceCapability.UNSUPPORTED:
        return api_error(RequestError.HOSPITAL_UNSUPPORTED)
    if parsed["clinic_code"] is None:
        if capability_of(parsed["hospital"]) is not SourceCapability.FULL_SCHEDULE:
            return api_error(RequestError.INVALID_REQUEST)
    elif not is_readable_clinic_code(parsed["hospital"], parsed["clinic_code"]):
        return api_error(RequestError.CLINIC_CODE_UNREADABLE)
    return parsed


def _bounded_code(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 64 or not value.strip():
        raise ValueError("invalid clinic code")
    return value.strip()


def _stop_answer(state: str | None) -> JSONResponse:
    """What every Stop route answers for the send gate's outcome."""
    if state is None:
        return api_error(RequestError.VISIT_NOT_FOUND)
    if state == RequestError.VISIT_ACTION_NOT_ALLOWED:
        return api_error(RequestError.VISIT_ACTION_NOT_ALLOWED)
    return JSONResponse({"state": state})


_REMOVAL_REFUSALS = MappingProxyType(
    {
        RecipientRemoval.VISIT_NOT_FOUND: RequestError.VISIT_NOT_FOUND,
        RecipientRemoval.NOT_ALLOWED: RequestError.VISIT_ACTION_NOT_ALLOWED,
        RecipientRemoval.LAST_REACHABLE: RequestError.LAST_REACHABLE_RECIPIENT,
        RecipientRemoval.STOPPING: RequestError.VISIT_STOPPING,
    }
)


def _removal_answer(outcome: str) -> Response:
    """What the removal route answers for the send gate's outcome.

    The Durable Object RPC delivers the gate's `RecipientRemoval` as a plain `str`.
    """
    removal = RecipientRemoval(outcome)
    if removal is RecipientRemoval.DONE:
        return Response(status_code=204)
    return api_error(_REMOVAL_REFUSALS[removal])


def _binding(env: Any, name: str) -> str:
    value = _binding_value(env, name, "")
    return value if isinstance(value, str) else ""


def _now(request: Request) -> datetime:
    return datetime.fromtimestamp(float(request.app.state.clock()), timezone.utc)


def _store(request: Request) -> CloudflareD1Store | None:
    env = request.scope.get("env")
    if isinstance(env, Mapping):
        binding = env.get("DB")
    else:
        binding = getattr(env, "DB", None) if env is not None else None
    if binding is None:
        return None
    return CloudflareD1Store(binding)


def _identity_repository(request: Request) -> IdentityRepository | None:
    configured = request.app.state.identity_repository
    if configured is not None:
        return configured
    store = _store(request)
    return IdentityRepository(store) if store is not None else None


def _visit_repository(request: Request) -> VisitRepository | None:
    configured = request.app.state.visit_repository
    if configured is not None:
        return configured
    store = _store(request)
    return VisitRepository(store) if store is not None else None


def _paused_services(interruption: str, actor: Actor) -> list[dict[str, Any]]:
    """What the organizer page says is paused, from `send_interruption_rpc`.

    The reason and start time go to the captain only.
    """
    if not interruption:
        return []
    captain_only = json.loads(interruption) if actor.is_captain else {}
    return [{"notice": NoticeCode.SEND_INTERRUPTED.value, **captain_only}]


def _send_gate(request: Request) -> Any | None:
    configured = request.app.state.send_gate
    if configured is not None:
        return configured
    env = request.scope.get("env")
    namespace = _binding_value(env, "SEND_GATE")
    if namespace is None:
        return None
    get_by_name = getattr(namespace, "getByName", None)
    if get_by_name is None:
        return None
    return get_by_name("next-is-you-system")


def _binding_value(env: Any, name: str, default: Any = None) -> Any:
    if isinstance(env, Mapping):
        return env.get(name, default)
    return getattr(env, name, default) if env is not None else default


def _friendship_client(request: Request) -> LineFriendshipClient | None:
    configured = request.app.state.friendship_client
    return configured if configured is not None else WorkersLineFriendshipClient()


async def _authorized(
    request: Request,
    action: Action,
    *,
    csrf: bool,
    allow_pending: bool = False,
):
    """Ask the access module; return (actor, None) or (None, refusal response)."""
    access_config = _access_config(request, _login_settings(request))
    decision = await authorize(
        action,
        config=access_config,
        session_cookie=request.cookies.get(SESSION_COOKIE_NAME, ""),
        csrf_header=request.headers.get("x-csrf-token"),
        now=int(request.app.state.clock()),
        csrf=csrf,
        identity=(
            _identity_repository(request) if action is Action.ACT_AS_RECIPIENT else None
        ),
        allow_pending=allow_pending,
    )
    if decision.refusal is None:
        return decision.actor, None
    return None, access_refusal_error(decision.refusal)


def _access_config(request: Request, config: LineLoginSettings) -> AccessConfig:
    return AccessConfig(
        session_secret=config.session_secret,
        organizer_subjects=config.organizer_subjects,
        captain_subject=config.captain_subject,
        login_ready=local_test_mode(request.scope.get("env")) or config.ready,
    )


def _captain_only_denial(request: Request, actor: Actor) -> Response | None:
    """The 403 for a captain-only action this actor may not take, else None."""
    config = _access_config(request, _login_settings(request))
    if config.captain_unavailable_reason is not None:
        return api_error(RequestError.CAPTAIN_NOT_CONFIGURED)
    if not may_change_send_interruption(actor):
        return api_error(RequestError.NOT_CAPTAIN)
    return None


def _clear_login_cookie(response: Response) -> None:
    response.delete_cookie(
        LOGIN_TRANSACTION_COOKIE_NAME,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax"
    )
    response.delete_cookie(
        CSRF_COOKIE_NAME, path="/", secure=True, httponly=False, samesite="lax"
    )


app = create_app()


async def run_cron(env: Any) -> None:
    """The Cron is only a watchdog for the send gate's alarm (ADR 0005).

    The alarm runs every tick. A Cron invocation cut short here cannot cancel
    or split a tick, because it never waits on one.
    """
    gate = _binding_value(env, "SEND_GATE").getByName("next-is-you-system")
    await gate.ensure_alarm()


if asgi is not None:
    ASGIEntrypoint = asgi.entrypoint(app)

    class Default(ASGIEntrypoint):
        async def scheduled(self, controller, env, ctx):
            await run_cron(self.env)
