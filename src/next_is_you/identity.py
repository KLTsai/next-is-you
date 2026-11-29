"""Invitation and recipient identity persistence operations."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from next_is_you.recipient_lifecycle import RecipientLifecycle, may_receive
from next_is_you.storage import SqlStore, Statement, iso_utc


INVITATION_TTL = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class Invitation:
    token: str
    expires_at: datetime


def hash_invitation(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class IdentityRepository:
    def __init__(self, store: SqlStore) -> None:
        self._store = store
        self.recipients = RecipientLifecycle(store)

    async def create_invitation(
        self, organizer: str, member_label: str, now: datetime
    ) -> Invitation:
        token = secrets.token_urlsafe(32)
        expires_at = now + INVITATION_TTL
        await self._store.execute(
            Statement(
                "INSERT INTO invitations (token_hash, expires_at, created_by, created_at, member_label) VALUES (?, ?, ?, ?, ?)",
                (
                    hash_invitation(token),
                    iso_utc(expires_at),
                    organizer,
                    iso_utc(now),
                    member_label,
                ),
            )
        )
        return Invitation(token, expires_at)

    async def invitation_is_valid(self, token: str, now: datetime) -> bool:
        rows = await self._store.fetch_all(
            Statement(
                "SELECT 1 FROM invitations WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
                (hash_invitation(token), iso_utc(now)),
            )
        )
        return bool(rows)

    async def recipient_is_active(self, line_subject: str) -> bool:
        rows = await self._store.fetch_all(
            Statement(
                f"SELECT 1 FROM recipients WHERE line_subject = ? AND {may_receive()}",
                (line_subject,),
            )
        )
        return bool(rows)

    async def recipient_is_pending(self, line_subject: str) -> bool:
        rows = await self._store.fetch_all(
            Statement(
                "SELECT 1 FROM recipients WHERE line_subject = ? AND active = 0",
                (line_subject,),
            )
        )
        return bool(rows)

    async def recipient_display_name(self, line_subject: str) -> str | None:
        rows = await self._store.fetch_all(
            Statement(
                "SELECT display_name FROM recipients WHERE line_subject = ?",
                (line_subject,),
            )
        )
        return str(rows[0]["display_name"]) if rows else None

    async def recipient_id(
        self, line_subject: str, *, active: bool | None = None
    ) -> str | None:
        predicate = "" if active is None else " AND active = ?"
        values = (line_subject,) if active is None else (line_subject, int(active))
        rows = await self._store.fetch_all(
            Statement(
                f"SELECT id FROM recipients WHERE line_subject = ?{predicate}", values
            )
        )
        return str(rows[0]["id"]) if rows else None

    async def recipient_subject(self, recipient_id: str) -> str | None:
        rows = await self._store.fetch_all(
            Statement(
                f"SELECT line_subject FROM recipients WHERE id = ? AND {may_receive()}",
                (recipient_id,),
            )
        )
        return str(rows[0]["line_subject"]) if rows else None
