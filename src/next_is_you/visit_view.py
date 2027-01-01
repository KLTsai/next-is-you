"""The organizer view of visits: repository rows in, the API's `visits` list out."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from next_is_you.attention_reasons import AttentionReason
from next_is_you.hospital_registry import picker_clinic_name
from next_is_you.attention_reason_writes import ORGANIZER_ROLE
from next_is_you.progress_links import progress_link
from next_is_you.refusal_catalog import ATTENTION_RULES, LINE_MAY_NOT_HAVE_DELIVERED
from next_is_you.visit_lifecycle import offered_actions, offers_recipient_removal


def organizer_visit_view(
    rows: Sequence[Mapping[str, Any]],
    attention: Mapping[str, Sequence[AttentionReason]],
) -> list[dict[str, Any]]:
    """Group `VisitRepository.organizer_visits()` rows, one item per visit.

    The rows are one per visit and recipient, and the items keep their order.
    `attention` is `VisitRepository.attention_reasons()`, already in display order.
    """
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        visit_id = str(row["id"])
        state = str(row["state"])
        # Null while the clinic is still to be chosen (#150).
        code = None if row["clinic_code"] is None else str(row["clinic_code"])
        item = grouped.setdefault(
            visit_id,
            {
                "id": visit_id,
                "hospital": str(row["hospital"]),
                "date": str(row["visit_date"]),
                "department_code": str(row["department_code"]),
                "clinic_code": code,
                "clinic_picker_name": None
                if code is None
                else picker_clinic_name(str(row["hospital"]), code),
                "session": str(row["clinic_session"]),
                "state": state,
                "version": int(row["version"]),
                "end_reason": row["end_reason"],
                "delete_after": row["delete_after"],
                "actions": offered_actions(state),
                "observation": {
                    "highest_called": row["near_last_current_number"],
                    "checked_at": row["latest_observed_at"],
                },
                "source_read": {
                    "status": str(row["latest_source_read_status"]),
                    "reason": str(row["latest_source_read_reason"]),
                },
                "notification": {
                    "count": int(row["notification_count"] or 0),
                    "accepted": int(row["accepted_count"] or 0),
                    "issues": int(row["issue_count"] or 0),
                },
                "recipients": [],
                "attention_reasons": [],
            },
        )
        item["patient_number"] = int(row["patient_number"])
        source_url = progress_link(str(row["hospital"]))
        if source_url is not None:
            item["source_url"] = source_url
        if row["recipient_id"] is not None:
            item["recipients"].append(
                {
                    "id": str(row["recipient_id"]),
                    "display_name": str(row["display_name"]),
                    "is_organizer": bool(row["is_organizer"]),
                }
            )
    reachable = {
        (str(row["id"]), str(row["recipient_id"])) for row in rows if row["may_receive"]
    }
    for visit_id, item in grouped.items():
        receiving = {
            recipient["id"]
            for recipient in item["recipients"]
            if (visit_id, recipient["id"]) in reachable
        }
        for recipient in item["recipients"]:
            removable = offers_recipient_removal(
                item["state"], bool(receiving - {recipient["id"]})
            )
            recipient["actions"] = ["remove"] if removable else []
        item["attention_reasons"] = _shown_reasons(
            item["recipients"], attention.get(visit_id, ())
        )
    return list(grouped.values())


def _shown_reasons(
    recipients: Sequence[Mapping[str, Any]], reasons: Sequence[AttentionReason]
) -> list[dict[str, Any]]:
    """The reasons as the organizer reads them, names in place of stored ids.

    Names are looked up each time, so none stays behind with the reason once a
    recipient is removed; a reason whose people are all gone is not shown.
    """
    names = {item["id"]: _recipient_name(item) for item in recipients}
    names[ORGANIZER_ROLE] = "設定者"
    shown = []
    for reason in reasons:
        detail = None if reason.detail is None else dict(reason.detail)
        if reason.code == LINE_MAY_NOT_HAVE_DELIVERED:
            told = dict.fromkeys(
                names[who]
                for who in (detail or {}).get("recipient_ids", ())
                if who in names
            )
            if not told:
                continue
            detail = {"recipient": "、".join(told)}
        rule = ATTENTION_RULES[reason.code]
        actions = ["acknowledge"] if rule.acknowledgeable else []
        shown.append({"code": reason.code, "detail": detail, "actions": actions})
    return shown


def _recipient_name(recipient: Mapping[str, Any]) -> str:
    """As the page names a recipient (`recipientLabel` in `main.ts`)."""
    if recipient["is_organizer"]:
        return "設定者"
    return recipient["display_name"].strip() or f"未命名 · {recipient['id'][:6]}"
