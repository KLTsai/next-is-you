"""`taipei_day` names the day the app sees, whatever the UTC date is (rule 9).

Fixture/mock evidence, with a frozen clock. 16:30 UTC on 3 December is 00:30 on
4 December in Taipei, the window in which a UTC-based "tomorrow" was wrong.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

import taipei_time


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch):
    def freeze(instant: datetime) -> None:
        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return instant.astimezone(tz)

        monkeypatch.setattr(taipei_time, "datetime", Frozen)

    return freeze


@pytest.mark.parametrize(
    ("utc_instant", "today", "tomorrow", "two_days_ago"),
    [
        (
            datetime(2026, 12, 3, 16, 30, tzinfo=timezone.utc),
            date(2026, 12, 4),
            date(2026, 12, 5),
            date(2026, 12, 2),
        ),
        (
            datetime(2026, 12, 3, 15, 59, tzinfo=timezone.utc),
            date(2026, 12, 3),
            date(2026, 12, 4),
            date(2026, 12, 1),
        ),
        (
            datetime(2026, 12, 3, 7, 0, tzinfo=timezone.utc),
            date(2026, 12, 3),
            date(2026, 12, 4),
            date(2026, 12, 1),
        ),
    ],
    ids=["00:30 Taipei", "23:59 Taipei", "15:00 Taipei"],
)
def test_a_day_is_the_taipei_day(at, utc_instant, today, tomorrow, two_days_ago):
    at(utc_instant)

    assert taipei_time.taipei_day() == today
    assert taipei_time.taipei_day(1) == tomorrow
    assert taipei_time.taipei_day(-2) == two_days_ago
