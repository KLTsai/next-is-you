"""A draft as the .feature files write it, and as the API takes and lists it."""

from __future__ import annotations

from typing import Any, Mapping

HOSPITALS = {"臺大總院": "ntuh-main", "新光醫院": "shin-kong-taipei"}
DEPARTMENTS = {"內科": "MED", "眼科": "OPH"}
SESSIONS = {"早診": "morning", "午診": "afternoon", "夜診": "evening"}
TO_BE_CHOSEN = "待選門診"
LEFT_OUT = "沒有填"
# A column of the tables -> the field the page sends.
FIELDS = {
    "醫院": "hospital",
    "看診日期": "date",
    "科別": "department_code",
    "門診": "clinic_code",
    "診次": "session",
    "看診號碼": "patient_number",
    "通知對象": "recipient_ids",
}
# What `dsl.md` calls 草稿的預設內容, without its recipients.
DEFAULTS = {
    "hospital": HOSPITALS["臺大總院"],
    "date": "2026-09-29",
    "department_code": DEPARTMENTS["眼科"],
    "clinic_code": "03/合成醫師甲/角膜",
    "session": SESSIONS["早診"],
    "patient_number": 85,
}


def field_value(column: str, text: str, ids: Mapping[str, str]) -> Any:
    """What the page sends for one field written as `text`."""
    if column == "看診號碼":
        return int(text)
    if column == "通知對象":
        return [ids[name] for name in text.split("、")]
    if column == "門診":
        return None if text == TO_BE_CHOSEN else text
    names = {"醫院": HOSPITALS, "科別": DEPARTMENTS, "診次": SESSIONS}.get(column)
    return text if names is None else names.get(text, text)


def change(
    body: dict[str, Any], column: str, text: str, ids: Mapping[str, str]
) -> dict[str, Any]:
    """`body` with one field changed, or sent without it."""
    field = FIELDS[column]
    if text != LEFT_OUT:
        return body | {field: field_value(column, text, ids)}
    if column == "通知對象":
        return body | {field: []}
    return {name: value for name, value in body.items() if name != field}


def body_of(row: Mapping[str, str], ids: Mapping[str, str]) -> dict[str, Any]:
    """A table row as the page sends it."""
    return DEFAULTS | {
        FIELDS[column]: field_value(column, text, ids) for column, text in row.items()
    }


def body_of_listed(visit: Mapping[str, Any]) -> dict[str, Any]:
    """A listed visit as the page sends it back unchanged."""
    fields = {name: visit[name] for name in DEFAULTS}
    return fields | {"recipient_ids": sorted(p["id"] for p in visit["recipients"])}
