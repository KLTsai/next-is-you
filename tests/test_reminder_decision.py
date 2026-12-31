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
    ReadSkipped,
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


# The patient's own status on the latest read that listed numbers is the memory the
# being-seen message reads.


def test_a_read_that_lists_numbers_without_the_patients_forgets_the_status(scope):
    read = replace(not_checked_in(scope, None), numbers=queue(2, patient=20))

    decision = decide35(scope, read, current=state(own="not_checked_in"))

    assert decision.memory == ReminderMemory(
        0, None, number_seen=True, clinic_called=True, listed_absent_reads=1
    )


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


def test_a_check_in_order_clinic_whose_position_never_moved_sends_nothing(scope):
    page = check_in_order_page(scope, 22, called=None)
    decision = decide(scope, waiting(scope, page, "clinic_not_started"))
    assert decision.reminders == ()
    # Nothing says this page is this session's, so it lists nobody yet (#169).
    assert decision.memory == replace(
        remembered(0, "checked_in", called=False), listed_absent_reads=None
    )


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


def absent(scope, highest: int | None, **changes):
    """A page that lists other numbers and not the patient's 35."""
    page = observation(
        scope, highest=highest, numbers=(NumberStatus(60, "not_checked_in"),)
    )
    return replace(page, **changes)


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


def test_a_page_of_another_clinic_cancels_nothing(scope):
    other = observation(replace(scope, clinic_code="MED-102"), numbers=queue(12))
    decision = decide(scope, other, current=holding(queued("almost_turn")))

    assert decision.cancelled == ()
