"""Clinic memory: what today's pages have shown about one clinic (GLOSSARY.md).

It is hospital-independent. A reader reports what one page proves; this module
keeps what several reads of the same clinic say together: whether the clinic has
called in this session, its highest called so far (as pages prove it), its last known
check-in position (報到順序, which a 敬老號 read hides), whether anything new changed,
the stretches in which its page stood still and then moved, and whether the clinic is
quiet: it has called and then stayed unchanged for `QUIET_AFTER`, which ends it.
Facts about one patient are reminder memory and never live here.

The memory keeps itself in the dict it is given, which the reader stores for the
day. What a reader learns from its own source, such as the baseline that
recognises a page frozen from an earlier session, stays in the reader and reaches
this module as `proves_call` and `carried_over`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from next_is_you.domain import ExpectedCall, NoChangeStretch, NumberStatus

# A clinic that has called and whose page then shows nothing new for this long has
# ended (#138, captain: 60 minutes for the pilot).
QUIET_AFTER = timedelta(minutes=60)
# Two reads of the page further apart than this do not show that it stood still in
# between: nobody was reading it (#509). Reads of a calling clinic are a few
# minutes apart, and a source asks to be left alone for at most this long.
UNWATCHED_AFTER = timedelta(minutes=10)


@dataclass(frozen=True, slots=True)
class PageFacts:
    """The page facts whose movement is a new change.

    This is the one place that decides what counts as a change.
    `proven_highest_called` is the highest called when the page proves that number
    was called (`proven_highest_called` in `domain.py`). It is not part of the
    change: the later block comparison reads it, and a raw highest called that goes
    down proves nothing. `highest_called` is the label as the page states it, so a
    page that moves only there still counts as moving. `flag` is the flag under the
    light, `expected` is 預計叫號 and `numbers` is the number list with statuses.
    """

    light: int | None = None
    highest_called: int | None = None
    check_in_position: int | None = None
    proven_highest_called: int | None = None
    flag: str | None = None
    expected: tuple[ExpectedCall, ...] = ()
    numbers: tuple[NumberStatus, ...] = ()

    def key(self) -> list[Any]:
        """As stored in JSON, so it compares equal after a round trip."""
        return [
            self.light,
            self.highest_called,
            self.check_in_position,
            self.flag,
            [[e.number, e.kind, e.check_in_position] for e in self.expected],
            [[n.number, n.state, n.check_in_position] for n in self.numbers],
        ]


@dataclass(frozen=True, slots=True)
class Observed:
    changed: bool


def waiting_reason(called: bool | None, check_in_order: bool) -> str | None:
    """Why a read that has no current number is a wait, or None when it is not."""
    if called is False:
        return "clinic_not_started"
    if check_in_order:
        return "check_in_order"
    return None


class ClinicMemory:
    def __init__(self, entry: dict[str, Any] | None = None) -> None:
        self._entry: dict[str, Any] = {} if entry is None else entry

    @property
    def called(self) -> bool:
        return bool(self._entry.get("called"))

    @property
    def top_called(self) -> int:
        return int(self._entry.get("top_called") or 0)

    @property
    def last_check_in_position(self) -> int | None:
        """The clinic's latest 報到順序 a page showed in this session, or None."""
        value = self._entry.get("check_in_position")
        return int(value) if value else None

    @property
    def quiet(self) -> bool:
        """Whether its page stopped changing, which ends it (`clinic_quiet`)."""
        return bool(self._entry.get("quiet"))

    @property
    def no_change_stretches(self) -> tuple[NoChangeStretch, ...]:
        """The stretches in which the page stood still and then moved, while calling.

        They are kept to check `QUIET_AFTER` against real clinics
        (`longest_no_change`). A stretch counts once a change ends it, which
        shows the clinic was still calling, so the one still running (the hour
        that ends a clinic among them) is left out. So is one that began before
        the clinic was seen calling. One that a later, longer one outlasts is
        dropped: it can be the longest within no visit.
        """
        return tuple(_stretch(spans) for spans in self._entry.get("stretches", ()))

    def is_below_top(self, highest_called: int) -> bool:
        return highest_called < self.top_called

    def mark_called(self) -> None:
        self._entry["called"] = True

    def observe(
        self,
        page: PageFacts,
        at: datetime,
        *,
        proves_call: bool = False,
        carried_over: int | None = None,
        carried_over_position: int | None = None,
    ) -> Observed:
        """Take in one fetched page of this clinic.

        `proves_call` is the reader's word that the page shows a call of this
        session. `carried_over` is a highest called the reader knows was left
        from an earlier session, which is not this session's. `carried_over_position`
        is the same for the check-in position.

        Only a page that was read is passed here, so time when the page cannot be
        read is never judged: the clinic ends only on a readable page, at least
        `QUIET_AFTER` after the last change.
        """
        was_called = self.called
        if proves_call:
            self.mark_called()
        if (
            self.called
            and page.proven_highest_called is not None
            and page.highest_called != carried_over
        ):
            self._entry["top_called"] = max(page.proven_highest_called, self.top_called)
        if (
            self.called
            and page.check_in_position is not None
            and page.check_in_position != carried_over_position
        ):
            self._entry["check_in_position"] = page.check_in_position
        changed = self._note_change(page, at, was_called=was_called)
        since = _time(self._entry.get("changed_at"))
        if self.called and since is not None and at - since >= QUIET_AFTER:
            self._entry["quiet"] = True
        return Observed(changed=changed)

    def page_unread(self) -> None:
        """A read that failed to get the page: time up to the next one is unknown."""
        self._entry["unread"] = True

    def _note_change(self, page: PageFacts, at: datetime, *, was_called: bool) -> bool:
        changed = page.key() != self._entry.get("facts")
        watched: list[list[str]] = self._entry.get("stretch", [])
        seen = _time(self._entry.get("seen_at"))
        unread = self._entry.pop("unread", False)
        if seen is not None and not unread and at - seen <= UNWATCHED_AFTER:
            if watched and watched[-1][1] == seen.isoformat():
                watched[-1][1] = at.isoformat()
            else:
                watched.append([seen.isoformat(), at.isoformat()])
        if changed:
            if was_called and watched:
                self._keep_stretch(watched)
            watched = []
            self._entry["facts"] = page.key()
            self._entry["changed_at"] = at.isoformat()
        self._entry["stretch"] = watched
        self._entry["seen_at"] = at.isoformat()
        return changed

    def _keep_stretch(self, spans: list[list[str]]) -> None:
        """Add a finished stretch, dropping the earlier ones it outlasts.

        A visit that saw any of an earlier one saw all of this later one.
        """
        length = _length(_stretch(spans))
        kept = self._entry.get("stretches", [])
        while kept and _length(_stretch(kept[-1])) <= length:
            kept.pop()
        self._entry["stretches"] = [*kept, spans]

    def record_unobserved(self, situation: str) -> bool:
        """True the first time this situation is seen at this clinic today."""
        recorded = self._entry.setdefault("unobserved", [])
        if situation in recorded:
            return False
        recorded.append(situation)
        return True

    def forget_page(self) -> None:
        """What was learnt from one page says nothing about another."""
        for fact in (
            "top_called",
            "check_in_position",
            "facts",
            "changed_at",
            "seen_at",
            "stretch",
            "unread",
        ):
            self._entry.pop(fact, None)


def longest_no_change(
    stretches: tuple[NoChangeStretch, ...], since: datetime
) -> timedelta:
    """The longest of `stretches` counted from `since`, when a visit started.

    One already running then counts from then.
    """
    return max((_length(stretch, since) for stretch in stretches), default=timedelta(0))


def _length(stretch: NoChangeStretch, since: datetime | None = None) -> timedelta:
    return sum(
        (
            max(end - (start if since is None else max(start, since)), timedelta(0))
            for start, end in stretch
        ),
        timedelta(0),
    )


def _stretch(spans: list[list[str]]) -> NoChangeStretch:
    return tuple(
        (datetime.fromisoformat(start), datetime.fromisoformat(end))
        for start, end in spans
    )


def _time(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else None
