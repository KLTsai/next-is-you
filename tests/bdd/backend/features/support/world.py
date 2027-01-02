"""One Example's service and the people who use it.

Fixture/mock evidence: the database, Durable Object storage, LINE, hospital page
and clock are stand-ins; everything else is this repository's own code.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import logging
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any, Coroutine, Iterator
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import ASGITransport, AsyncClient, Response

from line_identity_support import FakeFriendship, FakeOAuth, SECRET, csrf, set_session
from local_acceptance_support import LocalTestBindingApp
from local_d1 import LocalStore
from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.attention_reasons import AttentionReason
from next_is_you.domain import ClinicScope, ClinicSession, MatchQuery
from next_is_you.identity import IdentityRepository
from next_is_you.organizer_recipient import organizer_key
from next_is_you.persistence import VisitRepository
from next_is_you.scheduler import OutboxScheduler
from send_gate_support import (
    Clock,
    RecordingLine,
    a_paused_service,
    accept_database_edits,
    make_gate,
)
from ntuh_reads import accept_reader_values
from support import storage
from support.drafts import DEFAULTS, body_of_listed, change
from support.eye_clinic import VISIT_FIELDS, EyeClinicSite
from support.hospital_page import HospitalPage
from worker import create_app

# What `dsl.md` calls 現在時間.
NOW = "2026-09-27T21:00:00+08:00"
VISIT_DAY = "2026-09-27"
# Longest a single operation may take before the Example fails.
TIMEOUT_SECONDS = 5
ORIGIN = "https://family.example"
# What `dsl.md` calls 醫院與門診.
VISIT = {
    "hospital": "ntuh-main",
    "date": VISIT_DAY,
    "department_code": "MED",
    # The clinic code of 醫生 MED-A, in the form the NTUH reader parses.
    "clinic_code": "01/MED-A/OPD",
    "session": "afternoon",
}
VISIT_SCOPE = ClinicScope(
    hospital=VISIT["hospital"],
    visit_date=date.fromisoformat(VISIT_DAY),
    department_code=VISIT["department_code"],
    clinic_code=VISIT["clinic_code"],
    session=ClinicSession(VISIT["session"]),
)
# 需要處理的原因 as the page shows it -> its code.
REASONS = {
    "院方公告此診停診": "clinic_cancelled",
    "本月 LINE 訊息額度已用完": "line_monthly_limit",
    "門診表已公布，請選擇醫師": "clinic_to_be_chosen",
}
STATES = {"草稿": "draft", "追蹤中": "active", "停止中": "stopping", "已結束": "ended"}
RESEND_AFTER = timedelta(minutes=5)
CHECK_EVERY = timedelta(minutes=1)
SETTLED = {"accepted", "skipped", "cancelled"}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def line_id(name: str) -> str:
    return "U" + hashlib.sha256(name.encode()).hexdigest()[:32]


class World:
    def __init__(self) -> None:
        self.runner = asyncio.Runner()
        self.clock = Clock(NOW)
        self._patch = pytest.MonkeyPatch()
        self.clock.freeze_gate(self._patch)
        self.store = LocalStore()
        self.database = self.store.database
        self.gate = make_gate(self.database)
        self.oauth = FakeOAuth()
        self.web = create_app(
            settings={
                "line_login_channel_id": "local-channel",
                "line_login_channel_secret": "local-channel-secret",
                "line_login_redirect_uri": f"{ORIGIN}/auth/line/callback",
                "session_secret": SECRET,
                "organizer_subjects": set(),
            },
            line_client=self.oauth,
            friendship_client=FakeFriendship(True),
            identity_repository=IdentityRepository(self.store),
            visit_repository=VisitRepository(self.store),
            send_gate=self.gate,
            clock=self.clock,
        )
        self.clients: dict[str, AsyncClient] = {}
        self.organizers: list[str] = []
        self.captain: str | None = None
        # Everyone who has a LINE id in this Example.
        self.people: set[str] = set()
        # 通知對象對照: name -> recipient id (LINE ids come from `line_id`).
        self.ids: dict[str, str] = {}
        # 追蹤對照: patient number -> visit id.
        self.visit_ids: dict[int, str] = {}
        # What a When or a background step leaves for later steps.
        self.answer: Response | None = None
        self.opt_in_answer: Response | None = None
        self.before: dict[str, Any] = {}
        self.line_requests_at_removal: int | None = None
        # 先移除的答覆, when two removals were sent.
        self.first_answer: Response | None = None
        # 要移除的人 and 放行前的資料.
        self.removing: str | None = None
        self.before_release: dict[str, Any] = {}
        # 放回前的清單.
        self.withdrawn_before: list[dict[str, Any]] | None = None
        self.visits_before_stop: dict[str, dict[str, Any]] = {}
        self.stopped: int | None = None
        self.line_requests_at_stop: int | None = None
        # 院方頁面: what the next check reads, once a step has shown one.
        self.hospital_page = HospitalPage()
        # The website of the one real clinic, which only its own steps use.
        self.eye_clinic = EyeClinicSite()
        # 結束的時間 and 結束時的讀取次數, once a run of checks saw the end.
        self.ended_at: datetime | None = None
        self.reads_at_end: int | None = None
        # 這次檢查讀取的次數.
        self.reads_in_check: int | None = None
        # 看到的清單, in the order the service listed it.
        self.viewed: list[dict[str, Any]] = []
        # 開始前的清單: each visit's state and recipients.
        self.visits_before_start: dict[str, tuple[str, list[str]]] = {}
        # 儲存前的清單.
        self.visits_before_save: dict[str, dict[str, Any]] = {}
        # 檢查前的清單.
        self.visits_before_check: dict[str, dict[str, Any]] = {}
        # 檢查前的 LINE 請求數.
        self.requests_before_check = 0
        self.background_tick: asyncio.Task[Any] | None = None
        self.answered_before_release: bool | None = None
        # What the service printed during a When; None until one collected it.
        self.service_log: str | None = None

    def close(self) -> None:
        for client in self.clients.values():
            self.run(client.aclose())
        self.runner.close()
        self._patch.undo()

    def run(self, work: Coroutine[Any, Any, Any]) -> Any:
        async def limited() -> Any:
            async with asyncio.timeout(TIMEOUT_SECONDS):
                return await work

        return self.runner.run(limited())

    @contextlib.contextmanager
    def collecting_service_log(self) -> Iterator[None]:
        """Keep what the service prints or logs meanwhile in `service_log`."""
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        logging.getLogger().addHandler(handler)
        try:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                yield
        finally:
            logging.getLogger().removeHandler(handler)
            self.service_log = output.getvalue()

    def now_text(self) -> str:
        return self.clock.now.isoformat().replace("+00:00", "Z")

    # --- people ---------------------------------------------------------

    def client(self, name: str) -> AsyncClient:
        if name not in self.clients:
            self.clients[name] = AsyncClient(
                transport=ASGITransport(
                    app=LocalTestBindingApp(self.web), raise_app_exceptions=False
                ),
                base_url=ORIGIN,
            )
        return self.clients[name]

    def add_organizer(self, name: str, *, captain: bool = False) -> None:
        if name not in self.organizers:
            self.organizers.append(name)
        self.people.add(name)
        if captain:
            self.captain = name
        settings = self.web.state.line_login_settings
        self.web.state.line_login_settings = replace(
            settings,
            organizer_subjects=settings.organizer_subjects | {line_id(name)},
            captain_subject=line_id(name) if captain else settings.captain_subject,
        )

    def give_organizer_session(self, name: str) -> None:
        set_session(
            self.client(name), line_id(name), "organizer", now=int(self.clock())
        )

    async def request(
        self, name: str, method: str, path: str, **kwargs: Any
    ) -> Response:
        client = self.client(name)
        # Opening a correction is the one GET the page signs as a write.
        signed = method != "GET" or path.endswith("/correction")
        headers = csrf(client) if signed else {}
        return await client.request(method, path, headers=headers, **kwargs)

    def organizer(self) -> str:
        return self.organizers[0]

    def recipient_id(self, name: str) -> str:
        return self.ids[name]

    def add_family(self, labels: list[str]) -> None:
        for label in labels:
            self.people.add(label)
            self.ids[label] = f"family-{len(self.ids) + 1}"
            storage.insert_family_member(
                self.database, self.ids[label], line_id(label), label, self.now_text()
            )
        self.run(accept_database_edits(self.gate))
        stored = {
            (row["id"], row["display_name"])
            for row in storage.reachable_recipients(self.database)
        }
        assert stored == {(self.ids[label], label) for label in labels}, stored

    def sign_in_as_recipient_organizer(self, name: str, *, captain: bool) -> None:
        """An organizer whose own recipient record is on the list."""
        self.add_organizer(name, captain=captain)
        self.run(
            self.gate.organizer_signed_in(line_id(name), self.now_text(), "friend")
        )
        self.give_organizer_session(name)
        found = [
            row["id"]
            for row in storage.reachable_recipients(self.database)
            if row["line_subject"] == line_id(name)
        ]
        assert len(found) == 1, found
        self.ids[name] = found[0]
        assert self.ids[name] in self.roster()

    # --- reads ----------------------------------------------------------

    def roster(self) -> list[str]:
        response = self.run(
            self.request(self.organizer(), "GET", "/api/organizer/recipients")
        )
        assert response.status_code == 200, response.text
        return sorted(item["id"] for item in response.json()["recipients"])

    def visits(self) -> dict[str, dict[str, Any]]:
        response = self.run(
            self.request(self.organizer(), "GET", "/api/organizer/visits")
        )
        assert response.status_code == 200, response.text
        return {visit["id"]: visit for visit in response.json()["visits"]}

    def view_visits(self, organizer: str) -> None:
        response = self.run(self.request(organizer, "GET", "/api/organizer/visits"))
        assert response.status_code == 200, response.text
        self.viewed = response.json()["visits"]

    def viewed_visit(self, number: int) -> dict[str, Any]:
        (visit,) = [v for v in self.viewed if v["patient_number"] == number]
        return visit

    def visit_recipients(self) -> dict[str, tuple[str, list[str]]]:
        """Each visit's state and the IDs of its recipients."""
        return {
            visit_id: (
                visit["state"],
                sorted(person["id"] for person in visit["recipients"]),
            )
            for visit_id, visit in self.visits().items()
        }

    def data_now(self) -> dict[str, Any]:
        return {"roster": self.roster(), "visits": self.visit_recipients()}

    async def data_now_async(self) -> dict[str, Any]:
        """`data_now` from inside a running scenario, with the requests so far."""
        organizer = self.organizer()
        roster = await self.request(organizer, "GET", "/api/organizer/recipients")
        assert roster.status_code == 200, roster.text
        visits = await self.request(organizer, "GET", "/api/organizer/visits")
        assert visits.status_code == 200, visits.text
        snapshot = await self.gate.test_snapshot()
        return {
            "roster": sorted(item["id"] for item in roster.json()["recipients"]),
            "visits": {
                visit["id"]: (
                    visit["state"],
                    sorted(person["id"] for person in visit["recipients"]),
                )
                for visit in visits.json()["visits"]
            },
            "line_requests": len(snapshot["line_requests"]),
        }

    def line_requests(self) -> list[dict[str, Any]]:
        return self.run(self.gate.test_snapshot())["line_requests"]

    def sent_to(self, request: dict[str, Any]) -> str:
        return json.loads(request["body"])["to"]

    # --- visits and reminders -------------------------------------------

    async def _post_ok(self, path: str, expected: int, **kwargs: Any) -> Any:
        response = await self.request(self.organizer(), "POST", path, **kwargs)
        assert response.status_code == expected, response.text
        return response.json()

    def add_visits(self, wanted: list[tuple[int, str, list[str]]]) -> None:
        # Ended visits go first: only one visit can be running at a time.
        order = {"已結束": 0, "草稿": 1, "追蹤中": 2, "停止中": 2}
        for number, state, names in sorted(wanted, key=lambda row: order[row[1]]):
            self._add_visit(number, state, names)
        stored = self.visit_recipients()
        for number, state, names in wanted:
            expected = (STATES[state], sorted(self.ids[name] for name in names))
            assert stored[self.visit_ids[number]] == expected, (number, stored)

    def follow_eye_clinic(self, number: int, name: str) -> None:
        """A running visit whose clinic the product's own reader reads."""
        self._add_visit(number, "追蹤中", [name], clinic=VISIT_FIELDS)
        accept_reader_values(self._patch)
        self.read_the_eye_clinic()
        assert self.followed()["state"] == "active"

    def read_the_eye_clinic(self) -> None:
        """Whatever the service reads from the hospital now comes from this site."""
        self.gate.env["NTUH_READER_ENABLED"] = "1"
        self.gate.ntuh_fetcher = self.eye_clinic

    def check_until(self, last: datetime) -> None:
        """A check every minute from now to `last`; the clock ends a minute later."""
        assert self.clock.now <= last
        while self.clock.now <= last:
            self.tick()
            if self.ended_at is None and self.followed()["state"] == "ended":
                self.ended_at = self.clock.now
                self.reads_at_end = len(self.eye_clinic.requests)
            self.clock.set(self.clock.now + CHECK_EVERY)

    def check_until_still_running(self, last: datetime) -> None:
        requests = len(self.eye_clinic.requests)
        self.check_until(last)
        assert self.followed()["state"] == "active"
        assert len(self.eye_clinic.requests) > requests

    def start_calling(self, moment: datetime) -> None:
        """Checks see the clinic before its first call, then the call at `moment`."""
        self.check_until_still_running(moment - CHECK_EVERY)
        self.eye_clinic.start_calling()
        self.check_until_still_running(moment)

    def fail_to_save_the_end(self) -> None:
        stopped = False
        with self.database.failing_batches("SET state = 'ended'"):
            try:
                self.tick()
            except RuntimeError:
                stopped = True
        assert stopped, "the check ended no visit"
        assert self.followed()["state"] == "active"
        self.clock.set(self.clock.now + CHECK_EVERY)

    def _add_visit(
        self,
        number: int,
        state: str,
        names: list[str],
        clinic: dict[str, str] | None = None,
    ) -> None:
        body = (VISIT | (clinic or {})) | {
            "patient_number": number,
            "recipient_ids": [self.ids[name] for name in names],
        }
        visit_id = self.run(self._post_ok("/api/organizer/visits", 201, json=body))[
            "id"
        ]
        self.visit_ids[number] = visit_id
        if state == "草稿":
            return
        assert self.run(self.gate.set_test_observation(1))
        self.run(
            self._post_ok(
                f"/api/organizer/visits/{visit_id}/start", 200, json={"version": 1}
            )
        )
        if state == "已結束":
            self.run(self._post_ok(f"/api/organizer/visits/{visit_id}/stop", 200))
        elif state == "停止中":
            storage.set_visit_state(self.database, visit_id, "stopping")
            self.run(accept_database_edits(self.gate))

    def send_visit_removal(self, organizer: str, number: int, name: str) -> Any:
        return self.request(
            organizer,
            "DELETE",
            f"/api/organizer/visits/{self.visit_ids[number]}"
            f"/recipients/{self.ids[name]}",
        )

    def remove_from_visit(self, organizer: str, number: int, name: str) -> None:
        self.remember_before_removal()
        self.answer = self.run(self.send_visit_removal(organizer, number, name))

    def remove_from_visit_during_send(
        self, organizer: str, number: int, name: str
    ) -> None:
        self.remember_before_removal()

        async def scenario() -> None:
            removal = asyncio.create_task(
                self.send_visit_removal(organizer, number, name)
            )
            await asyncio.sleep(0.5)
            self.answered_before_release = removal.done()
            self.before_release = await self.data_now_async()
            await self.gate.release_test_request()
            assert self.background_tick is not None
            await self.background_tick
            self.answer = await removal

        self.run(scenario())

    def remove_two_from_visit_during_send(
        self, organizer: str, first: str, second: str
    ) -> None:
        """Two tabs take one person each off the one running visit."""
        (number,) = [
            number
            for number, visit_id in self.visit_ids.items()
            if self.visit_recipients()[visit_id][0] == "active"
        ]
        self.remember_before_removal()

        async def scenario() -> None:
            removals = []
            for name in (first, second):
                removals.append(
                    asyncio.create_task(
                        self.send_visit_removal(organizer, number, name)
                    )
                )
                await asyncio.sleep(0.5)
            await self.gate.release_test_request()
            assert self.background_tick is not None
            await self.background_tick
            self.first_answer = await removals[0]
            self.answer = await removals[1]

        self.run(scenario())

    def removable(self, number: int) -> list[str]:
        """The recipients the viewed card offers 移除 on."""
        return [
            person["id"]
            for person in self.viewed_visit(number)["recipients"]
            if "remove" in person["actions"]
        ]

    def start(self, organizer: str, number: int) -> None:
        """Start with 開始時的目前燈號 1, whatever the answer."""
        assert self.run(self.gate.set_test_observation(1))
        self.visits_before_start = self.visit_recipients()
        visit_id = self.visit_ids[number]
        self.answer = self.run(
            self.request(
                organizer,
                "POST",
                f"/api/organizer/visits/{visit_id}/start",
                json={"version": self.visits()[visit_id]["version"]},
            )
        )

    # --- drafts ---------------------------------------------------------

    def add_more_family(self, count: int) -> None:
        for _ in range(count):
            label = f"家人{len(self.ids) + 1}"
            self.ids[label] = f"family-{len(self.ids) + 1}"
            storage.insert_family_member(
                self.database, self.ids[label], line_id(label), label, self.now_text()
            )
        self.run(accept_database_edits(self.gate))

    def default_draft(self, written: dict[str, str]) -> dict[str, Any]:
        """草稿的預設內容 for the first person on the list, with `written` changed."""
        body = DEFAULTS | {"recipient_ids": self.roster()[:1]}
        for column, text in written.items():
            body = change(body, column, text, self.ids)
        return body

    def _save(self, organizer: str, method: str, path: str, **kwargs: Any) -> None:
        self.visits_before_save = self.visits()
        self.eye_clinic.requests.clear()
        self.answer = self.run(self.request(organizer, method, path, **kwargs))

    def create_draft(self, organizer: str, body: dict[str, Any]) -> None:
        self._save(organizer, "POST", "/api/organizer/visits", json=body)

    def correct_draft(self, organizer: str, number: int, body: dict[str, Any]) -> None:
        visit_id = self.visit_ids[number]
        listed = self.visits().get(visit_id)
        version = 1 if listed is None else listed["version"]
        path = f"/api/organizer/visits/{visit_id}"
        self._save(organizer, "PATCH", path, json=body | {"version": version})
        if self.answer is not None and self.answer.is_success:
            self.visit_ids[body["patient_number"]] = visit_id

    def correct_field(
        self, organizer: str, number: int, column: str, text: str
    ) -> None:
        listed = self.visit(number)
        body = (
            self.default_draft({"看診號碼": str(number)})
            if listed is None
            else body_of_listed(listed)
        )
        self.correct_draft(organizer, number, change(body, column, text, self.ids))

    def open_correction(self, organizer: str, number: int) -> None:
        listed = self.visit(number)
        version = 1 if listed is None else listed["version"]
        path = f"/api/organizer/visits/{self.visit_ids[number]}/correction"
        self._save(organizer, "GET", path, params={"version": version})

    def raise_reason(self, number: int, reason: str) -> None:
        listed = self.visit(number)
        assert listed is not None
        clinic = MatchQuery(
            hospital=listed["hospital"],
            department_code=listed["department_code"],
            visit_date=date.fromisoformat(listed["date"]),
            session=ClinicSession(listed["session"]),
            clinic_code=listed["clinic_code"],
        )
        visit_id = self.visit_ids[number]
        self.run(
            VisitRepository(self.store).raise_attention_reason(
                visit_id,
                AttentionReason(REASONS[reason]),
                guard=still_the_draft_of(visit_id, clinic),
                now=self.clock.now,
            )
        )

    def fail_clinic_changes(self) -> None:
        statement = "UPDATE visits SET hospital"
        self.database.fail_batches(statement)

        async def refused() -> bool:
            change = f"{statement} = hospital WHERE id = ?"
            try:
                await self.database.batch(
                    [self.database.prepare(change).bind("nobody")]
                )
            except RuntimeError:
                return True
            return False

        assert self.run(refused())

    def reasons(self, number: int) -> list[str]:
        """需要處理的原因 the list now shows for this visit."""
        listed = self.visit(number)
        assert listed is not None
        names = {code: text for text, code in REASONS.items()}
        return [names[item["code"]] for item in listed["attention_reasons"]]

    def visit(self, number: int) -> dict[str, Any] | None:
        """The visit as the list now shows it, or None once it is deleted."""
        return self.visits().get(self.visit_ids[number])

    async def _send_stop(self, organizer: str, number: int) -> Response:
        return await self.request(
            organizer, "POST", f"/api/organizer/visits/{self.visit_ids[number]}/stop"
        )

    def stop(self, organizer: str, number: int) -> None:
        self.visits_before_stop = self.visits()
        self.stopped = number
        # A send in flight stays the one request made before the Stop.
        self.line_requests_at_stop = len(self.line_requests())
        self.answer = self.run(self._send_stop(organizer, number))

    def ensure_stopped(self, organizer: str, number: int) -> None:
        self.stop(organizer, number)
        assert self.answer is not None
        assert self.answer.status_code == 200, self.answer.text
        state = self.answer.json()["state"]
        visit = self.visit(number)
        assert state in {"stopping", "ended"} and visit is not None
        assert visit["state"] == state, visit

    def stop_saved_halfway(self, organizer: str, number: int) -> None:
        """The Stop saves `stopping`, and the write that ends the visit fails."""
        with self.database.failing_batches("SET state = 'ended'"):
            response = self.run(self._send_stop(organizer, number))
        assert response.status_code == 500, response.text
        visit = self.visit(number)
        assert visit is not None and visit["state"] == "stopping", visit

    def move_clock_to(self, moment: datetime) -> None:
        """A tick at `moment`; the organizer signs in again, as a session is short."""
        self.clock.set(moment)
        self.tick()
        self.give_organizer_session(self.organizer())

    def set_time(self, moment: datetime) -> None:
        """Only the clock moves: no check runs in between."""
        before = self.visits()
        self.clock.set(moment)
        # A session is short.
        self.give_organizer_session(self.organizer())
        assert self.visits() == before

    def reach_during_check(self, stage: str, moment: datetime) -> None:
        """The next check starts now and finds the clock at `moment` from `stage` on."""
        assert self.clock.now < moment
        # A tick given its time reads that one time throughout otherwise.
        self.gate.clock = lambda: self.clock.now

        async def arrive() -> None:
            self.clock.set(moment)

        if stage == "讀完院方頁面時":
            self.hospital_page.after_read = lambda: self.clock.set(moment)
        else:
            assert stage == "向 LINE 送出前一刻", stage
            self.database.run_after("SET outcome = 'in_flight'", arrive)

    def show_page(self) -> HospitalPage:
        """The page the hospital answers with from now on, for a step to fill."""
        self.gate.hospital_reader_override = self.hospital_page
        return self.hospital_page

    def next_read(self) -> Any:
        """What the next check will be answered, without counting as a read."""
        return self.hospital_page.answer(VISIT_SCOPE, self.clock.now)

    def next_read_page(self) -> Any:
        read = self.next_read()
        return getattr(read, "progress", read)

    def tick(self) -> None:
        self.requests_before_check = len(self.line_requests())
        before = self.hospital_page.reads
        self.run(self.gate.scheduled_tick(self.clock.now.isoformat()))
        self.reads_in_check = self.hospital_page.reads - before

    def check_without_reminding(self) -> None:
        self.tick()
        assert self.reads_in_check
        assert self.requests_in_check() == []
        self.clock.set(self.clock.now + CHECK_EVERY)

    def requests_in_check(self) -> list[Any]:
        """What the fake LINE got during the latest check."""
        return self.line_requests()[self.requests_before_check :]

    def texts_sent_to(self, name: str, requests: list[Any] | None = None) -> list[str]:
        return [
            message["text"]
            for request in (self.line_requests() if requests is None else requests)
            if self.sent_to(request) == line_id(name)
            for message in json.loads(request["body"])["messages"]
        ]

    def is_followed_for(self, name: str) -> bool:
        """Whether a running visit tells `name`."""
        return any(
            state == "active" and self.ids[name] in recipients
            for state, recipients in self.visit_recipients().values()
        )

    def tick_and_expect_reminders(self) -> None:
        self.tick()
        assert self.requests_in_check()
        events = storage.outbound_events(self.database)
        # A less urgent one is stored as skipped, one out of date as cancelled.
        sent = [e for e in events if e["outcome"] not in {"skipped", "cancelled"}]
        assert sent and all(e["outcome"] == "accepted" for e in sent), events
        self.clock.set(self.clock.now + CHECK_EVERY)

    def prepare_without_sending(self) -> None:
        """A check cut short once its reminders are stored: LINE was never asked."""
        now = self.clock.now
        scheduler = OutboxScheduler(
            VisitRepository(self.store),
            self.gate.hospital_reader(),
            RecordingLine("accepted"),
            lambda: now,
            a_paused_service(),
        )
        requests = len(self.line_requests())
        self.run(scheduler.prepare_tick(now))
        self.run(accept_database_edits(self.gate))
        assert len(self.line_requests()) == requests
        waiting = {
            event["recipient_id"]
            for event in storage.outbound_events(self.database)
            if event["outcome"] == "pending"
        }
        assert waiting == self.told_recipients(), waiting
        self.clock.set(now + CHECK_EVERY)

    def told_recipients(self) -> set[str]:
        """The IDs of everyone a running visit tells."""
        return {
            recipient
            for state, recipients in self.visit_recipients().values()
            if state == "active"
            for recipient in recipients
        }

    def tick_without_line_answer(self) -> None:
        self.run(self.gate.set_test_line_mode("unknown"))
        self.tick()
        self.run(self.gate.set_test_line_mode("accepted"))
        # 之前已有結果的不算.
        events = [
            event
            for event in storage.outbound_events(self.database)
            if event["outcome"] not in SETTLED
        ]
        assert all(e["outcome"] == "unknown" for e in events), events
        running = self.told_recipients()
        assert running and {e["recipient_id"] for e in events} == running, events
        self.clock.set(self.clock.now + RESEND_AFTER)

    def followed(self) -> dict[str, Any]:
        """The one visit that was ever started."""
        (visit,) = [v for v in self.visits().values() if v["state"] != "draft"]
        return visit

    def end_while_telling(self, mode: str) -> None:
        """A check ends the visit and tells everyone; LINE answers as `mode`."""
        self.run(self.gate.set_test_line_mode(mode))
        self.tick()
        self.run(self.gate.set_test_line_mode("accepted"))
        visit = self.followed()
        assert visit["state"] == "ended", visit
        told = sorted(self.sent_to(request) for request in self.requests_in_check())
        names = {self.ids[name]: name for name in self.people if name in self.ids}
        everyone = [line_id(names[person["id"]]) for person in visit["recipients"]]
        assert told == sorted(everyone), told
        outcomes = [e["outcome"] for e in storage.outbound_events(self.database)]
        assert outcomes.count("unknown") == (len(told) if mode == "unknown" else 0)
        self.clock.set(
            self.clock.now + (RESEND_AFTER if mode == "unknown" else CHECK_EVERY)
        )

    def start_sending(self) -> str:
        """A tick holds its first LINE request open; answers whose it is."""

        async def start() -> None:
            await self.gate.set_test_line_mode("wait")
            self.background_tick = asyncio.create_task(
                self.gate.scheduled_tick(self.clock.now.isoformat())
            )
            await self.gate.wait_test_request_started()

        self.run(start())
        return self.sent_to(self.line_requests()[-1])

    def start_sending_to(self, name: str) -> None:
        assert self.start_sending() == line_id(name)

    def start_sending_to_the_first_of_two(self) -> None:
        ((_, recipients),) = [
            item for item in self.visit_recipients().values() if item[0] == "active"
        ]
        assert len(recipients) == 2, recipients
        first = self.start_sending()
        assert len(self.line_requests()) == 1
        assert first in {
            line_id(name) for name, own_id in self.ids.items() if own_id in recipients
        }

    def interrupt_a_send(self) -> None:
        """A tick dies during its first LINE request, so no result is saved."""

        async def cut_off() -> None:
            await self.gate.set_test_line_mode("crash_once")
            try:
                await self.gate.scheduled_tick(self.clock.now.isoformat())
            except asyncio.CancelledError:
                return
            raise AssertionError("the tick was not cut off")

        self.run(cut_off())
        assert len(self.line_requests()) == 1
        events = storage.outbound_events(self.database)
        assert sorted(e["outcome"] for e in events) == ["in_flight", "pending"], events

    def let_line_accept(self) -> None:
        """LINE accepts the request held open, and the tick around it ends."""

        async def accept() -> None:
            await self.gate.release_test_request()
            assert self.background_tick is not None
            await self.background_tick
            await self.gate.set_test_line_mode("accepted")

        self.run(accept())

    # --- removal ---------------------------------------------------------

    async def send_removal(
        self, organizer: str, recipient_id: str, body: dict[str, Any] | None = None
    ) -> Response:
        return await self.request(
            organizer,
            "POST",
            f"/api/organizer/recipients/{recipient_id}/withdraw",
            json=body,
        )

    def remember_before_removal(self) -> None:
        self.before = self.data_now() | {
            "rows": storage.recipient_rows(self.database),
            "events": storage.outbound_events(self.database),
        }
        self.line_requests_at_removal = len(self.line_requests())

    def remove(
        self, organizer: str, recipient_id: str, body: dict[str, Any] | None = None
    ) -> None:
        self.removing = recipient_id
        self.remember_before_removal()
        with self.collecting_service_log():
            self.answer = self.run(self.send_removal(organizer, recipient_id, body))

    def ask_to_leave(self, name: str) -> None:
        """退出的路徑, which the contract no longer has."""
        self.remember_before_removal()
        self.answer = self.run(self.request(name, "POST", "/api/recipient/withdraw"))

    def ensure_removed_in_the_past(self, name: str) -> None:
        """What an earlier removal of an organizer left behind."""
        storage.remove_organizer_record(self.database, line_id(name))
        self.run(accept_database_edits(self.gate))
        assert name in self.organizers
        assert self.ids[name] not in self.roster()

    def make_unreachable(self, name: str) -> None:
        """The organizer's next sign-in check says they are no longer a friend."""
        self.run(
            self.gate.organizer_signed_in(line_id(name), self.now_text(), "not_friend")
        )
        assert self.ids[name] not in self.roster()

    def ensure_removed(self, name: str) -> None:
        response = self.run(self.send_removal(self.organizer(), self.ids[name]))
        assert response.status_code == 200, response.text
        assert self.ids[name] not in self.roster()
        self.line_requests_at_removal = len(self.line_requests())

    def remove_during_send(
        self, organizer: str, name: str, body: dict[str, Any] | None = None
    ) -> None:
        self.removing = self.ids[name]
        self.remember_before_removal()

        async def scenario() -> None:
            removal = asyncio.create_task(
                self.send_removal(organizer, self.ids[name], body)
            )
            await asyncio.sleep(0.5)
            self.answered_before_release = removal.done()
            self.before_release = await self.data_now_async()
            await self.gate.release_test_request()
            assert self.background_tick is not None
            await self.background_tick
            self.answer = await removal

        self.run(scenario())

    def remove_two_during_send(self, organizer: str, first: str, second: str) -> None:
        """Two tabs remove one person each while a send is still out."""
        self.removing = self.ids[second]
        self.remember_before_removal()

        async def scenario() -> None:
            removals = []
            for name in (first, second):
                removals.append(
                    asyncio.create_task(self.send_removal(organizer, self.ids[name]))
                )
                await asyncio.sleep(0.5)
            await self.gate.release_test_request()
            assert self.background_tick is not None
            await self.background_tick
            self.first_answer = await removals[0]
            self.answer = await removals[1]

        self.run(scenario())

    def remove_while_opting_in(
        self, organizer: str, name: str, body: dict[str, Any] | None = None
    ) -> None:
        self.removing = self.ids[name]
        self.remember_before_removal()
        sent = False

        async def opt_in() -> None:
            nonlocal sent
            if not sent:
                sent = True
                self.opt_in_answer = await self.send_opt_in(name)

        async def scenario() -> None:
            # Lands between the removal's statements when it sends them one by
            # one; a removal written as one batch leaves no such gap.
            self.database.run_after("UPDATE recipients SET active = 0", opt_in)
            self.answer = await self.send_removal(organizer, self.ids[name], body)
            await opt_in()

        self.run(scenario())

    def edit_outside_the_gate(self) -> None:
        """A running visit, which the send record covers, changes under it."""
        (visit_id,) = [
            visit
            for visit, (state, _) in self.visit_recipients().items()
            if state == "active"
        ]
        storage.set_last_current_number(self.database, visit_id, 70)
        assert not self.run(self.gate.send_interruption_rpc())

    def fail_removal_writes(self) -> None:
        """The batch that erases a withdrawn recipient fails from now on."""
        statement = "DELETE FROM recipients"
        self.database.fail_batches(statement)

        async def probe() -> None:
            await self.database.batch(
                [self.database.prepare(f"{statement} WHERE id = ?").bind("nobody")]
            )

        with pytest.raises(RuntimeError):
            self.run(probe())

    # --- joining ----------------------------------------------------------

    async def send_opt_in(self, name: str) -> Response:
        return await self.request(name, "POST", "/api/recipient/opt-in")

    def opt_in(self, name: str) -> None:
        self.before = self.data_now()
        self.opt_in_answer = self.run(self.send_opt_in(name))

    async def _line_login(self, name: str, **params: str) -> Response:
        client = self.client(name)
        self.oauth.subject = line_id(name)
        start = await client.get("/auth/line", params=params)
        assert start.status_code == 302, start.text
        state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
        response = await client.get(
            "/auth/line/callback", params={"code": "local-code", "state": state}
        )
        assert response.status_code == 303, response.text
        return response

    def accept_invitation(self, name: str) -> None:
        """A new invitation and this person's LINE login, up to the consent page."""
        self.people.add(name)
        invitation = self.run(
            self._post_ok(
                "/api/organizer/invitations", 201, json={"member_label": name}
            )
        )
        token = parse_qs(urlparse(invitation["invitation_url"]).query)["invite"][0]
        response = self.run(self._line_login(name, invite=token))
        assert response.headers["location"] == "/recipient/consent"
        found = [
            row["id"]
            for row in storage.recipient_rows(self.database)
            if row["line_subject"] == line_id(name)
        ]
        assert len(found) == 1, found
        self.ids[name] = found[0]

    def join_by_invitation(self, name: str) -> None:
        self.accept_invitation(name)
        self.opt_in_answer = self.run(self.send_opt_in(name))

    def sign_in_again(self, name: str) -> None:
        self.run(self._line_login(name))
        # A record made by this sign-in has a new recipient id.
        for row in storage.reachable_recipients(self.database):
            if row["line_subject"] == line_id(name):
                self.ids[name] = row["id"]

    # --- putting organizers back -------------------------------------------

    def remove_from_organizers(self, name: str) -> None:
        settings = self.web.state.line_login_settings
        self.web.state.line_login_settings = replace(
            settings,
            organizer_subjects=settings.organizer_subjects - {line_id(name)},
        )
        self.organizers.remove(name)
        response = self.read_list(name)
        assert response.status_code in {401, 403}, response.text

    def read_list(self, name: str) -> Response:
        return self.run(self.request(name, "GET", "/api/organizer/recipients"))

    def withdrawn(self, viewer: str) -> list[dict[str, Any]]:
        """可以放回的清單, as this organizer reads it now."""
        response = self.read_list(viewer)
        assert response.status_code == 200, response.text
        return response.json()["withdrawn_organizers"]

    def put_back_key(self, name: str) -> str:
        return organizer_key(line_id(name), SECRET)

    def offered(self, viewer: str) -> list[tuple[str, str]]:
        """Who the viewer may put back, as (name, 本人)."""
        names = {self.put_back_key(name): name for name in self.people}
        return sorted(
            (names.get(item["key"], item["key"]), "是" if item["is_self"] else "否")
            for item in self.withdrawn(viewer)
        )

    def put_back(self, organizer: str, key: str) -> None:
        assert self.captain is not None
        self.withdrawn_before = self.withdrawn(self.captain)
        with self.collecting_service_log():
            self.answer = self.run(
                self.request(
                    organizer,
                    "POST",
                    f"/api/organizer/withdrawn-organizers/{key}/put-back",
                )
            )

    def ensure_put_back(self, organizer: str, name: str) -> None:
        self.put_back(organizer, self.put_back_key(name))
        assert self.answer is not None
        assert self.answer.status_code == 204, self.answer.text
        assert name not in [who for who, _ in self.offered(organizer)]

    def fail_put_back_writes(self) -> None:
        """Deleting a withdrawal record, one write on its own, fails from now on."""
        statement = "DELETE FROM withdrawn_organizers"
        self.database.fail_writes(statement)
        probe = self.database.prepare(f"{statement} WHERE line_subject = ?")
        with pytest.raises(RuntimeError):
            self.run(probe.bind("nobody").run())

    # --- the service log ---------------------------------------------------

    def assert_no_line_id(self, text: str) -> None:
        assert self.people
        leaked = [name for name in self.people if line_id(name) in text]
        assert not leaked, (leaked, text)
