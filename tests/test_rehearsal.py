from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

from screens import PHONE
from organizer_page import confirm_stop
from taipei_time import taipei_day
from rehearsal_support import rehearsal

# Patient 85 is checked in with 12 checked-in numbers below it, so a usable read
# owes the first checked-in reminder.
CHECKED_IN_OBSERVATION = {
    "current_number": 70,
    "trustworthy": True,
    "progress": {
        "called_in_session": True,
        "numbers": [[number, "checked_in", None] for number in range(73, 86)],
    },
}


def control(page, origin, operation, data=None):
    response = page.request.post(
        origin + "/__niy006_test/" + operation, data=data or {}
    )
    assert response.ok, response.text()
    return response.json() if response.status != 204 else {}


def test_rehearsal_empty_dashboard_keeps_the_running_section_visible(tmp_path, screen):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                running_section = page.get_by_role("region", name="進行中 0")
                expect(running_section).to_be_visible()
                expect(running_section).to_contain_text("目前沒有進行中的叫號追蹤")
        finally:
            context.close()
            browser.close()


def test_rehearsal_started_reminder_keeps_its_last_recipient(tmp_path, screen):
    day = taipei_day(1).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-remove-recipient",
                        "recipient_id": "rehearsal-removable-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                control(
                    page,
                    origin,
                    "observation",
                    CHECKED_IN_OBSERVATION,
                )
                assert page.request.post(origin + "/__niy006_test/alarm").ok
                page.get_by_role("button", name="重新整理").click()
                card = page.locator(
                    '[aria-labelledby="visit-rehearsal-remove-recipient"]'
                )
                expect(card).to_contain_text("看診號碼")
                expect(card).to_contain_text("85")
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                checking = next(
                    visit
                    for visit in visits
                    if visit["id"] == "rehearsal-remove-recipient"
                )["observation"]["checked_at"]
                expected_checked_at = (
                    datetime.fromisoformat(checking.replace("Z", "+00:00"))
                    .astimezone(ZoneInfo("Asia/Taipei"))
                    .strftime("%Y/%m/%d %H:%M")
                )
                expect(card).to_contain_text(expected_checked_at)
                expect(card).not_to_contain_text(checking)
                remove = card.locator(
                    '[data-remove-visit="rehearsal-remove-recipient"]'
                    '[data-remove-recipient="rehearsal-removable-recipient"]'
                )
                # The sole recipient of a running visit is offered no 移除.
                expect(remove).to_have_count(0)
                expect(card).to_contain_text("至少保留一位通知對象")
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                retained = next(
                    visit
                    for visit in visits
                    if visit["id"] == "rehearsal-remove-recipient"
                )
                assert retained["state"] == "active"
                assert [recipient["id"] for recipient in retained["recipients"]] == [
                    "rehearsal-removable-recipient"
                ]
        finally:
            context.close()
            browser.close()


