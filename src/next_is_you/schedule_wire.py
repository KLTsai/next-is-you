"""The words the main Worker and the reader Worker say to each other (ADR 0008).

The binding carries one JSON string each way, as the send gate's other RPC does,
so nothing but a string crosses the Worker boundary. A request names one
operation of `ScheduleReader` and its query; an answer is the operation's result,
or `{"refused": true}` for a schedule page the source refused or redirected, so
the main Worker, which owns the reading stop, can tell a refusal from a read
that merely failed.

The two Workers deploy apart and can run different versions for a while, so
this format only grows: a field is added with a default and never renamed,
retyped or dropped. The one deliberate break is the removal of `read_rpc`, the
call that read a whole schedule page in one invocation (#371, ADR 0008). A
reader that gets an operation or a field it does not know answers
`{"unsupported": true}` and the client reads that as no observation. A client
cannot decode a match kind it does not know, so a kind that narrows an older one
crosses as the older `kind` plus new fields: `moved` is `not_scheduled` with
`moved_room` and `moved_session` (#392).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from next_is_you.domain import (
    ClinicMatch,
    ClinicOption,
    ClinicRoster,
    ClinicSession,
    MatchKind,
    MatchQuery,
    MovedTo,
    Redirect,
    RosterQuery,
    ScheduleReader,
    SourceRefused,
)
from next_is_you.storage import TAIPEI

LIST_CLINICS = "list_clinics"
OFFERED_SESSIONS = "offered_sessions"
MATCH_CLINIC = "match_clinic"
# The visit-day check's match (#484): its own operation, so a reader that does
# not know it never answers it as `match_clinic`, from the light table.
MATCH_TODAY = "match_today"
_MATCHES = (MATCH_CLINIC, MATCH_TODAY)
OPERATIONS = frozenset((LIST_CLINICS, OFFERED_SESSIONS, *_MATCHES))

REFUSED = {"refused": True}
UNSUPPORTED = {"unsupported": True}
# The answer to a call from a stored read when the object holds no complete read.
NO_READ = {"no_read": True}

# What one page-driven step of a read came to (`advance_rpc`, #368).
READING = "reading"
WAITING = "waiting"
DONE = "done"
NEEDS_FETCH = "needs_fetch"
# Start accepts a read fetched at most this long ago (#188 decision 6).
START_FRESHNESS = timedelta(seconds=60)
# The clinic picker accepts a complete read of the same Taipei day at most this
# old without a new read (#371), and `advance_rpc` applies the same bound. When
# the read its page drove does not come, it asks `answer_rpc` for a complete read
# of any age (#344).
PICKER_FRESHNESS = timedelta(hours=4)
# `for` in a read target and in a step request: whose freshness the read follows.
FOR_PICKER = "picker"
# `for` of the captain's pre-live read (#427), which the main Worker alone tells
# apart; the reader gets `pre_live` in the step request.
FOR_PRE_LIVE = "pre_live"
# What a pre-live read came to, as `end_pre_live_rpc` answers it.
PRE_LIVE_COMPLETE = "complete"
PRE_LIVE_REFUSED = "refused"
PRE_LIVE_FAILED = "failed"
PRE_LIVE_UNFINISHED = "unfinished"
# Start's waiting page takes over a stored page only this soon after its fetch,
# so the page's own 30 s can finish it inside Start's 60 s. The picker takes one
# over within its own window (`picker_oldest`).
START_TAKES_OVER_WITHIN = timedelta(seconds=30)


def picker_oldest(now: datetime) -> datetime:
    """The oldest complete read the picker reuses: 4 hours, and never a past Taipei day."""
    midnight = now.astimezone(TAIPEI).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(now - PICKER_FRESHNESS, midnight)


@dataclass(frozen=True, slots=True)
class PickerRead:
    """The picker's roster and offered sessions, with when the stored read behind the roster was made.

    `fetched_at` is `None` for a roster that came from no stored read, such as
    the visit day's live light table.
    """

    roster: ClinicRoster | SourceRefused
    sessions: frozenset[ClinicSession] | SourceRefused | None
    fetched_at: datetime | None


async def run_operation(
    reader: ScheduleReader,
    operation: str,
    query: RosterQuery | MatchQuery,
    now: datetime,
) -> Any:
    """One `ScheduleReader` operation, by its wire name."""
    if operation == MATCH_CLINIC:
        assert isinstance(query, MatchQuery)
        return await reader.match_clinic(query, now)
    if operation == MATCH_TODAY:
        assert isinstance(query, MatchQuery)
        return await reader.match_today(query, now)
    assert isinstance(query, RosterQuery)
    if operation == OFFERED_SESSIONS:
        return await reader.offered_sessions(query, now)
    return await reader.list_clinics(query, now)


def encode_timed(fetched_at: datetime, answer: str, read_at: datetime | None) -> str:
    """An answer (`encode_answer`) with the time its freshness is judged by.

    `read_at` is the fetch time of the complete read the answer came from, and
    is left out for an answer from no stored read: then `fetched_at` is the
    failed read's or the request's time.
    """
    return json.dumps(
        {"fetched_at": fetched_at.isoformat(), "answer": json.loads(answer)}
        | ({} if read_at is None else {"read_at": read_at.isoformat()}),
        separators=(",", ":"),
    )


def stored_read_at(text: str) -> datetime | None:
    """When the complete read behind a timed answer was fetched, if one was used."""
    read_at = json.loads(text).get("read_at")
    return datetime.fromisoformat(read_at) if read_at else None


def decode_timed(text: str) -> tuple[datetime, str] | None:
    """The fetch time and the answer's own text, or `None` when there is no read."""
    body = json.loads(text)
    if body.get("no_read"):
        return None
    return datetime.fromisoformat(body["fetched_at"]), json.dumps(body["answer"])


