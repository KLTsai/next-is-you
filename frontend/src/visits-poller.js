// The one place that decides when the organizer page asks the server about the
// visits again (#192). Cloudflare's Free plan allows 100,000 Worker requests a
// day, so a page left open on a visit that stays `stopping` must back off.
//
// Rules: waits of 2, 4, 8, 16, 32, then 60 seconds while a visit is stopping;
// 60 seconds every time during a send interruption; nothing while the page is
// hidden and one poll at once when it is shown again; one poll at a time.

const WAITS_MS = [2000, 4000, 8000, 16000, 32000, 60000];
const INTERRUPTED_WAIT_MS = 60000;

export function createVisitsPoller({ poll, isHidden, setTimer, clearTimer }) {
  let timer = null;
  let inFlight = false;
  let step = 0;
  let latest = { stopping: false, interrupted: false };

  function cancel() {
    if (timer === null) return;
    clearTimer(timer);
    timer = null;
  }

  function schedule() {
    if (timer !== null || inFlight || isHidden() || !latest.stopping) return;
    const wait = latest.interrupted ? INTERRUPTED_WAIT_MS : WAITS_MS[Math.min(step, WAITS_MS.length - 1)];
    step += 1;
    timer = setTimer(() => {
      timer = null;
      void run();
    }, wait);
  }

  async function run() {
    if (inFlight) return;
    inFlight = true;
    try {
      const answer = await poll();
      if (answer) apply(answer);
    } catch {
      // A failed poll keeps the waits going; poll() shows the message.
    } finally {
      inFlight = false;
      schedule();
    }
  }

  function apply(answer) {
    latest = answer;
    if (!answer.stopping) {
      step = 0;
      cancel();
    }
  }

  return {
    answered(answer) {
      apply(answer);
      schedule();
    },
    stopPressed() {
      step = 0;
      cancel();
    },
    visibilityChanged() {
      cancel();
      if (isHidden()) return;
      void run();
    },
  };
}
