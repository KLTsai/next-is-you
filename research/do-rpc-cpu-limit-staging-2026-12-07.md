# Durable Object RPC CPU limit on Staging (Free plan), 2026-12-07

Evidence for #380 (parent #346). Label: **live provider, Staging only** (Free plan, confirmed by the captain 2026-12-07). Production was not measured.

## Question

The documented Workers Free figure is 10 ms of CPU per invocation, but the Durable Object docs conflict on whether it applies to a Durable Object RPC (cloudflare-docs#35901). The store step (#365) ran at 65 ms warm and 95 ms cold with outcome `ok`. At what CPU is a Durable Object RPC actually stopped?

## Method

- A throwaway Python Worker with its own name and its own SQLite-backed Durable Object, reached through a temporary `workers.dev` URL. It held no data.
- `GET /burn?iters=N` called `Burner.burn(N)` by RPC. The method touched SQLite once, then ran a pure-Python loop of N iterations and returned.
- `wrangler tail --format json` gave one entry per invocation with `cpuTime`, `wallTime` and `outcome`. The Durable Object RPC entries (`executionModel: durableObject`) are the ones below. The front Worker's own fetch used 3 to 24 ms CPU.
- The clock in workerd does not advance during synchronous work, so a level is an iteration count, not milliseconds. A calibration run measured about 120 to 130 ms CPU per million iterations. The ladder used 8,000 iterations per target millisecond, so the measured CPU came out about 15% below the nominal level at the high levels. The table shows measured values.
- Three runs per level, spaced 2 s apart. The probe Worker was deleted afterwards (`wrangler delete`; the Worker no longer exists and the URL returns 404).
- Raw material: 28 Durable Object invocations (7 calibration calls plus the 21 ladder calls), all `ok`.

## Result

| Level (nominal ms) | Iterations | Runs | `cpuTimeMs` per run | `wallTimeMs` per run | Outcome |
| --- | --- | --- | --- | --- | --- |
| 50 | 400,000 | 3 | 101, 70, 43 | 145, 110, 85 | ok |
| 100 | 800,000 | 3 | 86, 86, 83 | 127, 128, 124 | ok |
| 250 | 2,000,000 | 3 | 214, 208, 215 | 251, 249, 252 | ok |
| 500 | 4,000,000 | 3 | 421, 424, 426 | 462, 466, 467 | ok |
| 1,000 | 8,000,000 | 3 | 856, 842, 822 | 894, 883, 865 | ok |
| 2,000 | 16,000,000 | 3 | 1,699, 1,719, 1,717 | 1,764, 1,772, 1,773 | ok |
| 5,000 | 40,000,000 | 3 | 4,266, 4,502, 4,639 | 4,373, 4,662, 4,799 | ok |

All 21 ladder calls returned HTTP 200.

**No level up to about 4.6 s of CPU stopped a Durable Object RPC on Staging (Free plan).** There was no `exceededCpu` outcome and no exception. The store step's 65 to 95 ms is far inside what was measured.

## What this does and does not show

- It shows the Free-plan 10 ms figure is not enforced per Durable Object RPC invocation at least up to 4.6 s on this account today. That agrees with the Durable Object limits table (30 s, no plan split) and not with the FAQ sentence.
- It does not show the limit is absent. Cloudflare says a Worker is stopped when it "consistently" hits the limit, and the behavior can change without notice. The first 50 ms level run (101 ms against a 50 ms target) is noisy, possibly warm-up, and also passed.
- It does not cover Production, Promote or Live, the cron handler (its own limit was not in question), or a Durable Object invoked from a different shape of caller than a Worker fetch.
- `cpuTime` is reported in whole milliseconds.

## Use in #346

The margin that decides "keep the Durable Object SQLite store step or move to R2" is measured: the store step's 95 ms cold run is about 2% of the highest CPU tried (4,639 ms) without a stop. The decision is the captain's and is recorded in #346.
