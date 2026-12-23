"""The organizer view of visits: repository rows in, the API's `visits` list out."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from next_is_you.attention_reasons import AttentionReason
from next_is_you.hospital_registry import picker_clinic_name
from next_is_you.progress_links import progress_link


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
                "attention_reasons": [
                    {
                        "code": reason.code,
                        "detail": None
                        if reason.detail is None
                        else dict(reason.detail),
                    }
                    for reason in attention.get(visit_id, ())
                ],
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
    return list(grouped.values())
