"""Days in tests are Taipei days (CODING_STANDARDS.md rule 9).

Every hospital the product supports is in Taiwan, and the app decides what today
is in Taipei time. Taipei is 8 hours ahead of UTC, so from 00:00 to 08:00 in
Taipei the UTC date is still yesterday's. A day derived from UTC then lands one
day off from the day the app sees.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from next_is_you.storage import TAIPEI


def taipei_day(days: int = 0) -> date:
    """Today in Taipei, moved by `days`."""
    return (datetime.now(TAIPEI) + timedelta(days=days)).date()
