"""Duplicate visits and edits of an out-of-date visit are refused (#151).

Fixture/mock evidence: the real Worker app and send gate over a local database,
a synthetic hospital labelled "僅供測試" with scripted schedule answers. No
request leaves the process.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from browser_journey_support import Journey
from next_is_you import hospital_registry
from next_is_you.attention_reason_writes import still_the_draft_of
from next_is_you.refusal_catalog import ReasonClass
from next_is_you.attention_reasons import AttentionReason
from next_is_you.auth import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, issue_session
from next_is_you.domain import (
    ClinicMatch,
    ClinicSession,
    MatchKind,
    MatchQuery,
)
from next_is_you.persistence import VisitRepository
from local_acceptance_support import SECRET
from start_refusal_cases import NOW, TODAY, TOMORROW, full_schedule_registration
from synthetic_hospital import FULL_SCHEDULE_ID
from visit_states import move_draft_to

RECIPIENT_ID = "selected-family"


class Organizer:
    """The organizer's page as API calls on the app and gate of one journey."""

    def __init__(self, monkeypatch, *, canonical: str = "A-12") -> None:
        registration = full_schedule_registration(
            ClinicMatch(MatchKind.MATCHED, clinic_code=canonical)
        )
        monkeypatch.setitem(hospital_registry.HOSPITAL_REGISTRY, *registration)
        self.journey = Journey()
        self.journey.bind_scripted_schedule(registration[1])
        self.journey.now = NOW
        self.visits = VisitRepository(self.journey.database)
        session = issue_session(
            "niy006-synthetic-organizer",
            "organizer",
            SECRET,
            now=int(NOW.timestamp()),
        )
        self.http = AsyncClient(
            transport=ASGITransport(app=self.journey.app()),
            base_url="https://family.example",
            cookies={
                SESSION_COOKIE_NAME: session.value,
                CSRF_COOKIE_NAME: session.csrf_token,
            },
            headers={"x-csrf-token": session.csrf_token},
        )

    async def draft(
        self,
        visit_id: str,
        *,
        clinic_code: str | None = "A-12",
        day: date = TOMORROW,
        patient: int = 85,
        department: str = "OPH",
        session: str = "afternoon",
    ) -> None:
        await self.visits.create_draft(
            visit_id=visit_id,
            hospital=FULL_SCHEDULE_ID,
            visit_day=day,
            department_code=department,
            clinic_code=clinic_code,
            clinic_session=session,
            patient_number=patient,
            now=NOW,
        )
        assert await self.visits.add_recipient(visit_id, RECIPIENT_ID, NOW)

    def body(self, **changes: Any) -> dict[str, Any]:
        return {
            "hospital": FULL_SCHEDULE_ID,
            "date": TOMORROW.isoformat(),
            "department_code": "OPH",
            "clinic_code": "A-12",
            "session": "afternoon",
            "patient_number": 85,
            "recipient_ids": [RECIPIENT_ID],
        } | changes

    async def create(self, **changes: Any):
        return await self.http.post("/api/organizer/visits", json=self.body(**changes))

    async def save(self, visit_id: str, version: int, **changes: Any):
        return await self.http.patch(
            f"/api/organizer/visits/{visit_id}",
            json=self.body(**changes) | {"version": version},
        )

    async def start(self, visit_id: str, version: int):
        return await self.http.post(
            f"/api/organizer/visits/{visit_id}/start", json={"version": version}
        )

    async def correction(self, visit_id: str, version: int):
        return await self.http.get(
            f"/api/organizer/visits/{visit_id}/correction?version={version}"
        )

    async def listed(self) -> dict[str, dict[str, Any]]:
        answer = await self.http.get("/api/organizer/visits")
        return {item["id"]: item for item in answer.json()["visits"]}

    async def mismatch(self, visit_id: str, *, room: str = "09") -> None:
        """The daily recheck finds the draft's doctor moved."""
        await self.visits.raise_attention_reason(
            visit_id,
            AttentionReason("doctor_moved", {"room": room, "session": "morning"}),
            guard=still_the_draft_of(visit_id, await self.clinic_of(visit_id)),
            now=NOW,
        )

    async def clinic_of(self, visit_id: str) -> MatchQuery:
        item = (await self.listed())[visit_id]
        return MatchQuery(
            clinic_code=item["clinic_code"],
            hospital=item["hospital"],
            department_code=item["department_code"],
            visit_date=date.fromisoformat(item["date"]),
            session=ClinicSession(item["session"]),
        )


def duplicate_of(visit_id: str) -> dict[str, Any]:
    return {"error": {"code": "duplicate_visit", "visit_id": visit_id}}


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["draft", "active", "stopping"])
async def test_a_second_visit_of_an_open_one_is_refused_with_its_identity(
    monkeypatch, state
):
    organizer = Organizer(monkeypatch)
    await organizer.draft("existing", day=TODAY)
    await move_draft_to(
        organizer.visits,
        state,
        "existing",
        recipient_id=RECIPIENT_ID,
        visit_day=TODAY,
        now=NOW,
    )

    answer = await organizer.create(date=TODAY.isoformat())

    assert (answer.status_code, answer.json()) == (409, duplicate_of("existing"))
    assert list(await organizer.listed()) == ["existing"]


