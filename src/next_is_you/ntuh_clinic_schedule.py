"""Read NTUH's clinic schedule page (`RegDeptSchedule`) as a stream of bytes.

A department's page lists every clinic of the next 14 days as one card each, a
`<button class="doctor-tag ...">`, under a date column and a session header.
About 85% of the page is each card's modal dialog, which the reader never uses,
and much of the rest is white space (#188). So the scan keeps only the date
headers, the session headers and the cards, and passes everything between them
without decoding or keeping it. No step holds the page: a step's memory is a
few copies of its own slice of at most `SLICE_BYTES` (the slice, its lowercased
form searched for refusal wording, the slice joined to the carry) plus the
carry, at most `MAX_CARRY_BYTES` of markup cut off at the previous slice's end
(#341).

The scan is resumable. `ClinicScheduleScan` is the whole state between two slices, a
few small values and that carry, and `saved()` turns it into plain JSON values,
so the read can stop after any slice and continue in a later invocation from
what was saved (#346). Each slice returns the cards found in it, so a caller
keeps them apart from the state.

A read is complete or it is unreadable (#188 decision 3). It is complete only
when the page's end marker (`</html>`) was seen, every date and session header
read, and the number of cards equals the page's own count: the `doctor-tag`
class occurs on every card and on three legend entries (all five #205
captures). Anything else is `schema_drift`, and the caller changes nothing on
it. A card whose doctor or room does not read leaves the rest of the page
readable: its day and session are kept as unreadable, so a clinic missing there
is never taken as not scheduled (#341). A page where no card reads is
`schema_drift`.

A challenge or refusal page replaces the schedule, so challenge or denial
wording counts only on a page that is not complete. A complete page is the
schedule whatever its script or text says; the wording is kept on the result
for the log.
"""

from __future__ import annotations

import base64
from collections.abc import AsyncGenerator
from contextlib import aclosing
import html
import json
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import cast

from next_is_you.domain import ClinicSession
from next_is_you.page_markers import page_status

# `RegDeptSchedule` session header text (left of the clinic cards). Any other
# string makes the read unreadable.
SCHEDULE_SESSION_TEXT = {
    "上午門診": ClinicSession.MORNING,
    "下午門診": ClinicSession.AFTERNOON,
    "夜間門診": ClinicSession.EVENING,
}
# The page is refused as unreadable past this many bytes. 內科, the largest
# offered page, was 7.9 MB on 2026-11-25 (485 clinics); this leaves it room to
# double. It bounds the read's work, not its memory, which streaming bounds.
MAX_CLINIC_SCHEDULE_BYTES = 16_000_000
# The most bytes one step scans: a stream's chunks are cut to this size.
SLICE_BYTES = 64 * 1024
# The most bytes a step keeps past its slice: an unfinished card, date or
# session header. A card was at most 1,984 bytes on the five #205 captures.
MAX_CARRY_BYTES = 16 * 1024
# `doctor-tag` entries in the page's legend, which are not clinics.
LEGEND_DOCTOR_TAGS = 3

_DAY_OPEN = b'<div class="date" style="text-align:center">'
_SESSION_OPEN = b'<span class="me-2 date">'
_SESSION_CLOSE = b"</span>"
_CARD_OPEN = b'<button class="doctor-tag'
_CARD_CLOSE = b"</button>"
_OPENINGS = (_DAY_OPEN, _SESSION_OPEN, _CARD_OPEN)
_PAGE_COUNT = b"doctor-tag"
_END = b"</html>"
_MARKERS = (
    b"captcha",
    b"challenge",
    b"robot check",
    "驗證碼".encode(),
    "安全驗證".encode(),
    "機器人驗證".encode(),
    b"access denied",
    b"forbidden",
    "拒絕存取".encode(),
    "無權限".encode(),
)
# Bytes kept from the end of one slice so a marker cut by the slice boundary is
# found in the next: one less than the longest searched string.
_TAIL_BYTES = max(len(m) for m in (*_MARKERS, _PAGE_COUNT, _END, *_OPENINGS)) - 1
# The `MM/DD` after a date header; a date header shorter than this is waited for.
_DAY_TEXT_BYTES = 64
_MONTH_DAY_RE = re.compile(rb"\s*(\d{1,2})/(\d{1,2})\D")
# A card field is the text of the `<div>` carrying its class, tags inside it
# dropped. The class may share the attribute with other classes.


