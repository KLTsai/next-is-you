"""What one invocation costs on the Free plan with the reader Worker in the path (#352).

Fixture/mock evidence. The hospital is a scripted source and the binding is a
fake Durable Object namespace over a real `ClinicScheduleReader`, so a call
crosses the same JSON string boundary the deployed binding does.

Two Workers are counted separately, each invocation on its own:

- The main Worker's invocation (`SystemSendGate`) counts its external
  subrequests: its own hospital fetches, its LINE requests, and every call into
  the reader Worker. A call to another Worker is counted as a subrequest, the
  cautious reading of the Workers limits, which state the service binding case
  and leave the Durable Object `script_name` case unstated
  (`research/cloudflare-free-plan-separate-worker-2026-11-25.md`). Its D1
  queries come from `CountingD1`.
- The reader Worker's invocation counts the hospital requests of one
  `read_rpc` call. It has no D1 binding.

The Free plan allows 50 external subrequests and 1,000 D1 queries per
invocation. The limits here are the platform's own, not a tighter budget of this
repository (`test_d1_query_budget.py` holds that one).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta, timezone

import pytest

from counting_d1_support import CountingD1
from next_is_you import hospital_registry
from next_is_you.domain import (
    ClinicSession,
    MatchQuery,
    RosterQuery,
    SupportedDepartment,
)
from next_is_you.line_messaging import LinePushHttpResponse
from next_is_you.persistence import CloudflareD1Store, VisitRepository
from next_is_you.schedule_reader_client import (
    ReaderWorkerReaders,
    ReaderWorkerSchedule,
)
from next_is_you.schedule_reader_worker import ClinicScheduleReader
from next_is_you.send_gate import SystemSendGate
from ntuh_reader_support import (
    CLINIC,
    PAGE,
    SCHEDULE_FIXTURE,
    SCHEDULE_FIRST_VISIT,
    FakeSource,
    FetchedPage,
    preflight_now,
    seed_ntuh,
    seed_ntuh_at,
    taipei,
)
from reader_alarm_support import (
    CAPTURE_NOW,
    FakeClock,
    capture_body,
    capture_match,
    fire_one_alarm,
    stepped,
    streamed,
)
from send_gate_support import LocalContext, LocalDurableStorage

pytestmark = pytest.mark.usefixtures("serve_reader_values")

# The Workers Free plan's limits per invocation (HTTPS-SERVICE.md, #278).
SUBREQUEST_LIMIT = 50
D1_QUERY_LIMIT = 1000

TODAY = preflight_now()
SCHEDULE_CLINIC = "03/合成醫師甲/角膜"


class TooManySubrequests(RuntimeError):
    pass


@dataclass
class Meter:
    """The external subrequests of the invocation in progress."""

    limit: int
    count: int = 0

    def begin(self) -> None:
        self.count = 0

    def hit(self) -> None:
        """Count one subrequest; the platform refuses every one past the limit."""
        if self.count >= self.limit:
            raise TooManySubrequests("Too many subrequests by single Worker invocation")
        self.count += 1


class CountedFetch:
    """A hospital transport that counts each request against one invocation."""

    def __init__(self, inner: FakeSource, meter: Meter) -> None:
        self.inner, self.meter = inner, meter

    async def __call__(self, request):
        self.meter.hit()
        return await self.inner(request)


class CountedLine:
    """LINE's push endpoint and its account lookup, each a subrequest."""

    def __init__(self, meter: Meter) -> None:
        self.meter = meter

    async def post(self, url: str, *, headers: dict[str, str], body: str):
        self.meter.hit()
        return LinePushHttpResponse(status_code=200, request_id="fixture")

    async def basic_id(self, channel_access_token: str) -> str:
        self.meter.hit()
        return "@111aaaaa"