@pytest.mark.asyncio
@pytest.mark.parametrize("end_reason", ["organizer_stopped", "day_over"])
async def test_an_ended_visit_never_blocks(monkeypatch, end_reason):
    organizer = Organizer(monkeypatch)
    await organizer.draft("existing", day=TODAY)
    await move_draft_to(
        organizer.visits,
        "ended",
        "existing",
        recipient_id=RECIPIENT_ID,
        visit_day=TODAY,
        now=NOW,
        end_reason=end_reason,
    )

    answer = await organizer.create(date=TODAY.isoformat())

    assert answer.status_code == 201


@pytest.mark.asyncio
async def test_two_clinics_to_be_chosen_with_the_same_key_are_duplicates(monkeypatch):
    organizer = Organizer(monkeypatch)
    await organizer.draft("existing", clinic_code=None)

    same = await organizer.create(clinic_code=None)
    elsewhere = await organizer.create(clinic_code=None, department_code="MED")

    assert (same.status_code, same.json()) == (409, duplicate_of("existing"))
    assert elsewhere.status_code == 201


@pytest.mark.asyncio
async def test_saving_a_draft_onto_another_ones_key_changes_nothing(monkeypatch):
    organizer = Organizer(monkeypatch)
    await organizer.draft("existing")
    await organizer.draft("edited", patient=86)
    before = await organizer.listed()

    answer = await organizer.save("edited", 1, patient_number=85)

    assert (answer.status_code, answer.json()) == (409, duplicate_of("existing"))
    assert await organizer.listed() == before


@pytest.mark.asyncio
async def test_start_is_refused_when_the_day_clinic_code_is_another_drafts(monkeypatch):
    organizer = Organizer(monkeypatch, canonical="A-12")
    await organizer.draft("existing", day=TODAY)
    await organizer.draft("started", clinic_code="old-code", day=TODAY)
    before = await organizer.listed()

    answer = await organizer.start("started", 1)

    assert (answer.status_code, answer.json()) == (409, duplicate_of("existing"))
    assert await organizer.listed() == before


STALE_AFTER_MOVE = {
    "error": {
        "code": "visit_action_not_allowed",
        "attention_reasons": [
            {
                "code": "doctor_moved",
                "detail": {"room": "09", "session": "morning"},
                "actions": [],
            }
        ],
    }
}


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["save", "start", "correction"])
async def test_an_action_on_a_version_the_system_changed_shows_why(monkeypatch, action):
    organizer = Organizer(monkeypatch)
    await organizer.draft("v1")
    assert (await organizer.listed())["v1"]["version"] == 1
    await organizer.mismatch("v1")
    before = await organizer.listed()

    if action == "save":
        answer = await organizer.save("v1", 1, patient_number=90)
    elif action == "start":
        answer = await organizer.start("v1", 1)
    else:
        answer = await organizer.correction("v1", 1)

    assert (answer.status_code, answer.json()) == (409, STALE_AFTER_MOVE)
    assert await organizer.listed() == before


@pytest.mark.asyncio
async def test_a_save_over_another_save_is_refused(monkeypatch):
    organizer = Organizer(monkeypatch)
    await organizer.draft("v1")
    assert (await organizer.save("v1", 1, patient_number=90)).status_code == 200

    answer = await organizer.save("v1", 1, patient_number=91)

    assert answer.status_code == 409
    assert answer.json()["error"]["code"] == "visit_action_not_allowed"
    item = (await organizer.listed())["v1"]
    assert (item["patient_number"], item["version"]) == (90, 2)


@pytest.mark.asyncio
async def test_the_version_moves_only_when_the_reasons_do(monkeypatch):
    organizer = Organizer(monkeypatch)
    await organizer.draft("v1")

    async def version() -> int:
        return (await organizer.listed())["v1"]["version"]

    await organizer.visits.clear_attention_reasons(
        "v1", (ReasonClass.CONFIRMED_MISMATCH,)
    )
    assert await version() == 1
    await organizer.mismatch("v1")
    await organizer.mismatch("v1")
    assert await version() == 2
    await organizer.mismatch("v1", room="10")
    assert await version() == 3
    await organizer.visits.clear_attention_reasons(
        "v1", (ReasonClass.CONFIRMED_MISMATCH,)
    )
    assert await version() == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("version", [None, 0, "1", True])
async def test_an_action_without_the_version_seen_is_invalid(monkeypatch, version):
    organizer = Organizer(monkeypatch)
    await organizer.draft("v1")

    answers = [
        await organizer.http.patch(
            "/api/organizer/visits/v1",
            json=organizer.body() | ({} if version is None else {"version": version}),
        ),
        await organizer.http.post(
            "/api/organizer/visits/v1/start",
            json={} if version is None else {"version": version},
        ),
    ]

    assert [answer.json()["error"]["code"] for answer in answers] == [
        "invalid_request",
        "invalid_request",
    ]
