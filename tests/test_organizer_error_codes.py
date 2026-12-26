"""Every organizer API error answers a catalog code with the catalog's status (#429).

No organizer action reaches the generic 操作未完成 text from a backend answer, so
no organizer API error response may carry a bare `detail`. The sweep asks every
organizer route for each way it can fail and checks the answer against the
catalog; the cases after it pin the codes the issue names.

Fixture/mock evidence: the real Worker app over a local database, no network.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, csrf, set_session
from local_d1 import LocalD1, LocalStore
from next_is_you import hospital_registry
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from next_is_you.request_errors import status_of
from send_gate_support import make_gate
from synthetic_hospital import SYNTHETIC_ID, synthetic_entry
from worker import create_app

ORGANIZER = "line-organizer"
CAPTAIN = "line-captain"
SETTINGS = {
    "line_login_channel_id": "local-channel",
    "line_login_channel_secret": "local-channel-secret",
    "line_login_redirect_uri": "https://family.example/auth/line/callback",
    "session_secret": SECRET,
    "organizer_subjects": {ORGANIZER, CAPTAIN},
    "captain_subject": CAPTAIN,
}
INVITATIONS = ("POST", "/api/organizer/invitations")
RESUME = ("POST", "/api/organizer/scheduler/resume")
TEST_GATE_ENV = {"NIY006_LOCAL_TEST_MODE": "1", "NIY_ENVIRONMENT": "local-test"}

TEST_GATE_OPERATIONS = ("seed", "stop", "remove", "snapshot")


class WithEnv:
    """The Worker app with the local test mode on, as the browser journeys run it."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        await self.app({**scope, "env": TEST_GATE_ENV}, receive, send)


def build(*, bound: bool, local_test: bool = False):
    store = LocalStore(LocalD1())
    arguments: dict[str, Any] = {"settings": SETTINGS, "clock": lambda: 1_000}
    if bound:
        arguments |= {
            "identity_repository": IdentityRepository(store),
            "visit_repository": VisitRepository(store),
            "send_gate": make_gate(LocalD1()),
        }
    app = create_app(**arguments)
    return WithEnv(app) if local_test else app


def client(app) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="https://family.example"
    )


def body(response) -> Any:
    return response.json() if response.content else None


def assert_catalog_answer(response, context: str) -> None:
    """The answer carries a catalog code and the status the catalog gives it.

    A 404 for a path no route serves has no body; one that carries a `detail`
    (or anything else that is not a catalog answer) fails like any other.
    """
    if response.status_code == 404 and not response.content:
        return
    answer = body(response)
    assert isinstance(answer, dict) and set(answer) == {"error"}, (
        f"{context}: {response.status_code} {answer!r} carries no catalog code"
    )
    code = answer["error"]["code"]
    assert response.status_code == status_of(code), (
        f"{context}: {code} answered {response.status_code}, the catalog says "
        f"{status_of(code)}"
    )


# Sign-out is not under /api/organizer/, and the organizer page calls it.
LOGOUT = ("POST", "/auth/logout")


def organizer_routes(app) -> list[tuple[str, str]]:
    inner = app.app if isinstance(app, WithEnv) else app
    return [
        (method, route.path)
        for route in inner.routes
        if route.path.startswith("/api/organizer/")
        for method in sorted(route.methods - {"HEAD", "OPTIONS"})
    ] + [LOGOUT]


def filled(path: str) -> str:
    return path.replace("{", "").replace("}", "")


async def failures(app, method: str, path: str):
    """Every way one route can refuse, as (context, response)."""
    url = filled(path)
    answers = []
    async with client(app) as browser:
        answers.append(("signed out", await browser.request(method, url)))
        set_session(browser, "line-former", "organizer")
        answers.append(
            (
                "not an organizer",
                await browser.request(method, url, headers=csrf(browser)),
            )
        )
        set_session(browser, ORGANIZER, "organizer")
        answers.append(
            (
                "page expired",
                await browser.request(method, url, headers={"x-csrf-token": "stale"}),
            )
        )
        for name, content in (
            ("no body", None),
            ("bad json", b"{"),
            ("json that is not an object", b"[]"),
            ("empty object", b"{}"),
        ):
            # A call that succeeds (sign-out) clears the session: sign in again.
            set_session(browser, ORGANIZER, "organizer")
            answers.append(
                (
                    name,
                    await browser.request(
                        method, url, headers=csrf(browser), content=content
                    ),
                )
            )
    return [(f"{method} {path} {name}", response) for name, response in answers]


