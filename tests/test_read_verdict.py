"""The read verdict module answers "is this read usable, and if not, why".

Evidence: fixture/mock. Every status and reason today's code can produce is
asked through `judge_read`, with literal times (#256).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from next_is_you.domain import (
    ClinicScope,
    ClinicSession,
    QueueObservation,
    ReadFailed,
    ReadSkipped,
    SourceRefused,
)
from next_is_you.read_verdict import (
    FRESH_MAX_AGE,
    JudgedRead,
    judge_read,
    judged_read,
    reads_current_number,
)

SCOPE = ClinicScope(
    "ntuh-main", date(2026, 9, 27), "MED", "MED-A", ClinicSession.MORNING
)
OTHER_SCOPE = ClinicScope(
    "ntuh-main", date(2026, 9, 27), "MED", "MED-B", ClinicSession.MORNING
)
NOW = datetime(2026, 9, 27, 10, 2, 0, tzinfo=timezone.utc)


def observed(at: str = "2026-09-27T10:00:00+00:00", **changes) -> QueueObservation:
    fields = {
        "scope": SCOPE,
        "observed_at": at,
        "current_number": 70,
        "trustworthy_current": True,
    }
    return QueueObservation(**{**fields, **changes})


def test_a_read_observed_two_minutes_ago_is_usable():
    verdict = judge_read(observed(), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (True, "usable", "none")


def test_a_read_observed_two_minutes_and_one_second_ago_is_stale():
    later = datetime(2026, 9, 27, 10, 2, 1, tzinfo=timezone.utc)
    verdict = judge_read(observed(), SCOPE, later)
    assert (verdict.usable, verdict.status, verdict.reason) == (
        False,
        "stale",
        "stale_sample",
    )


def test_a_future_dated_read_is_stale():
    verdict = judge_read(observed("2026-09-27T10:02:01+00:00"), SCOPE, NOW)
    assert (verdict.status, verdict.reason) == ("stale", "stale_sample")


def test_the_freshness_rule_is_two_minutes():
    assert FRESH_MAX_AGE.total_seconds() == 120


@pytest.mark.parametrize("at", ["not a time", "2026-09-27T10:00:00", None])
def test_an_unreadable_observation_time_is_invalid_data(at):
    verdict = judge_read(observed(at), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (
        False,
        "invalid",
        "invalid_data",
    )


def test_another_clinic_is_a_scope_mismatch():
    verdict = judge_read(observed(), OTHER_SCOPE, NOW)
    assert (verdict.status, verdict.reason) == ("scope_mismatch", "scope_mismatch")


def test_an_untrusted_current_number_is_untrusted():
    verdict = judge_read(observed(trustworthy_current=False), SCOPE, NOW)
    assert (verdict.status, verdict.reason) == ("untrusted", "untrusted_source")


@pytest.mark.parametrize("number", [None, 0, -3, True])
def test_a_trusted_read_without_a_positive_number_is_invalid_data(number):
    verdict = judge_read(observed(current_number=number), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (
        False,
        "invalid",
        "invalid_data",
    )


def test_a_substitute_doctor_read_is_usable_with_its_own_reason():
    verdict = judge_read(observed(substitute_doctor=True), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (
        True,
        "usable",
        "substitute_doctor",
    )


def test_no_read_is_unavailable():
    verdict = judge_read(None, SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (
        False,
        "unavailable",
        "no_observation",
    )


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("unavailable", "timeout"),
        ("unavailable", "access_denied"),
        ("unavailable", "schema_drift"),
        ("invalid", "ambiguous_match"),
        ("scope_mismatch", "scope_mismatch"),
    ],
)
def test_a_failed_read_keeps_its_status_and_reason(status, reason):
    verdict = judge_read(ReadFailed(status, reason), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (False, status, reason)


@pytest.mark.parametrize(
    ("skipped", "status", "reason"),
    [
        (ReadSkipped("card_not_listed"), "unavailable", "card_not_found"),
        (ReadSkipped("clinic_not_started"), "unavailable", "no_observation"),
        (ReadSkipped("check_in_order"), "unavailable", "no_observation"),
        (ReadSkipped("unobserved_situation"), "unavailable", "no_observation"),
        (
            ReadSkipped("clinic_not_started", substitute_doctor=True),
            "unavailable",
            "substitute_doctor",
        ),
        (ReadSkipped("blank_after_call"), "unavailable", "empty_result"),
        (ReadSkipped("clinic_ended"), "unavailable", "empty_result"),
    ],
)
def test_a_skipped_read_maps_to_a_status_and_reason(skipped, status, reason):
    verdict = judge_read(skipped, SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (False, status, reason)


def test_a_skipped_read_that_records_nothing_has_no_status():
    verdict = judge_read(ReadSkipped("not_due"), SCOPE, NOW)
    assert (verdict.usable, verdict.status, verdict.reason) == (False, None, None)


def test_reads_current_number_ignores_age_but_checks_scope_trust_and_number():
    assert reads_current_number(observed("2026-09-27T09:00:00+00:00"), SCOPE)
    assert not reads_current_number(observed(), OTHER_SCOPE)
    assert not reads_current_number(observed(trustworthy_current=False), SCOPE)
    assert not reads_current_number(observed(current_number=0), SCOPE)
    assert not reads_current_number(None, SCOPE)


def test_the_sample_parsers_and_the_reader_cache_window_use_the_one_freshness_rule():
    from next_is_you import ntuh_reader, source_samples

    assert source_samples.FRESH_MAX_AGE is FRESH_MAX_AGE
    assert ntuh_reader.FRESH_MAX_AGE is FRESH_MAX_AGE


def test_a_judged_observation_keeps_its_page_even_when_stale():
    stale = observed("2026-09-27T10:00:00+00:00")
    judged = judged_read(stale, SCOPE, NOW + timedelta(seconds=1))
    assert judged == JudgedRead(
        judge_read(stale, SCOPE, NOW + timedelta(seconds=1)), stale
    )
    assert judged.verdict.status == "stale"
    assert judged.page is stale
    assert judged.skip_reason is None


def test_a_judged_skipped_read_carries_its_progress_and_reason():
    page = observed(current_number=None, numbers=())
    judged = judged_read(ReadSkipped("clinic_not_started", progress=page), SCOPE, NOW)
    assert judged.page is page
    assert judged.skip_reason == "clinic_not_started"
    assert judged.verdict.reason == "clinic_not_started"


def test_a_judged_skipped_read_may_carry_no_page():
    judged = judged_read(ReadSkipped("not_due"), SCOPE, NOW)
    assert judged == JudgedRead(
        judge_read(ReadSkipped("not_due"), SCOPE, NOW), None, "not_due"
    )


@pytest.mark.parametrize(
    "read", [ReadFailed("unavailable", "timeout"), SourceRefused(), None]
)
def test_a_judged_read_without_a_page_has_none_and_no_skip_reason(read):
    judged = judged_read(read, SCOPE, NOW)
    assert judged.page is None
    assert judged.skip_reason is None
    assert judged.verdict == judge_read(read, SCOPE, NOW)