def _card_field(name: bytes) -> re.Pattern[bytes]:
    return re.compile(
        rb'class="(?:[^"]*\s)?' + name + rb'(?:\s[^"]*)?"[^>]*>(.*?)</div>', re.DOTALL
    )


_DOC_NAME_FIELD = _card_field(b"doc-name")
_STATUS_FIELD = _card_field(b"first-reg")
_SUB_SPEC_FIELD = _card_field(b"sub-spec")
_TAG = re.compile(rb"<[^>]*>")
# Card doc-name reads `doctor | NN 診`; the ` 診` suffix is dropped.
_DOC_NAME_RE = re.compile(r"\s*(?P<doctor>[^|]+?)\s*\|\s*(?P<room>[^\s]+)\s*診?\s*$")


@dataclass(frozen=True, slots=True)
class ScheduleRow:
    """One (date, session, room, doctor) slot the dept schedule publishes.

    `clinic_type` is the schedule-side 診別 (`角膜`, `網膜`, `教學門診` ...)
    which uses a different vocabulary from the today-side light-table
    `clinic_type` (`醫師約診`, `特別門診` ...). Pre-flight validation matches on
    `(visit_date, session, room, doctor)` only, and the visit-day read finds
    the card by room and doctor too. A same-day Start may update the stored
    clinic code to the matched card's code; scheduled reads do not depend on
    that update.
    """

    visit_date: date
    session: ClinicSession
    room: str
    doctor: str
    clinic_type: str
    status: str
    # The department or specialty text before the `|` in `.sub-spec`
    # (`一般眼科 | 角膜`); empty when the card shows none.
    department: str = ""


# A day and session of the schedule.
Slot = tuple[date, ClinicSession]


@dataclass(frozen=True, slots=True)
class ClinicSchedule:
    """What a complete read of the page found."""

    rows: tuple[ScheduleRow, ...] = ()
    # The day and session of each card whose doctor or room did not read. A
    # clinic missing from `rows` there may be on that card.
    unreadable: frozenset[Slot] = frozenset()
    # `challenge` or `denied` when such wording was on the page all the same.
    refusal_wording: str | None = None


