"""The resettable environment: the real Worker app and send gate on SQLite, in Python.

The product itself answers `/__niy006_test/*`, as it does on the local service. This
adds `POST /__bdd/<operation>` for the setup that needs an environment of its own:

- `reset` swaps in an app with an empty database. With `now` the service stays at that
  time, and with `family` the recipient list holds exactly these family members.
- `organizer-record` signs the local organizer in as a LINE friend, which puts them on
  the recipient list.
- `captain` makes an organizer the captain: the local one, or another one by name.
- `removed-organizer` puts the same organizer on the recipient list and off it again.
- `former-organizer` leaves another account on the list that signed in as an
  organizer once and is no longer on the organizer list.
- `make-organizer` puts a family member's LINE account on the organizer list.
- `organizer-not-friend` records that the local organizer stopped being a friend.
- `running-visit` starts one visit for the given recipients.
- `visits` stores visits in the states asked for, as their cards show them. A row
  may name its own department, clinic, session and date.
- `visit-read`, `visit-messages` and `visit-department` change what one of them shows.
- `stop-elsewhere` leaves a running visit stopping, as another organizer's Stop does.
- `finish-stop` ends a visit that is stopping, as the service does once LINE answered.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from typing import Any

import uvicorn

from browser_journey_support import Journey
from local_worker import loopback_listener
from next_is_you.persistence import VisitRepository
from next_is_you.recipient_lifecycle import FriendshipCheck, may_receive
from next_is_you.storage import TAIPEI
from send_gate_support import accept_database_edits

# The account the local synthetic login signs in as.
ORGANIZER = "niy006-synthetic-organizer"
PREFIX = "/__bdd/"
# How long an ended visit is kept.
ENDED_KEPT_FOR = timedelta(hours=48)


def empty_journey(now: datetime) -> Journey:
    journey = Journey()
    journey.now = now
    # A Journey reads the real hospital page unless told not to.
    journey.gate.env.pop("NTUH_READER_ENABLED", None)
    return journey


class ResettableApp:
    def __init__(self) -> None:
        self.start(empty_journey(datetime.now(TAIPEI)))

    def start(self, journey: Journey) -> None:
        self.journey = journey
        self.app = journey.app()

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(PREFIX):
            await self.app(scope, receive, send)
            return
        operation = {
            "reset": self.reset,
            "organizer-record": self.organizer_record,
            "captain": self.captain,
            "removed-organizer": self.removed_organizer,
            "former-organizer": self.former_organizer,
            "make-organizer": self.make_organizer,
            "organizer-not-friend": self.organizer_not_friend,
            "running-visit": self.running_visit,
            "visits": self.visits,
            "visit-read": self.visit_read,
            "visit-messages": self.visit_messages,
            "visit-department": self.visit_department,
            "stop-elsewhere": self.stop_elsewhere,
            "finish-stop": self.finish_stop,
        }[scope["path"].removeprefix(PREFIX)]
        body, more = b"", True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        answer = await operation(json.loads(body))
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": json.dumps(answer).encode()})

    async def reset(self, wanted: dict[str, Any]) -> dict[str, Any]:
        now = wanted.get("now")
        self.start(
            empty_journey(datetime.fromisoformat(now) if now else datetime.now(TAIPEI))
        )
        return await self.replace_family(wanted["family"]) if "family" in wanted else {}

    def reachable(self) -> list[dict[str, Any]]:
        rows = self.journey.database.connection.execute(
            f"""SELECT id, line_subject, display_name FROM recipients
            WHERE {may_receive()}"""
        ).fetchall()
        return [dict(row) for row in rows]

    async def replace_family(self, labels: list[str]) -> dict[str, Any]:
        connection = self.journey.database.connection
        # A Journey starts with one family member of its own.
        connection.execute("DELETE FROM recipients")
        now = self.journey.now.astimezone(timezone.utc).isoformat()
        now = now.replace("+00:00", "Z")
        ids = {label: f"family-{number}" for number, label in enumerate(labels, 1)}
        for number, label in enumerate(labels, 1):
            connection.execute(
                """INSERT INTO recipients (
                    id, line_subject, display_name, consented_at,
                    friendship_checked_at, active, created_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?)""",
                (ids[label], f"U{number:032d}", label, now, now, now),
            )
        await accept_database_edits(self.journey.gate)
        stored = {row["id"]: row["display_name"] for row in self.reachable()}
        return {"ids": ids, "stored": stored}

    async def organizer_record(self, _wanted: dict[str, Any]) -> dict[str, str]:
        return {"id": await self.sign_in_as_friend(ORGANIZER)}

    async def sign_in_as_friend(self, subject: str) -> str:
        await self.journey.gate.organizer_signed_in(
            subject, self.journey.now.isoformat(), FriendshipCheck.FRIEND
        )
        (own,) = [r for r in self.reachable() if r["line_subject"] == subject]
        return own["id"]

    def allow_organizer(self, name: str | None) -> str:
        """The local organizer without a name, or another organizer."""
        subject = f"bdd-organizer-{name}" if name else ORGANIZER
        state = self.journey.web.state
        settings = state.line_login_settings
        state.line_login_settings = replace(
            settings, organizer_subjects=settings.organizer_subjects | {subject}
        )
        return subject

    async def captain(self, wanted: dict[str, Any]) -> dict[str, bool]:
        subject = self.allow_organizer(wanted["name"])
        state = self.journey.web.state
        state.line_login_settings = replace(
            state.line_login_settings, captain_subject=subject
        )
        return {"configured": state.line_login_settings.captain_subject == subject}

    async def removed_organizer(self, wanted: dict[str, Any]) -> dict[str, str]:
        """Off the list with the record an earlier removal left: the service
        no longer removes an organizer."""
        subject = self.allow_organizer(wanted["name"])
        recipient_id = await self.sign_in_as_friend(subject)
        connection = self.journey.database.connection
        connection.execute("DELETE FROM recipients WHERE id = ?", (recipient_id,))
        connection.execute(
            "INSERT INTO withdrawn_organizers (line_subject) VALUES (?)", (subject,)
        )
        await accept_database_edits(self.journey.gate)
        return {"id": recipient_id}

    def set_organizers(self, subject: str, *, allowed: bool) -> None:
        state = self.journey.web.state
        settings = state.line_login_settings
        subjects = settings.organizer_subjects
        state.line_login_settings = replace(
            settings,
            organizer_subjects=subjects | {subject}
            if allowed
            else subjects - {subject},
        )

    async def former_organizer(self, wanted: dict[str, Any]) -> dict[str, str]:
        subject = self.allow_organizer(wanted["name"])
        recipient_id = await self.sign_in_as_friend(subject)
        self.set_organizers(subject, allowed=False)
        return {"id": recipient_id}

    async def make_organizer(self, wanted: dict[str, Any]) -> dict[str, Any]:
        row = self.journey.database.connection.execute(
            "SELECT line_subject FROM recipients WHERE id = ?", (wanted["id"],)
        ).fetchone()
        self.set_organizers(row["line_subject"], allowed=True)
        return {}

    async def organizer_not_friend(self, _wanted: dict[str, Any]) -> dict[str, Any]:
        await self.journey.gate.organizer_signed_in(
            ORGANIZER, self.journey.now.isoformat(), FriendshipCheck.NOT_FRIEND
        )
        return {}

    async def running_visit(self, wanted: dict[str, Any]) -> dict[str, str]:
        journey, visit_id = self.journey, "running-visit"
        visits = VisitRepository(journey.database)
        # What `dsl.md` calls 醫院與門診.
        await visits.create_draft(
            visit_id=visit_id,
            hospital="ntuh-main",
            visit_day=date(2026, 9, 27),
            department_code="MED",
            clinic_code="MED-A",
            clinic_session="afternoon",
            patient_number=85,
            now=journey.now,
        )
        for recipient_id in wanted["recipient_ids"]:
            assert await visits.add_recipient(visit_id, recipient_id, journey.now)
        await accept_database_edits(journey.gate)
        assert await journey.gate.set_test_observation(1)
        assert await visits.lifecycle.start(visit_id, journey.now)
        await accept_database_edits(journey.gate)
        return {"id": visit_id}

    def change_visit(self, visit_id: str, **columns: Any) -> None:
        names = ", ".join(f"{name} = ?" for name in columns)
        changed = self.journey.database.connection.execute(
            f"UPDATE visits SET {names} WHERE id = ?", (*columns.values(), visit_id)
        )
        assert changed.rowcount == 1, visit_id

    def end_visit(self, visit_id: str, reason: str) -> None:
        self.change_visit(
            visit_id,
            state="ended",
            end_reason=reason,
            ended_at=self.journey.now.isoformat(),
            delete_after=(self.journey.now + ENDED_KEPT_FOR).isoformat(),
        )

    async def accept_edits(self) -> None:
        # Accepting them would end an interruption that a step has set up.
        if not await self.journey.gate.send_interruption_rpc():
            await accept_database_edits(self.journey.gate)

    async def visits(self, wanted: dict[str, Any]) -> dict[str, Any]:
        """Cards only: the states are stored as such, and nothing was started."""
        journey, ids = self.journey, {}
        visits = VisitRepository(journey.database)
        for row in wanted["visits"]:
            visit_id = ids[row["number"]] = f"visit-{row['number']}"
            # What `dsl.md` calls 追蹤的預設內容.
            await visits.create_draft(
                visit_id=visit_id,
                hospital="ntuh-main",
                visit_day=date.fromisoformat(row.get("date", "2026-09-27")),
                department_code=row.get("department", "OPH"),
                clinic_code=row.get("clinic", "03/合成醫師甲/角膜"),
                clinic_session=row.get("session", "morning"),
                patient_number=row["number"],
                now=journey.now,
            )
            for recipient_id in row["recipient_ids"]:
                assert await visits.add_recipient(visit_id, recipient_id, journey.now)
            if row["state"] == "ended":
                self.end_visit(visit_id, row["end_reason"])
            elif row["state"] != "draft":
                self.change_visit(visit_id, state=row["state"])
        await self.accept_edits()
        return {"ids": ids}

    async def visit_read(self, wanted: dict[str, Any]) -> dict[str, Any]:
        """What the last read of a visit's clinic left on it."""
        self.change_visit(wanted["id"], **wanted["columns"])
        await self.accept_edits()
        return {}

    async def visit_messages(self, wanted: dict[str, Any]) -> dict[str, Any]:
        connection = self.journey.database.connection
        for kind, outcome in wanted["outcomes"].items():
            connection.execute(
                """INSERT INTO outbound_events (
                    id, visit_id, recipient_id, event_kind, retry_key,
                    payload_json, outcome, attempt_count, created_at
                ) SELECT ?, visit_id, recipient_id, ?, ?, '{}', ?, 1, ?
                FROM visit_recipients WHERE visit_id = ?""",
                (kind, kind, kind, outcome, self.journey.now.isoformat(), wanted["id"]),
            )
        await self.accept_edits()
        return {}

    async def visit_department(self, wanted: dict[str, Any]) -> dict[str, Any]:
        self.change_visit(wanted["id"], department_code=wanted["code"])
        await self.accept_edits()
        return {}

    async def stop_elsewhere(self, wanted: dict[str, Any]) -> dict[str, Any]:
        self.change_visit(wanted["id"], state="stopping")
        await self.accept_edits()
        return {}

    async def finish_stop(self, wanted: dict[str, Any]) -> dict[str, Any]:
        self.end_visit(wanted["id"], "organizer_stopped")
        await self.accept_edits()
        return {}


if __name__ == "__main__":
    with loopback_listener() as (listener, origin):
        print(f"Serving on {origin}", flush=True)
        uvicorn.Server(
            uvicorn.Config(ResettableApp(), log_level="error", lifespan="off")
        ).run(sockets=[listener])
