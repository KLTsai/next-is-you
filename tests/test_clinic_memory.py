"""Clinic memory: observations of one clinic in, answers out (#255)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from next_is_you.clinic_memory import (
    ClinicMemory,
    PageFacts,
    longest_no_change,
    waiting_reason,
)

T0 = datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc)


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def facts(light=None, highest=None, position=None, proven=None) -> PageFacts:
    """`proven` is the highest called the page proves, as the reader works it out."""
    return PageFacts(
        light=light,
        highest_called=highest,
        check_in_position=position,
        proven_highest_called=proven,
    )


def test_a_clinic_has_not_called_until_a_page_proves_it():
    memory = ClinicMemory()
    memory.observe(facts(light=5), at(0), proves_call=False)
    assert memory.called is False
    memory.observe(facts(light=6), at(5), proves_call=True)
    assert memory.called is True
    memory.observe(facts(light=6), at(10), proves_call=False)
    assert memory.called is True


def test_the_highest_called_only_grows_and_ignores_a_value_left_from_before():
    memory = ClinicMemory()
    memory.observe(
        facts(highest=40, proven=40), at(0), proves_call=True, carried_over=40
    )
    assert memory.top_called == 0
    memory.observe(
        facts(highest=44, proven=44), at(5), proves_call=True, carried_over=40
    )
    memory.observe(
        facts(highest=42, proven=42), at(10), proves_call=True, carried_over=40
    )
    assert memory.top_called == 44
    assert memory.is_below_top(3) is True
    assert memory.is_below_top(44) is False


def test_the_highest_called_waits_until_the_clinic_has_called():
    memory = ClinicMemory()
    memory.observe(facts(highest=9, proven=9), at(0), proves_call=False)
    assert memory.top_called == 0


def test_a_highest_called_no_page_proves_never_becomes_the_top():
    memory = ClinicMemory()
    memory.observe(facts(light=5, highest=12), at(0), proves_call=True)
    assert memory.top_called == 0
    assert memory.is_below_top(11) is False


def test_a_new_change_is_any_of_light_highest_called_or_position_moving():
    memory = ClinicMemory()
    assert memory.observe(facts(light=5, highest=5), at(0)).changed is True
    assert memory.observe(facts(light=5, highest=5), at(5)).changed is False
    assert memory.observe(facts(light=6, highest=5), at(10)).changed is True
    assert memory.observe(facts(light=6, highest=7), at(15)).changed is True
    assert memory.observe(facts(light=6, highest=7, position=3), at(20)).changed


def read_every_5_minutes(memory, page, start: int, end: int) -> None:
    for minute in range(start, end + 1, 5):
        memory.observe(page, at(minute))


def longest(memory: ClinicMemory, since: int = 0) -> timedelta:
    """The longest stretch a visit started at minute `since` would record."""
    return longest_no_change(memory.no_change_stretches, at(since))


def calling(light: int) -> ClinicMemory:
    """A clinic seen calling at minute 0 with `light` on its page."""
    memory = ClinicMemory()
    memory.observe(facts(light=light), at(0), proves_call=True)
    return memory


def test_the_longest_no_change_stretch_is_one_the_page_moved_after():
    memory = calling(5)
    read_every_5_minutes(memory, facts(light=5), 5, 25)
    assert longest(memory) == timedelta(0)
    memory.observe(facts(light=6), at(30))
    assert longest(memory) == timedelta(minutes=30)
    read_every_5_minutes(memory, facts(light=6), 35, 90)
    assert longest(memory) == timedelta(minutes=30)
    memory.observe(facts(light=7), at(95))
    assert longest(memory) == timedelta(minutes=65)


def test_a_stretch_running_when_a_visit_starts_counts_from_its_start():
    memory = calling(5)
    read_every_5_minutes(memory, facts(light=5), 5, 40)
    memory.observe(facts(light=6), at(45))
    read_every_5_minutes(memory, facts(light=6), 50, 60)
    memory.observe(facts(light=7), at(65))
    # The first stretch ran 45 minutes, the second 20.
    assert longest(memory) == timedelta(minutes=45)
    assert longest(memory, since=30) == timedelta(minutes=20)
    assert longest(memory, since=50) == timedelta(minutes=15)
    assert longest(memory, since=65) == timedelta(0)


def test_stillness_before_the_first_call_is_not_counted():
    memory = ClinicMemory()
    read_every_5_minutes(memory, facts(light=4), 0, 40)
    memory.observe(facts(light=5), at(45), proves_call=True)
    assert longest(memory) == timedelta(0)


def test_the_time_around_a_failed_read_is_not_standing_still():
    memory = calling(5)
    memory.observe(facts(light=5), at(5))
    memory.page_unread()
    memory.observe(facts(light=5), at(12))
    memory.observe(facts(light=6), at(15))
    # 0 to 5 and 12 to 15.
    assert longest(memory) == timedelta(minutes=8)


def test_more_than_10_minutes_with_no_read_is_not_standing_still():
    memory = calling(5)
    memory.observe(facts(light=5), at(10))
    memory.observe(facts(light=5), at(21))
    memory.observe(facts(light=6), at(24))
    # 0 to 10 and 21 to 24.
    assert longest(memory) == timedelta(minutes=13)


def test_an_unobserved_situation_is_new_once_per_day():
    memory = ClinicMemory()
    assert memory.record_unobserved("later_block_opening") is True
    assert memory.record_unobserved("later_block_opening") is False
    assert memory.record_unobserved("another_situation") is True


def test_what_was_learnt_from_one_page_is_forgotten_when_the_page_changes():
    memory = ClinicMemory()
    memory.observe(facts(light=5, highest=9, proven=9), at(0), proves_call=True)
    assert memory.top_called == 9
    memory.forget_page()
    assert memory.top_called == 0
    assert memory.called is True


def test_a_card_number_means_called_and_waiting_has_one_answer():
    memory = ClinicMemory()
    memory.mark_called()
    assert memory.called is True
    assert waiting_reason(called=False, check_in_order=False) == "clinic_not_started"
    assert waiting_reason(called=False, check_in_order=True) == "clinic_not_started"
    assert waiting_reason(called=True, check_in_order=True) == "check_in_order"
    assert waiting_reason(called=None, check_in_order=True) == "check_in_order"
    assert waiting_reason(called=True, check_in_order=False) is None
    assert waiting_reason(called=None, check_in_order=False) is None


def test_the_last_known_check_in_position_is_kept_when_a_later_page_hides_it():
    memory = ClinicMemory()
    memory.observe(facts(light=5, position=12), at(0), proves_call=True)
    assert memory.last_check_in_position == 12
    # A 敬老號 read shows no 報到順序: the last known one stands.
    memory.observe(facts(light=6), at(5))
    assert memory.last_check_in_position == 12
    memory.observe(facts(light=7, position=15), at(10))
    assert memory.last_check_in_position == 15


def test_a_check_in_position_waits_for_a_call_and_ignores_one_left_from_before():
    memory = ClinicMemory()
    memory.observe(facts(position=9), at(0), proves_call=False)
    assert memory.last_check_in_position is None
    memory.observe(
        facts(light=5, position=9), at(5), proves_call=True, carried_over_position=9
    )
    assert memory.last_check_in_position is None
    memory.observe(facts(light=6, position=11), at(10), carried_over_position=9)
    assert memory.last_check_in_position == 11
    memory.forget_page()
    assert memory.last_check_in_position is None
