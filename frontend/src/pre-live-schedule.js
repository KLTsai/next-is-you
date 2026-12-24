// The captain's stepped read of a clinic schedule page (#427): the page drives it
// as Start does and times it, for the wall-time figure measured before going live.

import { finishPreLiveRead, startPreLiveRead, stepScheduleRead } from "./organizer-api.js";
import { withScheduleRead } from "./schedule-read.js";

// The server's whole time box; Start's own 30 s limit is what is measured against.
export const PRE_LIVE_SCHEDULE_LIMIT_MS = 60_000;

export function stepFigures(totalMs, roundTrips) {
  const sorted = [...roundTrips].sort((a, b) => a - b);
  const middle = sorted.length / 2;
  const median = sorted.length ? (sorted[Math.floor(middle - 0.5)] + sorted[Math.floor(middle)]) / 2 : 0;
  return {
    total_ms: Math.round(totalMs),
    steps: sorted.length,
    median_ms: Math.round(median),
    slowest_ms: Math.round(sorted.at(-1) ?? 0),
  };
}

export async function runPreLiveScheduleRead({
  start = () => startPreLiveRead({ page: "schedule" }),
  step = (target, signal) => stepScheduleRead(target, { signal }),
  finish = finishPreLiveRead,
  now = () => performance.now(),
  ...limits
} = {}) {
  const pressed = now();
  const roundTrips = [];
  return withScheduleRead({
    limitMs: PRE_LIVE_SCHEDULE_LIMIT_MS,
    ...limits,
    now,
    ask: (ended, target) => (ended ? finish(target.since, stepFigures(now() - pressed, roundTrips)) : start()),
    // A step that fails or is given up on still took its time.
    step: async (target, signal) => {
      const asked = now();
      try {
        return await step(target, signal);
      } finally {
        roundTrips.push(now() - asked);
      }
    },
  });
}