class ReaderBinding:
    """`SCHEDULE_READER`: the main Worker's way into the reader Worker.

    One `read_rpc` is one invocation of the reader Worker. `hospital_requests`
    holds what each one asked the hospital.
    """

    def __init__(self, source: FakeSource, main: Meter) -> None:
        self.main = main
        self.reader = Meter(SUBREQUEST_LIMIT)
        self.hospital_requests: list[int] = []
        self.worker = ClinicScheduleReader(LocalContext(LocalDurableStorage()), {})
        self.worker.fetcher = CountedFetch(source, self.reader)
        # The stepped read (#369): one object per department page, as deployed,
        # each with its own storage and alarm. `alarm_requests` holds what each
        # alarm invocation asked the hospital.
        self.source = source
        self.clock = FakeClock(TODAY)
        self.objects: dict[str, ClinicScheduleReader] = {}
        self.recheck_calls = 0
        self.alarm_requests: list[int] = []

    def getByName(self, name: str) -> _Object:
        return _Object(self, name)

    def object(self, name: str) -> ClinicScheduleReader:
        if name not in self.objects:
            worker = stepped(
                ClinicScheduleReader(LocalContext(LocalDurableStorage()), {}),
                self.clock,
            )
            worker.fetcher = CountedFetch(self.source, self.reader)
            self.objects[name] = worker
        return self.objects[name]

    async def recheck_rpc(self, name: str, request_json: str) -> str:
        self.main.hit()
        self.recheck_calls += 1
        return await self.object(name).recheck_rpc(request_json)

    async def fire_alarms(self) -> None:
        """Run every object's alarm chain, each alarm as its own invocation."""
        for worker in self.objects.values():
            while worker.ctx.storage.alarm is not None:
                self.reader.begin()
                await fire_one_alarm(worker, worker.ctx.storage, self.clock)
                self.alarm_requests.append(self.reader.count)

    async def invoke(self, name: str, method: str, request_json: str) -> str:
        """One call into a department page's object, as one reader invocation."""
        self.main.hit()
        self.reader.begin()
        try:
            return await getattr(self.object(name), method)(request_json)
        finally:
            self.hospital_requests.append(self.reader.count)

    async def read_rpc(self, request_json: str) -> str:
        self.main.hit()
        self.reader.begin()
        try:
            return await self.worker.read_rpc(request_json)
        finally:
            self.hospital_requests.append(self.reader.count)


class _Object:
    """One reader object as the binding hands it out: the RPC methods only."""

    async def answer_rpc(self, request_json: str) -> str:
        return await self.binding.invoke(self.name, "answer_rpc", request_json)

    async def advance_rpc(self, request_json: str) -> str:
        return await self.binding.invoke(self.name, "advance_rpc", request_json)

    def __init__(self, binding: ReaderBinding, name: str) -> None:
        self.binding, self.name = binding, name

    async def read_rpc(self, request_json: str) -> str:
        return await self.binding.read_rpc(request_json)

    async def recheck_rpc(self, request_json: str) -> str:
        return await self.binding.recheck_rpc(self.name, request_json)


class Deployment:
    """The main Worker's gate over a counting database, the binding and LINE."""

    def __init__(self, source: FakeSource) -> None:
        self.main = Meter(SUBREQUEST_LIMIT)
        self.database = CountingD1(D1_QUERY_LIMIT)
        self.binding = ReaderBinding(source, self.main)
        line = CountedLine(self.main)
        self.gate = SystemSendGate(
            LocalContext(LocalDurableStorage()),
            {
                "DB": self.database,
                "NIY_ENVIRONMENT": "staging",
                "NIY_LIVE": "true",
                "LINE_BOT_BASIC_ID": "@111aaaaa",
                "LINE_CHANNEL_ACCESS_TOKEN": "fixture-token",
                "SCHEDULE_READER": self.binding,
            },
        )
        self.gate.ntuh_fetcher = CountedFetch(source, self.main)
        self.gate.line_transport = line
        self.gate.line_bot_info = line

    async def invoke(self, call):
        """Run one main Worker invocation and return its result, its subrequests and queries."""
        self.main.begin()
        with self.database.invocation() as queries:
            result = await call
        return result, self.main.count, queries.queries

    def reader_calls(self) -> int:
        return len(self.binding.hospital_requests)


async def _draft_rows(deployment: Deployment, drafts: int) -> list:
    repository = VisitRepository(CloudflareD1Store(deployment.database))
    return [await repository.get_visit(f"draft-{n}") for n in range(1, drafts + 1)]


async def _rechecked(deployment: Deployment, drafts: int) -> int:
    rows = await _draft_rows(deployment, drafts)
    return len([row for row in rows if row["preflight_last_checked_date"]])


def _schedule_requests(source: FakeSource) -> int:
    return len([r for r in source.requests if "Schedule" in r.url])


# One reader step


def _ask(operation: str):
    roster = RosterQuery("ntuh-main", "OPH", SCHEDULE_FIRST_VISIT)
    match = MatchQuery(
        "ntuh-main", "OPH", SCHEDULE_FIRST_VISIT, ClinicSession.MORNING, SCHEDULE_CLINIC
    )

    async def call(reader, now):
        if operation == "match":
            return await reader.match_clinic(match, now)
        if operation == "roster":
            return await reader.list_clinics(roster, now)
        return await reader.offered_sessions(roster, now)

    return call


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["match", "roster", "sessions"])
@pytest.mark.parametrize(
    "page",
    [
        SCHEDULE_FIXTURE,
        FetchedPage(403, ""),
        FetchedPage(500, ""),
        RuntimeError("connection reset"),
    ],
    ids=["read", "refused", "server error", "transport error"],
)
async def test_a_reader_step_makes_one_request_to_the_hospital(
    operation: str, page
) -> None:
    binding = ReaderBinding(FakeSource(schedule=page), Meter(SUBREQUEST_LIMIT))
    reader = ReaderWorkerReaders(binding).schedule_reader("ntuh-main")

    await _ask(operation)(reader, TODAY)

    assert binding.hospital_requests == [1]


