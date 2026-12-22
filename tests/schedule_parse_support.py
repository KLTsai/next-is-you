"""A whole schedule page parsed in one call, as the expected value of a test.

Production never reads a page this way: the reader object scans its stored page
in steps (#418). Tests of what the parser finds, and of the stepped read giving
the same, compare against this.
"""

from __future__ import annotations

from datetime import date

from next_is_you.ntuh_clinic_schedule import ClinicSchedule, ClinicScheduleScan


def parse_schedule(page: str, today: date) -> tuple[str, ClinicSchedule]:
    """`("ok", schedule)` or why the whole page cannot be read."""
    state, rows = ClinicScheduleScan(today).feed(page.encode("utf-8"))
    return state.finish(rows)
