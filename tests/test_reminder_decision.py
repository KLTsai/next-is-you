from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you.captain_alert import alert_text
from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
    ExpectedCall,
    NumberState,
    NumberStatus,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
)
from next_is_you.paused_service import SendInterruptionReason
from next_is_you.read_verdict import judged_read
from next_is_you.reminder_decision import (
    REMINDER_KINDS,
    ReminderMemory,
    ReminderState,
    StoredReminder,
    StoredReminders,
    after_page_understood,
    after_start_read,
    decide_reminders,
    reminder_text,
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


def observation(
    scope: ClinicScope,
    current_number: int = 70,
    *,
    trustworthy: bool = True,
    highest: int | None = None,
    numbers: tuple[NumberStatus, ...] | None = None,
    expected: tuple[ExpectedCall, ...] = (),
):
    return QueueObservation(
        scope=scope,
        observed_at="2026-09-27T13:00:00+08:00",
        current_number=current_number,
        trustworthy_current=trustworthy,
        highest_called_number=highest,
        numbers=numbers,
        expected=expected,
        called_in_session=True,
    )


def queue(ahead: int, *, patient: int = 85, own: NumberState = "checked_in"):
    """The listed numbers of a clinic: `ahead` checked-in numbers below the patient's."""
    return (
        *(NumberStatus(patient - 1 - index, "checked_in") for index in range(ahead)),
        NumberStatus(patient, own),
    )


def state(
    unusable: int = 0,
    stored: tuple[tuple[str, str, str], ...] = (),
    own: NumberState | None = None,
) -> ReminderState:
    # Each was requested from LINE once, so a cancelled one still counts.
    rows = tuple(
        StoredReminder(recipient, kind, outcome, attempt_count=1, event_id="")
        for recipient, kind, outcome in stored
    )
    return ReminderState(remembered(unusable, own, called=False), StoredReminders(rows))


def remembered(
    unusable: int, own: NumberState | None, *, called: bool = True
) -> ReminderMemory:
    """The memory of a visit whose only listing read showed `own`."""
    return ReminderMemory(
        unusable,
        own,
        own in ("checked_in", "in_consultation"),
        number_seen=own is not None,
        clinic_called=called,
        listed_absent_reads=None if own is None else 0,
    )


CLINIC = "台大內科 07診"
# The time of the pages `observation` builds, so a read is as fresh as the scheduler judges it.
READ_AT = datetime(2026, 9, 27, 13, 0, tzinfo=timezone(timedelta(hours=8)))


def decide(
    scope,
    read,
    recipients=("family-a",),
    *,
    patient=85,
    current=None,
    started=True,
):
    return decide_reminders(
        expected_scope=scope,
        clinic=CLINIC,
        patient_number=patient,
        read=judged_read(read, scope, READ_AT),
        recipients=recipients,
        state=current or state(),
        after_published_start=started,
    )


def owed(decision) -> tuple[tuple[str, str], ...]:
    return tuple(
        (item.recipient_id, item.kind)
        for item in decision.reminders
        if not item.skipped
    )


def skipped(decision) -> tuple[str, ...]:
    return tuple(item.kind for item in decision.reminders if item.skipped)


def sent(kind: str, recipient: str = "family-a", outcome: str = "accepted"):
    return (recipient, kind, outcome)


CHECKED_IN_12_AHEAD = (
    "台大內科 07診：85 號已報到，前面約 12 人。"
    "叫號順序可能變動，系統會盡量在快輪到時通知你，但可能來不及，離開診間附近前請留意。"
)


def test_a_checked_in_number_is_told_how_many_people_are_ahead(scope):
    decision = decide(scope, observation(scope, numbers=queue(12)))

    assert owed(decision) == (("family-a", "checked_in"),)
    assert decision.reminders[0].text == CHECKED_IN_12_AHEAD


def test_the_checked_in_text_names_the_highest_called_only_when_the_read_has_one(scope):
    decision = decide(scope, observation(scope, highest=27, numbers=queue(12)))

    assert decision.reminders[0].text == (
        "台大內科 07診：85 號已報到，已叫最大號 27，前面約 12 人。"
        "叫號順序可能變動，系統會盡量在快輪到時通知你，但可能來不及，離開診間附近前請留意。"
    )


def test_getting_close_comes_at_8_people_ahead_and_almost_turn_at_5(scope):
    getting_close = decide(
        scope,
        observation(scope, numbers=queue(8)),
        current=state(stored=(sent("checked_in"),)),
    )
    almost = decide(
        scope,
        observation(scope, highest=27, numbers=queue(5)),
        current=state(stored=(sent("checked_in"), sent("getting_close"))),
    )

    assert owed(getting_close) == (("family-a", "getting_close"),)
    assert getting_close.reminders[0].text == (
        "台大內科 07診：85 號前面約剩 8 人，可以開始往診間走了。"
    )
    assert owed(almost) == (("family-a", "almost_turn"),)
    assert almost.reminders[0].text == (
        "台大內科 07診：85 號快輪到了，已叫最大號 27，請回到診間門口等候。"
    )


def test_getting_close_names_the_highest_called_when_the_read_has_one(scope):
    decision = decide(
        scope,
        observation(scope, highest=27, numbers=queue(7)),
        current=state(stored=(sent("checked_in"),)),
    )

    assert decision.reminders[0].text == (
        "台大內科 07診：85 號前面約剩 7 人，已叫最大號 27，可以開始往診間走了。"
    )


def test_a_number_listed_in_expected_calls_is_almost_turn_whatever_is_ahead(scope):
    decision = decide(
        scope,
        observation(
            scope, numbers=queue(12), expected=(ExpectedCall(85, "sequential"),)
        ),
        current=state(stored=(sent("checked_in"), sent("getting_close"))),
    )

    assert owed(decision) == (("family-a", "almost_turn"),)


def test_only_the_most_urgent_is_sent_and_the_others_count_as_sent(scope):
    decision = decide(scope, observation(scope, numbers=queue(4)))

    assert owed(decision) == (("family-a", "almost_turn"),)
    assert sorted(skipped(decision)) == ["checked_in", "getting_close"]
    assert "快輪到了" in decision.reminders[-1].text


def test_each_reminder_is_sent_once_and_a_later_rise_does_not_re_arm_it(scope):
    stored = (sent("checked_in"), sent("getting_close"), sent("almost_turn"))

    assert (
        decide(
            scope, observation(scope, numbers=queue(4)), current=state(stored=stored)
        ).reminders
        == ()
    )
    assert (
        decide(
            scope, observation(scope, numbers=queue(12)), current=state(stored=stored)
        ).reminders
        == ()
    )
    # A skipped reminder holds its kind too.
    held = (
        sent("checked_in", outcome="skipped"),
        sent("getting_close", outcome="skipped"),
        sent("almost_turn"),
    )
    assert (
        decide(
            scope, observation(scope, numbers=queue(7)), current=state(stored=held)
        ).reminders
        == ()
    )


def test_people_ahead_are_the_checked_in_and_being_seen_numbers_below_the_patients(
    scope,
):
    numbers = (
        NumberStatus(80, "in_consultation"),
        NumberStatus(81, "checked_in"),
        NumberStatus(82, "not_checked_in"),
        NumberStatus(83, "first_visit"),
        NumberStatus(86, "checked_in"),
        NumberStatus(85, "checked_in"),
    )
    decision = decide(scope, observation(scope, numbers=numbers))

    assert "前面約 2 人" in decision.reminders[0].text


def test_the_current_light_alone_never_triggers_a_reminder(scope):
    for light in (60, 82, 84, 85):
        assert (
            decide(
                scope,
                observation(scope, light, numbers=queue(12, own="not_checked_in")),
            ).reminders
            == ()
        )


def test_a_read_that_lists_no_numbers_is_never_counted_as_nobody_ahead(scope):
    decision = decide(scope, observation(scope, 84, numbers=None))

    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(0, clinic_called=True)


@pytest.mark.parametrize("own", ["not_checked_in", "first_visit", "in_consultation"])
def test_a_number_that_is_not_checked_in_gets_none_of_them(scope, own):
    assert decide(scope, observation(scope, numbers=queue(3, own=own))).reminders == ()


def test_a_number_the_page_does_not_list_gets_none_of_them(scope):
    numbers = tuple(item for item in queue(3) if item.number != 85)

    assert decide(scope, observation(scope, numbers=numbers)).reminders == ()


def test_a_check_in_order_clinic_gets_none_of_them(scope):
    read = replace(observation(scope, numbers=queue(3)), check_in_order=True)

    assert decide(scope, read).reminders == ()


def test_a_recipient_already_told_is_not_told_again_while_another_is(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(12)),
        ("family-a", "family-b"),
        current=state(stored=(sent("checked_in"),)),
    )

    assert owed(decision) == (("family-b", "checked_in"),)