def test_rehearsal_stop_shows_stopping_while_fake_line_request_is_in_flight(
    tmp_path, screen
):
    day = taipei_day(1).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        fail_next_visits = False

        def route_request(route):
            nonlocal fail_next_visits
            url = route.request.url
            if not url.startswith(origin + "/"):
                route.abort()
            elif url.endswith("/stop"):
                fail_next_visits = True
                route.continue_()
            elif url.endswith("/api/organizer/visits") and fail_next_visits:
                fail_next_visits = False
                route.fulfill(
                    status=503,
                    content_type="application/json",
                    body='{"error":{"code":"service_unavailable"}}',
                )
            else:
                route.continue_()

        context.route("**/*", route_request)
        page = context.new_page()
        request_waiting = False
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-stop-in-flight",
                        "recipient_id": "rehearsal-stop-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                control(
                    page,
                    origin,
                    "observation",
                    CHECKED_IN_OBSERVATION,
                )
                control(page, origin, "line-mode", {"mode": "wait"})
                page.evaluate(
                    "() => { window.scheduledRequest = fetch('/__niy006_test/alarm', { method: 'POST' }); }"
                )
                control(page, origin, "wait-request")
                request_waiting = True
                try:
                    card = page.locator(
                        '[aria-labelledby="visit-rehearsal-stop-in-flight"]'
                    )
                    confirm_stop(
                        page, card.locator('[data-stop="rehearsal-stop-in-flight"]')
                    )
                    expect(card.locator(".state")).to_have_text("停止中")
                    expect(card).to_contain_text("停止請求處理中")
                    expect(
                        page.get_by_role("status").filter(has_text="將自動重試")
                    ).to_be_visible()
                    expect(card.locator(".state")).to_have_text("停止中")
                    visits = page.evaluate(
                        "async () => (await fetch('/api/organizer/visits')).json()"
                    )["visits"]
                    stopping = next(
                        visit
                        for visit in visits
                        if visit["id"] == "rehearsal-stop-in-flight"
                    )
                    assert stopping["state"] == "stopping"
                    control(page, origin, "release-request")
                    request_waiting = False
                finally:
                    if request_waiting:
                        control(page, origin, "release-request")
                assert (
                    page.evaluate("async () => (await window.scheduledRequest).status")
                    == 200
                )
                expect(card.locator(".state")).to_have_count(0)
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                stopped = next(
                    visit
                    for visit in visits
                    if visit["id"] == "rehearsal-stop-in-flight"
                )
                assert stopped["state"] == "ended"
                assert stopped["end_reason"] == "organizer_stopped"
                snapshot = control(page, origin, "snapshot")
                assert not snapshot["held"]
                assert len(snapshot["events"]) == len(snapshot["line_requests"]) == 1
                assert snapshot["events"][0]["outcome"] == "accepted"
                assert page.request.post(origin + "/__niy006_test/alarm").ok
                assert control(page, origin, "snapshot") == snapshot
        finally:
            context.close()
            browser.close()


def test_rehearsal_expired_reminder_offers_no_correction(
    tmp_path,
    screen,
):
    day = taipei_day(1).isoformat()
    expired_at = datetime.fromisoformat(day).replace(tzinfo=timezone.utc) + timedelta(
        hours=16
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-expired-restart",
                        "recipient_id": "rehearsal-expired-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                control(
                    page,
                    origin,
                    "observation",
                    CHECKED_IN_OBSERVATION,
                )
                assert page.request.post(origin + "/__niy006_test/alarm").ok
                first = control(page, origin, "snapshot")
                assert len(first["events"]) == len(first["line_requests"]) == 1
                assert first["events"][0]["event_kind"] == "checked_in"
                control(page, origin, "tick", {"now": expired_at.isoformat()})
                page.get_by_role("button", name="重新整理").click()
                card = page.locator(
                    '[aria-labelledby="visit-rehearsal-expired-restart"]'
                )
                expect(card.locator(".state")).to_have_count(0, timeout=15000)
                expect(card).to_contain_text("看診日期已過")
                expect(card).to_contain_text("看診號碼")
                expect(card).to_contain_text("85")
                expect(card.locator("[data-correct]")).to_have_count(0)
                expect(card).not_to_contain_text("可重新檢查並啟動")
                expect(page.get_by_text("修正已結束的追蹤")).to_have_count(0)
                # Its one recipient stays, but an ended visit never restarts.
                expect(card).not_to_contain_text("至少保留一位通知對象")
        finally:
            context.close()
            browser.close()