@pytest.mark.parametrize("bound", [True, False], ids=["bound", "nothing bound"])
def test_no_organizer_api_error_answers_a_bare_detail(bound):
    app = build(bound=bound)
    routes = organizer_routes(app)
    assert len(routes) >= 15, f"the sweep found too few routes: {routes}"

    async def sweep():
        checked = 0
        for method, path in routes:
            for context, response in await failures(app, method, path):
                if response.status_code >= 400:
                    assert_catalog_answer(response, context)
                    checked += 1
        return checked

    assert asyncio.run(sweep()) > len(routes)


@pytest.mark.parametrize("operation", TEST_GATE_OPERATIONS)
def test_the_local_test_gate_routes_answer_catalog_codes(operation):
    async def refuse():
        async with client(build(bound=False, local_test=True)) as browser:
            no_gate = await browser.post(f"/__niy006_test/{operation}", json={})
        async with client(build(bound=True, local_test=True)) as browser:
            not_an_object = await browser.post(
                f"/__niy006_test/{operation}", content=b"[]"
            )
        return no_gate, not_an_object

    no_gate, not_an_object = asyncio.run(refuse())
    assert (no_gate.status_code, body(no_gate)) == (
        503,
        {"error": {"code": "service_unavailable"}},
    )
    assert (not_an_object.status_code, body(not_an_object)) == (
        400,
        {"error": {"code": "invalid_request"}},
    )


async def invite(app, **request):
    async with client(app) as browser:
        set_session(browser, ORGANIZER, "organizer")
        return await browser.post(INVITATIONS[1], headers=csrf(browser), **request)


def test_invitation_create_answers_service_unavailable_without_its_repository():
    response = asyncio.run(invite(build(bound=False), json={"member_label": "Mom"}))
    assert (response.status_code, body(response)) == (
        503,
        {"error": {"code": "service_unavailable"}},
    )


@pytest.mark.parametrize(
    "request_arguments",
    [
        {"content": b"{"},
        {"content": b""},
        {"json": {"member_label": "x" * 41}},
        {"json": {"member_label": 7}},
    ],
    ids=["bad json", "empty body", "label over 40 characters", "label not text"],
)
def test_invitation_create_answers_invalid_request_for_a_bad_request(
    request_arguments,
):
    response = asyncio.run(invite(build(bound=True), **request_arguments))
    assert (response.status_code, body(response)) == (
        400,
        {"error": {"code": "invalid_request"}},
    )


WITHDRAW = "/api/organizer/recipients/someone/withdraw"


async def withdraw(app):
    async with client(app) as browser:
        set_session(browser, ORGANIZER, "organizer")
        return await browser.post(WITHDRAW, headers=csrf(browser))


def test_removal_from_the_recipient_list_answers_service_unavailable_without_the_gate():
    response = asyncio.run(withdraw(build(bound=False)))
    assert (response.status_code, body(response)) == (
        503,
        {"error": {"code": "service_unavailable"}},
    )


def test_removing_someone_who_is_not_on_the_recipient_list_answers_done():
    response = asyncio.run(withdraw(build(bound=True)))
    assert (response.status_code, response.content) == (204, b"")


async def resume(app, **request):
    async with client(app) as browser:
        set_session(browser, CAPTAIN, "organizer")
        return await browser.post(RESUME[1], headers=csrf(browser), **request)


def test_the_resume_route_answers_invalid_request_for_a_missing_confirmation():
    response = asyncio.run(resume(build(bound=True), json={"reconciled": False}))
    assert (response.status_code, body(response)) == (
        400,
        {"error": {"code": "invalid_request"}},
    )