def test_a_recipient_at_the_cap_of_8_gets_no_reminder_and_is_reported(scope):
    kinds = (
        "check_in_soon",
        "passed",
        "check_in_order",
        "left_list",
        "left_list_not_checked_in",
        "unavailable",
    )
    stored = tuple(sent(kind) for kind in kinds) + (
        sent("checked_in"),
        sent("getting_close"),
    )
    decision = decide(
        scope,
        observation(scope, numbers=queue(4)),
        ("family-a", "family-b"),
        current=state(stored=stored),
    )

    assert owed(decision) == (("family-b", "almost_turn"),)
    assert decision.cap_blocked == ("family-a",)


def test_untrusted_or_wrong_scope_read_owes_no_checked_in_reminder(scope):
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
        scope,
        observation(other_scope, 82, numbers=queue(3)),
        current=state(unusable=1),
    )

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(2)
    assert decision.highest_called is None


def test_third_unusable_read_owes_one_warning_to_those_not_yet_warned(scope):
    decision = decide(
        scope,
        None,
        ("family-a", "family-b"),
        current=state(unusable=2, stored=(("family-a", "unavailable", "accepted"),)),
    )

    assert owed(decision) == (("family-b", "unavailable"),)
    assert (
        decision.reminders[0].text
        == "台大內科 07診：85 號，目前無法取得診間候診進度，請留意現場叫號。"
    )
    assert decision.memory == ReminderMemory(3)


def test_fourth_unusable_read_does_not_repeat_the_warning(scope):
    warned = state(unusable=3, stored=(sent("unavailable"),))
    decision = decide(scope, None, current=warned)

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(4)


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


