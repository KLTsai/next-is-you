"""The scan steps of a stored clinic schedule page (#366, #346, ADR 0008).

A stored page (`schedule_page_store`) is scanned in steps of at most
`STEP_BYTES`, each its own invocation, so no caller needs a whole-page read in
one invocation. A step is compare-and-advance on (read id, step number): it scans
the next bytes of the page with the scanner state the last step saved
(`ClinicScheduleScan`, which carries the bytes of a character or marker cut at
the slice end) and appends one row holding the cards it found. One row per step,
not per card, keeps SQLite row writes proportional to the step count (about 485
rows per 內科 read otherwise).

The bound is bytes, not time: the clock does not advance during synchronous
work. 128 KiB is two scanner slices. Local workerd put a whole step request at
about 8 to 14 ms of process CPU, most of it fixed cost per request rather than
per byte (`research/scan-step-local-measure-2026-12-07.md`), so the bound is a
starting figure and the Staging measurement decides it.

The last step checks completeness (#188 decision 3). A complete read keeps its
cards and the page's fetch time, which callers read their own freshness rule
against (Start 60 s, the daily recheck the same Taipei day). A read that is not
complete, is cut off, or has no step for 30 s is unreadable: it changes nothing,
and its page and partial rows are deleted. The stored page is deleted after the
read, complete or not. Every step is one synchronous block, so a reader of the
rows sees the old complete read or the new one, never a mix.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from next_is_you.ntuh_clinic_schedule import (
    SLICE_BYTES,
    ClinicSchedule,
    ClinicScheduleScan,
    ScheduleRow,
    rows_from_json,
    rows_to_json,
)
from next_is_you.schedule_page_store import LEASE, ROW_BYTES, PageStore

# The most bytes one scan step reads from the stored page.
STEP_BYTES = 128 * 1024

ADVANCED = "advanced"
DONE = "done"
UNREADABLE = "unreadable"
STALE = "stale"

_SCANNING = "scanning"
_COMPLETE = "complete"


@dataclass(frozen=True, slots=True)
class StepResult:
    """What one scan step came to."""

    outcome: str
    # The scan's status once it ended: `ok`, or why the page cannot be read.
    status: str | None = None
    next_step: int | None = None
    scanned: int = 0
    # Set by the last step of a page that read whole yet not as expected: the
    # days and sessions with an unreadable card, and any refusal wording (#341).
    doubt: dict[str, Any] | None = None

    def figures(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome,
            "status": self.status,
            "next_step": self.next_step,
            "scanned": self.scanned,
        }


@dataclass(frozen=True, slots=True)
class CompleteRead:
    """The last complete read of a page: what it found and when it was fetched."""

    fetched_at: datetime
    schedule: ClinicSchedule


def step_count(byte_count: int, step_bytes: int = STEP_BYTES) -> int:
    """How many steps scan a page of `byte_count` bytes (an empty page takes one)."""
    return max(1, -(-byte_count // step_bytes))


def _doubt(state: ClinicScheduleScan) -> dict[str, Any] | None:
    if not (state.unreadable or state.marker):
        return None
    return {
        "unreadable": sorted(
            f"{day.isoformat()} {session.value}" for day, session in state.unreadable
        ),
        "refusal_wording": state.marker,
    }


class PageScanner:
    """Scans a stored page one step at a time and keeps the complete read."""

    def __init__(self, store: PageStore, step_bytes: int = STEP_BYTES) -> None:
        self._store = store
        self._sql = store.sql
        self._step_bytes = step_bytes

    def expire(self, now: datetime) -> None:
        """Abandon the stored page of a read with no step for the lease."""
        page = self._store.stored()
        if page is None or page.fetched_at is None:
            return
        scan = self._scan(page.read_id)
        lease_until = page.fetched_at + LEASE if scan is None else scan[3]
        if lease_until <= now:
            self._discard_unfinished(page.read_id)

    def step(
        self, read_id: str, step_no: int, today: date, now: datetime
    ) -> StepResult:
        """Scan step `step_no` of the read's stored page, if it is the next step.

        `today` is the Taipei day the page was fetched: the first step resolves the
        page's year-less `MM/DD` columns against it, and later steps keep that.
        """
        self.expire(now)
        page = self._store.stored()
        if page is None or page.read_id != read_id:
            return StepResult(STALE)
        scan = self._scan(read_id)
        if scan is None:
            if step_no != 0:
                return StepResult(STALE)
            state = ClinicScheduleScan(today)
        else:
            if scan[0] != step_no or scan[4] != _SCANNING:
                return StepResult(STALE, next_step=scan[0])
            state = ClinicScheduleScan.restored(json.loads(scan[1]))
        offset = step_no * self._step_bytes
        data = self._page_bytes(read_id, offset, self._step_bytes)
        cards: list[ScheduleRow] = []
        for start in range(0, len(data), SLICE_BYTES):
            state, found = state.feed(data[start : start + SLICE_BYTES])
            cards.extend(found)
        scanned = offset + len(data)
        if scanned < page.byte_count and not state.failed:
            self._advance(read_id, step_no, today, state, cards, page.fetched_at, now)
            return StepResult(ADVANCED, next_step=step_no + 1, scanned=len(data))
        status = state.result()
        if status != "ok":
            self._discard_unfinished(read_id)
            return StepResult(UNREADABLE, status=status, scanned=len(data))
        self._finish(read_id, step_no, state, cards)
        return StepResult(DONE, status="ok", scanned=len(data), doubt=_doubt(state))

    def next_step(self, read_id: str) -> int:
        """The step the stored page of this read is waiting for."""
        scan = self._scan(read_id)
        return 0 if scan is None else scan[0]

    def complete_fetched_at(self) -> datetime | None:
        """When the last complete read was fetched, without loading its cards."""
        rows = self._sql.execute(
            "SELECT fetched_at FROM page_scans WHERE outcome = ?", _COMPLETE
        )
        return datetime.fromisoformat(rows[0][0]) if rows else None

    def complete_read(self) -> CompleteRead | None:
        """The last complete read, with its cards in page order."""
        rows = self._sql.execute(
            "SELECT read_id, state, fetched_at FROM page_scans WHERE outcome = ?",
            _COMPLETE,
        )
        if not rows:
            return None
        read_id, state_json, fetched_at = rows[0]
        state = ClinicScheduleScan.restored(json.loads(state_json))
        cards: list[ScheduleRow] = []
        for (text,) in self._sql.execute(
            "SELECT cards FROM scan_cards WHERE read_id = ? ORDER BY step", read_id
        ):
            cards.extend(rows_from_json(text))
        return CompleteRead(
            datetime.fromisoformat(fetched_at),
            ClinicSchedule(tuple(cards), frozenset(state.unreadable), state.marker),
        )

    def _scan(self, read_id: str) -> tuple[int, str, str, datetime, str] | None:
        rows = self._sql.execute(
            "SELECT next_step, state, today, lease_until, outcome FROM page_scans"
            " WHERE read_id = ?",
            read_id,
        )
        if not rows:
            return None
        step, state, today, lease_until, outcome = rows[0]
        return (
            int(step),
            str(state),
            str(today),
            datetime.fromisoformat(lease_until),
            str(outcome),
        )

    def _page_bytes(self, read_id: str, offset: int, length: int) -> bytes:
        """`length` bytes of the stored page from `offset`, across at most two rows."""
        out = bytearray()
        while len(out) < length:
            seq, inner = divmod(offset + len(out), ROW_BYTES)
            take = min(length - len(out), ROW_BYTES - inner)
            rows = self._sql.execute(
                "SELECT substr(body, ?, ?) FROM page_rows WHERE read_id = ? AND seq = ?",
                inner + 1,
                take,
                read_id,
                seq,
            )
            if not rows or not rows[0][0]:
                break
            out += bytes(rows[0][0])
        return bytes(out)

    def _advance(
        self,
        read_id: str,
        step_no: int,
        today: date,
        state: ClinicScheduleScan,
        cards: list[ScheduleRow],
        fetched_at: datetime | None,
        now: datetime,
    ) -> None:
        self._sql.execute(
            "INSERT INTO scan_cards (read_id, step, cards) VALUES (?, ?, ?)",
            read_id,
            step_no,
            rows_to_json(cards),
        )
        self._sql.execute(
            "INSERT INTO page_scans (read_id, today, next_step, state, lease_until,"
            " outcome, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (read_id) DO UPDATE SET next_step = excluded.next_step,"
            " state = excluded.state, lease_until = excluded.lease_until",
            read_id,
            today.isoformat(),
            step_no + 1,
            json.dumps(state.saved(), separators=(",", ":")),
            (now + LEASE).isoformat(),
            _SCANNING,
            (fetched_at or now).isoformat(),
        )

    def _finish(
        self,
        read_id: str,
        step_no: int,
        state: ClinicScheduleScan,
        cards: list[ScheduleRow],
    ) -> None:
        """Keep this read as the complete one and drop its page and the older read."""
        self._sql.execute(
            "INSERT INTO scan_cards (read_id, step, cards) VALUES (?, ?, ?)",
            read_id,
            step_no,
            rows_to_json(cards),
        )
        self._sql.execute(
            "DELETE FROM scan_cards WHERE read_id IN"
            " (SELECT read_id FROM page_scans WHERE outcome = ?)",
            _COMPLETE,
        )
        self._sql.execute("DELETE FROM page_scans WHERE outcome = ?", _COMPLETE)
        page = self._store.stored()
        self._sql.execute(
            "INSERT INTO page_scans (read_id, today, next_step, state, lease_until,"
            " outcome, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (read_id) DO UPDATE SET next_step = excluded.next_step,"
            " state = excluded.state, outcome = excluded.outcome",
            read_id,
            state.today.isoformat(),
            step_no + 1,
            json.dumps(state.saved(), separators=(",", ":")),
            page.fetched_at.isoformat() if page and page.fetched_at else "",
            _COMPLETE,
            page.fetched_at.isoformat() if page and page.fetched_at else "",
        )
        self._store.abandon(read_id)

    def _discard_unfinished(self, read_id: str) -> None:
        """Drop an unfinished scan with its cards, and the page it was scanning."""
        self._sql.execute("DELETE FROM scan_cards WHERE read_id = ?", read_id)
        self._sql.execute(
            "DELETE FROM page_scans WHERE read_id = ? AND outcome = ?",
            read_id,
            _SCANNING,
        )
        self._store.abandon(read_id)
