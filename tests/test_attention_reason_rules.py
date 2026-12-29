"""Each attention reason's rule, as one row (#137).

Fixture/mock: the catalog's data alone, no database.
"""

import pytest

from next_is_you.refusal_catalog import (
    ATTENTION_RULES,
    EXCLUSIVE_CLASSES,
    ClearedBy,
    ReasonClass,
)

SETUP_OR_MATCH = {ClearedBy.SETUP_CHANGE, ClearedBy.RECHECK_MATCH}
SETUP_OR_END = {ClearedBy.SETUP_CHANGE, ClearedBy.VISIT_END}
# (code, class, acknowledgeable, replaces its class, what clears it), in display order.
RULES = (
    ("clinic_not_scheduled", "confirmed_mismatch", False, True, SETUP_OR_MATCH),
    ("clinic_cancelled", "confirmed_mismatch", False, True, SETUP_OR_MATCH),
    ("doctor_moved", "confirmed_mismatch", False, True, SETUP_OR_MATCH),
    (
        "line_monthly_limit",
        "delivery_problem",
        False,
        False,
        {ClearedBy.SEND_ACCEPTED, ClearedBy.MONTH_END},
    ),
    (
        "line_may_not_have_delivered",
        "delivery_problem",
        True,
        False,
        {ClearedBy.VISIT_END},
    ),
    ("clinic_to_be_chosen", "draft_only", False, False, {ClearedBy.SETUP_CHANGE}),
    ("clinic_cards_ambiguous", "unconfirmed", False, False, SETUP_OR_END),
    ("clinic_card_missing", "unconfirmed", False, False, SETUP_OR_END),
    ("clinic_substitute_doctor", "unconfirmed", True, False, SETUP_OR_END),
)


def test_every_reason_has_one_row_in_display_order() -> None:
    assert [row[0] for row in RULES] == list(ATTENTION_RULES)


@pytest.mark.parametrize(
    ("code", "reason_class", "acknowledgeable", "exclusive", "cleared_by"), RULES
)
def test_the_rule_of_each_reason(
    code, reason_class, acknowledgeable, exclusive, cleared_by
) -> None:
    rule = ATTENTION_RULES[code]

    assert rule.reason_class == ReasonClass(reason_class)
    assert rule.acknowledgeable is acknowledgeable
    assert (rule.reason_class in EXCLUSIVE_CLASSES) is exclusive
    assert rule.cleared_by == cleared_by
