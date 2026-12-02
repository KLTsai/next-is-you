# Clinic schedule read in workerd: four approaches measured

Measured 2026-12-02 for [#340](https://github.com/KLTsai/next-is-you/issues/340) (slice 1 of [#188](https://github.com/KLTsai/next-is-you/issues/188), decision 5: measure first). Local integration only: local workerd on the captain's Mac, the committed #205 captures served from `127.0.0.1`, no request to NTUH, no Staging. Local workerd does not enforce the Free plan's 10 ms CPU limit, so every number is an estimate for choosing an approach, not a Free-plan measurement. The Staging CPU of the largest page belongs to #242.

## Answer

- **(c), the streamed read that drops modal markup and white space and scans cards, is far over 10 ms on 內科: 152 ms (median, net of the empty alarm) with the default stream reads, 81 ms with 64 KiB reads.** That is 8 to 15 times the bar, not too close to call. On 眼科 it is 49 ms and 25 ms. By decision 5 the bounded-steps follow-up is needed.
- **A bounded step that only fetches and stores the page also measured over 10 ms on 內科: 21 to 25 ms for (d)**, of which about 5 ms is the fetch into an `ArrayBuffer` and the rest is the SQLite write of 7.9 MB. Decision 5 says a bounded step over 10 ms stops the work and goes to the captain. Whether Cloudflare bills the SQLite write as isolate CPU is not known from this run (see Caveats).
- The cost of (c) is the Python work and the per-chunk reads, not the transfer: the request alone is about 0 ms, and `arrayBuffer()` of 7.9 MB is about 5 ms.
- Chunk size is the biggest lever on (b): the default stream delivered 1,932 chunks of about 4 KB and cost about 40 to 45 microseconds per chunk (78 ms for 內科 whether the bytes were copied into Python or not). Bring-your-own-buffer reads of 64 KiB made 126 chunks and cost 13 ms. The chunk size NTUH's real response gets on Cloudflare is not known.
- Python memory stays flat when streaming: the Pyodide heap stayed at its 30 MB starting size for (b), (c) and (d); `text()` grew it to 41.6 MB for 內科 and 36 MB for 眼科.

## Method

- Code: `research/spike-340/` (`worker.py`, a Python Durable Object `Spike` with one method per case; `driver.py`; `wrangler.jsonc`; raw `results.json`). Run with `uv run --with psutil python research/spike-340/driver.py 15`. The driver writes a temporary config at the repository root, because wrangler bundles `python_modules/` from the config's directory.
- Each measurement is one Durable Object alarm: `arm(case, url)` sets the alarm 5 ms ahead, the alarm runs the case once and stores its report, the driver polls until the report is back.
- CPU is the user plus system time of the `workerd` process, read with `psutil` before the arm and after the report, for each alarm. `Date.now()` and `performance.now()` do not advance during synchronous work in workerd, so the alarm cannot time itself. Each (page, case) runs on a fresh `wrangler dev` process: 5 empty-alarm warm-ups, 1 first run, 2 warm-ups of the case, then 15 alarms of an empty `noop` case and 15 of the case. The table gives the case median minus the `noop` median (the arm, poll and alarm overhead, 7.4 to 10.3 ms), and the range of the raw case values.
- Memory: the Pyodide heap (`HEAP8.length`) after the alarm, and the `workerd` RSS rise during the first run, sampled every 2 ms. The RSS rise is coarse (JavaScript heap and allocator reuse), so read it as an order of magnitude. Peak JavaScript memory is not observable from the alarm.
- Pages (CRLF kept as committed): 內科 `MED` 7,684,742 characters, 7,903,500 bytes, 485 clinics; 眼科 `OPH` 2,209,088 characters, 2,275,042 bytes, 136 clinics. The Python test server answers with a `Content-Length` and no compression.

## Results (net CPU in ms, median of 15; raw range in brackets)

| Case | 內科 MED | 眼科 OPH | Python heap after (MED / OPH) |
| --- | --- | --- | --- |
| (a) `text()`, body becomes a Python `str` | 28.0 [31.0 to 44.1] | 8.1 [14.5 to 23.7] | 41.6 / 36.0 MB |
| (b) default stream, bytes discarded in JavaScript | 77.8 [78.5 to 107.2] | 25.8 [28.5 to 46.9] | 30.0 / 30.0 MB |
| (b) default stream, each chunk copied to Python bytes | 76.4 [80.7 to 110.7] | 26.9 [30.8 to 41.6] | 30.0 / 30.0 MB |
| (b) 64 KiB reads, discarded in JavaScript | 12.8 [17.6 to 35.7] | 3.1 [9.7 to 16.7] | 30.0 / 30.0 MB |
| (c) default stream, drop modals and white space, card scan | 152.5 [151.8 to 184.6] | 48.5 [53.0 to 76.0] | 30.0 / 30.0 MB |
| (c) 64 KiB reads, same | 81.1 [83.7 to 97.9] | 25.0 [30.1 to 39.8] | 30.0 / 30.0 MB |
| (d) `arrayBuffer()` only, nothing stored | 4.7 [8.9 to 21.0] | 0.9 [7.9 to 12.1] | 30.0 / 30.0 MB |
| (d) `arrayBuffer()` into 1 SQLite row | 22.5 [23.0 to 39.4] | 5.1 [11.5 to 20.8] | 30.0 / 30.0 MB |
| (d) into 1 MiB rows | 24.8 [26.0 to 38.0] | 5.4 [12.0 to 22.4] | 30.0 / 30.0 MB |
| (d) into 4 MiB rows | 20.8 [24.7 to 31.5] | 4.6 [11.5 to 21.1] | 30.0 / 30.0 MB |
| Request, body cancelled unread | 0.3 | 0.0 | |

(c) found the same clinics as the committed parser: 485 cards, 11 days and 22 sessions on 內科; 136 cards, 11 days and 22 sessions on 眼科; the page's `</html>` end marker present; 350,172 characters kept of 7.68 M on 內科, 122,813 of 2.21 M on 眼科. This is a regex scan of the card fields, not the production parser, so it says what a cheap scan costs in Pyodide, not what the final read does.

Observed in passing:

- A 7.9 MB BLOB went into one SQLite row in local workerd without an error. The research of 2026-11-24 gives the Durable Object SQLite row limit as 8 MB, which a 7.9 MB page is within by 0.5 MB, and local workerd may not enforce it as the deployed runtime does. The follow-up ticket checks it before storing a page.
- The drop-and-scan Python work alone (c minus b with the same chunking) is about 68 ms for 內科 and 22 ms for 眼科, which is about 7 times and 2 times the 10 ms bar before any chunk reads.

## Caveats

- `workerd` process CPU includes work Cloudflare may not bill as isolate CPU: loopback socket reads, the SQLite write, garbage collection. The request-only and `arrayBuffer()` rows bound the transfer share (0 and 5 ms for 內科). The SQLite write share (about 18 ms for 內科) is the part to settle on Staging through #242's one pre-live read.
- The local server sends the page in one write with a `Content-Length`; NTUH's response may be chunked, compressed or paced, which changes the chunk count. (b) and (c) scale with the chunk count; (a) and (d) do not.
- The Pyodide slowdown against CPython is in these numbers: the same drop-and-scan costs about 25 ms in CPython on 內科 (2026-11-24 research) and about 68 ms here.
- Noise: the empty alarm's own cost moved between 7.4 and 10.3 ms across runs, and single alarms ran 5 to 20 ms above the median.

## Decision for #188

(c) does not fit one 10 ms invocation on 內科 even with 64 KiB reads, so decision 5 applies: build the bounded steps. The first step, fetching the page and storing it, already costs 21 to 25 ms on 內科 in local workerd, over the bar by itself. Decision 5 sends that case to the captain. The follow-up ticket carries the numbers.
