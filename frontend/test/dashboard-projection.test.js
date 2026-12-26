import test from "node:test";
import assert from "node:assert/strict";
import { projectDashboardVisits } from "../src/dashboard-projection.js";

const states = ["draft", "active", "stopping", "ended"];
const visits = states.map((state, index) => ({
  id: `visit-${index}`,
  state,
  hospital: "ntuh-main",
  date: "2026-10-03",
  department_code: "MED",
  clinic_code: "MED-101",
  session: "morning",
  observation: { current_number: null, checked_at: null },
  source_read: { status: "usable", reason: "none" },
  notification: { count: 0, accepted: 0, issues: 0 },
  recipients: [],
}));

test("running and ended visits are listed apart, drafts in neither", () => {
  const { drafts, running, ended } = projectDashboardVisits(visits);

  assert.deepEqual(drafts.map(({ state }) => state), ["draft"]);
  assert.deepEqual(running.map(({ state }) => state), ["active", "stopping"]);
  assert.deepEqual(ended.map(({ state }) => state), ["ended"]);
});
