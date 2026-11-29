"""Clinic memory: observations of one clinic in, answers out (#255)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from next_is_you.clinic_memory import ClinicMemory, PageFacts, waiting_reason

T0 = datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc)


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def facts(light=None, highest=None, position=None) -> PageFacts:
    return PageFacts(light=light, highest_called=highest, check_in_position=position)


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
    memory.observe(facts(highest=40), at(0), proves_call=True, carried_over=40)
    assert memory.top_called == 0
    memory.observe(facts(highest=44), at(5), proves_call=True, carried_over=40)
    memory.observe(facts(highest=42), at(10), proves_call=True, carried_over=40)
    assert memory.top_called == 44
    assert memory.is_below_top(3) is True
    assert memory.is_below_top(44) is False


def test_the_highest_called_waits_until_the_clinic_has_called():
    memory = ClinicMemory()
    memory.observe(facts(highest=9), at(0), proves_call=False)
    assert memory.top_called == 0


def test_a_new_change_is_any_of_light_highest_called_or_position_moving():
    memory = ClinicMemory()
    assert memory.observe(facts(light=5, highest=5), at(0)).changed is True
    assert memory.observe(facts(light=5, highest=5), at(5)).changed is False
    assert memory.observe(facts(light=6, highest=5), at(10)).changed is True
    assert memory.observe(facts(light=6, highest=7), at(15)).changed is True
    assert memory.observe(facts(light=6, highest=7, position=3), at(20)).changed


def test_the_longest_no_change_stretch_counts_the_one_still_running():
    memory = ClinicMemory()
    memory.observe(facts(light=5), at(0))
    memory.observe(facts(light=5), at(20))
    memory.observe(facts(light=6), at(30))
    assert memory.longest_no_change == timedelta(minutes=30)
    memory.observe(facts(light=6), at(45))
    memory.observe(facts(light=6), at(50))
    assert memory.longest_no_change == timedelta(minutes=30)
    memory.observe(facts(light=6), at(75))
    assert memory.longest_no_change == timedelta(minutes=45)


def test_a_light_that_goes_blank_then_returns_is_a_pause_reported_once():
    memory = ClinicMemory()
    memory.observe(facts(light=5), at(0), proves_call=True)
    memory.went_blank()
    memory.went_blank()
    assert memory.calling_resumed() is True
    assert memory.calling_resumed() is False


def test_calling_resumed_is_false_when_no_light_went_blank():
    assert ClinicMemory().calling_resumed() is False


def test_an_unobserved_situation_is_new_once_per_day():
    memory = ClinicMemory()
    assert memory.record_unobserved("evening_session") is True
    assert memory.record_unobserved("evening_session") is False
    assert memory.record_unobserved("midday_blank") is True


def test_the_clinic_ended_stays_ended():
    memory = ClinicMemory()
    assert memory.ended is False
    memory.end()
    assert memory.ended is True


def test_what_was_learnt_from_one_page_is_forgotten_when_the_page_changes():
    memory = ClinicMemory()
    memory.observe(facts(light=5, highest=9), at(0), proves_call=True)
    memory.went_blank()
    memory.forget_page()
    assert memory.top_called == 0
    assert memory.calling_resumed() is False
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
