# Page-driven Start in local workerd

Measured 2026-12-07 for [#368](https://github.com/KLTsai/next-is-you/issues/368). Evidence: **local integration**. Local workerd (`wrangler dev` through `pywrangler`) on the captain's Mac, three Workers in one dev session: the main Worker in local test mode with the `SCHEDULE_READER` binding, the Staging reader config and the Staging copy source serving the committed 內科 capture (7,903,500 bytes). No request to NTUH. Not the Free plan, and not a phone network: the Staging figure is #242's.

## Method

A throwaway Playwright script (not committed) signed in as the synthetic organizer, saved a draft for 2026-12-08 on a clinic the capture lists, and pressed 重新檢查並開始. 內科 is not a registered department yet (#180), so it was added to the registry for the run only. Time is from the click until the page could be used again; round trips are the browser's own request timing.

CPU is the user plus system time of the `workerd` processes this dev session started (`psutil`), divided over 300 sequential requests from the page, three rounds per run. For the step request the department's read was already complete, so the reader object does one query and answers `done`: the figure is the main Worker's step request plus that near-empty Durable Object call, an upper bound for the main Worker alone.

## Press to started (11 runs)

| Figure | Value |
| --- | --- |
| Steps per read | 62 requests (1 store step, 61 scan steps at 128 KiB); the last scan step answers `done` |
| Press to started | 0.8 to 1.4 s (limit 30 s) |
| Step requests answered | all 200, in every run |
| Median step round trip, per run | 9.3 to 15.0 ms |
| Slowest step round trip, per run | 61 to 138 ms |
| `exceededCpu` in the log | none |

## CPU per request (6 runs, 3 rounds each, ms)

| Request | Median | Range |
| --- | --- | --- |
| `GET /api/healthz` (no sign-in, no binding) | 3.7 | 2.7 to 5.9 |
| `GET /api/organizer/visits` (existing page poll) | 6.0 | 4.5 to 7.6 |
| `POST /api/organizer/schedule-read` | 6.0 | 4.5 to 8.5 |

Every round of the step request is at or below 10 ms. It is process CPU, not isolate CPU, and local workerd enforces no limit. The store step's main-Worker request, which also asks the send gate once, and the scan steps were not isolated for CPU. The deployed baseline in `docs/HTTPS-SERVICE.md` (about 14 ms median for a Python main-Worker invocation) is a different measurement and is not compared as a number.