def test_the_resume_route_answers_service_unavailable_when_the_gate_is_missing():
    response = asyncio.run(resume(build(bound=False), json={"reconciled": True}))
    assert (response.status_code, body(response)) == (
        503,
        {"error": {"code": "service_unavailable"}},
    )


def test_the_resume_route_answers_success_when_sending_is_not_interrupted():
    response = asyncio.run(resume(build(bound=True), json={"reconciled": True}))
    assert response.status_code == 204


def test_the_resume_route_answers_send_resume_refused_while_the_interruption_stays():
    async def resume_with_an_unreadable_send_record():
        database = LocalD1()
        gate = make_gate(database)
        assert await gate.hold_for_reconciliation()
        database.fail_batches("FROM outbound_events")
        app = build(bound=True)
        app.state.send_gate = gate
        response = await resume(app, json={"reconciled": True})
        assert await gate.send_interruption_rpc() != ""
        return response

    response = asyncio.run(resume_with_an_unreadable_send_record())
    assert (response.status_code, body(response)) == (
        409,
        {"error": {"code": "send_resume_refused"}},
    )


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/organizer/recipients"),
        ("DELETE", "/api/organizer/visits"),
        ("PUT", "/api/healthz"),
        ("PATCH", "/api/organizer/visits/v1/stop"),
    ],
)
def test_the_wrong_method_on_a_live_api_route_answers_405_not_404(method, path):
    async def call():
        async with client(build(bound=True)) as browser:
            return await browser.request(method, path)

    response = asyncio.run(call())
    assert response.status_code == 405


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_a_path_that_matches_no_api_route_answers_404(method):
    async def call():
        async with client(build(bound=True)) as browser:
            return await browser.request(method, "/api/organizer/nothing/here")

    assert asyncio.run(call()).status_code == 404


DRAFT = {
    "hospital": "ntuh-main",
    "date": "2099-01-05",
    "department_code": "MED",
    "clinic_code": "01/MED-A/OPD",
    "session": "morning",
    "patient_number": 45,
    "recipient_ids": ["nobody"],
}
UNKNOWN_VISIT = "/api/organizer/visits/unknown"
# An edit and a Start carry the visit version the organizer saw (#151).
SEEN = {"version": 1}
DRAFT_EDIT = DRAFT | SEEN


@pytest.mark.parametrize(
    ("method", "path", "request_body", "status", "code"),
    [
        ("GET", f"{UNKNOWN_VISIT}/correction?version=1", None, 404, "visit_not_found"),
        # The edit answers one code for a missing visit and one that cannot change.
        ("PATCH", UNKNOWN_VISIT, DRAFT_EDIT, 409, "visit_action_not_allowed"),
        ("POST", f"{UNKNOWN_VISIT}/start", SEEN, 404, "visit_not_found"),
        ("POST", f"{UNKNOWN_VISIT}/stop", None, 404, "visit_not_found"),
        ("DELETE", f"{UNKNOWN_VISIT}/recipients/nobody", None, 404, "visit_not_found"),
        ("POST", "/api/organizer/visits", DRAFT, 409, "ineligible_recipients"),
    ],
    ids=[
        "correction of an unknown visit",
        "edit of a visit that is not there",
        "start of an unknown visit",
        "stop of an unknown visit",
        "removal from an unknown visit",
        "draft for recipients who cannot be notified",
    ],
)
def test_a_domain_refusal_answers_its_catalog_code(
    method, path, request_body, status, code
):
    async def call():
        async with client(build(bound=True)) as browser:
            set_session(browser, ORGANIZER, "organizer")
            return await browser.request(
                method, path, headers=csrf(browser), json=request_body
            )

    response = asyncio.run(call())
    assert (response.status_code, body(response)) == (
        status,
        {"error": {"code": code}},
    )
    assert_catalog_answer(response, f"{method} {path}")


