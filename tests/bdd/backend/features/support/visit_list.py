"""The visit list as the .feature files write it, and as the API answers it."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

ACTIONS = {"修正": "edit", "開始": "start", "停止": "stop"}
# The official page each hospital's progress is read from.
LINKS = {
    "臺大總院": "https://registration.ntuh.gov.tw/WebReg/WebReg/"
    "ClinicCurrentLightNo?vHospCode=T0"
}
READ_RESULTS = {
    "讀到": {"status": "usable", "reason": "none"},
    "還沒讀過": {"status": "unavailable", "reason": "no_observation"},
    "醫院網站逾時": {"status": "unavailable", "reason": "timeout"},
}


def taipei_time(value: str | None) -> str:
    if value is None:
        return "無"
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment.astimezone(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M")