def test_rehearsal_ui_retains_drafts_and_deduplicates_after_process_restart(
    tmp_path, screen
):
    day = taipei_day(1).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                # Native fixture preparation happens only once, before the UI journey.
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-setup",
                        "recipient_id": "rehearsal-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                expect(page.locator("#visit-form")).to_be_visible()
                confirm_stop(page, page.locator('[data-stop="rehearsal-setup"]'))
                expect(
                    page.locator(
                        '#ended-visits-list [aria-labelledby="visit-rehearsal-setup"]'
                    )
                ).to_be_visible(timeout=15000)
                page.locator("input[name=date]").fill(day)
                page.locator("select[name=clinic_code]").wait_for()
                page.locator("input[name=patient_number]").fill("85")
                page.locator("select[name=clinic_code]").select_option(
                    "11 診/合成醫師丙/門診約診"
                )
                page.locator(
                    'input[name=recipient_ids][value="rehearsal-recipient"]'
                ).check()
                page.get_by_role("button", name="建立草稿").click()
                expect(page.get_by_role("heading", name="已儲存草稿 1")).to_be_visible(
                    timeout=15000
                )
                expect(page.locator("#saved-drafts-list")).to_be_hidden()
                page.get_by_role("button", name="展開草稿").click()
                edit = page.locator("#saved-drafts-list [data-edit]")
                visit_id = edit.get_attribute("data-edit")
                assert visit_id
                expect(page.locator("#saved-drafts-list")).to_contain_text("看診號碼")
                expect(page.locator("#saved-drafts-list")).to_contain_text("85")
                edit.click()
                expect(page.locator("input[name=patient_number]")).to_have_value("85")
                page.locator("input[name=patient_number]").fill("86")
                page.get_by_role("button", name="取消修正").click()
                edit.click()
                expect(page.locator("input[name=patient_number]")).to_have_value("85")
                page.locator("input[name=patient_number]").fill("86")
                page.get_by_role("button", name="儲存草稿", exact=True).click()
                expect(
                    page.get_by_text(
                        "草稿修改已儲存。請在已儲存草稿按「檢查並開始」。",
                        exact=True,
                    )
                ).to_be_visible()
                expect(page.locator("#saved-drafts-list")).to_contain_text("86")

            # The command reapplies migrations and rebuilds, without seeding/resetting.
            with rehearsal(tmp_path, urlsplit(origin).port):
                page.reload()
                expect(page.locator("#visit-form")).to_be_visible()
                page.get_by_role("button", name="展開草稿").click()
                expect(page.locator("#saved-drafts-list")).to_contain_text("看診號碼")
                expect(page.locator("#saved-drafts-list")).to_contain_text("86")
                page.locator(f'[data-edit="{visit_id}"]').click()
                expect(page.locator("input[name=patient_number]")).to_have_value("86")
                expect(page.locator("input[name=recipient_ids]")).to_be_checked()
                page.get_by_role("button", name="取消修正").click()
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": None, "trustworthy": False},
                )
                page.locator(f'[data-start="{visit_id}"]').click()
                expect(
                    page.get_by_text(
                        "目前沒有可用的可信院方觀察，維持草稿。", exact=True
                    )
                ).to_be_visible()
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                page.locator(f'[data-start="{visit_id}"]').click()
                expect(page.locator(f'[data-stop="{visit_id}"]')).to_be_visible()
                active_card = page.locator(f'article:has([data-stop="{visit_id}"])')
                expect(active_card).to_contain_text("看診號碼")
                expect(active_card).to_contain_text("86")
                control(
                    page,
                    origin,
                    "observation",
                    {
                        "current_number": 70,
                        "trustworthy": True,
                        "progress": {
                            "called_in_session": True,
                            "numbers": [
                                [number, "checked_in", None] for number in range(74, 87)
                            ],
                        },
                    },
                )
                assert page.request.post(origin + "/__niy006_test/alarm").ok
                first = control(page, origin, "snapshot")
                assert not first["held"]
                assert len(first["events"]) == len(first["line_requests"]) == 1
                event = first["events"][0]
                assert event["visit_id"] == visit_id
                assert event["outcome"] == "accepted"
                assert event["attempt_count"] == 1
                assert first["line_requests"][0]["retry_key"] == event["retry_key"]
                assert first["line_requests"][0]["outbox_persisted"]
                for _ in range(2):
                    assert page.request.post(origin + "/__niy006_test/alarm").ok
                assert control(page, origin, "snapshot") == first

            with rehearsal(tmp_path, urlsplit(origin).port):
                page.reload()
                expect(page.locator(f'[data-stop="{visit_id}"]')).to_be_visible()
                # Both the D1 event and DO fake-request log survived the process exit.
                assert control(page, origin, "snapshot") == first
                for _ in range(2):
                    assert page.request.post(origin + "/__niy006_test/alarm").ok
                assert control(page, origin, "snapshot") == first
                confirm_stop(page, page.locator(f'[data-stop="{visit_id}"]'))
                stopped_card = page.locator(f'[aria-labelledby="visit-{visit_id}"]')
                expect(stopped_card.locator(".state")).to_have_count(0, timeout=15000)
                expect(stopped_card).to_contain_text("看診號碼")
                expect(stopped_card).to_contain_text("86")
                assert page.request.post(origin + "/__niy006_test/alarm").ok
                assert control(page, origin, "snapshot") == first
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                saved = next(v for v in visits if v["id"] == visit_id)
                assert saved["state"] == "ended"
                assert saved["end_reason"] == "organizer_stopped"
                assert saved["patient_number"] == 86
                assert saved["date"] == day
        finally:
            context.close()
            browser.close()


