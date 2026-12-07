# Scan step CPU in local workerd

Measured 2026-12-07 for [#366](https://github.com/KLTsai/next-is-you/issues/366). Evidence: **local integration**. Local workerd (`pywrangler dev` with the Staging reader config and the copy source), the committed 內科 capture (7,903,500 bytes), no request to NTUH, not the Free plan.

Method: a temporary, uncommitted `/measure/step` route on the reader Worker's `fetch` called one `scan_step_rpc` per request. CPU is the user plus system time of all `workerd` processes (`psutil`) around each request, minus a `/nothing` request's CPU measured before and after each run. A step cannot be repeated (compare-and-advance), so each step is measured once per run.

## Results (STEP_BYTES = 128 KiB, 61 steps)

- Mean net CPU per step request, 15 runs: median 10.8 ms, range 8.1 to 14.4 ms.
- The last step (completeness check, cards row, deletion of the 8 page rows and the older read) ranged 6 to 41 ms.
- A first pass subtracting one baseline for the whole run gave per-step medians of 4 to 5 ms with single steps up to 10 ms; the baseline moved between 2.5 and 11.7 ms between passes, so that pass is noise-limited.
- A run with 32 KiB steps (242 steps) was unusable: the dev server reloaded `workerd` and the baseline drifted (mean net between -12 and +12 ms).

## What it says

- Process CPU per request is not isolate CPU: it includes the HTTP request, the Durable Object RPC and the SQLite calls. The scan itself was about 10 microseconds per KB in #340, about 1.3 ms for 128 KiB, so most of a step's cost looks like fixed cost per request, not per byte.
- Every step at or below 10 ms is **not** shown locally: the mean is about 10.8 ms and the last step is above it in some runs. This box goes back to the captain with these figures, and Staging's per-invocation CPU decides it.
