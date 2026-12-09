"""The organizer picks a clinic and the picker waits for the clinic schedule read (#371).

Local integration (browser) evidence: the built page, the real Worker app, send
gate and reader object over SQLite, the committed 眼科 capture served by a
scripted source (ADR 0006). The reader is called in process, not over a Durable
Object binding. No request leaves the local test server.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from next_is_you.ntuh_reader import SCHEDULE_PATH
from browser_journey_support import Journey, run_in_browser
from reader_alarm_support import CAPTURE_NOW, FakeClock
from stepped_start_support import LISTED, ReaderNamespace, schedule_source

pytestmark = pytest.mark.usefixtures("built_ui")


def test_the_picker_loads_its_clinics_through_steps(screen) -> None:
    source = schedule_source()
    journey = Journey()
    journey.now = CAPTURE_NOW
    journey.bind_schedule_reader(ReaderNamespace(source, FakeClock(CAPTURE_NOW)))
    journey.gate.ntuh_fetcher = source

    def steps(page) -> None:
        page.clock.install(time=CAPTURE_NOW)
        page.locator('select[name="department_code"]').select_option("OPH")
        page.locator('input[name="date"]').fill(LISTED.visit_date.isoformat())
        doctors = page.locator('select[name="clinic_code"]')
        expect(doctors.locator("option")).not_to_have_count(0)
        assert doctors.locator("option").count() > 1

    run_in_browser(journey, steps, screen)

    # The page drove the read: its clinics request and the step requests
    # reached the Worker, and the hospital's schedule page was read once.
    assert any(
        url.endswith("/api/organizer/schedule-read") for url in journey.requested
    )
    assert sum(r.url.startswith(SCHEDULE_PATH) for r in source.requests) == 1