def test_rehearsal_promotes_started_drafts_to_running_reminders_and_stops_them(
    tmp_path,
    screen,
):
    day = taipei_day(1).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-transition-setup",
                        "recipient_id": "rehearsal-transition-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                confirm_stop(
                    page, page.locator('[data-stop="rehearsal-transition-setup"]')
                )
                expect(
                    page.locator(
                        '#ended-visits-list [aria-labelledby="visit-rehearsal-transition-setup"]'
                    )
                ).to_be_visible(timeout=15000)
                page.locator("input[name=date]").fill(day)
                page.locator("select[name=clinic_code]").wait_for()
                page.locator("input[name=patient_number]").fill("88")
                page.locator("select[name=clinic_code]").select_option(
                    "SYN-DRAFT 診/合成醫師甲/門診約診"
                )
                page.locator(
                    'input[name=recipient_ids][value="rehearsal-transition-recipient"]'
                ).check()
                page.get_by_role("button", name="建立草稿").click()
                expect(page.get_by_role("heading", name="已儲存草稿 1")).to_be_visible(
                    timeout=15000
                )
                page.get_by_role("button", name="展開草稿").click()
                expect(page.locator("#saved-drafts-list")).to_be_visible()

                draft_id = page.locator(
                    "#saved-drafts-list [data-start]"
                ).get_attribute("data-start")
                assert draft_id
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                page.locator(f'[data-start="{draft_id}"]').click()

                expect(page.get_by_role("heading", name="已儲存草稿 0")).to_be_visible(
                    timeout=15000
                )
                expect(
                    page.locator(f'#saved-drafts-list [data-start="{draft_id}"]')
                ).to_have_count(0)
                active_card = page.locator(f'article:has([data-stop="{draft_id}"])')
                expect(active_card).to_be_visible()
                expect(active_card).to_contain_text("看診號碼")
                expect(active_card).to_contain_text("88")
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                started = next(visit for visit in visits if visit["id"] == draft_id)
                assert started["state"] == "active"
                assert started["patient_number"] == 88

                confirm_stop(page, active_card.locator(f'[data-stop="{draft_id}"]'))
                stopped = page.locator(f'[aria-labelledby="visit-{draft_id}"]')
                expect(stopped.locator(".state")).to_have_count(0, timeout=15000)
                expect(stopped.locator("[data-correct]")).to_have_count(0)
                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                ended = next(visit for visit in visits if visit["id"] == draft_id)
                assert ended["state"] == "ended"
                assert ended["end_reason"] == "organizer_stopped"
                assert ended["patient_number"] == 88
        finally:
            context.close()
            browser.close()


