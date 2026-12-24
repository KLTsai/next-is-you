import assert from "node:assert/strict";
import test from "node:test";

import { runPreLiveScheduleRead, stepFigures } from "../src/pre-live-schedule.js";

test("the figures are the step count, the median and the slowest round trip", () => {
  assert.deepEqual(stepFigures(1000.4, [300, 100, 200]), { total_ms: 1000, steps: 3, median_ms: 200, slowest_ms: 300 });
  assert.deepEqual(stepFigures(900, [100, 400, 200, 300]), { total_ms: 900, steps: 4, median_ms: 250, slowest_ms: 400 });
  assert.deepEqual(stepFigures(5, []), { total_ms: 5, steps: 0, median_ms: 0, slowest_ms: 0 });
});

test("a run drives the steps, times each one and ends with the figures", async () => {
  let clock = 0;
  const answers = [["reading", 100], ["reading", 300], ["done", 200]];
  const finished = [];
  const record = await runPreLiveScheduleRead({
    now: () => clock,
    start: async () => ({ outcome: "running", schedule_read: { since: "then" } }),
    step: async () => {
      const [read, took] = answers.shift();
      clock += took;
      return { read };
    },
    finish: async (since, figures) => {
      finished.push([since, figures]);
      return { outcome: "schedule_read" };
    },
  });

  assert.deepEqual(record, { outcome: "schedule_read" });
  assert.deepEqual(finished, [["then", { total_ms: 600, steps: 3, median_ms: 200, slowest_ms: 300 }]]);
});

test("a start with nothing to step answers as it is", async () => {
  const record = await runPreLiveScheduleRead({ start: async () => ({ outcome: "refused" }) });
  assert.deepEqual(record, { outcome: "refused" });
});
