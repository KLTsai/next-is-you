from datetime import date

import pytest

from next_is_you.domain import ClinicScope, ClinicSession, QueueObservation
from next_is_you.reminder_decision import (
    ReminderMemory,
    ReminderState,
    StoredReminders,
    after_page_understood,
    after_start_read,
    decide_reminders,
)


@pytest.fixture
def scope() -> ClinicScope:
    return ClinicScope(
        hospital="ntuh-main",
        visit_date=date(2026, 9, 27),
        department_code="MED",
        clinic_code="MED-101",
        session=ClinicSession.AFTERNOON,
        doctor_code="D-01",
        room_code="101",
    )


def observation(scope: ClinicScope, current_number: int, *, trustworthy: bool = True):
    return QueueObservation(
        scope=scope,
        observed_at="2026-09-27T13:00:00+08:00",
        current_number=current_number,
        trustworthy_current=trustworthy,
    )


def state(
    last: int | None = None,
    unusable: int = 0,
    stored: tuple[tuple[str, str, str], ...] = (),
) -> ReminderState:
    return ReminderState(
        ReminderMemory(last, unusable), StoredReminders.from_rows(stored)
    )


def decide(scope, read, recipients=("family-a",), *, patient=85, current=None):
    return decide_reminders(
        expected_scope=scope,
        patient_number=patient,
        observation=read,
        recipients=recipients,
        state=current or state(),
    )


def owed(decision) -> tuple[tuple[str, str], ...]:
    return tuple((item.recipient_id, item.kind) for item in decision.reminders)


@pytest.mark.parametrize("current", [82, 83, 84])
def test_near_window_remind_every_selected_recipient_on_a_move(scope, current):
    decision = decide(
        scope,
        observation(scope, current),
        ("family-a", "family-b"),
        current=state(last=81),
    )

    assert owed(decision) == (("family-a", "near"), ("family-b", "near"))
    assert decision.reminders[0].text == "候診進度已接近您的號碼，請留意現場叫號。"
    assert decision.memory == ReminderMemory(current, 0)
    assert decision.current_number == current


def test_first_in_window_read_reminds_when_no_previous_scheduled_read(scope):
    decision = decide(scope, observation(scope, 82))

    assert owed(decision) == (("family-a", "near"),)


def test_same_number_as_previous_scheduled_read_owes_nothing(scope):
    decision = decide(scope, observation(scope, 83), current=state(last=83))

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(83, 0)


def test_moving_backward_inside_the_window_reminds_again(scope):
    decision = decide(scope, observation(scope, 83), current=state(last=84))

    assert owed(decision) == (("family-a", "near"),)


def test_recipient_at_the_near_cap_gets_no_further_reminder(scope):
    stored = tuple(("family-a", "near", "accepted") for _ in range(20)) + tuple(
        ("family-b", "near", "superseded") for _ in range(19)
    )
    decision = decide(
        scope,
        observation(scope, 83),
        ("family-a", "family-b"),
        current=state(last=82, stored=stored),
    )

    assert owed(decision) == (("family-b", "near"),)
    assert decision.memory == ReminderMemory(83, 0)


@pytest.mark.parametrize("current", [81, 85, 86])
def test_outside_near_window_never_reminds_or_catches_up(scope, current):
    decision = decide(scope, observation(scope, current), current=state(last=70))

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(current, 0)


def test_untrusted_or_wrong_scope_read_owes_no_near_reminder(scope):
    other_scope = ClinicScope(
        hospital=scope.hospital,
        visit_date=scope.visit_date,
        department_code=scope.department_code,
        clinic_code=scope.clinic_code,
        session=ClinicSession.MORNING,
        doctor_code=scope.doctor_code,
        room_code=scope.room_code,
    )
    decision = decide(
        scope, observation(other_scope, 82), current=state(last=70, unusable=1)
    )

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(70, 2)
    assert decision.current_number is None


def test_third_unusable_read_owes_one_warning_to_those_not_yet_warned(scope):
    decision = decide(
        scope,
        None,
        ("family-a", "family-b"),
        current=state(unusable=2, stored=(("family-a", "unavailable", "accepted"),)),
    )

    assert owed(decision) == (("family-b", "unavailable"),)
    assert decision.reminders[0].text == "目前無法取得診間候診進度，請留意現場叫號。"
    assert decision.memory == ReminderMemory(None, 3)


def test_fourth_unusable_read_does_not_repeat_the_warning(scope):
    decision = decide(scope, None, current=state(unusable=3))

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(None, 4)


def test_a_warning_the_cap_stops_is_reported_for_that_recipient_only(scope):
    kinds = (
        "check_in_soon",
        "passed",
        "checked_in",
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list",
        "left_list_not_checked_in",
    )
    stored = tuple(("family-a", kind, "accepted") for kind in kinds)
    decision = decide(
        scope,
        None,
        ("family-a", "family-b"),
        current=state(unusable=2, stored=stored),
    )

    assert owed(decision) == (("family-b", "unavailable"),)
    assert decision.cap_blocked == ("family-a",)


def test_skipped_reminders_and_near_ones_do_not_count_toward_the_cap(scope):
    stored = (
        tuple(("family-a", "near", "accepted") for _ in range(10))
        + (("family-a", "passed", "skipped"),) * 1
        + tuple(
            ("family-a", kind, "accepted")
            for kind in ("check_in_soon", "checked_in", "getting_close")
        )
    )
    decision = decide(scope, None, current=state(unusable=2, stored=stored))

    assert owed(decision) == (("family-a", "unavailable"),)
    assert decision.cap_blocked == ()


def test_a_read_run_again_from_the_same_state_owes_the_same(scope):
    # A tick cut off before its commit leaves the state as it was.
    first = decide(scope, observation(scope, 83), current=state(last=82))
    second = decide(scope, observation(scope, 83), current=state(last=82))

    assert first == second


def test_valid_read_resets_the_unusable_run_and_equality_is_display_only(scope):
    decision = decide(scope, observation(scope, 85), current=state(last=83, unusable=2))

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(85, 0)
    assert decision.current_number == 85


def test_an_understood_page_without_a_number_ends_the_unusable_run():
    decision = after_page_understood(ReminderMemory(83, 2))

    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(83, 0)
    assert decision.current_number is None


def test_a_start_read_ends_the_unusable_run_and_keeps_the_last_scheduled_number():
    decision = after_start_read(ReminderMemory(83, 2), 84)

    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(83, 0)
    assert decision.current_number == 84
