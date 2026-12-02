"""Running-visit helpers the NTUH detail and read-window tests share."""

from __future__ import annotations

from next_is_you.persistence import CloudflareD1Store, VisitRepository
from ntuh_reader_support import DAY, gate_with_visit, page_with, seed_ntuh_at, taipei


BLANK_LIST = page_with("")
# Patient 28 is checked in with 12 checked-in people ahead: only the first
# checked-in reminder is due. No highest called of the tests lies in it.
QUEUE_28 = tuple((number, "checked_in") for number in (*range(2, 14), 28))


def queue_28(ahead: int):
    """Patient 28 checked in with `ahead` checked-in people in front of them."""
    return tuple((number, "checked_in") for number in (*range(28 - ahead, 28), 28))


async def running_visit(source, *, patient: int = 28, session: str = "afternoon"):
    """A visit on the fixture clinic that is already running on its day."""
    database, gate = await gate_with_visit(source)
    await seed_ntuh_at(database, gate, "v", DAY, session=session, patient=patient)
    repository = VisitRepository(CloudflareD1Store(database))
    assert await repository.lifecycle.start("v", taipei(0, 1))
    return database, gate


async def tick_at(gate, hour: int, minute: int) -> dict:
    return await gate.scheduled_tick(taipei(hour, minute).isoformat())


async def kinds(gate) -> list[str]:
    return [event["event_kind"] for event in (await gate.test_snapshot())["events"]]