def test_skipped_reminders_and_organizer_notices_do_not_count_toward_the_cap(scope):
    stored = (
        tuple(("family-a", "first_notice", "accepted") for _ in range(10))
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
    first = decide(scope, observation(scope, numbers=queue(4)), current=state())
    second = decide(scope, observation(scope, numbers=queue(4)), current=state())

    assert first == second


def test_valid_read_resets_the_unusable_run_and_equality_is_display_only(scope):
    decision = decide(scope, observation(scope, 85), current=state(unusable=2))

    assert owed(decision) == ()
    assert decision.memory == ReminderMemory(0, number_seen=True, clinic_called=True)
    assert decision.highest_called is None


def test_a_read_in_this_session_shows_its_highest_called(scope):
    decision = decide(scope, observation(scope, 85, highest=27), current=state())

    assert decision.highest_called == 27


def test_a_highest_called_from_the_frozen_state_is_not_shown(scope):
    stale = replace(observation(scope, 85, highest=27), called_in_session=False)

    assert decide(scope, stale, current=state()).highest_called is None
    assert after_page_understood(stale, ReminderMemory()).highest_called is None


def test_an_understood_page_without_a_number_ends_the_unusable_run():
    decision = after_page_understood(None, ReminderMemory())

    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(0)
    assert decision.highest_called is None


def test_an_understood_page_keeps_its_highest_called_for_the_organizer(scope):
    page = observation(scope, 85, highest=27)

    assert after_page_understood(page, ReminderMemory()).highest_called == 27


def test_a_start_read_ends_the_unusable_run(scope):
    decision = after_start_read(observation(scope, 84, highest=27), 85)

    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(0, clinic_called=True)
    assert decision.highest_called == 27


def test_a_skipped_read_with_a_page_ends_a_run_of_unusable_reads(scope):
    page = observation(scope, None, numbers=(), highest=27)
    decision = decide(
        scope,
        ReadSkipped("blank_after_call", progress=page),
        current=state(unusable=2),
    )
    understood = ReminderMemory(clinic_called=True)
    assert decision == after_page_understood(page, understood)
    assert decision.memory == understood
    assert decision.highest_called == 27


@pytest.mark.parametrize("reason", ["not_due", "clinic_not_started"])
def test_a_skipped_read_without_a_page_decides_nothing(scope, reason):
    assert decide(scope, ReadSkipped(reason), current=state(unusable=2)) is None


# Reminders (a), (b) and the being-seen message of a patient who has not checked in (#166).


def not_checked_in(scope, highest, *, own: NumberState = "not_checked_in", patient=35):
    return observation(
        scope,
        40,
        highest=highest,
        numbers=queue(0, patient=patient, own=own),
    )


def decide35(scope, read, *, current=None, recipients=("family-a",)):
    return decide(scope, read, recipients, patient=35, current=current)


def test_a_number_not_checked_in_is_told_it_will_be_called_soon(scope):
    decision = decide35(scope, not_checked_in(scope, 27))

    assert owed(decision) == (("family-a", "check_in_soon"),)
    assert decision.reminders[0].text == (
        "台大內科 07診：35 號快叫到了（已叫最大號 27），請先到診間插卡報到。"
    )


@pytest.mark.parametrize("own", ["not_checked_in", "first_visit"])
def test_a_first_visit_number_is_not_checked_in_either(scope, own):
    decision = decide35(scope, not_checked_in(scope, 27, own=own))

    assert owed(decision) == (("family-a", "check_in_soon"),)


@pytest.mark.parametrize(
    ("highest", "kinds"),
    [
        (24, ()),
        (25, ("check_in_soon",)),
        (34, ("check_in_soon",)),
        (35, ()),
        (36, ("passed",)),
    ],
)
def test_check_in_soon_is_within_10_below_and_passed_is_past_the_number(
    scope, highest, kinds
):
    decision = decide35(scope, not_checked_in(scope, highest))

    assert tuple(kind for _, kind in owed(decision)) == kinds


def test_a_number_the_clinic_has_called_past_is_told_to_check_in_now(scope):
    decision = decide35(scope, not_checked_in(scope, 40))

    assert owed(decision) == (("family-a", "passed"),)
    assert decision.reminders[0].text == (
        "台大內科 07診：35 號已經叫過了，但還沒報到。"
        "請盡快到診間插卡報到，報到後會再安排看診。"
    )


def test_a_jump_past_the_number_in_one_read_sends_only_the_passed_message(scope):
    decision = decide35(scope, not_checked_in(scope, 40))

    assert owed(decision) == (("family-a", "passed"),)
    assert skipped(decision) == ()


def test_each_of_them_is_sent_once_and_a_later_read_sends_the_next(scope):
    first = decide35(scope, not_checked_in(scope, 30))
    assert owed(first) == (("family-a", "check_in_soon"),)

    stored = (sent("check_in_soon"),)
    assert (
        decide35(
            scope, not_checked_in(scope, 31), current=state(stored=stored)
        ).reminders
        == ()
    )
    later = decide35(scope, not_checked_in(scope, 36), current=state(stored=stored))
    assert owed(later) == (("family-a", "passed"),)
    assert skipped(later) == ()

    both = stored + (sent("passed"),)
    assert (
        decide35(scope, not_checked_in(scope, 50), current=state(stored=both)).reminders
        == ()
    )


def test_a_page_frozen_from_an_earlier_session_sends_neither(scope):
    read = replace(not_checked_in(scope, 40), called_in_session=False)

    assert decide35(scope, read).reminders == ()


def test_no_highest_called_sends_neither(scope):
    assert decide35(scope, not_checked_in(scope, None)).reminders == ()


def test_a_check_in_order_clinic_gets_neither(scope):
    read = replace(not_checked_in(scope, 40), check_in_order=True)

    assert decide35(scope, read).reminders == ()


def test_a_number_the_page_does_not_list_gets_neither(scope):
    read = replace(not_checked_in(scope, 40), numbers=queue(2, patient=20))
    seen = ReminderState(ReminderMemory(number_seen=True), StoredReminders(()))

    assert decide35(scope, read, current=seen).reminders == ()


def test_a_read_that_lists_no_numbers_gets_neither(scope):
    read = replace(not_checked_in(scope, 40), numbers=None)

    assert decide35(scope, read).reminders == ()


BEING_SEEN_TEXT = (
    "台大內科 07診：診間正在叫 35 號，系統剛才看到還沒報到。"
    "如果還沒插卡，請盡快到診間報到。"
)


@pytest.mark.parametrize("before", ["not_checked_in", "first_visit"])
def test_being_seen_on_a_number_last_read_as_not_checked_in_sends_one_message(
    scope, before
):
    read = not_checked_in(scope, 33, own="in_consultation")

    decision = decide35(scope, read, current=state(own=before))

    assert owed(decision) == (("family-a", "passed"),)
    assert decision.reminders[0].text == BEING_SEEN_TEXT


def test_a_later_pass_after_the_being_seen_message_sends_nothing_more(scope):
    stored = (sent("passed"),)

    still_seen = decide35(
        scope,
        not_checked_in(scope, 33, own="in_consultation"),
        current=state(own="in_consultation", stored=stored),
    )
    passed_later = decide35(
        scope,
        not_checked_in(scope, 40),
        current=state(own="not_checked_in", stored=stored),
    )

    assert still_seen.reminders == ()
    assert passed_later.reminders == ()


@pytest.mark.parametrize("before", [None, "checked_in", "in_consultation"])
def test_being_seen_sends_nothing_without_a_not_checked_in_read_before(scope, before):
    read = not_checked_in(scope, 33, own="in_consultation")

    assert decide35(scope, read, current=state(own=before)).reminders == ()


def test_after_the_passed_message_a_later_being_seen_read_sends_nothing(scope):
    decision = decide35(
        scope,
        not_checked_in(scope, 40, own="in_consultation"),
        current=state(own="not_checked_in", stored=(sent("passed"),)),
    )

    assert decision.reminders == ()


def test_being_seen_on_a_checked_in_number_sends_nothing(scope):
    read = observation(scope, 40, numbers=queue(0, patient=35, own="in_consultation"))

    assert decide35(scope, read, current=state(own="checked_in")).reminders == ()


def test_the_cap_of_8_stops_the_not_checked_in_messages_too(scope):
    kinds = (
        "checked_in",
        "getting_close",
        "almost_turn",
        "check_in_order",
        "left_list",
        "left_list_not_checked_in",
        "unavailable",
        "moved_today",
    )
    decision = decide35(
        scope,
        not_checked_in(scope, 27),
        current=state(stored=tuple(sent(kind) for kind in kinds)),
    )

    assert owed(decision) == ()
    assert decision.cap_blocked == ("family-a",)


def labelled(scope, *, light=14, own: NumberState = "not_checked_in", **changes):
    """A page labelling 35 已叫最大號 that proves no call of it."""
    read = observation(scope, light, numbers=queue(0, patient=35, own=own))
    return replace(read, **{"labelled_highest_called": 35, **changes})


MAY_HAVE_BEEN_CALLED_TEXT = (
    "台大內科 07診：35 號可能已經叫過，或正要叫到，但還沒報到。請盡快到診間插卡報到。"
)


@pytest.mark.parametrize("own", ["not_checked_in", "first_visit"])
def test_a_number_labelled_highest_called_may_have_been_called(scope, own):
    decision = decide35(scope, labelled(scope, own=own))

    assert owed(decision) == (("family-a", "passed"),)
    assert decision.reminders[0].text == MAY_HAVE_BEEN_CALLED_TEXT
    # The label is not proof, so nothing is kept as the highest called.
    assert decision.highest_called is None


@pytest.mark.parametrize(
    "changes",
    [
        {"expected": (ExpectedCall(35, "sequential"),)},
        {"check_in_order": True},
        # A label left from an earlier session is left out by the reader.
        {"labelled_highest_called": None},
        {"labelled_highest_called": 34},
        {"called_in_session": False},
        {"current_number": 35},
        {"numbers": queue(0, patient=35, own="checked_in")},
    ],
)
def test_the_may_have_been_called_message_needs_every_condition(scope, changes):
    decision = decide35(scope, labelled(scope, **changes))

    assert "passed" not in [kind for _, kind in owed(decision)]


def test_a_blank_light_after_the_last_call_still_may_have_been_called(scope):
    blank = ReadSkipped("blank_after_call", progress=labelled(scope, light=None))

    first = decide35(scope, blank)
    again = decide35(scope, blank, current=state(stored=(sent("passed"),)))

    assert owed(first) == (("family-a", "passed"),)
    assert first.reminders[0].text == MAY_HAVE_BEEN_CALLED_TEXT
    assert again.reminders == ()


def test_may_have_been_called_is_more_urgent_than_check_in_soon(scope):
    decision = decide35(scope, labelled(scope, highest_called_number=30))

    assert owed(decision) == (("family-a", "passed"),)
    assert skipped(decision) == ("check_in_soon",)


def test_after_the_passed_kind_the_label_and_a_later_call_send_nothing(scope):
    told = state(own="not_checked_in", stored=(sent("passed"),))

    assert decide35(scope, labelled(scope), current=told).reminders == ()
    assert decide35(scope, not_checked_in(scope, 40), current=told).reminders == ()


# The patient's own status on the latest read that listed numbers is the memory the
# being-seen message reads.


@pytest.mark.parametrize(
    "own", ["not_checked_in", "first_visit", "checked_in", "in_consultation"]
)
def test_a_read_that_lists_the_number_remembers_its_status(scope, own):
    decision = decide35(scope, not_checked_in(scope, None, own=own))

    assert decision.memory == remembered(0, own)


def test_a_read_that_lists_numbers_without_the_patients_forgets_the_status(scope):
    read = replace(not_checked_in(scope, None), numbers=queue(2, patient=20))

    decision = decide35(scope, read, current=state(own="not_checked_in"))

    assert decision.memory == ReminderMemory(
        0, None, number_seen=True, clinic_called=True, listed_absent_reads=1
    )


def test_a_read_that_lists_no_numbers_keeps_the_status(scope):
    read = replace(not_checked_in(scope, None), numbers=None)

    decision = decide35(scope, read, current=state(own="not_checked_in"))

    assert decision.memory == remembered(0, "not_checked_in")


def test_an_unusable_read_that_lists_numbers_still_records_the_status(scope):
    read = replace(
        not_checked_in(scope, None, own="in_consultation"), trustworthy_current=False
    )

    decision = decide35(scope, read, current=state(unusable=1, own="not_checked_in"))

    assert decision.memory == remembered(2, "in_consultation")


def test_an_unusable_read_of_another_clinic_keeps_the_status(scope):
    other = replace(scope, clinic_code="MED-999")
    read = replace(not_checked_in(scope, None, own="in_consultation"), scope=other)

    decision = decide35(scope, read, current=state(own="not_checked_in"))

    assert decision.memory == remembered(1, "not_checked_in", called=False)


def test_a_failed_read_keeps_the_status(scope):
    decision = decide35(scope, None, current=state(own="not_checked_in"))

    assert decision.memory == remembered(1, "not_checked_in", called=False)


def test_a_skipped_read_that_lists_numbers_records_the_status(scope):
    page = not_checked_in(scope, None, own="first_visit")
    decision = decide35(
        scope,
        ReadSkipped("clinic_not_started", progress=page),
        current=state(unusable=2, own="not_checked_in"),
    )

    assert decision.memory == ReminderMemory(
        0, "first_visit", number_seen=True, clinic_called=True, listed_absent_reads=0
    )
    assert decision.reminders == ()


def test_a_start_read_records_the_status(scope):
    decision = after_start_read(not_checked_in(scope, None, own="first_visit"), 35)

    assert decision.memory == remembered(0, "first_visit")


# Check-in-order clinics (#167): (f), and (c), (d), (e) from 報到N minus 報到順序.


def check_in_order_page(
    scope,
    patient_check_in=None,
    *,
    own: NumberState = "checked_in",
    position: int | None = 20,
    last_known: int | None = None,
    called: bool | None = True,
    numbers="listed",
    expected: tuple[ExpectedCall, ...] = (),
    flag=None,
):
    listed = (
        (NumberStatus(85, own, patient_check_in),) if numbers == "listed" else numbers
    )
    return QueueObservation(
        scope=scope,
        observed_at=READ_AT.isoformat(),
        current_number=19,
        check_in_order=True,
        check_in_position=position,
        last_check_in_position=last_known,
        current_flag=flag,
        numbers=listed,
        expected=expected,
        called_in_session=called,
    )


def waiting(scope, page, reason="check_in_order"):
    return ReadSkipped(reason, progress=page)


def test_a_number_not_checked_in_is_told_once_the_clinic_calls_by_check_in_order(scope):
    page = check_in_order_page(scope, own="not_checked_in")
    decision = decide(scope, waiting(scope, page))

    assert owed(decision) == (("family-a", "check_in_order"),)
    assert decision.reminders[0].text == (
        "台大內科 07診：此診依報到順序看診，請盡早到診間報到。"
    )
    assert decision.highest_called is None
    again = decide(
        scope, waiting(scope, page), current=state(stored=(sent("check_in_order"),))
    )
    assert again.reminders == ()


@pytest.mark.parametrize("reason", ["clinic_not_started", "check_in_order"])
def test_the_check_in_order_reminder_may_come_before_the_clinic_calls(scope, reason):
    # Today's list card says check-in order and lists no numbers.
    card = check_in_order_page(scope, numbers=None, position=None, called=False)
    decision = decide(scope, waiting(scope, card, reason))

    assert owed(decision) == (("family-a", "check_in_order"),)


def test_the_check_in_order_reminder_is_sent_when_the_page_does_not_list_the_number(
    scope,
):
    page = check_in_order_page(scope, numbers=(NumberStatus(7, "checked_in", 3),))
    assert owed(decide(scope, waiting(scope, page))) == (
        ("family-a", "check_in_order"),
    )


def test_a_number_already_checked_in_is_not_told_to_check_in(scope):
    page = check_in_order_page(scope, 22, called=False)
    assert decide(scope, waiting(scope, page, "clinic_not_started")).reminders == ()


def test_a_check_in_order_clinic_never_sends_a_or_b(scope):
    page = check_in_order_page(scope, own="not_checked_in")
    page = replace(page, highest_called_number=90)
    decision = decide(scope, waiting(scope, page))
    assert {item.kind for item in decision.reminders} == {"check_in_order"}


def test_people_ahead_are_the_patients_check_in_minus_the_clinics_position(scope):
    page = check_in_order_page(scope, 32, position=20)
    decision = decide(scope, waiting(scope, page))

    assert owed(decision) == (("family-a", "checked_in"),)
    assert decision.reminders[0].text == (
        "台大內科 07診：85 號已報到，診間目前看到報到順序 20，前面約 12 人。"
        "叫號順序可能變動，系統會盡量在快輪到時通知你，但可能來不及，離開診間附近前請留意。"
    )


@pytest.mark.parametrize(
    ("check_in", "kinds"),
    [
        (28, ("checked_in", "getting_close")),
        (25, ("checked_in", "getting_close", "almost_turn")),
    ],
)
def test_getting_close_and_almost_turn_follow_the_people_ahead(scope, check_in, kinds):
    page = check_in_order_page(scope, check_in, position=20)
    decision = decide(scope, waiting(scope, page))

    assert tuple(item.kind for item in decision.reminders) == kinds
    assert tuple(item.skipped for item in decision.reminders) == (
        (True,) * (len(kinds) - 1) + (False,)
    )
    assert (
        decision.reminders[-1].text
        == {
            "getting_close": (
                "台大內科 07診：85 號前面約剩 8 人，診間目前看到報到順序 20，可以開始往診間走了。"
            ),
            "almost_turn": (
                "台大內科 07診：85 號快輪到了，診間目前看到報到順序 20，請回到診間門口等候。"
            ),
        }[kinds[-1]]
    )


def test_a_number_in_the_expected_calls_is_almost_turn_whatever_is_ahead(scope):
    page = check_in_order_page(
        scope, 40, position=20, expected=(ExpectedCall(85, "check_in", 40),)
    )
    kinds = [item.kind for item in decide(scope, waiting(scope, page)).reminders]
    assert kinds[-1] == "almost_turn"


def test_a_senior_read_counts_from_the_last_known_check_in_position(scope):
    page = check_in_order_page(scope, 25, position=None, last_known=20, flag="senior")
    decision = decide(scope, waiting(scope, page))

    assert tuple(item.kind for item in decision.reminders) == (
        "checked_in",
        "getting_close",
        "almost_turn",
    )
    assert "診間目前看到報到順序 20，" in decision.reminders[-1].text


def test_a_senior_read_with_no_known_check_in_position_owes_nothing(scope):
    page = check_in_order_page(scope, 26, position=None, last_known=None)
    assert decide(scope, waiting(scope, page)).reminders == ()


def test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing(scope):
    page = check_in_order_page(scope, 22, called=None)
    decision = decide(scope, waiting(scope, page, "clinic_not_started"))
    assert decision.reminders == ()
    # Nothing says this page is this session's, so it lists nobody yet (#169).
    assert decision.memory == replace(
        remembered(0, "checked_in", called=False), listed_absent_reads=None
    )


def test_a_number_being_seen_in_a_check_in_order_clinic_sends_none(scope):
    page = check_in_order_page(scope, 27, own="in_consultation", position=27)
    assert decide(scope, waiting(scope, page)).reminders == ()


def test_a_patient_ahead_of_the_clinic_is_not_told_a_negative_count(scope):
    page = check_in_order_page(scope, 18, position=20)
    decision = decide(scope, waiting(scope, page))
    assert "前面約 0 人" in decision.reminders[0].text


def test_the_cap_of_8_stops_a_check_in_order_reminder_too(scope):
    stored = tuple(
        sent(kind)
        for kind in (
            "check_in_soon",
            "passed",
            "checked_in",
            "getting_close",
            "almost_turn",
            "left_list",
            "left_list_not_checked_in",
            "unavailable",
        )
    )
    page = check_in_order_page(scope, own="not_checked_in")
    decision = decide(scope, waiting(scope, page), current=state(stored=stored))
    assert decision.reminders == ()
    assert decision.cap_blocked == ("family-a",)


def test_a_number_remembered_as_checked_in_is_not_told_to_check_in_by_a_list_card(
    scope,
):
    card = check_in_order_page(scope, numbers=None, position=None, called=False)
    decision = decide(
        scope,
        waiting(scope, card, "clinic_not_started"),
        current=state(own="checked_in"),
    )
    assert decision.reminders == ()


def test_a_check_in_is_remembered_after_reads_that_leave_the_number_out(scope):
    seen = check_in_order_page(scope, 27, own="in_consultation", position=27)
    absent = check_in_order_page(scope, numbers=(NumberStatus(7, "checked_in", 3),))
    memory = state()
    for page in (seen, absent, absent, absent):
        decision = decide(scope, waiting(scope, page), current=memory)
        assert "check_in_order" not in [item.kind for item in decision.reminders]
        memory = ReminderState(decision.memory, memory.stored)

    assert memory.memory == ReminderMemory(
        0,
        None,
        checked_in_shown=True,
        number_seen=True,
        clinic_called=True,
        listed_absent_reads=3,
    )


def test_nothing_is_sent_before_the_sessions_published_start(scope):
    card = check_in_order_page(scope, numbers=None, position=None, called=False)
    early = replace(card, before_published_start=True)
    decision = decide(scope, waiting(scope, early, "clinic_not_started"))
    assert decision.reminders == ()
    assert decision.memory == ReminderMemory(0, None)


def unusable_for(reason: str) -> ReadFailed:
    status = "invalid" if reason == "ambiguous_match" else "unavailable"
    return ReadFailed(status, reason)


@pytest.mark.parametrize("reason", ["card_not_found", "ambiguous_match"])
def test_a_card_not_found_or_matched_twice_warns_on_the_first_read(scope, reason):
    first = decide(scope, unusable_for(reason))

    assert owed(first) == (("family-a", "unavailable"),)

    warned = state(unusable=1, stored=(sent("unavailable"),))
    assert owed(decide(scope, unusable_for(reason), current=warned)) == ()


@pytest.mark.parametrize(
    "read", [ReadFailed("unavailable", "timeout"), unusable_for("ambiguous_match")]
)
def test_an_unreadable_source_sends_nothing_before_the_published_start(scope, read):
    decision = decide(scope, read, current=state(unusable=2), started=False)

    assert decision.reminders == ()
    assert decision.memory.unusable_reads == 3


def test_a_source_still_unreadable_at_the_published_start_warns_once_then(scope):
    decision = decide(scope, None, current=state(unusable=7))

    assert owed(decision) == (("family-a", "unavailable"),)


def test_a_clinic_already_calling_opens_the_gate_before_the_published_start(scope):
    called = decide(scope, observation(scope, numbers=queue(12)), started=False)
    assert called.memory.clinic_called is True

    later = decide(
        scope,
        None,
        current=ReminderState(
            replace(called.memory, unusable_reads=2), StoredReminders(())
        ),
        started=False,
    )

    assert owed(later) == (("family-a", "unavailable"),)


def test_a_usable_read_after_the_warning_resumes_reminders_without_a_recovery(scope):
    warned = state(unusable=3, stored=(sent("unavailable"),))

    decision = decide(scope, observation(scope, numbers=queue(12)), current=warned)

    assert owed(decision) == (("family-a", "checked_in"),)
    assert decision.memory.unusable_reads == 0


def absent(scope, highest: int | None, **changes):
    """A page that lists other numbers and not the patient's 35."""
    page = observation(
        scope, highest=highest, numbers=(NumberStatus(60, "not_checked_in"),)
    )
    return replace(page, **changes)


@pytest.mark.parametrize("highest", [None, 34, 35])
def test_a_number_not_yet_called_past_is_not_reported_as_never_seen(scope, highest):
    assert decide35(scope, absent(scope, highest)).reminders == ()


def test_a_number_called_past_that_never_appeared_warns_once(scope):
    decision = decide35(scope, absent(scope, 36))

    assert owed(decision) == (("family-a", "unavailable"),)
    assert decision.reminders[0].text == (
        "台大內科 07診：35 號，目前無法取得診間候診進度，請留意現場叫號。"
    )
    warned = state(stored=(sent("unavailable"),))
    assert decide35(scope, absent(scope, 37), current=warned).reminders == ()


def test_a_number_listed_once_is_never_reported_as_never_seen(scope):
    listed = decide35(scope, not_checked_in(scope, 20, own="checked_in"))
    remembered_visit = ReminderState(listed.memory, StoredReminders(()))

    decision = decide35(scope, absent(scope, 36), current=remembered_visit)

    assert decision.reminders == ()
    assert decision.memory.number_seen is True


@pytest.mark.parametrize(
    "changes",
    [
        {"expected": (ExpectedCall(35, "sequential"),)},
        {"current_number": 35},
    ],
)
def test_a_number_the_page_names_outside_its_list_has_appeared(scope, changes):
    assert decide35(scope, absent(scope, 36, **changes)).reminders == ()


@pytest.mark.parametrize("numbers", [None, ()])
def test_a_read_that_lists_no_numbers_is_no_evidence_of_never_seen(scope, numbers):
    assert decide35(scope, absent(scope, 36, numbers=numbers)).reminders == ()


def test_a_highest_called_left_from_an_earlier_session_proves_nothing(scope):
    frozen = absent(scope, 36, called_in_session=False)

    assert decide35(scope, frozen).reminders == ()


def test_a_blank_page_after_the_calls_still_shows_a_number_never_seen(scope):
    page = absent(scope, 36, current_number=None, trustworthy_current=False)
    blank = ReadSkipped("blank_after_call", progress=page)

    decision = decide35(scope, blank)

    assert owed(decision) == (("family-a", "unavailable"),)


def test_the_warning_takes_one_of_the_8_messages(scope):
    seven = tuple(
        sent(kind)
        for kind in (
            "check_in_soon",
            "passed",
            "checked_in",
            "check_in_order",
            "left_list",
            "left_list_not_checked_in",
            "getting_close",
        )
    )
    warning = decide(scope, None, current=state(unusable=2, stored=seven))
    assert owed(warning) == (("family-a", "unavailable"),)

    after = state(stored=(*seven, sent("unavailable")))
    next_read = decide(scope, observation(scope, numbers=queue(3)), current=after)

    assert owed(next_read) == ()
    assert next_read.cap_blocked == ("family-a",)


def test_a_number_read_as_the_highest_called_has_appeared(scope):
    labelled = decide35(scope, absent(scope, 35))
    remembered_visit = ReminderState(labelled.memory, StoredReminders(()))

    assert decide35(scope, absent(scope, 36), current=remembered_visit).reminders == ()


def test_no_line_message_holds_markup_and_a_line_break_is_a_newline():
    kinds = (
        *REMINDER_KINDS,
        "being_seen",
        "may_have_been_called",
        "unavailable",
    )
    texts = [
        reminder_text(
            kind,
            clinic="台大內科 07診",
            patient_number=30,
            ahead=13,
            highest_called=27,
            check_in_position=position,
        )
        for kind in kinds
        for position in (None, 27)
    ] + [
        alert_text(reason, "https://example.test/paused")
        for reason in SendInterruptionReason
    ]

    assert not [text for text in texts if "<" in text or "\\n" in text]
    # A 報到順序 with a number is always said to be the clinic's. (f) names no
    # number: it says how the clinic calls.
    numbered = [text for text in texts if "報到順序 " in text]
    assert numbered
    assert all(
        text.count("報到順序 ") == text.count("診間目前看到報到順序 ")
        for text in numbered
    )
    assert all(
        "\n" in alert_text(reason, "https://example.test/paused")
        for reason in SendInterruptionReason
    )


# A queued message is sent only while the latest read supports it (#294).


def queued(
    kind: str,
    attempts: int = 0,
    *,
    outcome: str | None = None,
    recipient: str = "family-a",
    event_id: str | None = None,
):
    """One stored reminder still to be sent: never requested, or owed a retry."""
    return (
        recipient,
        kind,
        outcome or ("unknown" if attempts else "pending"),
        attempts,
        event_id or kind,
    )


def holding(*rows, own: NumberState | None = "checked_in") -> ReminderState:
    stored = StoredReminders(tuple(StoredReminder(*row) for row in rows))
    return replace(state(own=own), stored=stored)


def reworded(decision) -> dict[str, str]:
    return dict(decision.reworded)


def test_a_queued_message_the_next_read_contradicts_is_cancelled(scope):
    decision = decide35(
        scope,
        not_checked_in(scope, 38),
        current=holding(queued("check_in_soon"), own="not_checked_in"),
    )

    assert decision.cancelled == ("check_in_soon",)
    assert owed(decision) == (("family-a", "passed"),)


def test_a_queued_message_gives_way_to_a_more_urgent_one(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(4)),
        current=holding(queued("checked_in")),
    )

    assert decision.cancelled == ("checked_in",)
    assert owed(decision) == (("family-a", "almost_turn"),)


