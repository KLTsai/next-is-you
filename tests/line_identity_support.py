"""Fakes and request helpers for the LINE identity route tests."""

from __future__ import annotations

import asyncio
from datetime import datetime
from httpx import AsyncClient
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.line_login import VerifiedLineIdentity
from next_is_you.line_messaging import FriendshipResult
from next_is_you.persistence import VisitRepository


SECRET = "local-test-secret-with-at-least-32-bytes"


class FakeOAuth:
    def __init__(self, subject: str = "line-recipient") -> None:
        self.subject = subject

    async def verify_login(self, **_kwargs):
        return VerifiedLineIdentity(self.subject, "transient-user-token")


class FakeFriendship:
    def __init__(self, result: bool | None = True) -> None:
        self.result = result
        self.tokens: list[str] = []

    async def check_friendship(self, user_access_token: str) -> FriendshipResult:
        self.tokens.append(user_access_token)
        return FriendshipResult(self.result)


class FakeSendGate:
    def __init__(self, visits: VisitRepository) -> None:
        self.visits = visits
        self.held = False

    async def add_visit_recipient(
        self, visit_id: str, recipient_id: str, now: datetime
    ) -> bool:
        return await self.visits.add_recipient(visit_id, recipient_id, now)

    async def withdraw_recipient(self, recipient_id: str, _now: str) -> bool:
        return await self.visits.recipients.withdraw(recipient_id)

    async def organizer_signed_in(
        self, line_subject: str, now: str, friendship_checked_at: str | None
    ) -> None:
        await self.visits.recipients.organizer_signed_in(
            line_subject,
            datetime.fromisoformat(now),
            None
            if friendship_checked_at is None
            else datetime.fromisoformat(friendship_checked_at),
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