def test_rehearsal_failed_start_explains_reason_on_the_draft_card_and_aligns_fields(
    tmp_path,
    screen,
):
    day = taipei_day(1).isoformat()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": None, "trustworthy": False},
                )
                control(
                    page,
                    origin,
                    "seed",
                    {
                        "visit_id": "rehearsal-failure-setup",
                        "recipient_id": "rehearsal-failure-recipient",
                        "visit_day": day,
                        "patient_number": 85,
                        "now": datetime.now(timezone.utc).isoformat(),
                    },
                )
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                expect(page.locator("#visit-form")).to_be_visible()
                confirm_stop(
                    page, page.locator('[data-stop="rehearsal-failure-setup"]')
                )
                expect(
                    page.locator(
                        '#ended-visits-list [aria-labelledby="visit-rehearsal-failure-setup"]'
                    )
                ).to_be_visible(timeout=15000)

                # Department and date share the first cascading row on a wide screen
                # and stack on a phone; either way they stay aligned.
                department_box = page.locator(
                    'select[name="department_code"]'
                ).bounding_box()
                date_box = page.locator("input[name=date]").bounding_box()
                assert department_box and date_box
                assert abs(department_box["height"] - date_box["height"]) < 1
                if screen.get("is_mobile"):
                    assert abs(department_box["x"] - date_box["x"]) < 1
                    assert abs(department_box["width"] - date_box["width"]) < 1
                else:
                    assert abs(department_box["y"] - date_box["y"]) < 1

                page.locator("input[name=date]").fill(day)
                page.locator("select[name=clinic_code]").wait_for()
                page.locator("input[name=patient_number]").fill("85")
                page.locator("select[name=clinic_code]").select_option(
                    "11 診/合成醫師丙/門診約診"
                )
                page.locator(
                    'input[name=recipient_ids][value="rehearsal-failure-recipient"]'
                ).check()
                page.get_by_role("button", name="建立草稿").click()
                expect(page.get_by_role("heading", name="已儲存草稿 1")).to_be_visible(
                    timeout=15000
                )
                page.get_by_role("button", name="展開草稿").click()
                expect(page.locator("#saved-drafts-list")).to_be_visible()
                draft = page.locator("#saved-drafts-list .visit-card")
                draft.locator("[data-start]").click()

                expect(
                    draft.get_by_role("alert").get_by_text(
                        "目前沒有可用的可信院方觀察，維持草稿。", exact=True
                    )
                ).to_be_visible()
                expect(draft.locator("[data-start]")).to_be_enabled()
                expect(page.get_by_role("heading", name="已儲存草稿 1")).to_be_visible()

                draft.get_by_role("button", name="修正草稿").click()
                expect(page.locator("input[name=patient_number]")).to_have_value("85")
                page.locator("input[name=patient_number]").fill("86")
                page.get_by_role("button", name="儲存草稿").click()
                draft = page.locator("#saved-drafts-list .visit-card")
                expect(draft).to_contain_text("86")
                expect(draft.get_by_role("alert")).to_have_count(0)

                visits = page.evaluate(
                    "async () => (await fetch('/api/organizer/visits')).json()"
                )["visits"]
                saved_draft = next(
                    visit for visit in visits if visit["state"] == "draft"
                )
                assert saved_draft["state"] == "draft"
                assert saved_draft["patient_number"] == 86

                control(
                    page,
                    origin,
                    "observation",
                    {"current_number": 70, "trustworthy": True},
                )
                draft.locator("[data-start]").click()
                expect(page.get_by_role("heading", name="已儲存草稿 0")).to_be_visible(
                    timeout=15000
                )
        finally:
            context.close()
            browser.close()