@dataclass(frozen=True, slots=True)
class ClinicScheduleScan:
    """Where a streamed read of one schedule page stands between two slices.

    A read begins as `ClinicScheduleScan(today)`; `today` resolves the page's
    `MM/DD` dates.
    """

    today: date
    # Unread bytes cut off at the last slice's end: an unfinished card or header,
    # or the few bytes that could begin one. At most `MAX_CARRY_BYTES`.
    carry: bytes = b""
    # The last `_TAIL_BYTES` of the page so far, for markers cut by a boundary.
    tail: bytes = b""
    visit_date: date | None = None
    session: ClinicSession | None = None
    size: int = 0
    rows: int = 0
    # Cards that did not read, and each day and session they were on, once.
    skipped: int = 0
    unreadable: tuple[Slot, ...] = ()
    page_count: int = 0
    ended: bool = False
    marker: str | None = None
    # Set once the page cannot be read whole; later slices find no more cards.
    failed: bool = False

    def feed(self, data: bytes) -> tuple[ClinicScheduleScan, list[ScheduleRow]]:
        """Scan the next slice of the page: the state after it and its cards."""
        size = self.size + len(data)
        window = self.tail + data
        lowered = window.lower()
        marker = self.marker or _marker(lowered, len(self.tail))
        state = replace(
            self,
            tail=window[-_TAIL_BYTES:],
            size=size,
            page_count=self.page_count
            + window.count(_PAGE_COUNT)
            - self.tail.count(_PAGE_COUNT),
            ended=self.ended or _END in window,
            marker=marker,
        )
        if state.failed or size > MAX_CLINIC_SCHEDULE_BYTES:
            return replace(state, carry=b"", failed=True), []
        return state._cards(self.carry + data)

    def result(self) -> str:
        """`ok` when the page was read whole, else why not, once the page ended.

        `challenge` or `denied` for an incomplete page with that wording,
        `schema_drift` for any other page cut off, too large, with a header
        that does not read, no card that reads, or a count that does not match.
        """
        complete = (
            not self.failed
            and self.ended
            and self.rows > 0
            and self.rows + self.skipped == self.page_count - LEGEND_DOCTOR_TAGS
        )
        if complete:
            return "ok"
        return self.marker or "schema_drift"

    def finish(self, rows: list[ScheduleRow]) -> tuple[str, ClinicSchedule]:
        """The read's status, with what it found only when the page read whole.

        `rows` are the cards every slice returned, in order.
        """
        status = self.result()
        if status != "ok":
            return status, ClinicSchedule()
        return status, ClinicSchedule(
            tuple(rows), frozenset(self.unreadable), self.marker
        )

    def saved(self) -> dict[str, object]:
        """The state as plain JSON values, for a later step to continue from."""
        return {
            "today": self.today.isoformat(),
            "carry": base64.b64encode(self.carry).decode("ascii"),
            "tail": base64.b64encode(self.tail).decode("ascii"),
            "visit_date": self.visit_date.isoformat() if self.visit_date else None,
            "session": self.session.value if self.session else None,
            "size": self.size,
            "rows": self.rows,
            "skipped": self.skipped,
            "unreadable": [
                [day.isoformat(), session.value] for day, session in self.unreadable
            ],
            "page_count": self.page_count,
            "ended": self.ended,
            "marker": self.marker,
            "failed": self.failed,
        }

    @classmethod
    def restored(cls, saved: dict[str, object]) -> ClinicScheduleScan:
        """The state `saved()` gave."""
        visit_date, session = saved["visit_date"], saved["session"]
        return cls(
            today=date.fromisoformat(str(saved["today"])),
            carry=base64.b64decode(str(saved["carry"])),
            tail=base64.b64decode(str(saved["tail"])),
            visit_date=date.fromisoformat(str(visit_date)) if visit_date else None,
            session=ClinicSession(str(session)) if session else None,
            size=int(str(saved["size"])),
            rows=int(str(saved["rows"])),
            skipped=int(str(saved["skipped"])),
            unreadable=tuple(
                (date.fromisoformat(day), ClinicSession(session))
                for day, session in cast(list[list[str]], saved["unreadable"])
            ),
            page_count=int(str(saved["page_count"])),
            ended=bool(saved["ended"]),
            marker=str(saved["marker"]) if saved["marker"] else None,
            failed=bool(saved["failed"]),
        )

    def _cards(self, buffer: bytes) -> tuple[ClinicScheduleScan, list[ScheduleRow]]:
        """Read every whole header and card in `buffer`; carry the unfinished rest."""
        rows: list[ScheduleRow] = []
        skipped: list[Slot] = []
        visit_date, session = self.visit_date, self.session
        position = 0
        # Each opening's next place, found again only once passed, so a slice is
        # searched once per opening rather than once per card. An opening absent
        # from the rest of the buffer stays absent (-1).
        ahead: dict[bytes, int | None] = dict.fromkeys(_OPENINGS)
        while True:
            for opening, next_at in ahead.items():
                if next_at is None or 0 <= next_at < position:
                    ahead[opening] = buffer.find(opening, position)
            found = [
                (at, opening)
                for opening, at in ahead.items()
                if at is not None and at >= 0
            ]
            if not found:
                # Keep only bytes that could begin a header or card.
                position = max(position, len(buffer) - _TAIL_BYTES)
                break
            at, opening = min(found)
            body = at + len(opening)
            if opening is _CARD_OPEN:
                end = buffer.find(_CARD_CLOSE, body)
                if end < 0:
                    position = at
                    break
                if visit_date is None or session is None:
                    return self._failure(), rows
                row = _card_row(buffer[body:end], visit_date, session)
                if row is None:
                    skipped.append((visit_date, session))
                else:
                    rows.append(row)
                position = end + len(_CARD_CLOSE)
            elif opening is _SESSION_OPEN:
                end = buffer.find(_SESSION_CLOSE, body)
                if end < 0:
                    position = at
                    break
                session = SCHEDULE_SESSION_TEXT.get(_text(buffer[body:end]) or "")
                if session is None:
                    return self._failure(), rows
                position = end + len(_SESSION_CLOSE)
            else:
                if len(buffer) - body < _DAY_TEXT_BYTES:
                    position = at
                    break
                visit_date = _day(buffer[body : body + _DAY_TEXT_BYTES], self.today)
                if visit_date is None:
                    return self._failure(), rows
                # A new day starts with its own session header.
                session = None
                position = body
        carry = buffer[position:]
        if len(carry) > MAX_CARRY_BYTES:
            return self._failure(), rows
        return (
            replace(
                self,
                carry=carry,
                visit_date=visit_date,
                session=session,
                rows=self.rows + len(rows),
                skipped=self.skipped + len(skipped),
                unreadable=self.unreadable
                + tuple(s for s in dict.fromkeys(skipped) if s not in self.unreadable),
            ),
            rows,
        )

    def _failure(self) -> ClinicScheduleScan:
        return replace(self, carry=b"", failed=True)


