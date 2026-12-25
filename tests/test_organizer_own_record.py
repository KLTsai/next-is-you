"""An organizer's own record keeps working, and the page says when it cannot (#488)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient

from line_identity_support import SECRET, FakeFriendship, FakeOAuth, csrf
from local_d1 import LocalD1
from next_is_you.identity import IdentityRepository
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from send_gate_support import make_gate
from worker import create_app

CAPTAIN = "line-captain"
OTHER = "line-second-organizer"


class Deployment:
    """One database, with a client per organizer who signs in to it."""

    def __init__(self) -> None:
        database = LocalD1()
        self.gate = make_gate(database)
        self.store = CloudflareD1Store(database)
        self.identity = IdentityRepository(self.store)

    def client(self, subject: str, friendship) -> AsyncClient:
        visits = VisitRepository(self.store)
        app = create_app(
            settings={
                "line_login_channel_id": "local-channel",
                "line_login_channel_secret": "local-channel-secret",
                "line_login_redirect_uri": "https://family.example/auth/line/callback",
                "session_secret": SECRET,
                "organizer_subjects": {CAPTAIN, OTHER},
                "captain_subject": CAPTAIN,
            },
            line_client=FakeOAuth(subject),
            friendship_client=friendship,
            identity_repository=self.identity,
            visit_repository=visits,
            send_gate=self.gate,
            clock=lambda: 1_000,
        )
        return AsyncClient(
            transport=ASGITransport(app=app), base_url="https://family.example"
        )


async def sign_in(http: AsyncClient) -> None:
    start = await http.get("/auth/line")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    response = await http.get(
        "/auth/line/callback", params={"code": "local-code", "state": state}
    )
    assert response.status_code == 303


async def roster(http: AsyncClient) -> dict:
    response = await http.get("/api/organizer/recipients")
    assert response.status_code == 200
    assert CAPTAIN not in response.text and OTHER not in response.text
    return response.json()


async def remove_own(http: AsyncClient) -> None:
    (own,) = (await roster(http))["recipients"]
    response = await http.post(
        f"/api/organizer/recipients/{own['id']}/withdraw", headers=csrf(http)
    )
    assert response.status_code == 204


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unanswered",
    [
        FakeFriendship(TimeoutError("LINE did not answer")),
        FakeFriendship(None),
        None,
    ],
)
async def test_a_check_with_no_answer_keeps_the_verified_friendship(unanswered):
    deployment = Deployment()
    async with deployment.client(CAPTAIN, FakeFriendship(True)) as http:
        await sign_in(http)
        assert (await roster(http))["own_record"] is None
    async with deployment.client(CAPTAIN, unanswered) as http:
        await sign_in(http)
        answer = await roster(http)
    assert await deployment.identity.recipient_is_active(CAPTAIN)
    assert len(answer["recipients"]) == 1
    assert answer["own_record"] == "check_failed"


@pytest.mark.asyncio
async def test_not_a_friend_clears_the_friendship_and_friend_restores_it():
    deployment = Deployment()
    friendship = FakeFriendship(True)
    async with deployment.client(CAPTAIN, friendship) as http:
        await sign_in(http)
        friendship.result = False
        await sign_in(http)
        assert not await deployment.identity.recipient_is_active(CAPTAIN)
        assert (await roster(http))["own_record"] == "not_friend"
        friendship.result = True
        await sign_in(http)
        assert await deployment.identity.recipient_is_active(CAPTAIN)
        assert (await roster(http))["own_record"] is None


@pytest.mark.asyncio
async def test_a_friendship_never_answered_is_never_verified():
    deployment = Deployment()
    async with deployment.client(CAPTAIN, FakeFriendship(None)) as http:
        await sign_in(http)
        assert (await roster(http))["own_record"] == "never_verified"


@pytest.mark.asyncio
async def test_the_captain_puts_back_themselves_and_another_organizer(capsys):
    deployment = Deployment()
    friendship = FakeFriendship(True)
    async with (
        deployment.client(CAPTAIN, friendship) as captain,
        deployment.client(OTHER, friendship) as other,
    ):
        await sign_in(captain)
        await remove_own(captain)
        await sign_in(other)
        await remove_own(other)

        answer = await roster(captain)
        assert answer["own_record"] == "withdrawn"
        removed = answer["withdrawn_organizers"]
        assert sorted(item["is_self"] for item in removed) == [False, True]
        # Only the captain is offered anyone to put back.
        assert (await roster(other))["withdrawn_organizers"] == []
        assert (await roster(other))["own_record"] == "withdrawn"

        for item in removed:
            url = f"/api/organizer/withdrawn-organizers/{item['key']}/put-back"
            assert (await captain.post(url, headers=csrf(captain))).status_code == 204
            # Already back is done too, not an error.
            assert (await captain.post(url, headers=csrf(captain))).status_code == 204

        answer = await roster(captain)
        assert answer["withdrawn_organizers"] == []
        assert answer["own_record"] == "never_verified"
        for subject, http in ((CAPTAIN, captain), (OTHER, other)):
            await sign_in(http)
            assert await deployment.identity.recipient_is_active(subject)
    out = capsys.readouterr().out
    assert CAPTAIN not in out and OTHER not in out


@pytest.mark.asyncio
async def test_an_organizer_who_is_not_the_captain_cannot_put_anyone_back():
    deployment = Deployment()
    friendship = FakeFriendship(True)
    async with (
        deployment.client(CAPTAIN, friendship) as captain,
        deployment.client(OTHER, friendship) as other,
    ):
        await sign_in(other)
        await remove_own(other)
        await sign_in(captain)
        (item,) = (await roster(captain))["withdrawn_organizers"]

        refused = await other.post(
            f"/api/organizer/withdrawn-organizers/{item['key']}/put-back",
            headers=csrf(other),
        )

        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "not_captain"
        assert (await roster(captain))["withdrawn_organizers"] == [item]
