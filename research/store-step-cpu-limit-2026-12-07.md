# Does the Free 10 ms CPU limit bind the store step? Evidence for #365 and #346

Researched 2026-12-07. Labels: **documented** (a Cloudflare page says it), **observed** (the captain's Staging Workers Logs, or the repo's local measurements), **inferred** (reasoned). Fetches were summarized by a small model, so quotes are as returned, not byte-checked; recheck a quote before acting on it. Earlier findings: `research/workers-free-cpu-limit-2026-11-21.md`, `store-step-r2-fit-2026-12-06.md`, `store-step-byob-measure-2026-12-06.md`.

## Conclusion

1. The docs do not say a Free-plan Durable Object RPC is held to 10 ms. The DO limits table says 30 s CPU with no plan split, while its FAQ says DOs have "the same per invocation CPU limits as any Workers", and the Workers table says 10 ms on Free. Cloudflare's own docs issue asking which applies is open with no staff reply (cloudflare-docs #35901, opened 2026-12-01). **Documented conflict.**
2. Even the 10 ms figure is not documented as a hard per-invocation kill: it is "terminated" only if the Worker "starts hitting the limit consistently". Staging ran every 15 minutes at 65 to 95 ms (DO) and 10 to 13 ms (cron) with `ok`, so either the DO limit is not 10 ms, or enforcement is lenient, or the account is not on Free. Observed data cannot tell these apart.
3. The 30 s wall time is very likely the repo's own `asyncio.timeout(LEASE)` (30 s): Pyodide's event loop never calls `clearTimeout`, so the cancelled timer stays pending until it fires. **Inferred from documented source**; one cheap Staging probe confirms it.
4. Recommendation: keep the DO SQLite design for now, fix the timer, and run the cheap probes below before paying for R2. Do not treat "ok at 65 ms" as proof that Production may rely on it.

## Limits as documented (fetched 2026-12-07)

| Page | Row or text as returned | Plan split? |
| --- | --- | --- |
| Workers limits, CPU time | Free: "10 ms" per HTTP request and per Cron Trigger. Paid: "5 min (default: 30 seconds)" per HTTP request; cron "5 min (default: 30 seconds) for intervals under 1 hour". https://developers.cloudflare.com/workers/platform/limits/ | Yes |
| Workers limits, DO | No separate Durable Object CPU row on this page | n/a |
| Workers pricing | Free plan table: "10 milliseconds of CPU time per invocation"; "Refer to Limits to review definitions and behavior after a limit is hit." CPU time is not defined there. https://developers.cloudflare.com/workers/platform/pricing/ | Yes |
| DO limits table | SQLite-backed "CPU per request": "30 seconds (default) / configurable to 5 minutes of active CPU time". https://developers.cloudflare.com/durable-objects/platform/limits/ | No plan column |
| DO limits FAQ | "Durable Objects are Worker scripts, and have the same per invocation CPU limits as any Workers do" (quoted by the earlier research; this fetch confirms it links to the Workers plan limits). Footnote: each incoming request resets CPU to 30 seconds. `limits.cpu_ms` can raise it (example 300,000). CPU is "active processing time", not network, storage or other I/O. Whether `cpu_ms` can exceed 10 ms on Free is not stated. | No |
| DO pricing | Free: 100,000 requests/day, 13,000 GB-s/day, 5 million rows read, 100,000 rows written, 5 GB SQL. No CPU column. "If you exceed any one of the free tier limits, further operations of that type will fail with an error." https://developers.cloudflare.com/durable-objects/platform/pricing/ | Yes, but no CPU |
| Workers limits, wall time | Cron: 15 minutes. DO RPC/HTTP: "No hard limit while the caller stays connected to the Durable Object." | n/a |
| Workers limits, startup | Startup capped at 1 second; "Script startup exceeded CPU time limit" is error 10021. Page does not mention Python. | n/a |

## Q1. Does the 10 ms bind the call shapes?