def encode_request(
    operation: str,
    query: RosterQuery | MatchQuery,
    now: datetime,
    *,
    after_read: bool = False,
    fetched_since: datetime | None = None,
    started_at: datetime | None = None,
) -> str:
    body: dict[str, Any] = {
        "operation": operation,
        "hospital": query.hospital,
        "department_code": query.department_code,
        "visit_date": query.visit_date.isoformat(),
        "now": now.isoformat(),
    }
    if isinstance(query, MatchQuery):
        body["session"] = query.session.value
        body["clinic_code"] = query.clinic_code
    if after_read:
        body["after_read"] = True
    if fetched_since is not None:
        body["fetched_since"] = fetched_since.isoformat()
    if started_at is not None:
        body["started_at"] = started_at.isoformat()
    return json.dumps(body, separators=(",", ":"))


def decode_request(text: str) -> tuple[str, RosterQuery | MatchQuery, datetime]:
    body = json.loads(text)
    operation = str(body["operation"])
    if operation not in OPERATIONS:
        raise ValueError(f"unknown operation {operation!r}")
    visit_date = date.fromisoformat(str(body["visit_date"]))
    now = datetime.fromisoformat(str(body["now"]))
    if operation in _MATCHES:
        query: RosterQuery | MatchQuery = MatchQuery(
            hospital=str(body["hospital"]),
            department_code=str(body["department_code"]),
            visit_date=visit_date,
            session=ClinicSession(str(body["session"])),
            clinic_code=str(body["clinic_code"]),
        )
    else:
        query = RosterQuery(
            hospital=str(body["hospital"]),
            department_code=str(body["department_code"]),
            visit_date=visit_date,
        )
    return operation, query, now


def is_after_read(text: str) -> bool:
    """Whether the caller has just driven a read and wants to hear that it failed."""
    return json.loads(text).get("after_read") is True


def fetched_since(text: str) -> datetime | None:
    """The oldest fetch the caller accepts; an older read is no read to it."""
    return _datetime(json.loads(text).get("fetched_since"))


def started_at(text: str) -> datetime | None:
    """When the visit asking was last started (#484)."""
    return _datetime(json.loads(text).get("started_at"))


