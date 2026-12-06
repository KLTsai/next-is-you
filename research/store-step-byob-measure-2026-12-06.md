# Store step with 64 KiB BYOB reads: local measurement

Measured 2026-12-06 for [#365](https://github.com/KLTsai/next-is-you/issues/365). Evidence: **local integration**. Local workerd on the captain's Mac, the committed 內科 capture served by the copy-source Worker through a service binding, no request to NTUH, no Staging, not the Free plan. Local workerd does not enforce the 10 ms bar, and process CPU may include work Cloudflare does not bill as isolate CPU (loopback, SQLite write, GC). Method follows `research/ntuh-schedule-read-measure-2026-12-02.md` (#340).

## Answer

- Switching `_response_bytes` to a 64 KiB BYOB read cuts the store step from about **85 ms to about 27 ms net CPU** locally (1,930 chunks to 121). That is a 3x cut, not "near 10 ms".
- The remaining ~27 ms is mostly not per-chunk Python: #340 measured `arrayBuffer()` into 1 MiB SQLite rows at about 25 ms with a single read, so the 7.9 MB SQLite write plus byte copies is the floor for this design. BYOB cannot go below it.
- Verdict: adopt it (it removes about 58 ms and costs 17 lines), but do not expect it to clear the 10 ms bar locally. Whether the SQLite write is billed as CPU is still a Staging question (#346).
- Rows are byte-identical: 7,903,500 bytes, 8 rows, and the SHA-256 of the streamed bytes equals the committed capture `tests/fixtures/hospitals/ntuh_captures/schedule_med_2026-11-25_1015.html` (fcdaf909...55ae). Checked with a temporary hash in the store loop, since removed.

## Method

- `uv run pywrangler dev -c reader-worker.staging.jsonc -c copy-source-worker.staging.jsonc --port 8793 --inspector-port 9293 --test-scheduled`, one dev process for the whole session, code hot-reloaded between cases.
- Each run: `GET /cdn-cgi/handler/scheduled?cron=*/15+*+*+*+*` (the Staging cron path: `read_copy_once` then `store_page_rpc`), one at a time.
- CPU: user plus system time of this dev process's `workerd` processes, read with `psutil` before and after each request. Per case: 3 scheduled warm-ups, 5 noop warm-ups, 20 requests to a 404 path (`/nothing`, the noop baseline), 20 scheduled requests. Reported: median of the scheduled runs minus median of noop, and the raw range. The `schedule_page_read` log line gives bytes, rows and chunks.
- The scheduled request returns when the read finishes, so wall time is the request time.

## Results (內科 MED, 7,903,500 bytes, 8 rows)

| Case | Chunks (min to max bytes) | Net CPU median (ms) | Raw range (ms) | Wall median (ms) |
| --- | --- | --- | --- | --- |
| Current code, default reader (first run) | 1,930 (2,316 to 4,096) | 80.7 (15 runs) | 77.5 to 99.5 | 87 |
| Current code, default reader (rerun, after) | 1,930 (2,316 to 4,096) | 85.0 | 80.9 to 104.3 | 87 |
| BYOB 16 KiB | 483 (6,412 to 16,384) | 40.4 | 38.0 to 65.6 | 42 |
| BYOB 64 KiB | 121 (39,180 to 65,536) | 26.0 / 26.9 / 26.8 / 28.0 | 22.6 to 52.6 | 29 to 33 |
| BYOB 256 KiB | 121 (39,180 to 65,536) | 28.2 | 25.3 to 45.9 | 31 |

- The noop baseline was 0.5 to 1.5 ms, much lower than #340's 7 to 10 ms (no Durable Object alarm round trip here).
- 256 KiB reads still returned at most 65,536 bytes: the source stream hands out 64 KiB at most (the asset Worker's chunking), so a larger buffer changes nothing here. Real NTUH chunking on Staging may differ.
- Sensitivity: per-chunk cost is about 20 microseconds at 16 KiB and 64 KiB alike, so the cost is roughly (chunk count) x (constant) plus a floor of about 20 to 25 ms. 16 KiB is clearly worse; 64 KiB is at the floor.

## What changed

- `src/next_is_you/ntuh_reader.py`: `_response_bytes` now takes `getReader({mode: "byob"})` and reads into a 64 KiB `Uint8Array`, reusing the buffer each read returns (a BYOB read transfers the buffer). `READ_BYTES = 65_536`. The cancel-on-unfinished behaviour is kept.
- `tests/test_schedule_copy_source.py`: the fake body, reader and view now follow the BYOB shape, `js` and `pyodide.ffi` are stubbed in `sys.modules`, and two tests were added (64 KiB reads with buffer reuse; an unfinished read cancels the body).
- `_response_bytes` is used only by `page_from_response(..., stream=True)`, which only the store step requests (`PageRequest.stream`). `WorkersFetcher` and `CopySourceFetcher` both call it, so the change reaches the real NTUH fetch too, but no other reader streams, so no other behaviour changes.

## Caveats

- Local workerd, not the Free plan; figures are for choosing, not a Free-plan measurement.
- The service binding on Staging and NTUH's real response may chunk differently (chunked transfer, compression, pacing). If NTUH sends smaller pieces, BYOB still reads whatever is available per call, so the chunk count could stay high.
- A BYOB read may return fewer bytes than the buffer holds; the code handles that (it yields what arrived).
- The per-run raw range reaches 52 ms at times, so a single Staging read may land far above the median.
- Net figures between sessions differ (80.7 and 85.0 for the same code), so compare within one run of the session only.

## Verdict

- Worth adopting: about 58 ms saved locally for a small change, and the repo's recommended first step before R2 (`research/store-step-r2-fit-2026-12-06.md`).
- Not enough alone to meet 10 ms locally (about 27 ms). Staging decides whether the SQLite write counts; if it does, R2 `put` of the body (needs a known length) is the next candidate.
- Separate ticket or same? The edit sits in `_response_bytes`, which `WorkersFetcher` shares with the real NTUH path, so it changes the production stream read. It is small and has no other callers, so it can ride with #365, but a separate ticket is the safer split if the captain wants the shared fetcher change reviewed on its own.
