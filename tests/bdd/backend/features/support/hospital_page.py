"""What the hospital's page says at the next check, given as a read result.

The one fake at the hospital edge: no page is written by hand, so what a page
nobody captured would hold is stated as the reader's answer.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Callable

from next_is_you.domain import (
    ClinicScope,
    ExpectedCall,
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
)
from next_is_you.hospital_registry import is_after_published_start

# What `dsl.md` calls 目前燈號.
LIGHT = 40
STATES: dict[str, NumberState] = {
    "未報到": "not_checked_in",
    "初診": "first_visit",
    "已報到": "checked_in",
    "看診中": "in_consultation",
}


class HospitalPage:
    """A hospital reader that answers every read with the page the steps built."""

    def __init__(self) -> None:
        self._facts: dict[str, Any] | None = None
        self._age = timedelta()
        # When a page the reader hands out again was fetched.
        self._fetched_at: datetime | None = None
        self._unobserved = False
        # The answer in place of a page, until another page is shown.
        self._no_page: ReadFailed | ReadSkipped | None = None
        self.reads = 0
        # Called once the hospital has answered a read.
        self.after_read: Callable[[], None] = lambda: None

    def show(self, numbers: tuple[NumberStatus, ...] | None, **facts: Any) -> None:
        """A page of a clinic that is calling, in place of any page shown before."""
        self._facts = {
            "current_number": LIGHT,
            "called_in_session": True,
            "numbers": numbers,
            **facts,
        }
        self._age = timedelta()
        self._fetched_at = None
        self._unobserved = False
        self._no_page = None

    def show_queue(self, number: int, ahead: int) -> None:
        self.show(
            tuple(
                NumberStatus(listed, "checked_in")
                for listed in range(number - ahead, number + 1)
            )
        )

    def show_numbers(self, rows: list[tuple[int, str]]) -> None:
        self.show(tuple(NumberStatus(number, STATES[state]) for number, state in rows))

    def show_check_in_order(
        self, number: int, order: int, *, clinic: int | None
    ) -> None:
        self.show(
            (NumberStatus(number, "checked_in", order),),
            check_in_order=True,
            check_in_position=clinic,
        )

    def show_check_in_order_list(
        self, numbers: tuple[NumberStatus, ...] | None, *, clinic: int
    ) -> None:
        self.show(numbers, check_in_order=True, check_in_position=clinic)

    def fail(self) -> None:
        """The hospital does not answer until another page is shown."""
        self._no_page = ReadFailed("unavailable", "timeout")

    def put_off(self) -> None:
        """The reader finds it too early to ask the hospital again."""
        self._no_page = ReadSkipped("not_due")

    def lose_the_card(self) -> None:
        """The day's list no longer has the visit's clinic."""
        self._no_page = ReadFailed("unavailable", "card_not_found")

    def match_two_cards(self) -> None:
        self._no_page = ReadFailed("invalid", "ambiguous_match")

    def show_seeing(self, number: int, order: int) -> None:
        """A check-in-order clinic whose number being seen is `number`."""
        self.show(
            (NumberStatus(number, "in_consultation", order),),
            current_number=number,
            check_in_order=True,
            check_in_position=order,
        )

    def change(self, **facts: Any) -> None:
        assert self._facts is not None, "no page is shown yet"
        self._facts |= facts

    def expect_call(self, number: int) -> None:
        self.change(expected=(ExpectedCall(number, None),))

    def call_a_senior(self) -> None:
        """The page shows 敬老號 where it showed the clinic's 報到順序."""
        assert self._facts is not None and self._facts["check_in_position"]
        self.change(
            last_check_in_position=self._facts["check_in_position"],
            check_in_position=None,
            current_flag="senior",
        )

    def read_earlier(self, minutes: int) -> None:
        self.change()
        self._age = timedelta(minutes=minutes)

    def hand_out_again(self, fetched_at: datetime) -> None:
        """The reader answers with the page it fetched at `fetched_at`."""
        self.change()
        self._fetched_at = fetched_at

    def show_something_unobserved(self) -> None:
        """A situation nobody has seen on a real page of this kind."""
        self.change()
        self._unobserved = True

    def answer(self, scope: ClinicScope, now: datetime) -> Any:
        """The read result, with the same reasons as the hospital's own reader."""
        if self._no_page is not None:
            missing = self._no_page.reason == "card_not_found"
            if missing and not is_after_published_start(scope, now):
                return ReadSkipped("card_not_listed")
            return self._no_page
        assert self._facts is not None, "no page is shown yet"
        page = QueueObservation(
            scope=scope,
            observed_at=(self._fetched_at or now - self._age).isoformat(),
            **self._facts,
        )
        if self._unobserved:
            return ReadSkipped("unobserved_situation", progress=page)
        if not page.called_in_session:
            return ReadSkipped("clinic_not_started", progress=page)
        if page.check_in_order:
            return ReadSkipped("check_in_order", progress=page)
        if page.current_number is None:
            return ReadSkipped("blank_after_call", progress=page)
        return replace(page, trustworthy_current=True)

    async def observe(self, scope: ClinicScope, now: datetime) -> Any:
        self.reads += 1
        answer = self.answer(scope, now)
        self.after_read()
        return answer

    async def observe_for_start(self, scope: ClinicScope, now: datetime) -> Any:
        return await self.observe(scope, now)