def encode_refusal(refused: SourceRefused) -> dict[str, Any]:
    """A refusal as the wire says it; a reader that predates redirects sends none."""
    redirect = refused.redirect
    if redirect is None:
        return dict(REFUSED)
    return REFUSED | {
        "redirect": [redirect.status, redirect.same_host, redirect.same_path]
    }


def decode_refusal(body: dict[str, Any]) -> SourceRefused:
    redirect = body.get("redirect")
    return SourceRefused(None if redirect is None else Redirect(*redirect))


def encode_answer(
    result: ClinicRoster
    | ClinicMatch
    | frozenset[ClinicSession]
    | SourceRefused
    | None,
) -> str:
    if isinstance(result, SourceRefused):
        return json.dumps(encode_refusal(result))
    if isinstance(result, ClinicRoster):
        body: dict[str, Any] = {
            "available": result.available,
            "reason": result.reason,
            "clinics": [
                {
                    "session": c.session.value,
                    "room": c.room,
                    "doctor": c.doctor,
                    "clinic_type": c.clinic_type,
                    "clinic_code": c.clinic_code,
                    "label": c.label,
                    "details": [list(pair) for pair in c.details],
                }
                for c in result.clinics
            ],
            "schedule_end": _iso(result.schedule_end),
            "release_time": _iso(result.release_time),
            "incomplete": result.incomplete,
        }
    elif isinstance(result, ClinicMatch):
        moved = result.kind is MatchKind.MOVED
        to = result.moved_to
        body = {
            "kind": (MatchKind.NOT_SCHEDULED if moved else result.kind).value,
            "clinic_code": result.clinic_code,
            "reason": result.reason,
            "schedule_end": _iso(result.schedule_end),
            "release_time": _iso(result.release_time),
            "substitute_doctor": result.substitute_doctor,
            "moved_room": "" if to is None else to.room,
            "moved_session": None if to is None else to.session.value,
        }
    elif result is None:
        body = {"sessions": None}
    else:
        body = {"sessions": sorted(s.value for s in result)}
    return json.dumps(body, separators=(",", ":"))


def decode_roster(text: str) -> ClinicRoster | SourceRefused:
    body = json.loads(text)
    if body.get("refused"):
        return decode_refusal(body)
    return ClinicRoster(
        available=bool(body["available"]),
        clinics=tuple(
            ClinicOption(
                session=ClinicSession(c["session"]),
                room=c["room"],
                doctor=c["doctor"],
                clinic_type=c["clinic_type"],
                clinic_code=c["clinic_code"],
                label=c.get("label", ""),
                details=tuple((str(k), str(v)) for k, v in c.get("details", ())),
            )
            for c in body["clinics"]
        ),
        reason=str(body["reason"]),
        schedule_end=_date(body.get("schedule_end")),
        release_time=_datetime(body.get("release_time")),
        incomplete=bool(body.get("incomplete", False)),
    )


def decode_match(text: str) -> ClinicMatch | SourceRefused:
    body = json.loads(text)
    if body.get("refused"):
        return decode_refusal(body)
    session = body.get("moved_session")
    return ClinicMatch(
        kind=MatchKind(body["kind"]) if session is None else MatchKind.MOVED,
        clinic_code=str(body.get("clinic_code", "")),
        reason=str(body.get("reason", "")),
        schedule_end=_date(body.get("schedule_end")),
        release_time=_datetime(body.get("release_time")),
        substitute_doctor=bool(body.get("substitute_doctor", False)),
        moved_to=None
        if session is None
        else MovedTo(str(body.get("moved_room", "")), ClinicSession(session)),
    )


def decode_sessions(text: str) -> frozenset[ClinicSession] | SourceRefused | None:
    body = json.loads(text)
    if body.get("refused"):
        return decode_refusal(body)
    sessions = body.get("sessions")
    if sessions is None:
        return None
    return frozenset(ClinicSession(s) for s in sessions)


def is_unsupported(text: str) -> bool:
    return bool(json.loads(text).get("unsupported"))


def _iso(value: date | datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _date(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def _datetime(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)