def test_a_superseded_message_is_not_queued_again_by_the_next_read(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(4)),
        current=holding(
            ("family-a", "checked_in", "cancelled", 0, "old"),
            queued("almost_turn"),
        ),
    )

    assert (decision.reminders, decision.cancelled) == ((), ())


def test_a_message_never_requested_takes_the_latest_figures(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(3)),
        current=holding(queued("almost_turn")),
    )

    assert decision.cancelled == ()
    assert reworded(decision) == {
        "almost_turn": "台大內科 07診：85 號快輪到了，請回到診間門口等候。"
    }


def test_a_queued_checked_in_message_names_the_people_ahead_now(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(10)),
        current=holding(queued("checked_in")),
    )

    assert reworded(decision) == {
        "checked_in": CHECKED_IN_12_AHEAD.replace("12 人", "10 人")
    }


def test_a_message_already_requested_keeps_its_text(scope):
    decision = decide(
        scope,
        observation(scope, numbers=queue(10)),
        current=holding(queued("checked_in", 1)),
    )

    assert (decision.cancelled, decision.reworded) == ((), ())


@pytest.mark.parametrize(
    ("read", "words"),
    [
        (lambda scope: not_checked_in(scope, 38), "已經叫過了"),
        (lambda scope: labelled(scope), "可能已經叫過"),
        (
            lambda scope: not_checked_in(scope, 35, own="in_consultation"),
            "診間正在叫 35 號",
        ),
    ],
)
@pytest.mark.parametrize("previous", ["not_checked_in", "in_consultation"])
def test_a_queued_passed_message_takes_the_text_the_page_supports(
    scope, read, words, previous
):
    page = read(scope)
    patient = 35
    decision = decide35(scope, page, current=holding(queued("passed"), own=previous))

    assert decision.cancelled == ()
    assert words in reworded(decision)["passed"]
    assert f"{patient} 號" in reworded(decision)["passed"]