# A clinic code the hospital reader cannot parse is refused when saved (#149).
# 2099 is far past any clinic schedule's end date, so no schedule could refuse
# the code for the save.
UNREADABLE = {**DRAFT, "clinic_code": "03/合成醫師甲"}


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", "/api/organizer/visits"), ("PATCH", UNKNOWN_VISIT)],
    ids=["save", "update"],
)
@pytest.mark.parametrize(
    "clinic_code", ["MED-A", "03/合成醫師甲", "03//角膜", "/合成醫師甲/角膜"]
)
def test_an_unreadable_clinic_code_is_refused_and_nothing_is_stored(
    method: str, path: str, clinic_code: str
) -> None:
    app = build(bound=True)

    async def call():
        async with client(app) as browser:
            set_session(browser, ORGANIZER, "organizer")
            answer = await browser.request(
                method,
                path,
                json={**UNREADABLE, "clinic_code": clinic_code}
                | (SEEN if method == "PATCH" else {}),
                headers=csrf(browser),
            )
            listed = await browser.get("/api/organizer/visits")
            return answer, listed

    answer, listed = asyncio.run(call())

    assert answer.status_code == 400
    assert answer.json() == {"error": {"code": "clinic_code_unreadable"}}
    assert listed.json()["visits"] == []


# A null clinic code is a clinic to be chosen (#150): only a hospital with a
# clinic schedule saves one, through both save paths, and it stays null.
TO_BE_CHOSEN = {**DRAFT, "clinic_code": None, "recipient_ids": ["family"]}


def one_database():
    """The app and its send gate over one database holding one recipient."""
    database = LocalD1()
    store = LocalStore(database)
    store.connection.execute(
        """INSERT INTO recipients (id, line_subject, display_name, consented_at,
        friendship_checked_at, active, created_at)
        VALUES ('family', 'U00000000000000000000000000000001', 'Family',
        '2026-09-27T00:00:00Z', '2026-09-27T00:00:00Z', 1, '2026-09-27T00:00:00Z')"""
    )
    return create_app(
        settings=SETTINGS,
        clock=lambda: 1_000,
        identity_repository=IdentityRepository(store),
        visit_repository=VisitRepository(store),
        send_gate=make_gate(database),
    )


def test_a_clinic_code_with_a_blank_type_is_saved_as_typed() -> None:
    app = one_database()

    async def call():
        async with client(app) as browser:
            set_session(browser, ORGANIZER, "organizer")
            saved = await browser.post(
                "/api/organizer/visits",
                json={**TO_BE_CHOSEN, "clinic_code": "03/合成醫師甲/"},
                headers=csrf(browser),
            )
            listed = await browser.get("/api/organizer/visits")
            return saved, listed

    saved, listed = asyncio.run(call())

    assert saved.status_code == 201
    [visit] = listed.json()["visits"]
    assert visit["clinic_code"] == "03/合成醫師甲/"
    assert visit["clinic_picker_name"] == "03 · 合成醫師甲"


def test_a_clinic_to_be_chosen_is_saved_updated_and_listed_as_null() -> None:
    app = one_database()

    async def call():
        async with client(app) as browser:
            set_session(browser, ORGANIZER, "organizer")
            saved = await browser.post(
                "/api/organizer/visits", json=TO_BE_CHOSEN, headers=csrf(browser)
            )
            updated = await browser.patch(
                f"/api/organizer/visits/{saved.json()['id']}",
                json={**TO_BE_CHOSEN, "patient_number": 86} | SEEN,
                headers=csrf(browser),
            )
            listed = await browser.get("/api/organizer/visits")
            return saved, updated, listed

    saved, updated, listed = asyncio.run(call())

    assert (saved.status_code, updated.status_code) == (201, 200)
    assert [
        (visit["clinic_code"], visit["patient_number"])
        for visit in listed.json()["visits"]
    ] == [(None, 86)]


def test_a_hospital_without_a_clinic_schedule_needs_a_clinic_code(
    monkeypatch,
) -> None:
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY, SYNTHETIC_ID, synthetic_entry(None)
    )

    async def call():
        async with client(one_database()) as browser:
            set_session(browser, ORGANIZER, "organizer")
            return await browser.post(
                "/api/organizer/visits",
                json={**TO_BE_CHOSEN, "hospital": SYNTHETIC_ID},
                headers=csrf(browser),
            )

    answer = asyncio.run(call())

    assert answer.status_code == 400
    assert answer.json() == {"error": {"code": "invalid_request"}}
