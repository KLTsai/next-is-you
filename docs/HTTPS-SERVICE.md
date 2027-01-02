# Private HTTPS service: provisioning and operation (Issue #18)

> **This document provisions and operates an environment. It is not the
> deployment procedure for a change.** Ongoing deployment is owned by
> [docs/CI-CD.md](CI-CD.md): a commit reaches staging automatically after
> a green push to `main` (the `Deploy staging` job in
> `.github/workflows/ci.yml`, GitHub environment `staging`) and production
> through **Promote** (`.github/workflows/promote.yml`, GitHub environment
> `prod`), using the committed `wrangler.staging.jsonc` and
> `wrangler.production.jsonc`. Both environments accept deployments from branch
> `main` only. [docs/SECRETS.md](SECRETS.md) lists what each one holds.
>
> Do not hand-deploy production from a local `.wrangler.production.jsonc`. That
> file declares `LINE_LOGIN_REDIRECT_URI`, which commit `6a4af1c` deliberately
> removed from the committed config so the deployed value is preserved through
> `--keep-vars` instead. A hand deployment would overwrite the live value, and
> the account's `workers.dev` subdomain has since changed, so any older local
> copy carries a dead URL.

Sections are grouped by what they are for, because they are not all the same
kind of text:

| Section | Kind |
| --- | --- |
| [Scope and authorization](#scope-and-authorization), [Free plan and origin decision](#free-plan-and-origin-decision) | Decisions this environment rests on |
| [Local proof](#local-proof-before-any-remote-action), [Provisioning](#provisioning-a-fresh-environment), [Acceptance checks](#acceptance-checks) | Instructions, to follow in order |
| [Stop, failure recovery and rollback](#stop-failure-recovery-and-rollback) | Operational procedure for a running environment |
| [Recorded evidence](#recorded-evidence-for-the-owners-production-environment) | A dated log of one environment. Not an instruction |

## Scope and authorization

[Issue #18](https://github.com/KLTsai/next-is-you/issues/18) owns this work.
Repository preparation covers an isolated native Wrangler production template,
fail-closed authentication and synthetic controls, a production that sends nothing, and
local executable regression evidence. Observable checks are same-origin assets
and API, rejected synthetic requests, restricted organizer access, a production
hospital-reader hold that cannot Start, and a send interruption that survives a
local Worker restart. The [NTUH reader guide](NTUH-READER.md) owns reader scope
and rehearsal behavior. Existing retry identity, deduplication, Stop ordering,
consent, cutoff, and recovery tests remain the behavior seams.

Dependencies are the owner's Cloudflare Free account/resource authorization,
agreed fixed HTTPS origin and privacy interpretation, private LINE configuration
and organizer subject, then separately authorized deployment/manual acceptance.
The held bootstrap was deployed as recorded in
[Recorded evidence](#recorded-evidence-for-the-owners-production-environment);
see the [README status](../README.md#status) for the current user-facing state.
Deployment does not authorize live reads or reminder sends, and publication of
repository changes does not authorize a new deployment.

Non-goals: enabling sends, enabling the hospital reader in production before
the Issue #22 pilot, LINE or handset acceptance, paid resources, domain purchase,
another service/database, a storage rewrite, or a deployment automation layer.
The [NTUH reader guide](NTUH-READER.md) owns reader scope and behavior.

## Free plan and origin decision

Zero added spend is required. As checked against official documentation on
2026-10-03, the required resource types exist on Workers Free:

| Resource | Free limits relevant to this bootstrap |
| --- | --- |
| Worker | 100,000 requests/day; 10 ms CPU per HTTP request and Cron invocation; 128 MB memory; 64 MiB bundle; five Cron triggers per account |
| D1 | 5 million rows read/day; 100,000 rows written/day; 5 GB account storage; 500 MB per database |
| Per invocation | 1,000 D1 queries (measured on a Free account, [#278](https://github.com/KLTsai/next-is-you/issues/278); each Durable Object invocation has its own, and `db.batch()` counts as one; source: [`research/d1-free-plan-query-limit-2026-11-28.md`](../research/d1-free-plan-query-limit-2026-11-28.md)); 50 external subrequests (NTUH and LINE fetches; source: Workers limits); 10 ms CPU (source: Workers limits) |
| SQLite DO | 100,000 requests/day; 13,000 GB-s duration/day; 5 million rows read/day; 100,000 rows written/day; 5 GB account storage |

Sources: [Workers limits](https://developers.cloudflare.com/workers/platform/limits/),
[D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/),
[D1 limits](https://developers.cloudflare.com/d1/platform/limits/), and
[DO pricing](https://developers.cloudflare.com/durable-objects/platform/pricing/).
D1 and DO operations fail when their Free quotas are exhausted; these are
availability limits, not permission to upgrade. Account quotas include other
applications. The Cron runs every 5 minutes (288 invocations/day) and only restores
a missing alarm on the named gate ([ADR 0005](adr/0005-scheduler-tick-runs-from-a-durable-object-alarm.md)).
The alarm runs the tick: every minute while a visit is running, an ended one still owes
its final message ([end reasons](END-REASONS.md)) or a draft still owes its
doctor-moved message ([reading rules](NTUH-READER.md#reading-rules)), every 5 minutes otherwise. While production is not live, a tick returns before hospital access or LINE sends,
but data cleanup still runs on every tick (Issue #117), so each one reads
and may write D1. The [daily budget](#daily-budget-issue-192) below adds these up.
Do not store patient data in this bootstrap. Full live workload/retention measurement belongs to acceptance criterion 6 of #22.

The Free plan is the proposed plan for this held bootstrap, not proven sufficient for
this Python/FastAPI app's deployed CPU, startup, memory, or workload. Check those
metrics after authorized deployment; a quota/startup failure is a stop condition,
not an invitation to enable Paid. The local dry run proves compilation only.
The 2026-10-03 native dry run with pywrangler 1.17.4 / Wrangler 4.147.0 reported
9,329.18 KiB total upload (2,305.70 KiB gzip), 1,018 modules and four asset files.
No startup latency, memory, quota usage or provider measurements are available;
deployed CPU is in the two sections below. Local wall-clock test timing is not a Free-plan CPU measurement.

### Daily budget (Issue #192)

Staging and Production can share one Cloudflare account, and the Free quotas
belong to the account. This table adds up one day with **both environments
running one visit each**, one organizer page left open on a visit stuck in
`stopping` in each (the worst case for polling), the Cron, and the alarm.
Worker requests and Durable Object requests reset at 00:00 UTC. After a limit,
Cloudflare answers Workers with Error 1027, and the pages do not say whether
Cron Triggers and alarms still run, so the budget keeps every limit under 50%.

| What | Worker requests | DO requests | DO GB-s | D1 rows read | D1 rows written |
| --- | --- | --- | --- | --- | --- |
| One running visit: the alarm, every minute (1,440) | 0 | 1,440 | about 360 | about 430,000 | about 4,300 |
| The Cron, every 5 minutes (288), calling `ensure_alarm` | 288 | 288 | about 4 | about 14,000 | 0 |
| One open page stuck in `stopping`: at most 1,500 polls | 1,500 | 1,500 | about 19 | about 300,000 | 0 |
| One page opening (the page, its files, four API reads) | about 10 | about 2 | 0 | about 1,000 | 0 |
| The organizer's own actions (estimate: 20 a day, five requests each) | 100 | 20 | 0 | about 10,000 | about 60 |
| Family pages, LINE login and webhooks (estimate) | 100 | 20 | 0 | about 1,000 | about 20 |
| Clinic schedule reads and calls into the reader Worker ([estimate below](#clinic-schedule-read-budget-issue-372): two department pages, 10 reads each, 10 drafts, 10 picker loads) | about 690 | about 940 | about 55 | 0 | 0 |
| **One environment** | **about 2,700** | **about 4,200** | **about 435** | **about 760,000** | **about 4,400** |
| **Staging and Production together** | **about 5,400** | **about 8,400** | **about 870** | **about 1,520,000** | **about 8,800** |
| Free limit | 100,000 | 100,000 | 13,000 | 5,000,000 | 100,000 |
| Share of the limit | 5% | 8% | 7% | 30% | 9% |

Where each number comes from:

- **Poll rate (measured, then bounded).** Before #192 an open page polled a
  stopping visit about every second with four requests: 1,490 Worker requests in
  1,017 s on Staging, read only with `wrangler tail` on 2026-11-22, about 126,000
  a day. Now a poll is one request, the visits list, and the waits run 2, 4, 8,
  16, 32, then 60 seconds (`frontend/src/visits-poller.js`), which
  `specs/truth/features/frontend/自動更新追蹤清單.feature` proves with a fake
  clock. That is at most about 1,445 requests in 24 hours, so the table uses
  1,500. During a send interruption the
  wait is 60 seconds from the start, which is fewer. A hidden page sends nothing.
  Each poll also asks the gate whether sending is interrupted, which is one
  Durable Object request.
- **Cron and alarm (from the code).** `wrangler.staging.jsonc` and
  `wrangler.production.jsonc` set `*/5 * * * *`. The gate's alarm delay is one
  minute with a running visit and five minutes without (`send_gate.py`). The
  #170 check on Staging saw the alarm about every minute and Cron invocations
  every 5 minutes.
- **Static files.** The Workers config sets `run_worker_first`, so every page
  file is a Worker request. A page opening is counted at about 10: the page, its
  script and style, the icon, and the API reads. Serving them without the Worker
  is outside #192.
- **Durable Object GB-s (estimate).** 128 MB is 0.125 GB. The alarm is assumed to
  stay busy about 2 s of wall time while it reads the hospital page and sends:
  1,440 x 2 s x 0.125 GB = 360 GB-s. A poll or a Cron call is assumed to take
  0.1 s. The 11,000 GB-s figure in the #192 problem statement was a Durable
  Object busy the whole day. The Staging check below can replace this estimate
  with the dashboard figure.
- **D1 rows (estimate, deliberately high).** Not measured. A tick is assumed to
  read 300 rows (at most 50 queries, which is the budget in
  `tests/test_d1_query_budget.py`, most of them by key), a Cron data cleanup 50,
  and the visits list 200 (visits, recipients and events joined, at household
  size with 48 hours of retention). Writes: about 3 rows a tick for the latest
  observation and read status, plus a few for sends and actions. The send
  gate's own SQLite storage is tiny (alarm and digest bookkeeping). The reader
  object's SQLite rows are counted in the
  [clinic schedule read budget](#clinic-schedule-read-budget-issue-372).
- **Reader Worker calls and reads (estimate, #352, #372).** Each call from the main
  Worker to the reader Worker is one Durable Object request, and a read is
  stepped (#366), so it is many requests. The counts per read, the day's totals
  and the worst case are in the
  [clinic schedule read budget](#clinic-schedule-read-budget-issue-372). The
  Worker column counts these calls too, because the docs do not say whether a
  call into another script's object also counts as a Worker request.
- **Not counted.** The per-invocation Free limits (D1 queries, subrequests, CPU)
  are in the table above (#298). Requests from other applications in the same
  account, and anyone who reaches the public address (#131).

Every column stays under 50% with both environments. Only one visit may be
active or stopping at a time ([#172](https://github.com/KLTsai/next-is-you/issues/172)),
so the alarm row does not multiply. The Staging check in #192 (`wrangler tail`
for 15 minutes) confirms the poll rate. Replace the estimates with Cloudflare's
dashboard figures when Staging has run for a day.

### Clinic schedule read budget (Issue #372)

The reader's Durable Object (one per department page) reads a department's
schedule page in steps ([#366](https://github.com/KLTsai/next-is-you/issues/366),
`STEP_BYTES` = 128 KiB). Every figure below is labelled **measured** (observed
on a run), **from the code** (counted from the statements and the call graph), or
**estimate**. No SQLite row count here is measured: the Durable Object bills rows
read and written, and neither the local workerd nor `wrangler tail` reports them.
Replace them with the dashboard figures when Staging has run a day of reads.

**Per read, one department page.** A read is one store step (the page into 1 MiB
rows) and then scan steps. Both driving paths take the same steps.

| Per read | 內科 (7,903,500 bytes) | 眼科 (2,275,042 bytes) |
| --- | --- | --- |
| Steps (measured on Staging 2026-12-07 for 內科: 61 scan steps; PR #384 for 眼科: 19 alarms) | 1 store + 61 scan | 1 store + 18 scan |
| Page rows stored (`ROW_BYTES` = 1 MiB; from the code) | 8 | 3 |
| Page-driven (Start, picker): Worker requests | about 63 | about 20 |
| Page-driven: reader Durable Object requests (steps, plus the store step asked twice and the answers) | about 65 | about 21 |
| Page-driven: send gate requests (`may_read_hospital`, store step only) | 1 | 1 |
| Alarm-stepped (daily recheck): alarm invocations (measured: 62 over about 70 s for 內科, 19 for 眼科) | 62 | 19 |
| SQLite rows written, page-driven (from the code: 2 per scan step, `page_reads` 2, page rows, deletes of the older read) | about 200 | about 65 |
| SQLite rows written, alarm-stepped (adds the `recheck_job` rewrite and one alarm set per invocation) | about 330 | about 105 |
| SQLite rows read, either path (from the code: about 8 lookups per step, plus 61 or 18 card rows when the stored read answers) | about 565 | about 165 |

A call that answers from the stored read (`answer_rpc`, or `recheck_rpc` with
today's read) reads every card row of the read: about 65 rows for 內科 and 22 for
眼科. Rows deleted count as rows written, which is the conservative reading.

**One day at the pilot's expected use, one environment (estimate).** Two
department pages, 內科 and 眼科, each read ten times: the daily recheck's read,
one visit-day check read (#484), 6 picker-driven reads (the most the picker's
4-hour reuse allows in a day, #371) and 2 Starts. Ten drafts, ten picker loads,
two Starts, one running visit's check on each page. The picker, Start and the
recheck share a read when they can, so ten is a ceiling when no read fails. The
visit-day check takes only a read fetched at or after its own time (2 hours
before the session's published start), so an earlier read of the day does not
serve it.

| What | Worker requests | DO requests | DO SQLite rows written | DO SQLite rows read | Alarm invocations |
| --- | --- | --- | --- | --- | --- |
| 內科: 2 alarm-stepped reads, 8 page-driven | about 505 | about 650 | about 2,260 | about 5,700 | 124 |
| 眼科: 2 alarm-stepped reads, 8 page-driven | about 160 | about 210 | about 740 | about 1,700 | 38 |
| 10 draft rechecks, 2 visit-day checks (about 3 calls each), 10 picker loads (3 calls each), 2 Starts | about 20 | about 80 | about 20 | about 2,000 | 0 |
| **One environment** | **about 690** | **about 940** | **about 3,000** | **about 9,400** | **162** |
| **Staging and Production together** | **about 1,380** | **about 1,880** | **about 6,000** | **about 18,800** | **324** |
| Free limit | 100,000 | 100,000 | 100,000 | 5,000,000 | none stated |
| Share of the limit | 1% | 2% | 6% | under 1% | |

The Worker and DO request columns are the "reader" row of the table above, and
the main table's totals include them. The DO SQLite columns are not in that
table: they are the reader objects' own storage, and the Free limits are per
account for all Durable Objects. DO GB-s is an estimate of 4 GB-s a 內科 read
(about 10 s of store step waiting on the hospital, then 0.3 s a scan step, at
0.125 GB) and 1.5 for 眼科.

**Worst case, one environment (estimate).** The hospital page unreadable all day
with a visit running and 10 drafts that cannot be rechecked:

- **Calls.** 960 ticks x 10 drafts = 9,600 `recheck_rpc` calls (1,920 without a
  running visit). Each reads the stored cards of a read of an earlier day, about
  65 rows for 內科, so about 620,000 SQLite rows read, 12% of the limit, 25% for both
  environments. Those calls do not each read the hospital: a failing page is read
  at most 6 times a Taipei day, and a retry starts at the next call at or after
  its time (#343, ADR 0008).
- **Visit-day check (#484).** Each check time (07:00, 11:30 and 16:00) adds at
  most 3 failed or unanswerable reads of a page (at once, 30 minutes later and
  an hour after that), plus one for each Start pressed in the 2 hours after a
  read failed. The running visit asks on every tick of those hours, at most 360
  calls a day; a call that finds a read unable to answer reads its card rows,
  about 23,000 rows a day for 內科.
- **Visit-day live list (#525).** Only a running visit whose clinic is not on
  the clinic schedule reads the day's live list: one selector page and one list
  for each such visit's check, so at most 2 requests a day with one running
  visit (#172). A list that fails, or has no card, is asked again on the check's
  retry times, at most 3 tries a check time plus one for each Start pressed
  after a failed try. A refused list is not asked again for that check. Each try
  writes its SQLite row, and deletes it when the list answers.
- **Failed reads.** Six daily-recheck reads and, with all three check times, 9
  visit-day check reads a day for each of the two pages, each failing at the
  last step: 15 x 62 + 15 x 19 = about 1,200 alarm invocations, about 6,800 rows
  written (a failed read writes about 340 for 內科, which includes the discard
  of its page and cards).
- **Both environments.** About 8,400 DO requests from the table above, plus
  19,900 calls and 2,400 alarm invocations, is about 30,700: 31% of the limit.
  SQLite rows written are about 6,000 + 13,600 = 19,600: 20%. Rows read are about
  1,310,000: 26%. Worker requests rise by the calls too: about 5,400 + 19,900 = 25,300:
  25%. Each Start pressed after a failed check read adds about 80 alarm
  invocations at most.

**Verdict.** Every column stays under 50% of its Free limit, both in the expected
use (at most 8%) and in the worst case (at most 31%). The gap that matters is
not a limit but an unmeasured figure: the SQLite row counts and whether an
alarm invocation counts as a Durable Object request. The row counts are from the
code, and the table counts alarms as requests, the conservative choice. The
dashboard figures after a day of Staging reads settle both. A change to the read
to make it fit is not needed (#372 non-goal).

Other per-invocation facts from the earlier budget still hold. A draft's recheck is one
call plus LINE's account lookup on a new object, so a tick's recheck is stopped
by the platform at about 49 drafts (50 subrequests), and nothing in the code
caps it: the refused calls read as no observation, the drafts left over stay
unchecked, and the next tick takes them. D1 queries are not the limit there, at
about two a draft (`tests/test_reader_worker_free_plan.py`). Saving or editing a
draft calls the reader none (#370). A hospital's reading stop holds
these calls.

### Detail-page reader CPU check (Issue #162, 2026-11-21)

Question: does reading NTUH's per-clinic detail page every 2 minutes
([#136](https://github.com/KLTsai/next-is-you/issues/136)) fit the Free plan's
10 ms CPU per invocation? Two measurements, each labelled with what it is.

**Deployed (Staging, held tick only).** `wrangler tail` on Staging for 14
minutes on 2026-11-21 (about 15:14 +08:00) caught 15 minute Cron ticks. Staging
runs version `1d437b55-249e-4000-b4d0-d296c5ccf6f0`, uploaded 2026-11-20
09:54 UTC. The deployment records no commit; the upload is later than #157
(`53553b9`) and earlier than #158's merge, so it does not hold #158. A held tick
returns before any hospital read, so this is the cost of the tick without a
reader. Every invocation ended `ok`. CPU time per invocation, in whole ms as
`wrangler tail` reports it:

| Invocation | Samples | Min | Median | Max | Above 10 ms |
| --- | --- | --- | --- | --- | --- |
| Worker `scheduled` (Cron handler) | 15 | 5 | 14 | 27 | 11 of 15 |
| Durable Object `scheduled_tick` | 15 | 3 | 3 | 8 | 0 of 15 |

**Local integration (local workerd, not a Free-plan measurement).** Parse cost
inside the real Python runtime. `pywrangler dev --local` with
`wrangler.niy006.test.jsonc`, one seeded active visit, the test hospital reader
patched for the run to parse an embedded detail page, then 1,000 full ticks
(lifecycle, a faked hospital read, the parse, evaluation) driven through the
test endpoints after 10 warm-up ticks. The figure is the CPU of the whole
`workerd` process divided by the ticks, so it includes the two test HTTP
requests per tick and is only useful as a difference. Three runs each, ms per
tick:

| Page parsed | Run 1 | Run 2 | Run 3 | Added by the parse |
| --- | --- | --- | --- | --- |
| None | 17.7 | 18.3 | 18.5 | baseline |
| 11 KB, 3 numbers (median of the 361 pages captured on 2026-11-20) | 20.0 | 20.3 | 22.8 | about 3 ms |
| 53 KB, 57 numbers (largest of them) | 26.0 | 23.3 | 24.4 | about 6 ms |

The fixture pages were synthetic pages padded to those sizes. The patch and the
measuring script were thrown away after the run. The parser itself passes
against synthetic fixtures (`tests/test_ntuh_detail.py`) and, run locally and
not committed, parsed all 361 captured pages.

**Verdict: stop.** The detail-page reader is not shown to fit the Free plan:

- The held tick alone has a Worker invocation above 10 ms in 11 of 15 samples
  (median 14 ms, maximum 27 ms), before any hospital read.
- The parse adds roughly 3 ms for a typical page and 6 ms for the largest, on
  top of the Durable Object invocation's 3 to 8 ms, the hospital read, its D1
  work and the evaluation.
- Staging ended every one of these invocations `ok` even above 10 ms. Whether
  the Free plan enforces the limit on them is not observed, so the held numbers
  do not prove a failure either. The choice belongs to the captain
  ([#136](https://github.com/KLTsai/next-is-you/issues/136): stop and bring the
  choice; no paid upgrade).

Captain decision (2026-11-21): bring CPU under the limit first, on the Free plan,
in [#170](https://github.com/KLTsai/next-is-you/issues/170), which now blocks
#163. Research: [`research/workers-free-cpu-limit-2026-11-21.md`](../research/workers-free-cpu-limit-2026-11-21.md).

The deployed CPU of a reading tick is not measured here. It is left to #163's CPU
condition and to #22, which records CPU for each run, one visit at a time (#172,
[`PRE-LIVE-CHECKLIST.md`](PRE-LIVE-CHECKLIST.md)).

### Scheduler CPU after the alarm change (Issue #170, 2026-11-21)

[#170](https://github.com/KLTsai/next-is-you/issues/170) made two changes. The
Durable Object alarm now drives the tick, and the Cron only keeps that alarm
alive ([ADR 0005](adr/0005-scheduler-tick-runs-from-a-durable-object-alarm.md)).
The detail page is parsed only from its progress panel to the legend.

The ledger check is unchanged. Retention already bounds what it reads: an ended
visit is deleted with its events 48 hours after it ends.

Scope decision (#359, 2026-12-04): an ended visit is final and is never reopened
for correction (ADR 0009), so its event history can no longer act as the dedupe
of a later send. The check still keeps ended visits instead of narrowing to
running ones. A change to an ended visit made outside the gate, such
as a rewound history or a state put back to running, is the sign of a restore or
a hand edit, and sending should stop for it. What narrowing would save is small:
the 48-hour retention already bounds the rows, and they go in the same batched
read.

**Local integration (local workerd, spike).** In local workerd, a Python
Durable Object received `alarm()` after `ctx.storage.setAlarm(...)`. Alarms 3
seconds apart fired in a steady chain. An alarm set for the current time from
inside the alarm handler stalled the chain, so the handler always sets a time in
the future (1 or 5 minutes). An empty alarm cost about 8 ms of `workerd` process
CPU, about the same as one `/api/healthz` request (20 alarms 160 ms; 20 requests
150 to 190 ms). These are whole-process figures, not Free-plan measurements.

**Local integration (local workerd, not a Free-plan measurement).** This uses
the #162 method. `pywrangler dev --local` ran with `wrangler.niy006.test.jsonc`.
For the run only, the test hospital reader was patched to parse a synthetic
detail page on every read. The page copied the real layout: the progress panel
at about 13.7 KB, the legend about 4.5 KB before the end, and 35 KB (median) or
52 KB (largest) in total. Each case ran 100 warm-up ticks, then three runs of
500 ticks through `POST /__niy006_test/tick`. "Before" is the base commit
`dea8ff2`. "After" is the #170 branch. The figure is `workerd` process CPU
divided by ticks, so it includes one test HTTP request per tick (about 8 ms on
its own). The table gives ms per tick for runs 1 to 3:

| Case | Before | After |
| --- | --- | --- |
| 1 visit, no page | 16.9, 13.1, 12.5 | 18.1, 13.8, 13.4 |
| 1 visit, 35 KB page | 19.3, 15.7, 14.9 | 19.0, 15.0, 14.2 |
| 1 visit, 52 KB page | 20.4, 16.1, 21.5 | 19.9, 16.4, 21.8 |
| 3 visits, 52 KB page | 34.4, 35.7, 34.5 | 32.7, 34.0, 29.0 |
| 3 visits, 52 KB page, through `POST /__niy006_test/alarm` | | 34.4, 34.0, 30.8 |
| 1 visit, 52 KB page parsed 10 times per read | 53.7, 48.7, 54.8 | 46.0, 41.1, 46.7 |
| 1 visit, no page (same server setup as the row above) | 17.6, 13.4, 12.3 | 17.3, 13.4, 12.4 |

The parse cost comes from the 10-times rows. One 52 KB parse costs about 3.8 ms
before and 3.0 ms after, roughly 20% less. On that page the progress panel is
about 65% of the bytes. In CPython, across the 351 detail pages captured on
2026-11-20 (private, not committed), the old and new parsers gave identical
results on every page. Parse time fell from 0.85 to 0.44 ms per page.

Each further running visit adds about 7 ms per tick, from its hospital read, its
parse and its D1 work. With the request overhead taken out, one visit with a
large page is about 5 to 14 ms, which is at the limit. Three visits are about 21
to 26 ms, which is over it on every tick.

**Deployed (Staging, not live).** Version `ac118822-e99e-4c3d-84c4-df6fe57416d5`
(`main` at `15e5ad4`) was deployed by hand from the captain's Mac on
2026-11-21, with the commands CI uses, after migration 0008 was applied and
rehearsed. Staging was in a send interruption and held the 0008 rehearsal rows,
including an active visit and a stopping visit, so the alarm stayed at 1 minute.
`wrangler tail` ran from 16:45 to 17:02 UTC and caught 27 invocations. All of
them ended `ok`:

| Invocation | Samples | CPU ms |
| --- | --- | --- |
| Durable Object alarm (the tick) | 17 | 5 to 9, median 6 |
| Durable Object `ensure_alarm` | 5 | 1 to 2 |
| Worker `scheduled` (the watchdog Cron) | 5 | 4, 6, 8, 10, 12 |

Every Durable Object invocation stayed at or below 10 ms. The alarm fired every
minute, about a second after the previous one. The watchdog ran over once (12
ms). That is harmless because it only calls `ensure_alarm()`, and it now runs
every 5 minutes instead of every minute. One extra Cron fired at 16:47, right
after the deploy, before the new `*/5` schedule took effect. A tick that is not
live reads no hospital, so these figures still say nothing about a read. They
also predate PR #333 (#250): since then a list read that finds a card also reads
the card's detail page in the same read (up to 3 requests), and the tick's CPU
has not been measured since. #242 re-measures it.

**Verdict for #163: go, with conditions.**

- Captain decision (2026-11-21): for now, only one visit may be active or
  stopping at a time, on any date. Splitting the tick into one visit per alarm
  step is not adopted yet. The limit is
  [#172](https://github.com/KLTsai/next-is-you/issues/172), which blocks #163.
- Before #163 turns reading on, Staging measures one synthetic visit reading a
  real NTUH detail page with `wrangler tail`. Each Durable Object invocation must
  stay at or below 10 ms. If one does not, stop and bring the choice to the
  captain. (Superseded 2026-12-28 by the CPU rule of #546, in [`PRE-LIVE-CHECKLIST.md`](PRE-LIVE-CHECKLIST.md).)
- The Staging check in #170 confirms the alarm and watchdog invocations after
  this merges. Staging is not live yet, so its ticks read no hospital, and that
  check cannot measure a read.

### Origin

Proposed origin: `https://<approved-worker-name>.<owner-subdomain>.workers.dev`.
[Cloudflare documents](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/)
that this origin is public, suitable for personal/hobby use, and recommends custom
domains for business-critical production. The static shell and health endpoint
are public; organizer data and mutations require an allowlisted LINE session and
mutations require CSRF. Recipient enrollment additionally requires an invitation,
friendship verification and consent. The owner must explicitly agree whether
this application-level privacy meets "private HTTPS." No domain purchase or
additional Access service is assumed. If network-level privacy is required,
stop for a separate origin/access decision and callback rehearsal.

The current Login flow uses a browser redirect, not a provider-to-server webhook.
A publicly reachable HTTPS `workers.dev` callback has no inherent conflict with
that flow (inference from the existing code and the
[LINE web Login documentation](https://developers.line.biz/en/docs/line-login/integrate-line-login/)).
Actual LINE registration and round-trip success remain provider gates. The exact
callback, once the origin is approved, is:

`https://<approved-worker-name>.<owner-subdomain>.workers.dev/auth/line/callback`

Register that exact URL in LINE Developers Console > the correct LINE Login
channel > LINE Login > Callback URL. Enable the channel's Web app type. Use the
same URL in `LINE_LOGIN_REDIRECT_URI`, with no query, fragment or trailing slash.
The Worker rejects invalid callbacks and callbacks for a different request origin.
Keep the Worker name and account subdomain fixed; renaming either changes the URL.

## Two Workers per environment: which one to open (#342)

The clinic schedule is read in its own Worker, the reader Worker, so a memory or
CPU overrun there cannot reach a running visit's read or its LINE sends
([ADR 0008](adr/0008-clinic-schedule-reader-runs-in-its-own-worker.md)). Each
environment has two:

| Environment | Main Worker | Reader Worker | Reader config |
| --- | --- | --- | --- |
| Staging | `next-is-you-staging` | `next-is-you-staging-reader` | `reader-worker.staging.jsonc` |
| Production | `next-is-you-held` | `next-is-you-held-reader` | `reader-worker.production.jsonc` |

The reader Worker has no public route, no D1 database and no live switch. The main
Worker reaches it through its `SCHEDULE_READER` Durable Object binding
(`script_name`), at one object per department page, named for the hospital and
department (for example `ntuh-main:MED`), so each page has its own alarm, its own
one read at a time and its own stored pages. Objects named `clinic-schedule-reader`
from before hold no schedule state and are unused. The main Worker
asks the paused service module first, and records every source
status and reading stop itself. CI deploys the reader first, so the binding
always names a Worker that exists; the two may run different versions for a
while, so the messages between them only grow (`schedule_wire.py`), with one
deliberate break: the removal of `read_rpc` (#371, PR #417, ADR 0008). Until the
main Worker follows a reader deploy, a previous main Worker's picker gets no
observation and offers manual entry.

| Symptom | Open |
| --- | --- |
| A clinic picker, Start or daily recheck says the schedule could not be read (`no_observation`, `unavailable`) | The reader Worker's logs first: a memory or CPU exceeded error is there. The main Worker shows only that the call failed. |
| A reminder was late or missing, a tick did not run, a send failed | The main Worker (`SystemSendGate`). The reader Worker is not on that path. |
| The schedule page was refused (`access_denied`) or a reading stop is set | The main Worker: it records the stop. The reader only reports the refusal. |
| A deploy of one Worker looks wrong | The Worker that deployed. A reader deploy resets only the reader's object, a main deploy only the main Worker's. |
| The captain's usage page | Both Workers count against the same account (`usage.yml`). |

### When Cloudflare stops an invocation

The hourly usage check ([CI-CD.md](CI-CD.md#daily-usage-on-the-free-plan)) counts
today's (UTC) invocations that Cloudflare stopped for exceeding a resource limit: CPU,
memory, or another runtime limit. There is one row for Worker invocations and one for
Durable Object invocations, each naming the script, the count and Cloudflare's status
(`exceededResources`, `exceededCpu`, `exceededMemory`). Any stop marks the row
**stopped** and fails the run (#543).

Running over 10 ms of CPU is an accepted risk as long as nothing is stopped (the CPU rule
in [PRE-LIVE-CHECKLIST.md](PRE-LIVE-CHECKLIST.md)). A stop means that no longer holds, and
whatever the invocation was doing, such as a tick, a hospital read or a page request, did
not finish. When the row says **stopped**:

1. Open Workers Logs of the named script before they expire, and find the day's
   invocations whose outcome is `exceededCpu` or `exceededMemory`. Record the time, the
   trigger and the CPU time.
2. Bring them to the captain. One stopped for CPU reopens the choice of splitting the
   reads and ticks.

`not available` means the dataset does not say how its invocations ended, so the check
cannot see a stop of that kind. Look for it in Workers Logs instead.

### The stored page read

The object `ntuh-main:<department>` fetches the department's schedule page, stores it
in rows of about 1 MiB, then scans it in steps of at most 128 KiB, one invocation per step
(#366, [ADR 0008](adr/0008-clinic-schedule-reader-runs-in-its-own-worker.md)). Each store
prints one `schedule_page_read` line with the bytes, rows, chunk count and sizes, and
`Content-Encoding`; open the reader Worker's logs or `npx wrangler tail` on that Worker,
where the CPU is on the invocation. A request to the hospital that fails, from either
Worker, also prints one `hospital_request_failed` line with `request` (`selector`,
`list`, `detail_page` or `schedule_page`), `http_status` or the `error` type, and
`elapsed_ms`, never the URL (#540). Local workerd (2026-12-06, local integration, not the
Free plan's limit): the 內科 capture costs about 27 ms of `workerd` CPU per store (22.6 to
52.6 ms raw), net of an empty request, with the stream read in 64 KiB BYOB reads (121
chunks of 39,180 to 65,536 bytes, no `Content-Encoding`), stored as 8 rows of 7,903,500
bytes. The default reader took about 85 ms for 1,930 chunks
(`research/store-step-byob-measure-2026-12-06.md`). The Staging figures and the accepted
exceptions are recorded in #346 and the pre-live checklist. The copy of the 內科 capture
that Staging measured them on, and the reader's cron, are removed from the repository (#395).

## Local proof before any remote action

Install the locked dependencies using the [README developer guidance](../README.md#for-developers).
These commands change only local build/test state:

```sh
npm run build
npm run typecheck
uv run pytest -q tests/test_held_service.py tests/test_held_service_runtime.py tests/test_worker_startup.py
uv run python -m pywrangler deploy --dry-run --config wrangler.production.example.jsonc --outdir .wrangler/held-dry-run
```

`wrangler.production.example.jsonc` is a template, not an approved deployment
target. It has a placeholder D1 ID, production mode, synthetic mode disabled,
`workers_dev: false` and `preview_urls: false`. It keeps dashboard variables on
subsequent deployments. The existing SQLite class export provisions the native
DO class on deployment; do not add a legacy DO migration alongside `exports`.
The singleton name remains `next-is-you-system`.

Synthetic login, test controls and fake providers require both
`NIY_ENVIRONMENT=local-test` and `NIY006_LOCAL_TEST_MODE=1`, as configured in
`wrangler.niy006.test.jsonc`. Every other mode keeps sends held and the hospital
reader unavailable; a test flag alone cannot enable the rehearsal.

The runtime regression uses this production template with fixture credentials,
self-signed loopback HTTPS, real local D1/SQLite DO bindings, and current built
assets. It creates an invitation through the authorized API, sets a send
interruption, restarts the Worker with the same local state, reads it back from the DO, and
queries the original D1 invitation count. Fixture identity bypasses LINE solely
inside the test; production has no synthetic session route. Browser assertions
check the real login shell, same-origin assets and hidden synthetic login button.
The separate startup regression rejects synthetic controls even when the test
flag is mistakenly set with a production environment.

Fixture/mock tests additionally prove missing/invalid settings fail closed,
allowlist enforcement, production reader unavailability, refusal to send in
production even after a resume, and no outbound event creation for an already
active restored fixture.
Existing scheduler tests cover retry keys, deduplication, Stop ordering,
withdrawal, cutoff and recovery reconciliation. This is genuine local integration
with fixture identity plus fixture/mock evidence. It is not deployed integration,
LINE provider acceptance or handset evidence.

## Provisioning a fresh environment

These five steps create one environment from nothing. Every one of them needs
the account owner's explicit authorization: the selected account, the new D1
database and Worker/DO resources, the fixed origin and what privacy it is taken
to mean, Workers Free with no plan purchase, and an organizer subject supplied
privately. That subject belongs to the LINE provider used by this Login channel;
a display name is not an identifier, and the allowlist must not be broadened to
discover one.

The owner's own production environment was provisioned this way. What that run
established, and what it did not, is in
[Recorded evidence](#recorded-evidence-for-the-owners-production-environment).

1. Copy the template to the ignored repository-root `.wrangler.production.jsonc`.
   Set `name` to the approved unique Worker name, and `account_id` to the
   authorized account ID. Keep public routes disabled for initial setup. Never
   deploy a local or rehearsal config remotely. Name this explicit production
   config on every command; no named environment inherits test bindings. Local
   state and the new remote database are separate.
2. Authenticate with native Wrangler and create only the approved D1 database:

   ```sh
   uv run python -m pywrangler login
   uv run python -m pywrangler d1 create next-is-you-production --config .wrangler.production.jsonc
   ```

   Keep the returned resource ID private and replace the template's zero UUID
   with it in the ignored config. If another database name is chosen, use that
   exact name both in the config and in every command below. Stop if Wrangler
   selects another account or requests a plan upgrade. Do not accept resource
   auto-creation beyond the approved Worker, D1 and SQLite DO.
3. Build and dry-run the config first. Then apply migrations to the one approved
   remote database and deploy the service with the origin still disabled:

   ```sh
   uv run python -m pywrangler d1 migrations apply next-is-you-production --remote --config .wrangler.production.jsonc
   uv run python -m pywrangler deploy --config .wrangler.production.jsonc --keep-vars
   ```

   Deployment provisions `ASSETS`, `SEND_GATE`/`SystemSendGate` with SQLite
   storage, and the scheduler alarm with its watchdog Cron ([ADR
   0005](adr/0005-scheduler-tick-runs-from-a-durable-object-alarm.md)) on this one Worker.
   No second service is needed. Missing auth settings deny login and protected
   APIs; every non-local-test runtime is held by code even if a push token exists.
4. Provision `LINE_LOGIN_CHANNEL_ID` and the exact approved
   `LINE_LOGIN_REDIRECT_URI` as this Worker's dashboard variables. Provision the
   three secrets through native masked interactive prompts or the dashboard's
   secret controls:

   ```sh
   uv run python -m pywrangler secret put LINE_LOGIN_CHANNEL_SECRET --config .wrangler.production.jsonc
   uv run python -m pywrangler secret put SESSION_SIGNING_SECRET --config .wrangler.production.jsonc
   uv run python -m pywrangler secret put ORGANIZER_LINE_SUBJECTS --config .wrangler.production.jsonc
   ```

   Use an independently generated session signing secret of at least 32 UTF-8
   bytes. Paste values only into private masked controls, never into shell
   arguments, tracked files, logs, reports or chat. Do not provision
   `LINE_CHANNEL_ACCESS_TOKEN` for a held bootstrap; it is set before the
   restore rehearsal, for the captain alert only
   ([PRE-LIVE-CHECKLIST.md](PRE-LIVE-CHECKLIST.md#how-an-environment-is-made-live)).
   Root `.env` and local `.dev.vars` are not production provisioning sources.
   Keep `NIY_ENVIRONMENT=production` and `NIY006_LOCAL_TEST_MODE=0`; neither is
   a secret. [docs/SECRETS.md](SECRETS.md) is the inventory for both deployed
   environments.
5. Register the exact callback above in LINE Console, with an appropriate
   channel status or tester permission for the account that will sign in. Once
   the public-origin choice is agreed, set `workers_dev: true` in the ignored
   config and deploy again, keeping `preview_urls: false`. Record the exact URL
   Wrangler returns, the account and plan, resource IDs, deployed
   commit/version, migration versions and the time, privately.

## Acceptance checks

Run these against the live deployed origin once provisioning is complete. Daily
use needs only a browser; open the exact stable URL. Report fixture/mock,
genuine local, deployed, provider and handset results separately, and keep all
[pre-live gates](PRE-LIVE-CHECKLIST.md) open for later exercises: a successful
LINE Login proves nothing about reminder delivery.

1. **Origin and fail-closed API.** The current UI and its JS/CSS load over HTTPS
   from this same origin. `/api/healthz` returns
   `{"status":"ok","mode":"held-service"}`. An unauthenticated
   `POST /api/organizer/invitations` returns `401`, other logged-out organizer
   API calls are refused, and missing or invalid configuration returns `503`.
   The synthetic `/__niy006_test/organizer-session`, `/seed` and `/snapshot`
   routes return `404`, and no synthetic login button is rendered.
2. **LINE round trip.** Complete a real LINE login and reach organizer access,
   with the exact callback returning to this origin. Check that a second test
   account outside the allowlist gets `403`, and that a callback with missing
   state or code returns `401`. Do not add an unauthorized account to the
   allowlist. Do not capture callback codes, cookies, provider tokens or patient
   information in evidence.
3. **Send interruption.** Set `CAPTAIN_LINE_ID` for this environment first, to an
   ID that is also in `ORGANIZER_LINE_SUBJECTS`, and sign in as that captain;
   otherwise the call answers `403`. Set a send interruption through the authorized
   status API and confirm the status endpoint reports `held: true`,
   `live: false`, `recovery_hold: true`, `hospital_reader_available: false`,
   `line_unavailable_reason: "not_live"` and
   `captain_unavailable_reason: null`. The console
   snippet is in
   [Stop, failure recovery and rollback](#stop-failure-recovery-and-rollback).
   Do not resume as part of this bootstrap or as an operational workaround:
   resuming ends the interruption on a deployed environment too (#241), though
   nothing is sent before the environment is live.
4. **D1 persistence.** Prove it without synthetic login or consent: create one
   unused owner invitation through the existing API, discard its private URL,
   and record only the row count in private operator evidence. In the signed-in
   console:

   ```js
   console.log((await fetch('/api/organizer/invitations', {method: 'POST', headers: {'x-csrf-token': csrf}})).status); // 201
   ```

   Owner read-only query:

   ```sh
   uv run python -m pywrangler d1 execute next-is-you-production --remote --config wrangler.production.jsonc --command 'SELECT COUNT(*) AS total FROM invitations'
   ```

   Record that count before and after redeploying the same approved config and
   commit; only the comparison establishes survival across a deployment. Reload
   the same URL and check `recovery_hold` is still true. Do not rename the Worker,
   DO class, binding or singleton, and do not replace D1.
5. **Cron and platform metrics.** Confirm Cron is configured and observe a
   successful held scheduled invocation using native Cloudflare metrics. Record
   HTTP and Cron CPU, startup errors, DO requests/duration/storage, and D1 rows
   read/written/storage and errors. Compare remaining account quota to the
   [Free-plan table](#free-plan-and-origin-decision). Do not dump request
   headers or private payloads into logs. A local scheduled hook is not deployed
   Cron proof. Production Start remains held and does not read the live hospital
   until the Issue #22 pilot; the [NTUH reader guide](NTUH-READER.md) owns the
   reader gate, and real consented recipient and Start/provider journeys remain
   gated by the pre-live checklist.

## Longest no-change records

The 60 minutes without a change that ends a visit (`clinic_quiet`,
[END-REASONS.md](END-REASONS.md)) is a pilot value, checked against real visits
after the pilot (#22). When a visit whose clinic had called ends, one row is kept
in `no_change_records` (#509):

| Column | Meaning |
| --- | --- |
| `visit_date`, `department_code`, `clinic_session` | The visit day, department and session. |
| `longest_minutes` | The longest the clinic's page stood still and then moved during this visit, while the clinic was calling, in whole minutes. A stretch already running when the visit started counts from its start. |
| `end_reason` | Why the visit ended. |

The stretch still running when a visit ends is not counted, so the hour that ends
a visit as `clinic_quiet` is not in it. Time the page could not be read, or was
not read for more than 10 minutes, is not counted either. A row names no patient
number, recipient, doctor or visit, and outlives the visit's 48-hour deletion.

Owner read-only query, longest first:

```sh
uv run python -m pywrangler d1 execute next-is-you-production --remote --config wrangler.production.jsonc --command 'SELECT visit_date, department_code, clinic_session, longest_minutes, end_reason FROM no_change_records ORDER BY longest_minutes DESC, visit_date'
```

For a local database, replace `--remote --config wrangler.production.jsonc` with
`--local`.

## Stop, failure recovery and rollback

For local foreground sessions Ctrl-C stops only that process; preserve its state
directory. On the deployed service closing the browser does not stop Cron. UI
**停止追蹤** then **確定停止** closes an active visit only after the service confirms it; a request
already started may settle first. If Stop fails, retry and inspect the saved
state. It is not a retraction of an accepted LINE notification.

To hold the whole service, the captain (the one `CAPTAIN_LINE_ID` names, see
[SECRETS.md](SECRETS.md)) signed in on this environment sets a send
interruption through the authorized status API. The call, and resuming sending, are captain-only: an organizer who
is not the captain gets 403 `not_captain`, and with no captain set (or one not
on the organizer allowlist) everyone gets 403 `captain_not_configured`, with
`captain_unavailable_reason` in the status answer saying which. The page has no
interrupt button for anyone. Why the send interruption exists, what enters it and the
step-by-step send flow are in
[ADR 0007](adr/0007-send-interruption-guards-the-send-record.md). These application actions use the current session's CSRF
cookie without displaying it:

```js
const csrf = decodeURIComponent(document.cookie.split('; ').find(v => v.startsWith('__Host-ny_csrf='))?.split('=').slice(1).join('=') ?? '');
const hold = await fetch('/api/organizer/scheduler/recovery-hold', {method: 'POST', headers: {'x-csrf-token': csrf}});
console.log(hold.status); // 204; otherwise stop and investigate
console.log(await (await fetch('/api/organizer/scheduler/status')).json());
// held: true, live: false, recovery_hold: true,
// hospital_reader_available: false, line_unavailable_reason: "not_live",
// captain_unavailable_reason: null,
// captain_alert_failure: null, (or why the alert did not go out)
// last_tick_at: "2026-10-27T03:05:00+00:00" (the last tick that ran to its end)
// line_monthly_limit: false
```

`line_monthly_limit` is `true` once LINE has answered a message with its
monthly-limit `429`, until a later message goes through or the Taipei month
ends. The visit that met the limit shows 本月 LINE 訊息額度已用完 for as long,
but the field stays `true` even if that visit is deleted first. A retry LINE
answers with `409` was accepted earlier, so it does not count as a message gone
through.

A new send interruption, whatever its cause, sends the captain one LINE alert
with no patient data; a later cause while it is in force sends nothing. The
alert is attempted once. An environment that is not live sends it too. The only
other message it sends is the captain's alert for a new reading stop
([NTUH-READER.md](NTUH-READER.md#reading-stop)).
`captain_alert_failure` is `null` when there is no interruption, when LINE
accepted the alert, or when the interruption started before this alert was
deployed (none was sent for it, and none will be). Otherwise it says why the
alert did not go out: a captain or LINE token reason as in the other two fields,
`captain_id_invalid`, `monthly_limit_reached`, `line_refused`, or
`line_unconfirmed` (LINE did not answer clearly or within 10 seconds, or the
attempt was cut short, so the alert may or may not arrive).

The alert ends with a link to this environment's organizer page,
`https://<origin of LINE_LOGIN_REDIRECT_URI>/?panel=paused-service`, and is sent
without a link when that callback is not valid. Signing in from that page
(`/auth/line?panel=paused-service`) returns to it. The sign-in takes no other
return target: anything else lands on `/`.

`last_tick_at` in the same answer is the tick time of the last scheduler tick
that ran to its end, or `null` before the first one. A tick that returns early
while sending is interrupted or the environment is not live has run to its end;
a tick that raises has not, so the time stops moving while every tick fails.

Whether the environment is live comes from its committed config (`NIY_LIVE`,
[pre-live checklist](PRE-LIVE-CHECKLIST.md#how-an-environment-is-made-live)), and a send interruption is
stored separately in the named DO, so it survives Worker restarts. Set one
before any restore, code rollback or later live experiment and verify the
status API. While it is active, the organizer visits response lists it in
`paused_services` as `{"notice": "send_interrupted"}`, with `reason_text` and
`started_at` added for the captain only. The whole organizer page then says
**LINE 通知暫停發送**: the header status, and a summary line that opens the
paused-service panel, also with no running visit. The panel's sending row tells
every organizer that family members receive nothing for now; the captain also
sees the reason and start time, and the resume button. Resuming takes two presses
(**恢復發送 LINE 通知**, then **確定**) and works on every environment; resuming
when sending is not interrupted answers success and writes nothing, and a resume
that fails answers `send_resume_refused` with the interruption left in place.
Running and draft cards replace their state sentence with one about the
interruption; a stopping card says what an organizer-stopped one says,
interrupted or not. The alert link (`?panel=paused-service`) opens the panel.
All of it disappears after authorized resume, except that the panel the captain
resumed from says so until it is closed. If auth is broken, keep the held version
deployed and fix only its private settings.

To take the HTTP service offline, set `workers_dev: false`, keep
`preview_urls: false`, then deploy the same held code and config after owner
authorization. This disables public browsing, not Cron. To stop Cron too, set
this Worker's `triggers.crons` to `[]` and deploy. Preserve D1 and DO resources;
do not delete or clear any environment. When restoring the schedule or origin,
use the same IDs and name and verify both holds again.

[docs/CI-CD.md](CI-CD.md#rollback) owns the primary rollback procedure: run
**Promote** with an earlier version number, which restores a known deployed
commit's code only. The
native Wrangler commands below remain the emergency path for when Promote is
unusable. Before a change, record the last known-good
held version:

```sh
uv run python -m pywrangler deployments list --config wrangler.production.jsonc
uv run python -m pywrangler rollback <known-good-held-version-id> --config wrangler.production.jsonc
```

[Rollback](https://developers.cloudflare.com/workers/versions-and-deployments/rollbacks/)
selects the earlier Worker's code, assets and versioned bindings/settings; it
does not reverse D1 migrations or restore DO data. Routes and Cron triggers are
[managed separately](https://developers.cloudflare.com/workers/versions-and-deployments/deployment-management/)
and must be checked explicitly after rollback; rolling back does not undo an
operator's route or schedule shutdown. Roll back only to a version compatible
with the current schema and preserved SQLite class. Do not roll back to pre-hold/test-capable
code. If native rollback rejects a migration/storage/asset constraint, leave
sends held and deploy a forward fix; do not delete resources to force it.
Review settings after rollback and repeat the status, asset and persistence
checks. Unknown notification outcomes or a D1/DO ledger mismatch require private
reconciliation with preserved event IDs/retry keys before any future authorized
release. Enabling live sends requires a later accepted implementation and
provider/source gates; this task deliberately provides no production release
switch.

## Recorded evidence for the owner's production environment

This section is a record of one environment, the owner's production Worker. It
is not an instruction, and nothing here should be repeated by anyone setting up
their own copy.

**Provisioning.** Deployment history confirms an initial deploy on 2026-10-23,
three "Secret Change" events on 2026-10-27 matching the three required secrets,
and that the version live during the 2026-10-27/28 verification was from
2026-10-27. `wrangler secret list` confirmed `LINE_LOGIN_CHANNEL_SECRET`,
`ORGANIZER_LINE_SUBJECTS` and `SESSION_SIGNING_SECRET` are all provisioned
(names only; values were never read). Provisioning steps 1-5 are complete on
this evidence. The owner authorized the account, the resources, the fixed origin
and its privacy meaning, and Workers Free with no plan purchase, and supplied the
organizer subject privately. The allowlist was not broadened to discover that
identity, and no private account data was inspected during preparation or
verification.

**Acceptance**, run directly against the live deployed origin on 2026-10-27/28:

| Check | Result |
| --- | --- |
| 1 Origin and fail-closed API | **Partly confirmed.** UI and JS/CSS loaded over HTTPS from the same origin, `/api/healthz` returned `{"status":"ok","mode":"held-service"}`, an unauthenticated `POST /api/organizer/invitations` returned `401`, and `/__niy006_test/organizer-session` returned `404`. Other logged-out organizer responses, the `503` for missing or invalid configuration, the `/seed` and `/snapshot` routes and the synthetic login button were not exercised. |
| 2 LINE round trip | **Partly confirmed, 2026-10-27.** The owner completed a real LINE login and reached organizer access, and the exact callback returned to this origin. The `403` for an account outside the allowlist and the `401` for a callback with missing state or code were not exercised and remain unverified. |
| 3 Send interruption | **Confirmed, 2026-10-27.** The owner set it and the status endpoint reported the four expected values. Not re-checked since that date. |
| 4 D1 persistence | **Partly confirmed, 2026-10-28.** The owner created one unused invitation through the existing API and a direct read-only query against the remote database returned the expected row count. The before/after-redeploy comparison was not repeated, though the service has been redeployed several times since with no indication of data loss. |
| 5 Cron and platform metrics | **Deferred, not run**, consistent with this issue's acceptance wording, which defers full live workload measurement to acceptance criterion 6 of #22. |

What this pass did not establish: survival of data across a deployment,
restored-backup consistency, and live notification deduplication. No deployed
CPU, startup latency, memory, quota usage or provider measurement exists for
this environment.

Taking the HTTP service offline, stopping Cron, and the native Wrangler rollback
commands have never been exercised here. A recorded stable URL and the deployed
evidence exist privately.