def test_a_queued_passed_message_is_cancelled_once_the_patient_checks_in(scope):
    decision = decide35(
        scope,
        not_checked_in(scope, 38, own="checked_in"),
        current=holding(queued("passed"), own="not_checked_in"),
    )

    assert decision.cancelled == ("passed",)


def test_each_recipient_keeps_only_what_the_page_supports(scope):
    decision = decide35(
        scope,
        not_checked_in(scope, 38),
        recipients=("family-a", "family-b"),
        current=holding(
            queued("check_in_soon", event_id="a"),
            queued("passed", recipient="family-b", event_id="b"),
            own="not_checked_in",
        ),
    )

    assert decision.cancelled == ("a",)
    assert owed(decision) == (("family-a", "passed"),)


def test_a_blank_page_after_the_calls_cancels_check_in_soon_once_passed(scope):
    page = not_checked_in(scope, 38)
    skip = ReadSkipped("blank_after_call", progress=replace(page, current_number=None))
    decision = decide35(
        scope, skip, current=holding(queued("check_in_soon"), own="not_checked_in")
    )

    assert decision.cancelled == ("check_in_soon",)


@pytest.mark.parametrize(
    "read",
    [
        None,
        ReadFailed("unavailable", "timeout"),
        SourceRefused(),
        ReadSkipped("not_due"),
    ],
)
def test_a_failed_refused_or_missing_read_cancels_nothing(scope, read):
    decision = decide(scope, read, current=holding(queued("almost_turn")))

    assert decision is None or decision.cancelled == ()


