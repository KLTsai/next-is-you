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
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import VisitRepository
from next_is_you.request_errors import status_of
from send_gate_support import make_gate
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
    """The answer carries a catalog code and the status the catalog gives it."""
    answer = body(response)
    assert isinstance(answer, dict) and set(answer) == {"error"}, (
        f"{context}: {response.status_code} {answer!r} carries no catalog code"
    )
    code = answer["error"]["code"]
    assert response.status_code == status_of(code), (
        f"{context}: {code} answered {response.status_code}, the catalog says "
        f"{status_of(code)}"
    )


def organizer_routes(app) -> list[tuple[str, str]]:
    inner = app.app if isinstance(app, WithEnv) else app
    return [
        (method, route.path)
        for route in inner.routes
        if route.path.startswith("/api/organizer/")
        for method in sorted(route.methods - {"HEAD", "OPTIONS"})
    ]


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
    assert len(routes) >= 14, f"the sweep found too few routes: {routes}"

    async def sweep():
        checked = 0
        for method, path in routes:
            for context, response in await failures(app, method, path):
                if response.status_code >= 400 and response.status_code != 404:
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


def test_the_resume_route_answers_send_resume_refused_while_the_interruption_stays():
    # Nothing was interrupted, so the gate has nothing to end and refuses.
    response = asyncio.run(resume(build(bound=True), json={"reconciled": True}))
    assert (response.status_code, body(response)) == (
        409,
        {"error": {"code": "send_resume_refused"}},
    )