@pytest.mark.asyncio
async def test_a_second_step_within_the_memo_makes_no_request() -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    binding = ReaderBinding(source, Meter(SUBREQUEST_LIMIT))
    reader = ReaderWorkerReaders(binding).schedule_reader("ntuh-main")

    for operation in ("match", "roster", "sessions"):
        await _ask(operation)(reader, TODAY + timedelta(seconds=10))

    assert binding.hospital_requests == [1, 0, 0]
    assert _schedule_requests(source) == 1


# The main Worker's invocations


@pytest.mark.asyncio
async def test_one_picker_load_stays_within_the_free_plan() -> None:
    source = FakeSource(schedule=SCHEDULE_FIXTURE)
    deployment = Deployment(source)

    roster, subrequests, queries = await deployment.invoke(
        deployment.gate.list_clinics(
            "ntuh-main", "OPH", SCHEDULE_FIRST_VISIT.isoformat(), TODAY.isoformat()
        )
    )

    assert roster["available"] and roster["clinics"]
    # The roster and the offered sessions are two calls into the reader Worker,
    # and the second is served from the reader's memo. The first invocation of a
    # new object also asks LINE whose token it holds.
    assert deployment.binding.hospital_requests == [1, 0]
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT


@pytest.mark.asyncio
async def test_a_visit_day_start_stays_within_the_free_plan() -> None:
    """Start asks the reader about today's clinic, then reads the progress itself."""
    source = FakeSource(PAGE)
    deployment = Deployment(source)
    repository = await seed_ntuh(deployment.database, deployment.gate, "d1")
    reads_before = deployment.reader_calls()

    started, subrequests, queries = await deployment.invoke(
        deployment.gate.start_visit("d1", taipei(15, 0).isoformat())
    )

    assert started == {"state": "active"}
    assert (await repository.get_visit("d1"))["state"] == "active"
    assert deployment.reader_calls() == reads_before + 1
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT
    assert max(deployment.binding.hospital_requests) < SUBREQUEST_LIMIT


@pytest.mark.asyncio
async def test_a_start_before_the_visit_day_stays_within_the_free_plan() -> None:
    """Start, each step request and the second Start are their own invocations (#368)."""
    source = _capture_source()
    deployment = Deployment(source)
    deployment.binding.clock.now = CAPTURE_NOW
    await _drafts(deployment, ["OPH"], 1)

    def start(schedule_read: str = ""):
        return deployment.gate.start_visit(
            "draft-1", CAPTURE_NOW.isoformat(), schedule_read
        )

    repository = VisitRepository(CloudflareD1Store(deployment.database))
    await repository.add_recipient("draft-1", await _recipient(deployment), TODAY)
    waiting, subrequests, queries = await deployment.invoke(start())

    assert "schedule_read" in waiting
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT

    reader = ReaderWorkerSchedule(deployment.binding)
    for _ in range(100):
        step, subrequests, queries = await deployment.invoke(
            reader.advance("ntuh-main", "OPH", deployment.gate.may_read_hospital)
        )
        assert subrequests < SUBREQUEST_LIMIT
        assert queries == 0
        if step == "done":
            break

    started, subrequests, queries = await deployment.invoke(start("done"))

    assert started == {"state": "active"}
    assert _schedule_requests(source) == 1
    assert max(deployment.binding.hospital_requests) == 1
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT


async def _recipient(deployment: Deployment) -> str:
    """A consenting recipient, as `seed_ntuh` makes one, on another visit."""
    await seed_ntuh(deployment.database, deployment.gate, "seed")
    return "r1"


async def _drafts(
    deployment: Deployment, departments: list[str], per_department: int
) -> int:
    """`per_department` drafts in each department, all on the capture's schedule."""
    listed = capture_match("oph")
    repository = VisitRepository(CloudflareD1Store(deployment.database))
    count = 0
    for department in departments:
        for _ in range(per_department):
            count += 1
            await repository.create_draft(
                visit_id=f"draft-{count}",
                hospital="ntuh-main",
                visit_day=listed.visit_date,
                department_code=department,
                clinic_code=listed.clinic_code,
                clinic_session=listed.session.value,
                patient_number=count,
                now=TODAY,
            )
    return count