- **(a) `scheduled()` handler.** **Documented** 10 ms on Free (table above). Observed 10 and 13 ms, `ok`.
- **(b) DO RPC (jsrpc) and (c) DO called from a Worker.** **Documented gap and conflict.** The DO table says 30 s, no plan split; the FAQ defers to Workers limits (10 ms on Free). A Free account can only use SQLite-backed DOs (documented), so there is no other class. Docs issue #35901 asks exactly this and is open, no staff reply as of the fetch. https://github.com/cloudflare/cloudflare-docs/issues/35901 (primary repo, but a user report, not an answer). **Inferred:** a called DO is its own invocation, so (b) and (c) have the same limit; the Worker caller's CPU is separate (Staging showed cron 13 ms vs DO 65 to 95 ms, consistent).
- **Enforcement style.** **Documented:** "Each isolate has some built-in flexibility to allow for cases where your Worker infrequently runs over the configured limit" and "If your Worker starts hitting the limit consistently, its execution will be terminated" (earlier research quotes the same paragraph; this fetch confirms the two sentences). So it is not documented as a hard kill at 10 ms per invocation; the tolerance is unquantified. "Infrequently" is undefined, and a 96-times-a-day cron at 65 to 95 ms is not obviously infrequent.
- **Outcome value.** **Documented:** exceeding gives Error 1102 "Worker exceeded resource limits" to HTTP clients, and the `exceededCpu` outcome in analytics, Logpush and tail ("The Worker invocation exceeded either its CPU limits"). https://developers.cloudflare.com/workers/runtime-apis/handlers/tail/ The outcome can differ from the response (for example a `waitUntil` task overrunning later). Cron and DO RPC have no client page, so only the outcome signals it. No changelog entry mentioning CPU limit enforcement was found in the changelog page fetched (it listed items up to 2026-12-03); that is a silence, not a promise.
- **Does `cpuTimeMs` match the limit's measure?** **Documented gap.** The Workers Logs page and the tail page do not define `cpuTimeMs`, `wallTimeMs`, `eventType`, `executionModel`, `jsrpc`. Nothing says the logged figure is the figure compared against the limit, or whether Python snapshot restore and instance init are included (the earlier research found no source for this either). **Inferred:** Staging DO 65 to 95 ms against 27 ms local suggests the logged figure includes per-invocation overhead (Python instance start, SQLite, timer callback) that local process CPU did not.
- **Plan check.** The Staging account's plan is unconfirmed. If it is on Paid, every observation above says nothing about Free. **This is the cheapest thing to settle.**

## Q2. Python Workers

- **Documented silence.** The Python Workers page ("how Python Workers work") gives no CPU limits, startup CPU rules or Free-plan notes. Its only CPU mention is that older Python versions may suffer "higher latency or CPU time usage". It describes a memory snapshot taken after top-level execution. https://developers.cloudflare.com/workers/languages/python/how-python-workers-work/
- The Workers limits page does not mention Python. The 1 second startup cap and 10 ms table are language-neutral as documented. **Inferred:** the snapshot makes startup cheap, but per-invocation instance init still costs CPU (earlier research read workerd source: a new Python instance per invocation).

## Q3. Why 30 s wall time (short)

