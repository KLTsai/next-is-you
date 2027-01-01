import test from "node:test";
import assert from "node:assert/strict";
import { canRequestStart, formatSourceRead } from "../src/visit-state.js";

const visit = {
  id: "synthetic-visit",
  hospital: "ntuh-main",
  date: "2026-09-28",
  department_code: "MED",
  clinic_code: "MED-101",
  session: "afternoon",
  state: "draft",
  actions: ["edit", "start"],
  observation: { current_number: null, checked_at: null },
  source_read: { status: "usable", reason: "none" },
  notification: { count: 0, accepted: 0, issues: 0 },
  recipients: [{ id: "synthetic-recipient", display_name: "Family" }],
};

test("Start can only be requested for a complete draft and a selected recipient", () => {
  assert.equal(canRequestStart(visit), true);
  assert.equal(canRequestStart({ ...visit, source_read: { status: "unavailable", reason: "no_observation" } }), true);
  assert.equal(canRequestStart({ ...visit, recipients: [] }), false);
  assert.equal(canRequestStart({ ...visit, clinic_code: "" }), false);
  // A clinic to be chosen: Start is offered and refused with its reason.
  assert.equal(canRequestStart({ ...visit, clinic_code: null }), true);
  // The backend says whether Start is offered; the page keeps no state rule.
  assert.equal(canRequestStart({ ...visit, actions: ["stop"] }), false);
});

test("every other source status and reason pair keeps both parts", () => {
  assert.equal(formatSourceRead("usable", "substitute_doctor"), "資料已核對 · 今天由其他醫師代診，追蹤照常。請確認是否仍要前往");
  assert.equal(formatSourceRead("stale", "none"), "資料已過期 · 來源資料已核對");
  assert.equal(formatSourceRead("unavailable", "no_observation"), "來源暫不可用 · 尚無院方觀察");
  assert.equal(formatSourceRead("usable", "a_newer_reason"), "資料已核對 · 來源狀態尚未提供");
  assert.equal(formatSourceRead("unavailable", undefined), "來源暫不可用 · 來源狀態尚未提供");
});