def test_a_page_of_another_clinic_cancels_nothing(scope):
    other = observation(replace(scope, clinic_code="MED-102"), numbers=queue(12))
    decision = decide(scope, other, current=holding(queued("almost_turn")))

    assert decision.cancelled == ()


def test_an_old_page_still_cancels(scope):
    old = replace(not_checked_in(scope, 38), observed_at="2026-09-27T12:00:00+08:00")
    decision = decide35(
        scope, old, current=holding(queued("check_in_soon"), own="not_checked_in")
    )

    assert decision.cancelled == ("check_in_soon",)


def test_a_queued_check_in_order_message_is_cancelled_at_being_seen(scope):
    page = check_in_order_page(scope, own="in_consultation")
    decision = decide(
        scope, waiting(scope, page), current=holding(queued("almost_turn"))
    )

    assert decision.cancelled == ("almost_turn",)


def test_a_queued_check_in_order_message_takes_the_latest_figures(scope):
    page = check_in_order_page(scope, 12, position=10)
    decision = decide(
        scope, waiting(scope, page), current=holding(queued("almost_turn"))
    )

    assert decision.cancelled == ()
    assert reworded(decision) == {
        "almost_turn": (
            "台大內科 07診：85 號快輪到了，診間目前看到報到順序 10，請回到診間門口等候。"
        )
    }


def test_a_page_that_lists_no_numbers_cancels_only_what_it_answers(scope):
    """A list card, read when the detail page fails, says nothing of the patient."""
    decision = decide(
        scope,
        observation(scope),
        current=holding(queued("almost_turn"), queued("unavailable")),
    )

    assert decision.cancelled == ("unavailable",)
    assert decision.reworded == ()