@pytest.fixture
def three_departments(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Registers two more departments, as #180 will, so a sweep spans three."""
    entry = hospital_registry.HOSPITAL_REGISTRY["ntuh-main"]
    more = (SupportedDepartment("MED", "內科"), SupportedDepartment("ORTH", "骨科"))
    monkeypatch.setitem(
        hospital_registry.HOSPITAL_REGISTRY,
        "ntuh-main",
        replace(entry, departments=entry.departments + more),
    )
    return ["OPH", "MED", "ORTH"]


def _capture_source() -> FakeSource:
    return FakeSource(schedule=streamed(capture_body("oph")))


@pytest.mark.asyncio
@pytest.mark.parametrize("per_department", [1, 5, 16])
async def test_a_tick_with_the_daily_recheck_stays_within_the_free_plan(
    three_departments: list[str], per_department: int
) -> None:
    source = _capture_source()
    deployment = Deployment(source)
    drafts = await _drafts(deployment, three_departments, per_department)
    now = TODAY.astimezone(timezone.utc)

    # The first tick starts one read per department and awaits no hospital fetch.
    first, subrequests, queries = await deployment.invoke(
        deployment.gate.scheduled_tick(now.isoformat())
    )

    assert first["held"] is False
    assert await _rechecked(deployment, drafts) == 0
    assert deployment.binding.recheck_calls == drafts
    assert _schedule_requests(source) == 0
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT

    # The alarms step each department's read; none asks the hospital twice.
    await deployment.binding.fire_alarms()

    assert _schedule_requests(source) == len(three_departments)
    assert max(deployment.binding.alarm_requests) <= 1

    # The next tick matches every draft from the stored reads.
    _, subrequests, queries = await deployment.invoke(
        deployment.gate.scheduled_tick((now + timedelta(minutes=1)).isoformat())
    )

    assert await _rechecked(deployment, drafts) == drafts
    assert _schedule_requests(source) == len(three_departments)
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT


@pytest.mark.asyncio
async def test_a_recheck_past_the_subrequest_limit_is_finished_by_a_later_tick(
    three_departments: list[str],
) -> None:
    """Each draft costs the main Worker one call into the reader Worker.

    The calls fill the 50 subrequests of one tick at 50 drafts. The drafts left
    over stay unchecked, are asked again by a later tick, and none is flagged for
    the failed call.
    """
    deployment = Deployment(_capture_source())
    drafts = await _drafts(deployment, three_departments, 17)
    now = TODAY.astimezone(timezone.utc)

    _, first, _ = await deployment.invoke(
        deployment.gate.scheduled_tick(now.isoformat())
    )
    await deployment.binding.fire_alarms()
    _, second, _ = await deployment.invoke(
        deployment.gate.scheduled_tick((now + timedelta(minutes=1)).isoformat())
    )
    done_second = await _rechecked(deployment, drafts)
    _, third, _ = await deployment.invoke(
        deployment.gate.scheduled_tick((now + timedelta(minutes=2)).isoformat())
    )

    assert first == second == SUBREQUEST_LIMIT
    assert done_second == SUBREQUEST_LIMIT < drafts
    assert third < SUBREQUEST_LIMIT
    assert await _rechecked(deployment, drafts) == drafts
    rows = await _draft_rows(deployment, drafts)
    assert not [r for r in rows if r["latest_source_read_status"] == "scope_mismatch"]


@pytest.mark.asyncio
async def test_a_tick_with_a_running_visit_and_the_recheck_stays_within_the_free_plan(
    three_departments: list[str],
) -> None:
    """The tick reads the running visit's progress itself, and rechecks the drafts."""
    source = FakeSource(PAGE, schedule=streamed(capture_body("oph")))
    deployment = Deployment(source)
    drafts = await _drafts(deployment, three_departments, 5)
    # The visit day is the simulated today, in the afternoon session.
    repository = await seed_ntuh_at(
        deployment.database, deployment.gate, "run", TODAY.date(), clinic_code=CLINIC
    )
    assert await repository.lifecycle.start("run", taipei(14, 59))
    tick = TODAY.replace(hour=14, minute=30).astimezone(timezone.utc)

    first, _, _ = await deployment.invoke(
        deployment.gate.scheduled_tick(tick.isoformat())
    )
    await deployment.binding.fire_alarms()
    result, subrequests, queries = await deployment.invoke(
        deployment.gate.scheduled_tick((tick + timedelta(minutes=5)).isoformat())
    )

    assert first["visits_evaluated"] == 1
    assert result["held"] is False and result["visits_evaluated"] == 1
    assert await _rechecked(deployment, drafts) == drafts
    # Beyond the calls into the reader Worker, the tick fetched the running
    # visit's progress and asked LINE about its account.
    assert subrequests > drafts
    assert subrequests < SUBREQUEST_LIMIT
    assert queries < D1_QUERY_LIMIT
