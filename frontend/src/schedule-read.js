// A request that needs a fresh clinic schedule waits here: Start (#368) and the
// clinic picker (#371). The page asks for the read one step at a time, then asks
// again, with how the steps ended and the read it stepped. Leaving the page ends
// the steps, so nothing starts and the draft stays a draft.

import { OrganizerApiError } from "./organizer-api.js";

export const SCHEDULE_READ_LIMIT_MS = 30_000;
// Before asking again when a step had nothing to do.
const RETRY_MS = 1_000;

export async function withScheduleRead({
  ask,
  step,
  onReading = () => {},
  now = () => performance.now(),
  wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  limitMs = SCHEDULE_READ_LIMIT_MS,
}) {
  const deadline = now() + limitMs;
  const first = await ask();
  if (!first.schedule_read) return first;
  onReading();
  while (now() < deadline) {
    let read = "waiting";
    try {
      read = (await within(deadline - now(), (signal) => step(first.schedule_read, signal))).read;
    } catch (error) {
      if (error instanceof OrganizerApiError && (error.status === 401 || error.status === 403)) throw error;
    }
    if (now() >= deadline) break;
    if (read === "done") return ask("done", first.schedule_read);
    if (read !== "reading") await wait(Math.min(RETRY_MS, deadline - now()));
  }
  // The service records on the draft that the read did not finish.
  try {
    return await ask("unfinished", first.schedule_read);
  } catch (error) {
    if (error instanceof OrganizerApiError) throw error;
    throw new OrganizerApiError(503, "schedule_read_unfinished");
  }
}

// `request`, given up after `ms`.
async function within(ms, request) {
  const controller = new AbortController();
  let timer;
  const limit = new Promise((_, reject) => {
    timer = setTimeout(() => {
      controller.abort();
      reject(new Error("the step did not answer in time"));
    }, ms);
  });
  try {
    return await Promise.race([request(controller.signal), limit]);
  } finally {
    clearTimeout(timer);
  }
}
