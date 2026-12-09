"""An organizer's sign-in never changes the send record outside the send gate (#434)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from line_identity_support import FakeFriendship
from local_d1 import LocalD1
from next_is_you.organizer_recipient import record_organizer_sign_in
from send_gate_support import make_gate, seed, set_checked_in, tick

ORGANIZER = "line-organizer"
NOW = datetime(2026, 9, 27, 13, 0, tzinfo=timezone.utc)


async def _gate_with_organizer_recipient(state: str):
    database = LocalD1()
    gate = make_gate(database)
    await seed(gate)
    await set_checked_in(gate, 12)
    database.connection.execute(
        "UPDATE recipients SET line_subject = ?, is_organizer = 1 WHERE id = 'r1'",
        (ORGANIZER,),
    )
    if state != "active":
        database.connection.execute(
            """UPDATE visits SET state = 'ended', end_reason = 'organizer_stopped',
            ended_at = '2026-09-27T12:59:00Z', delete_after = '2026-09-29T12:59:00Z'
            WHERE id = 'v1'"""
        )
    # The setup edits above are the test's own: reconcile so the gate saves them.
    assert await gate.hold_for_reconciliation()
    assert await gate.resume_after_reconciliation(True)
    await tick(gate)
    assert await gate.sending_interrupted() is False
    return database, gate


def _checked_at(database: LocalD1):
    return database.connection.execute(
        "SELECT friendship_checked_at FROM recipients WHERE line_subject = ?",
        (ORGANIZER,),
    ).fetchone()[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["active", "ended"])
async def test_signing_in_again_does_not_interrupt_sending(state: str) -> None:
    database, gate = await _gate_with_organizer_recipient(state)

    for step, result in enumerate((True, False, None, True), start=1):
        await record_organizer_sign_in(
            gate,
            FakeFriendship(result),
            line_subject=ORGANIZER,
            user_access_token="t",
            now=NOW + timedelta(minutes=step),
        )
        await tick(gate, (NOW + timedelta(minutes=step, seconds=30)).isoformat())

        assert await gate.sending_interrupted() is False
        assert (_checked_at(database) is not None) is (result is True)


@pytest.mark.asyncio
async def test_a_failed_gate_call_still_completes_and_logs_without_the_identity(
    capsys,
) -> None:
    class Failing:
        async def organizer_signed_in(self, *_args) -> None:
            raise RuntimeError(f"{ORGANIZER} transient-token")

    friend = await record_organizer_sign_in(
        Failing(),
        FakeFriendship(True),
        line_subject=ORGANIZER,
        user_access_token="transient-token",
        now=NOW,
    )

    out = capsys.readouterr().out
    assert friend is True
    assert json.loads(out)["reason"] == "record_failed"
    assert ORGANIZER not in out and "transient" not in out
