# Is R2 the right store for the clinic schedule page? Fit check for #365 and #346

Researched 2026-12-06 for [#365](https://github.com/KLTsai/next-is-you/issues/365) and [#346](https://github.com/KLTsai/next-is-you/issues/346). Sources are Cloudflare docs fetched on that date (fetches summarized by a small model, so quotes are as returned, not byte-checked). Each claim is labeled **documented** (a Cloudflare page says it) or **inferred** (reasoned from documented facts or from the repo's own measurements). Local measurements come from `research/ntuh-schedule-read-measure-2026-12-02.md` (#340), local workerd, not a Free-plan figure.

## Conclusion

- R2 is a fit for the intent (object storage for one multi-MB body), but it is not needed for the stated problem yet: the open question is CPU of the store step, and R2 only helps if a native stream pipe skips per-chunk Pyodide reads (inferred, never documented).
- R2 has two Free-plan costs the ticket already named: an R2 subscription checkout, and usage billed past the free tier.
- Recommended order: (1) DO SQLite with 64 KiB BYOB reads, measured on Staging (#340 saw about 13 ms vs 78 ms for the same read); (2) R2 `put(key, response.body)` if (1) is over 10 ms and the origin sends `Content-Length`; (3) a scan with no storage only if the scan itself moves native (HTMLRewriter, JS side).
- Cache API and KV do not fit (Cache API is per data center and not durable; KV Free writes are 1,000 per day, and a single value is allowed up to 25 MiB).

## Options compared

| Option | Fits intent | Per-chunk Python CPU | Free-plan limits | Consistency | Verdict |
| --- | --- | --- | --- | --- | --- |
| R2 `put(key, body)` | Yes: object storage for a whole body | None if the stream is piped natively (inferred); needs known length | 10 GB-month, 1M Class A, 10M Class B per month; needs R2 subscription checkout | Strong read-after-write; 1 write per second per key | Good fallback; costs a payment step; unproven on Staging |
| DO SQLite rows, 64 KiB BYOB reads | Partly: DO storage is for state, 8 MB row cap fits 1 MiB rows | About 126 reads instead of 1,930 (13 ms vs 78 ms local, #340); SQLite write adds more | 100,000 rows written per day, 5 GB total; no payment | Strong, transactional | Try first; measure on Staging |
| DO SQLite rows, default reader | Same | About 91 ms local (1,930 chunks) | Same | Same | Fails the 10 ms bar |
| DO KV API | Weak: key plus value capped | Same read cost | Key+value 8 MB on SQLite-backed objects | Strong | No gain over SQL rows |
| Workers KV | Weak: config-style data, value up to 25 MiB | Same read cost unless piped | 100,000 reads, 1,000 writes per day, 1 GB; 1 write per second per key | Not stated on the fetched pages | Not a fit |
| Cache API | No: a cache, not a store | Same | Object up to 512 MB; calls share the 50 subrequest quota | Per data center; no replication | Not a fit |
| Stream-through scan, no storage | Yes if the scan is native | Python scan measured 81 to 152 ms (#340) | none | n/a | Only with HTMLRewriter-class native parsing; not a Python path |

## 1. R2 purpose and fit

- R2 `put()` accepts `ReadableStream | ArrayBuffer | ArrayBufferView | string | null | Blob`. A `ReadableStream` must have a known length (for example a request body with `Content-Length`) or be the readable half of a `FixedLengthStream`; otherwise it throws `Provided readable stream must have a known length`, including chunked bodies. Workaround: buffer with `arrayBuffer()` first. **Documented.** https://developers.cloudflare.com/r2/api/workers/workers-api-reference/
- `get()` returns `R2ObjectBody` with `body` as a `ReadableStream`; one byte range is supported (offset/length or suffix); a missing or multi-range header reads the whole object. **Documented.** Same URL.
- Consequence for #365: `bucket.put(key, upstream.body)` works only if NTUH's response has `Content-Length`. The #340 test server had one; the real NTUH response and the Staging service-binding copy are not known to. **Inferred risk.** If absent, the fallback is `arrayBuffer()` (about 5 ms in #340, but holds 7.9 MB of memory against the 128 MB cap) or a `FixedLengthStream`, which needs a length from somewhere.
- Whether the pipe avoids per-chunk Pyodide reads: the streams page says a Worker that forwards a subrequest response body without reading it already has optimal body handling. **Documented** for forwarding to a client. https://developers.cloudflare.com/workers/runtime-apis/streams/ That `put()` consumes a body natively with no JS-side reads is **inferred**; no page states CPU for it.
- Python Workers: the Python page lists R2 as a binding family, and the FFI page shows only KV usage, with nothing on R2, streams, or avoiding copies into Python. **Documented gap.** https://developers.cloudflare.com/workers/languages/python/ and https://developers.cloudflare.com/workers/languages/python/ffi/ Passing `response.body` (a JS proxy) straight to `env.BUCKET.put(...)` without reading it is **inferred** to work, since the FFI exposes JS objects directly. The DO that holds the store step would need its own R2 binding (**inferred**).

## 2. R2 Free plan limits and pricing

- Free tier: 10 GB-month storage, 1 million Class A, 10 million Class B per month; egress free via the Workers API; free tier applies to Standard storage only. **Documented.** https://developers.cloudflare.com/r2/pricing/ `PutObject` is Class A, `GetObject` Class B (same page). One read of one page is a few operations; the quota is not the issue (**inferred**).
- Account requirement: "You need a Cloudflare account with an R2 subscription", added through the dashboard checkout flow; usage is billed monthly past the free allowance. **Documented.** https://developers.cloudflare.com/r2/get-started/ Whether a card is required at checkout is not stated on the fetched pages (#346 decision 1 says a subscription checkout is needed). **Flag: this is the Free-plan blocker the captain already named; overage is billed, unlike a DO limit that errors.**
- Limits: 5 TiB per object, 5 GiB single-part upload, 1 write per second per key (extra concurrent writes get HTTP 429), 1,024-byte keys, 8,192 bytes of metadata. **Documented.** https://developers.cloudflare.com/r2/platform/limits/ Reusing one key per department page would hit the 1 per second write rate only on rapid rewrites (**inferred**).
- Consistency: strongly consistent read-after-write globally and strongly consistent listing; last writer wins. **Documented.** https://developers.cloudflare.com/r2/reference/consistency/

## 3. Workers limits and CPU accounting

- Free: 10 ms CPU per HTTP request and per cron trigger; 128 MB memory; 50 subrequests. Paid default CPU is 30 s. **Documented.** https://developers.cloudflare.com/workers/platform/limits/
- "Waiting on network requests (such as `fetch()` calls, KV reads, or database queries) does not count toward CPU time." **Documented.** Same URL. So the 7.9 MB transfer wait is free; the per-chunk Python reads are executed CPU and are billed (**inferred**, consistent with #340's 78 ms vs 13 ms by chunk size).
- Whether native stream piping or a SQLite write counts as CPU: the Workers pricing page never defines CPU time and does not say. **Documented gap.** https://developers.cloudflare.com/workers/platform/pricing/ #346 already notes this; it can only be answered on Staging.
- The Python Workers docs fetched give no CPU or memory limits; they warn older Python versions may have "higher latency or CPU time usage". **Documented.** https://developers.cloudflare.com/workers/languages/python/how-python-workers-work/
- Service binding calls count toward the subrequest limit and a 32-invocation cap per request. **Documented.** https://developers.cloudflare.com/workers/runtime-apis/bindings/service-bindings/

## 4. Durable Object storage

- SQLite-backed objects: max string, BLOB or row size 8 MB; with the KV API key plus value cannot exceed 8 MB; 10 GB per object on Paid; Free accounts get 5 GB total. **Documented.** https://developers.cloudflare.com/durable-objects/platform/limits/ The 8 MB figure (not 2 MB) is the current page; the BLOB cap applies at the same value.
- Free plan DO: 100,000 requests per day, 5 million rows read, 100,000 rows written, 5 GB SQL data. **Documented.** https://developers.cloudflare.com/durable-objects/platform/pricing/ A 7.9 MB page in 1 MiB rows is about 8 rows written per read, so 100,000 rows per day is not a binding limit at household scale (**inferred**). Over the limit, requests error rather than bill (matches #346 decision 1).
- Intended use: "a compute with storage building block", private, transactional, strongly consistent state; no guidance on blobs or R2 on that page. **Documented.** https://developers.cloudflare.com/durable-objects/best-practices/access-durable-objects-storage/ Storing a transient 7.9 MB page there is a stretch of intent but within documented limits (**inferred**).

## 5. Alternatives

- **Cache API:** works on custom domains; contents do not replicate outside the data center; `cache.put` returns 413 if the response is too large; max object 512 MB; calls share the 50-subrequest quota. **Documented.** https://developers.cloudflare.com/workers/runtime-apis/cache/ and the limits page. Eviction is not described there. A cache that can miss does not suit a stored page that a later step must read.
- **KV:** Free 100,000 reads and 1,000 writes per day, 1 GB, 1 write per second per key, 25 MiB value. **Documented.** https://developers.cloudflare.com/kv/platform/limits/ Eventual consistency is not on the fetched page, so it is a known property I did not verify here.
- **Stream through (`new Response(upstream.body)`):** documented as optimal for forwarding, but it stores nothing and a later step cannot rescan. https://developers.cloudflare.com/workers/runtime-apis/streams/
- **HTMLRewriter:** "zero-copy streaming parsing", handlers on elements, comments and text; text arrives in chunks you must concatenate. JS API only on the fetched page; Python is not mentioned and its memory behavior is not described. **Documented.** https://developers.cloudflare.com/workers/runtime-apis/html-rewriter/ A Python handler per element would pay a Pyodide call per callback (**inferred**).
- **BYOB reader:** the streams page links BYOB but does not describe it; the 64 KiB BYOB result is the repo's own measurement (13 ms vs 78 ms, #340). Workflows and Queues: not fetched; their per-step limits would still apply to the same 10 ms bar (**not verified**).

## 6. Avoiding whole-page storage

- What #346 needs: the scan steps (#366) read a stored page in byte-bounded slices because a Python scan costs 81 to 152 ms on 內科; the fetch cannot be split across invocations. A scan as the body arrives is one invocation, so it fails the 10 ms bar unless the scan is native. **Inferred** from #346 and #340.
- HTMLRewriter is the only documented native streaming parse, but it is JS and is a different language from the repo's scanner (`ClinicScheduleScan`, #341), and the page needs a modal-markup drop plus an end-marker completeness check (#188 decision 3). Not evaluated.
- A ranged fetch of the NTUH origin: no Cloudflare document can say whether the hospital honors `Range`; it needs an origin test (and ADR 0006 / #188 decision 7 limit requests to NTUH).

## What this does not prove

- That `bucket.put(key, upstream.body)` from a Python Worker costs under 10 ms: no source states CPU for native piping; needs a Staging measurement (top item).
- Whether NTUH, and the Staging service-binding copy, send `Content-Length` (R2 `put` needs it); the chunk sizes on Cloudflare are unknown (#340).
- Whether SQLite writes count as isolate CPU (#346 notes the same gap).
- Whether the R2 subscription checkout needs a card on the Free plan; the fetched pages do not say.
- That Python Workers can pass a JS stream to an R2 binding unread: no doc example.
- KV consistency, Cache API eviction, Workflows and Queues limits, and HTMLRewriter use from Python: not confirmed from a fetched page.
- Fetches were summaries from a small model; a quote worth acting on should be rechecked on the page.
