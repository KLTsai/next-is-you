"""What the committed clinic schedule captures of 2026-11-25 10:15 answer the recheck."""

from __future__ import annotations

from datetime import date

from next_is_you.attention_reasons import AttentionReason
from stepped_start_support import completed_read, schedule_source

NOT_SCHEDULED = AttentionReason("clinic_not_scheduled")
CANCELLED = AttentionReason("clinic_cancelled")


async def captured_reader():
    """A reader object that has read the committed capture of the clinic schedule."""
    return await completed_read(schedule_source())


# Eye clinics the captures say cannot happen: code, day, session and reason.
CAPTURED = {
    # 王清泓 is nowhere on the clinic schedule of 11/27.
    "not scheduled": (
        "02/王清泓/青光眼",
        date(2026, 11, 27),
        "morning",
        NOT_SCHEDULED,
    ),
    "cancelled": ("03/王清泓/青光眼", date(2026, 11, 26), "afternoon", CANCELLED),
    # 賴佐庭 consults only in the afternoon on 11/27.
    "moved": (
        "02/賴佐庭/網膜",
        date(2026, 11, 27),
        "morning",
        AttentionReason("doctor_moved", {"room": "02", "session": "afternoon"}),
    ),
    "role title listed elsewhere": (
        "11/總醫師/普通門診",
        date(2026, 11, 27),
        "morning",
        NOT_SCHEDULED,
    ),
}
