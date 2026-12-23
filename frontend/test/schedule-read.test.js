import assert from "node:assert/strict";
import test from "node:test";

import { OrganizerApiError } from "../src/organizer-api.js";
import { withScheduleRead } from "../src/schedule-read.js";

const TARGET = { hospital: "ntuh-main", department_code: "MED" };
const READ_NEEDED = { state: "draft", schedule_read: TARGET };

// A fake clock that a step or a wait moves.
function scripted({ starts, steps = [], stepTakes = 100 }) {
  const calls = [];
  let time = 0;
  return {
    calls,
    options: {
      ask: async (scheduleRead) => {
        calls.push(scheduleRead ? `start:${scheduleRead}` : "start");
        const answer = starts.shift();
        if (answer instanceof Error) throw answer;
        return answer;
      },
      step: async (target) => {
        assert.deepEqual(target, TARGET);
        calls.push("step");
        time += stepTakes;
        const answer = steps.length > 1 ? steps.shift() : steps[0];
        if (answer instanceof Error) throw answer;
        return { read: answer };
      },
      onReading: () => calls.push("reading"),
      now: () => time,
      wait: async (ms) => { time += ms; },
    },
  };
}

test("a Start that needs no read is sent once", async () => {
  const { calls, options } = scripted({ starts: [{ state: "active" }] });
  assert.deepEqual(await withScheduleRead(options), { state: "active" });
  assert.deepEqual(calls, ["start"]);
});

test("the page steps the read until it is done, then sends Start", async () => {
  const { calls, options } = scripted({
    starts: [READ_NEEDED, { state: "active" }],
    steps: ["reading", "waiting", "done"],
  });
  assert.deepEqual(await withScheduleRead(options), { state: "active" });
  assert.deepEqual(calls, ["start", "reading", "step", "step", "step", "start:done"]);
});

test("the last ask names the read the page stepped, however the steps ended", async () => {
  for (const [ending, stepTakes] of [["done", 100], ["unfinished", 31_000]]) {
    const { options } = scripted({ starts: [], steps: ["done"], stepTakes });
    const asks = [];
    options.ask = async (...ask) => {
      asks.push(ask);
      return asks.length === 1 ? READ_NEEDED : { state: "active" };
    };
    await withScheduleRead(options);
    assert.deepEqual(asks, [[], [ending, TARGET]]);
  }
});

test("a read not complete in 30 s stops the steps and reports it unfinished", async () => {
  const refusal = new OrganizerApiError(503, "schedule_read_unfinished");
  const { calls, options } = scripted({
    starts: [READ_NEEDED, refusal],
    steps: ["reading"],
    stepTakes: 10_000,
  });
  await assert.rejects(withScheduleRead(options), refusal);
  assert.deepEqual(calls, ["start", "reading", "step", "step", "step", "start:unfinished"]);
});

test("a step that does not answer is abandoned at the limit", async () => {
  const refusal = new OrganizerApiError(503, "schedule_read_unfinished");
  const { options } = scripted({ starts: [READ_NEEDED, refusal] });
  options.step = () => new Promise(() => {});
  options.now = undefined;
  await assert.rejects(withScheduleRead({ ...options, now: Date.now, limitMs: 20 }), refusal);
});

test("the unfinished text still shows when reporting it fails", async () => {
  const { options } = scripted({
    starts: [READ_NEEDED, new TypeError("network")],
    steps: ["reading"],
    stepTakes: 31_000,
  });
  await assert.rejects(withScheduleRead(options), { code: "schedule_read_unfinished" });
});

test("a step lost to the network is asked again", async () => {
  const { calls, options } = scripted({
    starts: [READ_NEEDED, { state: "active" }],
    steps: [new TypeError("network"), "done"],
  });
  await withScheduleRead(options);
  assert.deepEqual(calls, ["start", "reading", "step", "step", "start:done"]);
});

test("a signed-out step stops the Start", async () => {
  const signedOut = new OrganizerApiError(401, "request_failed");
  const { options } = scripted({ starts: [READ_NEEDED], steps: [signedOut] });
  await assert.rejects(withScheduleRead(options), signedOut);
});
