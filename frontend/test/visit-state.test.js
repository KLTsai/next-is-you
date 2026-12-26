import test from "node:test";
import assert from "node:assert/strict";
import { canRequestStart, endReasonText, formatDeletionTime, formatSourceRead, formatSourceStatus, formatVisitState, visitStatusKey } from "../src/visit-state.js";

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

test("source availability and lifecycle state remain distinct in the UI", () => {
  assert.equal(visitStatusKey({ ...visit, state: "draft", source_read: { status: "unavailable" } }), "source-unavailable");
  assert.equal(visitStatusKey({ ...visit, state: "draft", source_read: { status: "usable" } }), "draft");
  assert.equal(visitStatusKey({ ...visit, state: "ended", end_reason: "day_over" }), "ended");
  assert.deepEqual(["draft", "active", "stopping", "ended"].map(formatVisitState), ["草稿", "追蹤中", "停止中", "已結束"]);
  assert.deepEqual(["usable", "unavailable", "stale", "untrusted", "scope_mismatch", "invalid"].map(formatSourceStatus), ["資料已核對", "來源暫不可用", "資料已過期", "來源尚未驗證", "診次資料不相符", "資料格式無效"]);
});

test("an ended visit says why it ended, in the organizer's words", () => {
  const ended = { ...visit, state: "ended" };
  assert.equal(endReasonText({ ...ended, end_reason: "organizer_stopped" }), "已停止追蹤，不會再發新的 LINE 通知。");
  assert.equal(endReasonText({ ...ended, end_reason: "day_over" }), "看診日期已過");
  assert.equal(endReasonText({ ...visit, state: "active", end_reason: null }), null);
});

test("a usable read with no reason says it is checked once", () => {
  assert.equal(formatSourceRead("usable", "none"), "資料已核對");
});

test("every other source status and reason pair keeps both parts", () => {
  assert.equal(formatSourceRead("usable", "substitute_doctor"), "資料已核對 · 今天由其他醫師代診，追蹤照常。請確認是否仍要前往");
  assert.equal(formatSourceRead("stale", "none"), "資料已過期 · 來源資料已核對");
  assert.equal(formatSourceRead("unavailable", "no_observation"), "來源暫不可用 · 尚無院方觀察");
  assert.equal(formatSourceRead("usable", "a_newer_reason"), "資料已核對 · 來源狀態尚未提供");
  assert.equal(formatSourceRead("unavailable", undefined), "來源暫不可用 · 來源狀態尚未提供");
});

test("the deletion time is shown in Taipei time", () => {
  assert.equal(formatDeletionTime("2026-11-28T06:30:00Z"), "11/28 14:30 清除");
  // 23:59 in Taipei on 1/5, written in UTC.
  assert.equal(formatDeletionTime("2027-01-05T15:59:00+00:00"), "01/05 23:59 清除");
  assert.equal(formatDeletionTime(null), "");
});
