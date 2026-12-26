"""The organizer view of visits, over literal repository rows (#394).

Fixture/mock evidence: a pure function, no database, no network.
"""

from __future__ import annotations

from typing import Any

import pytest

from next_is_you.attention_reasons import AttentionReason
from next_is_you.refusal_catalog import (
    LINE_MAY_NOT_HAVE_DELIVERED,
    LINE_MONTHLY_LIMIT,
    EndReason,
)
from next_is_you.visit_view import organizer_visit_view


def a_row(**changes: Any) -> dict[str, Any]:
    """One row of `VisitRepository.organizer_visits()`: a visit and a recipient."""
    row: dict[str, Any] = {
        "id": "v1",
        "hospital": "ntuh-main",
        "visit_date": "2026-11-27",
        "department_code": "OPH",
        "clinic_code": "11/總醫師/普通門診",
        "clinic_session": "morning",
        "patient_number": 42,
        "state": "draft",
        "version": 1,
        "end_reason": None,
        "delete_after": None,
        "near_last_current_number": None,
        "latest_observed_at": None,
        "latest_source_read_status": "unavailable",
        "latest_source_read_reason": "no_observation",
        "recipient_id": "r1",
        "display_name": "Family A",
        "is_organizer": 0,
        "notification_count": None,
        "accepted_count": None,
        "issue_count": None,
    }
    row.update(changes)
    return row


def test_one_item_per_visit_in_row_order_with_its_recipients() -> None:
    rows = [
        a_row(),
        a_row(recipient_id="r2", display_name="Family B"),
        a_row(id="v0", recipient_id=None, display_name=None),
    ]

    visits = organizer_visit_view(rows, {})

    assert [visit["id"] for visit in visits] == ["v1", "v0"]
    assert visits[0]["recipients"] == [
        {"id": "r1", "display_name": "Family A", "is_organizer": False, "actions": []},
        {"id": "r2", "display_name": "Family B", "is_organizer": False, "actions": []},
    ]
    assert visits[1]["recipients"] == []


def test_a_row_becomes_the_item_the_organizer_page_reads() -> None:
    row = a_row(
        state="active",
        near_last_current_number=17,
        latest_observed_at="2026-11-27T01:00:00Z",
        latest_source_read_status="usable",
        latest_source_read_reason="none",
        notification_count=3,
        accepted_count=2,
        issue_count=1,
    )

    (visit,) = organizer_visit_view([row], {})

    assert visit == {
        "id": "v1",
        "hospital": "ntuh-main",
        "date": "2026-11-27",
        "department_code": "OPH",
        "clinic_code": "11/總醫師/普通門診",
        "clinic_picker_name": "11 · 總醫師",
        "session": "morning",
        "state": "active",
        "version": 1,
        "end_reason": None,
        "delete_after": None,
        "actions": ["stop"],
        "observation": {"highest_called": 17, "checked_at": "2026-11-27T01:00:00Z"},
        "source_read": {"status": "usable", "reason": "none"},
        "notification": {"count": 3, "accepted": 2, "issues": 1},
        "recipients": [
            {
                "id": "r1",
                "display_name": "Family A",
                "is_organizer": False,
                "actions": [],
            }
        ],
        "attention_reasons": [],
        "patient_number": 42,
        "source_url": (
            "https://registration.ntuh.gov.tw/WebReg/WebReg/"
            "ClinicCurrentLightNo?vHospCode=T0"
        ),
    }


def test_a_hospital_with_no_link_has_no_source_url() -> None:
    (visit,) = organizer_visit_view([a_row(hospital="nowhere")], {})

    assert "source_url" not in visit


def test_a_clinic_still_to_be_chosen_has_a_null_clinic_code() -> None:
    (visit,) = organizer_visit_view([a_row(clinic_code=None)], {})

    assert visit["clinic_code"] is None


def test_each_visit_carries_its_own_reasons_in_the_order_given() -> None:
    attention = {
        "v1": (
            AttentionReason("doctor_moved", {"room": "09", "session": "afternoon"}),
            AttentionReason("line_monthly_limit"),
        )
    }

    first, second = organizer_visit_view([a_row(), a_row(id="v0")], attention)

    assert first["attention_reasons"] == [
        {
            "code": "doctor_moved",
            "detail": {"room": "09", "session": "afternoon"},
            "actions": [],
        },
        {"code": "line_monthly_limit", "detail": None, "actions": []},
    ]
    assert second["attention_reasons"] == []


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        # Room and doctor as the picker joins them; the session is named apart.
        ({}, "11 · 總醫師"),
        ({"clinic_code": "05/合成醫師甲/風濕病/關節炎"}, "05 · 合成醫師甲"),
        # Typed by hand in no shape the reader splits: shown as typed.
        ({"clinic_code": "11診 總醫師"}, "11診 總醫師"),
        ({"hospital": "nowhere"}, "11/總醫師/普通門診"),
        ({"clinic_code": None}, None),
    ],
)
def test_a_clinic_is_named_the_way_the_picker_names_it(
    changes: dict[str, Any], name: str | None
) -> None:
    (visit,) = organizer_visit_view([a_row(**changes)], {})

    assert visit["clinic_picker_name"] == name


def two_recipients(**changes: Any) -> list[dict[str, Any]]:
    return [a_row(**changes), a_row(recipient_id="r2", **changes)]


def acknowledge_reason() -> dict[str, list[AttentionReason]]:
    detail = {"recipient_ids": ["r1"]}
    return {"v1": [AttentionReason(LINE_MAY_NOT_HAVE_DELIVERED, detail)]}


# (state, end reason, the visit's actions, each recipient's actions)
CARD_ACTIONS = [
    ("draft", None, ["edit", "start"], []),
    ("active", None, ["stop"], ["remove"]),
    ("stopping", None, [], ["remove"]),
    *(("ended", reason.value, [], []) for reason in EndReason),
]


@pytest.mark.parametrize(
    ("state", "end_reason", "actions", "per_recipient"), CARD_ACTIONS
)
def test_a_visit_carries_the_actions_its_card_offers(
    state: str, end_reason: str | None, actions: list[str], per_recipient: list[str]
) -> None:
    rows = two_recipients(state=state, end_reason=end_reason)

    (visit,) = organizer_visit_view(rows, {})

    assert visit["actions"] == actions
    assert [r["actions"] for r in visit["recipients"]] == [per_recipient] * 2


@pytest.mark.parametrize("state", ["active", "stopping"])
def test_the_only_recipient_of_a_running_visit_offers_no_removal(state: str) -> None:
    (visit,) = organizer_visit_view([a_row(state=state)], {})

    assert visit["recipients"][0]["actions"] == []


# A draft keeps 知道了 too: its organizer notice may not have arrived (#532).
@pytest.mark.parametrize("state", ["draft", "active", "stopping", "ended"])
def test_only_an_informational_reason_offers_acknowledge(state: str) -> None:
    reasons = acknowledge_reason()
    reasons["v1"].append(AttentionReason(LINE_MONTHLY_LIMIT, None))

    (visit,) = organizer_visit_view([a_row(state=state)], reasons)

    assert [r["actions"] for r in visit["attention_reasons"]] == [["acknowledge"], []]


@pytest.mark.parametrize("end_reason", [reason.value for reason in EndReason])
def test_an_ended_visit_carries_the_time_it_will_be_deleted(end_reason: str) -> None:
    row = a_row(
        state="ended", end_reason=end_reason, delete_after="2026-11-29T06:30:00Z"
    )

    (visit,) = organizer_visit_view([row], {})

    assert visit["delete_after"] == "2026-11-29T06:30:00Z"
