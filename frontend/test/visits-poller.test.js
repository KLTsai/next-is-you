import test from "node:test";
import assert from "node:assert/strict";
import { createVisitsPoller } from "../src/visits-poller.js";

// A fake clock: timers fire only when the test advances time.
function harness({ hidden = false } = {}) {
  let now = 0;
  let nextId = 1;
  const timers = new Map();
  const polls = [];
  let answer = { stopping: true, interrupted: false };
  let pending = null;
  const env = {
    hidden,
    holdPolls: false,
    failPolls: false,
  };
  const poller = createVisitsPoller({
    poll: () => {
      polls.push(now);
      if (env.holdPolls) return new Promise((resolve) => { pending = resolve; });
      return Promise.resolve(env.failPolls ? null : answer);
    },
    isHidden: () => env.hidden,
    setTimer: (fn, ms) => {
      const id = nextId++;
      timers.set(id, { at: now + ms, fn });
      return id;
    },
    clearTimer: (id) => timers.delete(id),
  });
  async function advance(ms) {
    const target = now + ms;
    for (;;) {
      const due = [...timers.entries()].filter(([, t]) => t.at <= target).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      now = due[1].at;
      timers.delete(due[0]);
      due[1].fn();
      await settle();
    }
    now = target;
  }
  async function settle() {
    for (let i = 0; i < 5; i++) await Promise.resolve();
  }
  return {
    poller, env, polls, advance, settle,
    setAnswer: (next) => { answer = next; },
    release: () => pending?.(answer),
    timerCount: () => timers.size,
    now: () => now,
  };
}

const gaps = (polls) => polls.slice(1).map((at, i) => (at - polls[i]) / 1000);

test("while a visit stays stopping the waits are 2, 4, 8, 16, 32, then 60 seconds", async () => {
  const h = harness();
  h.poller.answered({ stopping: true, interrupted: false });
  await h.advance(2000);
  await h.advance(4000);
  await h.advance(8000);
  await h.advance(16000);
  await h.advance(32000);
  await h.advance(60000);
  await h.advance(60000);
  assert.deepEqual([h.polls[0], ...gaps(h.polls)].map((v, i) => (i === 0 ? v / 1000 : v)), [2, 4, 8, 16, 32, 60, 60]);
});

test("no timer runs while no visit is stopping", async () => {
  const h = harness();
  h.poller.answered({ stopping: false, interrupted: false });
  assert.equal(h.timerCount(), 0);
  await h.advance(10 * 60 * 1000);
  assert.equal(h.polls.length, 0);
});

test("a stopping visit that finished ends the polling and resets the waits", async () => {
  const h = harness();
  h.poller.answered({ stopping: true, interrupted: false });
  await h.advance(2000);
  await h.advance(4000);
  h.setAnswer({ stopping: false, interrupted: false });
  await h.advance(8000);
  assert.equal(h.polls.length, 3);
  assert.equal(h.timerCount(), 0);
  h.poller.answered({ stopping: true, interrupted: false });
  const before = h.polls.length;
  await h.advance(2000);
  assert.equal(h.polls.length, before + 1);
});

test("pressing Stop starts again at 2 seconds", async () => {
  const h = harness();
  h.poller.answered({ stopping: true, interrupted: false });
  for (const wait of [2000, 4000, 8000, 16000]) await h.advance(wait);
  const before = h.polls.length;
  h.poller.stopPressed();
  h.poller.answered({ stopping: true, interrupted: false });
  await h.advance(1999);
  assert.equal(h.polls.length, before);
  await h.advance(1);
  assert.equal(h.polls.length, before + 1);
  await h.advance(4000);
  assert.equal(h.polls.length, before + 2);
});

test("during a send interruption every wait is 60 seconds", async () => {
  const h = harness();
  h.setAnswer({ stopping: true, interrupted: true });
  h.poller.answered({ stopping: true, interrupted: true });
  await h.advance(59999);
  assert.equal(h.polls.length, 0);
  await h.advance(1);
  await h.advance(60000);
  await h.advance(60000);
  assert.equal(h.polls.length, 3);
});

test("a hidden page does not poll, and polls at once when shown again", async () => {
  const h = harness();
  h.poller.answered({ stopping: true, interrupted: false });
  h.env.hidden = true;
  h.poller.visibilityChanged();
  assert.equal(h.timerCount(), 0);
  await h.advance(10 * 60 * 1000);
  assert.equal(h.polls.length, 0);
  h.env.hidden = false;
  h.poller.visibilityChanged();
  await h.settle();
  assert.equal(h.polls.length, 1);
  assert.equal(h.polls[0], 10 * 60 * 1000);
});

test("shown again without a stopping visit still polls once, and then stays quiet", async () => {
  const h = harness();
  h.setAnswer({ stopping: false, interrupted: false });
  h.poller.answered({ stopping: false, interrupted: false });
  h.poller.visibilityChanged();
  await h.settle();
  assert.equal(h.polls.length, 1);
  assert.equal(h.timerCount(), 0);
});

test("a page that opens hidden does not start a timer", async () => {
  const h = harness({ hidden: true });
  h.poller.answered({ stopping: true, interrupted: false });
  assert.equal(h.timerCount(), 0);
});

test("one poll at a time: shown again during a poll adds none", async () => {
  const h = harness();
  h.env.holdPolls = true;
  h.poller.answered({ stopping: true, interrupted: false });
  await h.advance(2000);
  assert.equal(h.polls.length, 1);
  h.poller.visibilityChanged();
  h.poller.visibilityChanged();
  await h.settle();
  assert.equal(h.polls.length, 1);
  h.release();
  await h.settle();
  assert.equal(h.timerCount(), 1);
  await h.advance(4000);
  assert.equal(h.polls.length, 2);
});

test("a failed poll keeps the waits going and the next success ends them", async () => {
  const h = harness();
  h.env.failPolls = true;
  h.poller.answered({ stopping: true, interrupted: false });
  for (const wait of [2000, 4000, 8000]) await h.advance(wait);
  assert.equal(h.polls.length, 3);
  assert.equal(h.timerCount(), 1);
  h.env.failPolls = false;
  h.setAnswer({ stopping: false, interrupted: false });
  await h.advance(16000);
  assert.equal(h.polls.length, 4);
  assert.equal(h.timerCount(), 0);
});

test("at most 1,500 polls in 24 hours while a visit stays stopping", async () => {
  const h = harness();
  h.poller.answered({ stopping: true, interrupted: false });
  await h.advance(24 * 60 * 60 * 1000);
  assert.ok(h.polls.length <= 1500, `${h.polls.length} polls`);
  assert.ok(h.polls.length > 1400);
});
