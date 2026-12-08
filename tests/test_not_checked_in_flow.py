"""A number that is not checked in is reminded across ticks (#166).

Evidence: fixture/mock. A scripted hospital reader (the system edge) on LocalD1,
through the tick entry (`SystemSendGate.scheduled_tick`), read back through the
gate's event snapshot and `VisitRepository.reminder_state`. The patient is 35 in a
number-order clinic.
"""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from local_d1 import LocalD1
from next_is_you.domain import (
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadSkipped,
)
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.storage import Statement
from ntuh_reader_support import (
    DAY,
    PAGE,
    TwoPageSource,
    gate_with_visit,
    seed_ntuh_at,
    taipei,
)
from ntuh_reads import progress
from send_gate_support import make_gate
from tick_read_support import ScriptedReader, minute, queued, running_visit


def listing(
    own: NumberState,
    highest: int | None,
    *,
    in_session: bool = True,
    patient: int = 35,
):
    """A read of the visit's clinic that lists the patient's number with `own` status."""

    def read(scope, now):
        return QueueObservation(
            scope,
            now.isoformat(),
            highest if highest is not None else 5,
            trustworthy_current=True,
            highest_called_number=highest,
            numbers=(NumberStatus(patient, own),),
            called_in_session=in_session,
        )

    return read


def not_started(own: NumberState):
    """A mid-session first read: a skipped read that carries a page listing numbers."""

    def read(scope, now):
        page = QueueObservation(
            scope,
            now.isoformat(),
            None,
            numbers=(NumberStatus(35, own),),
            called_in_session=False,
        )
        return ReadSkipped("clinic_not_started", progress=page)

    return read


async def run_ticks(*script, patient_number: int = 35):
    gate, repository = await running_visit(
        ScriptedReader(*script), patient_number=patient_number
    )
    results = []
    for index in range(len(script)):
        await gate.scheduled_tick(minute(index))
        results.append(await queued(gate))
    return gate, repository, results


async def texts(gate) -> list[str]:
    snapshot = await gate.test_snapshot()
    return [json.loads(event["payload_json"])["text"] for event in snapshot["events"]]


@pytest.mark.asyncio
async def test_the_soon_and_passed_messages_each_go_out_once_as_the_clinic_calls_on():
    gate, _, after = await run_ticks(
        listing("not_checked_in", 20),
        listing("not_checked_in", 27),
        listing("not_checked_in", 31),
        listing("not_checked_in", 40),
        listing("not_checked_in", 41),
    )

    assert after[0] == []
    assert after[1] == [("r1", "check_in_soon")]
    assert after[2] == after[1]
    assert after[3] == [("r1", "check_in_soon"), ("r1", "passed")]
    assert after[4] == after[3]
    assert (await texts(gate))[0].endswith(
        "35 號快叫到了（已叫最大號 27），請先到診間插卡報到。"
    )
    assert (await texts(gate))[1].endswith(
        "35 號已經叫過了，但還沒報到。請盡快到診間插卡報到，報到後會再安排看診。"
    )


@pytest.mark.asyncio
async def test_a_jump_past_the_number_in_one_read_sends_only_the_passed_message():
    _, _, after = await run_ticks(
        listing("not_checked_in", 20), listing("not_checked_in", 40)
    )

    assert after[1] == [("r1", "passed")]


@pytest.mark.asyncio
async def test_being_seen_after_a_not_checked_in_read_sends_its_message_once():
    gate, repository, after = await run_ticks(
        listing("not_checked_in", 20),
        listing("in_consultation", 35),
        listing("in_consultation", 35),
    )

    assert after[0] == []
    assert after[1] == [("r1", "passed")]
    assert after[2] == after[1]
    assert "診間正在叫 35 號，系統剛才看到還沒報到" in (await texts(gate))[0]
    assert (
        await repository.reminder_state("v1")
    ).memory.own_status == "in_consultation"


@pytest.mark.asyncio
async def test_a_skipped_read_that_lists_the_number_records_its_status():
    _, repository, after = await run_ticks(not_started("first_visit"))
    assert after[0] == []
    assert (await repository.reminder_state("v1")).memory.own_status == "first_visit"

    _, repository, after = await run_ticks(
        not_started("first_visit"), listing("in_consultation", 35)
    )
    assert after[1] == [("r1", "passed")]


@pytest.mark.asyncio
async def test_being_seen_after_the_passed_message_sends_nothing_more():
    _, _, after = await run_ticks(
        listing("not_checked_in", 40), listing("in_consultation", 40)
    )

    assert after[0] == [("r1", "passed")]
    assert after[1] == after[0]


@pytest.mark.asyncio
async def test_being_seen_with_no_earlier_read_or_after_checking_in_sends_nothing():
    _, _, no_earlier = await run_ticks(listing("in_consultation", 35))
    _, _, checked_in = await run_ticks(
        listing("checked_in", 30), listing("in_consultation", 35)
    )

    assert no_earlier[0] == []
    # Checking in at the clinic owes the checked-in reminder, never the being-seen one.
    assert ("r1", "passed") not in checked_in[1]


@pytest.mark.asyncio
async def test_a_frozen_highest_called_from_an_earlier_session_sends_nothing():
    _, _, after = await run_ticks(listing("not_checked_in", 80, in_session=False))

    assert after[0] == []


@pytest.mark.asyncio
async def test_the_own_status_is_stored_on_the_visit_in_its_typed_column():
    _, repository, _ = await run_ticks(listing("first_visit", None))
    database_state = await repository.reminder_state("v1")

    assert database_state.memory.own_status == "first_visit"


@pytest.mark.asyncio
async def test_start_records_the_own_status_of_its_read():
    database = LocalD1()
    gate = make_gate(database)
    store = CloudflareD1Store(database)
    created = datetime.fromisoformat("2026-09-27T09:00:00+00:00")
    await store.execute(
        Statement(
            """INSERT INTO recipients (id, line_subject, display_name, consented_at,
            friendship_checked_at, active, created_at) VALUES
            ('r1', 'synthetic-r1', 'Synthetic one', ?, ?, 1, ?)""",
            (created.isoformat(), created.isoformat(), created.isoformat()),
        )
    )
    repository = VisitRepository(store)
    await repository.create_draft(
        visit_id="v1",
        hospital="ntuh-main",
        visit_day=created.date(),
        department_code="MED",
        clinic_code="MED-A",
        clinic_session="morning",
        patient_number=35,
        now=created,
    )
    assert await repository.add_recipient("v1", "r1", created)
    gate.hospital_reader_override = ScriptedReader(listing("not_checked_in", 20))

    assert await gate.start_visit("v1", "2026-09-27T09:00:00Z") == {"state": "active"}

    assert (await repository.reminder_state("v1")).memory.own_status == "not_checked_in"


@pytest.mark.asyncio
@pytest.mark.usefixtures("serve_reader_values")
async def test_start_on_a_clinic_not_started_records_the_status_its_page_lists():
    """Start waits for the first number, and its page already lists the patient (28)."""
    source = TwoPageSource(PAGE, progress(numbers=((28, "not_checked_in"),)))
    database, gate = await gate_with_visit(source)
    repository = await seed_ntuh_at(database, gate, "v", DAY)
    assert await gate.start_visit("v", taipei(15, 0).isoformat()) == {"state": "active"}
    assert (await repository.reminder_state("v")).memory.own_status == "not_checked_in"

    source.detail = progress(current=28, highest=28, numbers=((28, "in_consultation"),))
    await gate.scheduled_tick(taipei(15, 2).isoformat())

    assert await queued(gate) == [("r1", "passed")]