def parse_schedule(page: str, today: date) -> tuple[str, ClinicSchedule]:
    """Return `("ok", schedule)` or why the whole page cannot be read.

    `today` resolves the day-column `MM/DD` to a full date; use the Taipei date
    the caller is working against (the one that opens the picker's window).
    """
    state, rows = ClinicScheduleScan(today).feed(page.encode("utf-8"))
    return state.finish(rows)


async def read_clinic_schedule(
    chunks: AsyncGenerator[bytes, None], today: date
) -> tuple[str, ClinicSchedule]:
    """Scan a schedule page as it streams in: `("ok", schedule)` or why not.

    However large the chunks arrive, each is scanned in slices of at most
    `SLICE_BYTES`, so a step's memory stays within its bound. Only the scan's
    small state and the rows found are kept between slices. A page past
    `MAX_CLINIC_SCHEDULE_BYTES` stops the read there.
    """
    state = ClinicScheduleScan(today)
    rows: list[ScheduleRow] = []
    async with aclosing(chunks):
        async for chunk in chunks:
            for start in range(0, len(chunk), SLICE_BYTES):
                state, found = state.feed(chunk[start : start + SLICE_BYTES])
                rows.extend(found)
            if state.size > MAX_CLINIC_SCHEDULE_BYTES:
                break
    return state.finish(rows)


def _marker(lowered: bytes, tail: int) -> str | None:
    """A challenge or denial wording that ends past the first `tail` bytes."""
    for marker in _MARKERS:
        at = lowered.find(marker, max(0, tail - len(marker) + 1))
        if at >= 0:
            return page_status(marker.decode())
    return None


def _text(field: bytes) -> str | None:
    try:
        return html.unescape(field.decode("utf-8")).strip()
    except UnicodeDecodeError:
        return None


def _day(text: bytes, today: date) -> date | None:
    match = _MONTH_DAY_RE.match(text)
    if match is None:
        return None
    return _resolve_schedule_date(int(match.group(1)), int(match.group(2)), today)


def _resolve_schedule_date(month: int, day: int, today: date) -> date | None:
    """`MM/DD` on the day-column has no year; roll Dec→Jan forward from today."""
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    if candidate < today - timedelta(days=7):
        try:
            return date(today.year + 1, month, day)
        except ValueError:
            return None
    return candidate


def _card_row(
    card: bytes, visit_date: date, session: ClinicSession
) -> ScheduleRow | None:
    """The card's row, or `None` when its doctor and room do not read.

    The status tag and the specialty line are optional, as on the page.
    """
    doc_name = _field(_DOC_NAME_FIELD, card)
    sub_spec = _field(_SUB_SPEC_FIELD, card, absent="")
    status = _field(_STATUS_FIELD, card, absent="")
    if doc_name is None or sub_spec is None or status is None:
        return None
    match = _DOC_NAME_RE.match(doc_name)
    if match is None:
        return None
    department, _, clinic_type = sub_spec.rpartition("|")
    return ScheduleRow(
        visit_date=visit_date,
        session=session,
        room=match.group("room"),
        doctor=match.group("doctor"),
        clinic_type=clinic_type.strip(),
        status=status,
        department=department.split("|")[0].strip(),
    )


def _field(
    pattern: re.Pattern[bytes], card: bytes, absent: str | None = None
) -> str | None:
    """The field's text, `absent` when the card has none, `None` if it does not read."""
    match = pattern.search(card)
    if match is None:
        return absent
    return _text(_TAG.sub(b"", match.group(1)))


def rows_to_json(rows: list[ScheduleRow]) -> str:
    """One step's cards as compact JSON, for the row a step appends (#366)."""
    return json.dumps(
        [
            [
                r.visit_date.isoformat(),
                r.session.value,
                r.room,
                r.doctor,
                r.clinic_type,
                r.status,
                r.department,
            ]
            for r in rows
        ],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def rows_from_json(text: str) -> list[ScheduleRow]:
    """The cards `rows_to_json` gave."""
    return [
        ScheduleRow(
            visit_date=date.fromisoformat(day),
            session=ClinicSession(session),
            room=room,
            doctor=doctor,
            clinic_type=clinic_type,
            status=status,
            department=department,
        )
        for day, session, room, doctor, clinic_type, status, department in json.loads(
            text
        )
    ]