def test_setup_form_shows_the_readers_label_and_the_chosen_clinics_details(
    tmp_path, screen
):
    # Local integration: the real page and backend, with the clinics request
    # answered in the browser because local test mode does not run the reader.
    day = taipei_day(2).isoformat()
    roster = {
        "available": True,
        "reason": "ok",
        "clinics": [
            {
                "session": "morning",
                "room": "05",
                "doctor": "合成醫師乙",
                "clinic_type": "網膜",
                "clinic_code": "05/合成醫師乙/網膜",
                "label": "05 · 合成醫師乙（早診）",
                "details": [
                    {"label": "診間", "value": "05"},
                    {"label": "醫師", "value": "合成醫師乙"},
                    {"label": "科別", "value": "一般眼科"},
                    {"label": "診別", "value": "網膜"},
                    {"label": "時段", "value": "早診"},
                    {"label": "狀態", "value": "額滿"},
                ],
            },
            {
                "session": "afternoon",
                "room": "",
                "doctor": "合成醫師丁",
                "clinic_type": "青光眼",
                "clinic_code": "/合成醫師丁/青光眼",
                "label": "合成醫師丁（午診）",
                "details": [{"label": "醫師", "value": "合成醫師丁"}],
            },
        ],
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**screen)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        page.route(
            "**/clinics?**",
            lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(roster)
            ),
        )
        try:
            with rehearsal(tmp_path) as origin:
                page.goto(origin)
                page.get_by_role("button", name="本機合成測試登入").click()
                page.locator("#visit-form").wait_for()
                page.locator("input[name=date]").fill(day)
                select = page.locator('select[name="clinic_code"]')
                select.wait_for()
                labels = [
                    option.inner_text() for option in select.locator("option").all()
                ]
                assert labels == [
                    "請選擇醫師",
                    "05 · 合成醫師乙（早診）",
                    "合成醫師丁（午診）",
                ]
                expect(page.locator(".clinic-details")).to_have_count(0)
                select.select_option("05/合成醫師乙/網膜")
                details = page.locator(".clinic-details")
                expect(details).to_be_visible()
                expect(details.locator("dt")).to_have_text(
                    ["診間", "醫師", "科別", "診別", "時段", "狀態"]
                )
                expect(details.locator("dd")).to_have_text(
                    ["05", "合成醫師乙", "一般眼科", "網膜", "早診", "額滿"]
                )
                helper = page.locator("form small", has_text="只列出該日該科排班")
                expect(helper).to_have_text(
                    "只列出該日該科排班的醫師；診間與診次自動帶入。"
                    "院方可能調整排班，系統每天會重新核對，按開始時也會再核對一次。"
                )
                assert "兩週" not in page.locator("body").inner_text()
                details.locator("xpath=..").screenshot(
                    path=str(tmp_path / "clinic-details.png")
                )
        finally:
            context.close()
            browser.close()


def test_rehearsal_joined_family_member_is_told_how_to_return_to_the_organizer_view(
    tmp_path,
):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**PHONE)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "pending-recipient-session",
                    {"recipient_id": "synthetic-joiner", "now": "2026-11-18T01:00:00Z"},
                )
                page.goto(origin + "/recipient/consent")
                page.get_by_role("button", name="確認加入").click()
                joined = page.get_by_role("status")
                expect(joined).to_contain_text("已加入，可以關閉這個頁面了。")
                expect(joined).to_contain_text(
                    "不帶邀請連結再次使用 LINE 登入，就會回到設定者畫面"
                )
                page.screenshot(path=str(tmp_path / "joined.png"))
        finally:
            context.close()
            browser.close()


def test_rehearsal_invitee_who_waits_through_a_scheduler_tick_still_joins(tmp_path):
    # Issue #134, local integration: the invitee is on the consent page when the
    # per-minute tick runs, presses 確認加入 two minutes later and joins.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(**PHONE)
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page = context.new_page()
        try:
            with rehearsal(tmp_path) as origin:
                control(
                    page,
                    origin,
                    "pending-recipient-session",
                    {"recipient_id": "synthetic-joiner", "now": "2026-11-20T01:00:00Z"},
                )
                page.goto(origin + "/recipient/consent")
                control(page, origin, "tick", {"now": "2026-11-20T01:02:00Z"})
                page.get_by_role("button", name="確認加入").click()
                expect(page.get_by_role("status")).to_contain_text(
                    "已加入，可以關閉這個頁面了。"
                )

                control(page, origin, "organizer-session")
                page.goto(origin + "/")
                members = page.locator("section", has=page.locator("#members-heading"))
                expect(members).to_contain_text("Synthetic joiner")
                members.screenshot(path=str(tmp_path / "members.png"))
        finally:
            context.close()
            browser.close()
