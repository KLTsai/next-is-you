"""Fakes and request helpers for the LINE identity route tests."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from httpx import AsyncClient
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.line_login import VerifiedLineIdentity
from next_is_you.line_messaging import FriendshipResult
from next_is_you.persistence import VisitRepository
from next_is_you.recipient_lifecycle import FriendshipCheck


SECRET = "local-test-secret-with-at-least-32-bytes"


class FakeOAuth:
    def __init__(self, subject: str = "line-recipient") -> None:
        self.subject = subject

    async def verify_login(self, **_kwargs):
        return VerifiedLineIdentity(self.subject, "transient-user-token")


class FakeFriendship:
    def __init__(self, result: bool | None | Exception = True) -> None:
        self.result = result
        self.tokens: list[str] = []

    async def check_friendship(self, user_access_token: str) -> FriendshipResult:
        self.tokens.append(user_access_token)
        if isinstance(self.result, Exception):
            raise self.result
        return FriendshipResult(self.result)


class FakeSendGate:
    def __init__(self, visits: VisitRepository) -> None:
        self.visits = visits
        self.held = False

    async def withdraw_recipient(self, recipient_id: str, _now: str) -> bool:
        return await self.visits.recipients.withdraw(recipient_id)

    async def withdraw_recipient_rpc(self, request_json: str) -> str:
        # No visit runs in these route tests, so nothing needs confirming.
        recipient_id = json.loads(request_json)["recipient_id"]
        await self.visits.recipients.withdraw(recipient_id)
        return json.dumps({"ended_visit_ids": []})

    async def organizer_signed_in(
        self, line_subject: str, now: str, check: str
    ) -> None:
        await self.visits.recipients.organizer_signed_in(
            line_subject, datetime.fromisoformat(now), FriendshipCheck(check)
        )

    async def hold_for_reconciliation(self) -> bool:
        self.held = True
        return True

    async def resume_after_reconciliation(self, reconciled: bool) -> bool:
        if not reconciled or not self.held:
            return False
        self.held = False
        return True


def run(coroutine):
    return asyncio.run(coroutine)


def set_session(client: AsyncClient, subject: str, role: str, now: int = 1_000) -> None:
    session = issue_session(subject, role, SECRET, now=now)
    client.cookies.set(
        SESSION_COOKIE_NAME, session.value, domain="family.example", path="/"
    )
    client.cookies.set(
        CSRF_COOKIE_NAME, session.csrf_token, domain="family.example", path="/"
    )


def csrf(client: AsyncClient) -> dict[str, str]:
    return {"x-csrf-token": client.cookies[CSRF_COOKIE_NAME]}
