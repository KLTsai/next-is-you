"""A number called between two reads is reported as maybe called (#487).

Evidence: fixture/mock. Real detail pages of 眼科部 09診 on the afternoon of
2026-11-20 (ADR 0006), read by the NTUH reader through the tick entry. Number 28,
the last of the session, was 看診中 at 14:35, which no read here catches, and
未報到 again from 14:45, with 已叫最大號 28 throughout. The list card and the
recipients are invented.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you.persistence import CloudflareD1Store
from next_is_you.storage import Statement
from ntuh_captures_support import before_the_call, capture
from ntuh_reader_support import TwoPageSource, gate_with_visit, seed_ntuh_at
from ntuh_reads import card, listing, served
from tick_read_support import queued

BEFORE = "detail_oph09_not_checked_in_2026-11-20_1425.html"
AFTER = "detail_oph09_not_checked_in_2026-11-20_1445.html"


def at(hour: int, minute: int) -> str:
    taipei = timezone(timedelta(hours=8))
    return datetime(2026, 11, 20, hour, minute, tzinfo=taipei).isoformat()


@pytest.mark.asyncio
@pytest.mark.usefixtures("serve_reader_values")
async def test_a_call_between_two_reads_is_told_to_each_recipient_once():
    source = TwoPageSource(
        served(listing(card("09 診", "楊書瑄", "普通門診", "022"))),
        before_the_call(BEFORE),
    )
    database, gate = await gate_with_visit(source)
    repository = await seed_ntuh_at(
        database, gate, "v", date(2026, 11, 20), "09診/楊書瑄/普通門診", patient=28
    )
    await CloudflareD1Store(database).execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r2', 'U' || lower(hex(randomblob(16))), 'Synthetic two', ?, ?, 1, ?)""",
            (at(14, 0),) * 3,
        )
    )
    assert await repository.add_recipient("v", "r2", datetime.fromisoformat(at(14, 0)))
    assert await gate.start_visit("v", at(14, 20)) == {"state": "active"}

    source.detail = capture(BEFORE)
    await gate.scheduled_tick(at(14, 25))
    soon = [("r1", "check_in_soon"), ("r2", "check_in_soon")]
    assert sorted(await queued(gate)) == soon

    source.detail = capture(AFTER)
    await gate.scheduled_tick(at(14, 45))
    told = await queued(gate)
    assert sorted(told) == sorted(soon + [("r1", "passed"), ("r2", "passed")])
    snapshot = await gate.test_snapshot()
    texts = [json.loads(e["payload_json"])["text"] for e in snapshot["events"]]
    assert [t for t in texts if "可能已經叫過" in t] == texts[2:]
    assert texts[2].endswith(
        "：28 號可能已經叫過，或正要叫到，但還沒報到。請盡快到診間插卡報到。"
    )

    await gate.scheduled_tick(at(14, 47))
    await gate.scheduled_tick(at(14, 55))
    assert await queued(gate) == told
