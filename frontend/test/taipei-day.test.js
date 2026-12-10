import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { taipeiDay } from "../src/taipei-day.js";

// Taipei is UTC+8 with no daylight saving. Each row is an instant and the
// day a Taipei clock shows at it, written out by hand.
const INSTANTS = [
  ["2026-12-31T15:59:59Z", "2026-12-31"], // 23:59:59 on 12-31 in Taipei
  ["2026-12-31T16:00:00Z", "2027-01-01"], // midnight in Taipei, still 12-31 in UTC
  ["2026-12-31T17:00:00Z", "2027-01-01"], // 01:00 in Taipei
  ["2027-01-01T00:30:00Z", "2027-01-01"], // 08:30 in Taipei
  ["2026-12-09T17:00:00Z", "2026-12-10"], // 01:00 in Taipei, 17:00 in UTC
  ["2026-07-01T12:00:00Z", "2026-07-01"], // 20:00 in Taipei
];

test("the day is Taipei's for an instant given explicitly", () => {
  for (const [iso, day] of INSTANTS) {
    assert.equal(taipeiDay(new Date(iso)), day, iso);
  }
});

test("the day is Taipei's from the page clock when no instant is given", (context) => {
  for (const [iso, day] of INSTANTS) {
    context.mock.timers.enable({ apis: ["Date"], now: new Date(iso) });
    assert.equal(taipeiDay(), day, iso);
    context.mock.timers.reset();
  }
});

test("the day does not depend on the browser's zone", () => {
  const zone = process.env.TZ;
  try {
    for (const browserZone of ["UTC", "America/Los_Angeles", "Asia/Taipei", "Pacific/Kiritimati"]) {
      process.env.TZ = browserZone;
      for (const [iso, day] of INSTANTS) {
        assert.equal(taipeiDay(new Date(iso)), day, `${browserZone} ${iso}`);
      }
    }
  } finally {
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  }
});

test("the day is not taken from the browser's locale", () => {
  const original = Intl.DateTimeFormat;
  // A locale that formats a date day-first with slashes, as en-GB or ja-JP would.
  Intl.DateTimeFormat = function (_locale, options) {
    return new original("en-GB", options);
  };
  try {
    assert.equal(taipeiDay(new Date("2026-12-31T16:00:00Z")), "2027-01-01");
  } finally {
    Intl.DateTimeFormat = original;
  }
});