- Repo code: `_fetch_and_store` wraps the stream in `asyncio.timeout(LEASE.total_seconds())` (`src/next_is_you/schedule_page_store.py` line 219), and `LEASE` is 30 s (issue #365 says a 30 s lease). Observed wall 30005 and 30001 ms matches 30 s to within a few ms. **Observed match.**
- Pyodide `WebLoop` (https://raw.githubusercontent.com/pyodide/pyodide/main/src/py/pyodide/webloop.py): `call_at` goes to `call_later`, which calls `scheduleCallback(...)` (a JS `setTimeout`) and never stores the timer id. `_timer_handle_cancelled` is a no-op ("we use browser setTimeout which handles cancellation automatically"); when the timer fires, `run_handle` sees `h.cancelled()` and returns. `clearTimeout` does not appear in the file. **Documented in source (as returned by the fetch).** So a cancelled `asyncio.timeout` leaves the JS timer pending until its deadline.
- Whether workerd keeps a DO RPC invocation open while a JS timer is pending: **not documented** (the DO base-class page is silent on pending timers and `waitUntil`; the limits page says wall time has "No hard limit while the caller stays connected"). **Inferred:** the cron caller returned in 0.6 to 1.1 s while the DO invocation logged 30 s, so the caller saw the result early and the DO side lingered until the timer fired. That fits the timer theory and rules out the RPC response itself waiting.
- Side effect to check: the timer callback and any lease-expiry code running at 30 s may add to the DO invocation's `cpuTimeMs`. Fix is separate (cancel via a path that does not leave a timer, or no `asyncio.timeout`; use `asyncio.wait_for` only if it too does not leave one, which is the same loop and so also leaves one).

## Q4. Decision input: adopt R2?

**(i) If the 10 ms is not enforced for this call shape.** Risk of relying on it: the docs promise only "infrequent" overrun tolerance and a 10 ms Free figure (Workers) or 30 s (DO table), and they conflict. Cloudflare could clarify the DO page to 10 ms, or tighten tolerance, without notice. Failure mode is documented: `exceededCpu`, with the read failing every 15 minutes on Staging, or per-visit reads failing on Production. Mitigation that costs nothing: Production runs would log `cpuTimeMs` and treat any `exceededCpu` as a stop signal (this repo already plans per-invocation acceptance). Not a reason to add R2 now, but a reason not to call the design "within limits".

**(ii) If enforced at 10 ms.** Design options (none verified on Staging):

| Design | Python per-chunk code touches the 7.9 MB? | Notes |
| --- | --- | --- |
| DO SQLite, 64 KiB BYOB reads (now) | Yes, 121 reads, then a Python copy into 1 MiB rows | ~27 ms local floor (BYOB measurement); fails 10 ms if enforced |
| R2 `put(key, upstream.body)` from the Python DO | No, if the JS proxy is passed unread (**inferred**, no doc or CPU figure) | R2 `put` needs known length (Content-Length or `FixedLengthStream`), otherwise it throws; needs R2 subscription checkout; free tier 10 GB-month, 1M Class A, 10M Class B per month (https://developers.cloudflare.com/r2/pricing/; the page is silent on whether a payment method is needed) |
| Small JS Worker or JS DO doing fetch and write | No Python at all; JS chunk reads are cheap but unmeasured | Adds a language and a Worker; SQLite write cost (~25 ms local with one `arrayBuffer()`) is unchanged, so only R2 removes it |
| Split across invocations (HTTP Range to NTUH, or part per call) | Yes per slice, but each slice has its own CPU (**inferred** from per-invocation limits) | Needs NTUH to honor Range (unknown, no Cloudflare doc can say), extra hospital requests; a 27 ms floor needs at least 3 slices, and 5+ for margin |
| Workers streams page: forward body unread | Not applicable: stores nothing | Docs say forwarding a subrequest body unread is "already optimal" |

Only R2 `put` of the unread body (or a JS equivalent) keeps Python per-chunk code and the SQLite write off the CPU meter, and even that is inferred. R2 also adds a billing relationship, and its `Content-Length` need is open for NTUH (the repo's earlier note: only the local test server was known to send one).

**Recommendation: keep the DO SQLite design as is, with these stated risks, and run probes before choosing R2.** Reasons: the docs do not establish a 10 ms bind for DOs, observed runs ended `ok` at 6 to 9 times the figure, and R2 adds a checkout step, a length requirement and an unmeasured CPU claim. Adopt R2 if probe 2 shows enforcement at 10 ms on Free for DO RPC, or if Production later logs `exceededCpu`.

**What a Staging measurement must show to confirm the recommendation:** (1) account plan is Free; (2) a deliberate CPU burn in a DO RPC survives past 10 ms (say 100 ms, 1 s) with `ok`, and the point where `exceededCpu` appears is known; (3) store step `cpuTimeMs` stays steady across at least 20 runs (not 2); (4) no `exceededCpu` across a day of cron runs. If (2) shows kills near 10 ms, switch to R2 and measure `put(body)` with a known length.

## Cheap experiments (each a small Staging deploy), by value

1. **Confirm the Staging account plan** (dashboard, no deploy). Everything else depends on it.
2. **CPU burn probe.** A Staging-only DO method burning a set CPU time in a Python loop (50, 200, 1000, 5000 ms), called by the cron, plus the same in `scheduled()` itself. Read `outcome` and `cpuTimeMs`. This answers (a), (b), (c) and the "tolerance" question directly.
3. **Timer probe.** Remove `asyncio.timeout` around the store step (or use a loop-less guard) and check the DO invocation wall drops from 30 s to about 1 s; confirms Q3 and shows the timer callback's CPU share.
4. **No-op DO RPC.** A DO method that returns immediately: baseline `cpuTimeMs` per invocation (Python instance init, cold and warm), to split the 65 to 95 ms between startup and work.
5. **Chunk and header log.** Log `Content-Length`, `Content-Encoding` and chunk sizes from the service-binding copy source (the ticket already asks for chunk info); needed before any R2 `put`.
6. **R2 `put(body)` probe**, only if probe 2 shows enforcement: needs the R2 subscription; measure CPU of `put(key, upstream.body)` with and without a known length.
7. **Range probe on the copy source** (not NTUH): whether asset serving honors Range, to test the slice-split design without extra hospital requests; NTUH Range support must be checked separately under ADR 0006 and #188 limits.

## What this does not prove

- Which CPU limit applies to a Free-plan DO RPC: unresolved in the docs and open in cloudflare-docs #35901.
- What "infrequently" and "consistently" mean in numbers.
- That Workers Logs `cpuTimeMs` is the metered figure, or whether it includes Python startup or snapshot restore.
- That the Staging account is on Free.
- That a pending JS timer keeps a DO invocation open (inferred from one match of 30 s and the cron's early return); the workerd source was not read.
- That R2 `put` of an unread body from Python costs under 10 ms, or that NTUH sends `Content-Length`.
- That NTUH honors HTTP Range.
- Nothing here is a live-provider measurement: Staging used a copy of the capture, not NTUH, and chunking from a real fetch may differ (#340).
