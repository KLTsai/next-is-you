import test from "node:test";
import assert from "node:assert/strict";
import { FRONTEND_ONLY_CODES, REFUSAL_TEXTS, startRefusalMessage, visitErrorMessage } from "../src/refusal-texts.js";
import { unpublishedDayNotice } from "../src/schedule-window.js";

test("visitErrorMessage maps the backend's Start-time error codes to user-facing text", () => {
  assert.ok(visitErrorMessage("doctor_not_scheduled").includes("並沒有看診"));
  assert.equal(visitErrorMessage("session_not_offered"), "臺大公布的門診表上，這個科別這天沒有夜間門診。");
  assert.ok(visitErrorMessage("schedule_unavailable").includes("請稍後再試"));
  assert.equal(visitErrorMessage("visit_date_out_of_schedule_window"), "");
  assert.ok(visitErrorMessage("visit_date_past").includes("看診日期已過"));
  assert.ok(visitErrorMessage("clinic_combo_mismatch").includes("改到其他診間或診次"));
  assert.ok(visitErrorMessage("clinic_combo_mismatch", { doctor: "合成醫師甲", room: "09診", session: "afternoon" }).includes("合成醫師甲醫師那天改到午診 09 診"));
  assert.equal(visitErrorMessage("observation_unavailable"), "目前沒有可用的可信院方觀察，維持草稿。");
  assert.equal(visitErrorMessage("not_a_refusal_code"), "");
  assert.equal(visitErrorMessage("toString"), "");
  assert.equal(visitErrorMessage(""), "");
});

test("a hospital with no clinic schedule explains each refused Start in plain words", () => {
  assert.equal(
    visitErrorMessage("start_on_visit_day_only", { visitDate: "2026-11-20" }),
    "這家醫院沒有公布門診表，11/20 看診當天才能開始。",
  );
  assert.equal(
    visitErrorMessage("start_on_visit_day_only", { visitDate: "2026-12-01" }),
    "這家醫院沒有公布門診表，12/1 看診當天才能開始。",
  );
  assert.equal(
    visitErrorMessage("hospital_cannot_find_clinic"),
    "院方目前查不到此診。如果還沒開診，請開診後再試；否則請核對診間代碼。",
  );
  assert.equal(
    visitErrorMessage("hospital_page_unreachable"),
    "暫時讀不到院方資料，請稍後再試。",
  );
});

test("the visit-day refusal still reads without a date", () => {
  assert.equal(
    visitErrorMessage("start_on_visit_day_only"),
    "這家醫院沒有公布門診表，看診當天才能開始。",
  );
});

test("a refused Start for an unpublished day shows the same text as the setup form, with a release time", () => {
  const input = {
    hospitalName: "臺大醫院總院",
    scheduleEnd: "2026-12-01",
    releaseTime: "2026-11-21T00:00:00+08:00",
    visitDate: "2026-12-05",
  };
  const message = startRefusalMessage({ code: "visit_date_out_of_schedule_window", ...input });
  assert.equal(
    message,
    "臺大醫院總院 目前只公布到 12/1 的門診表。12/5 的門診表預計 11/21 00:00 公布，公布後系統會自動核對你存的草稿。",
  );
  assert.equal(message, unpublishedDayNotice(input));
});

test("a refused Start without a release time tells the organizer to ask the hospital", () => {
  const message = startRefusalMessage({
    code: "visit_date_out_of_schedule_window",
    hospitalName: "合成醫院",
    scheduleEnd: "2026-12-01",
    releaseTime: null,
    visitDate: "2026-12-05",
  });
  assert.equal(
    message,
    "合成醫院 目前只公布到 12/1 的門診表。院方未公布這一天門診表的確切時間，請向院方確認。",
  );
});

test("startRefusalMessage falls back to a plain notice, never the reload hint, when the facts are missing", () => {
  assert.ok(startRefusalMessage({ code: "doctor_not_scheduled" }).includes("並沒有看診"));
  assert.equal(startRefusalMessage({ code: "not_a_refusal_code" }), "");
  assert.equal(
    startRefusalMessage({ code: "visit_date_out_of_schedule_window", hospitalName: "合成醫院", visitDate: "2026-12-05" }),
    "院方還沒公布這一天的門診表，公布後再開始追蹤。",
  );
  assert.equal(
    startRefusalMessage({ code: "visit_date_out_of_schedule_window", scheduleEnd: "2026-12-01", visitDate: "2026-12-05" }),
    "院方還沒公布這一天的門診表，公布後再開始追蹤。",
  );
});

test("a refused Start for a hospital with no clinic schedule names the visit day the backend gave", () => {
  assert.equal(
    startRefusalMessage({ code: "start_on_visit_day_only", visitDate: "2026-11-20" }),
    "這家醫院沒有公布門診表，11/20 看診當天才能開始。",
  );
  assert.equal(
    startRefusalMessage({ code: "hospital_page_unreachable" }),
    "暫時讀不到院方資料，請稍後再試。",
  );
});

test("a refused Start while another visit runs tells the organizer to stop it first", () => {
  assert.equal(
    startRefusalMessage({ code: "another_visit_running" }),
    "目前已有一筆追蹤在進行中，請先停止它再開始這一筆。",
  );
});

const KNOWN_ACTIONS = new Set([
  "open_existing_visit",
  "retry_later",
  "reload",
  "pick_recipients",
  "pick_date",
  "pick_again",
  "wait_for_schedule",
  "start_on_visit_day",
  "check_clinic_code",
  "stop_running_visit",
  "book_another_day",
  "contact_captain",
  "sign_in_again",
  "check_input",
  "acknowledge",
  "tell_recipients",
]);

test("every refusal text names a known action and is a string or a function of facts", () => {
  for (const [code, entry] of Object.entries(REFUSAL_TEXTS)) {
    assert.ok(KNOWN_ACTIONS.has(entry.action), `${code} has unknown action ${entry.action}`);
    assert.ok(typeof entry.text === "string" || typeof entry.text === "function", code);
  }
});

test("each confirmed mismatch has its own text and next step", () => {
  assert.equal(visitErrorMessage("clinic_not_scheduled"), "院方門診表上，這天沒有這位醫師的此診");
  assert.equal(REFUSAL_TEXTS.clinic_not_scheduled.nextStep, "請核對掛號資料，再重新選擇門診。");
  assert.equal(visitErrorMessage("clinic_cancelled"), "院方公告此診停診");
  assert.equal(REFUSAL_TEXTS.clinic_cancelled.nextStep, "請改掛其他日期的門診。");
  assert.equal(
    visitErrorMessage("doctor_moved", { room: "09", session: "afternoon" }),
    "這位醫師這天改到午診 09 診",
  );
  assert.equal(REFUSAL_TEXTS.doctor_moved.nextStep, "請核對掛號資料，再重新選擇門診。");
});

test("a moved doctor's room is written with one 診, and is not worded without its facts", () => {
  assert.equal(
    visitErrorMessage("doctor_moved", { room: "09 診", session: "morning" }),
    "這位醫師這天改到早診 09 診",
  );
  assert.equal(visitErrorMessage("doctor_moved", { room: "09" }), "");
  assert.equal(visitErrorMessage("doctor_moved", { session: "morning" }), "");
});

test("each request error has the sentence that names the organizer's situation", () => {
  assert.equal(visitErrorMessage("session_expired"), "登入已過期，請重新登入。");
  assert.equal(visitErrorMessage("not_an_organizer"), "這個 LINE 帳號不是設定者，請聯絡服務負責人。");
  assert.equal(visitErrorMessage("page_expired"), "頁面已過期，請重新載入。");
  assert.equal(
    visitErrorMessage("not_an_active_recipient"),
    "這個 LINE 帳號不在通知名單上，請聯絡服務負責人。",
  );
  assert.equal(visitErrorMessage("login_not_configured"), "登入服務尚未設定，請聯絡服務負責人。");
  assert.equal(visitErrorMessage("invalid_request"), "資料不完整或格式不正確，請檢查後再試。");
  assert.equal(visitErrorMessage("hospital_unsupported"), "這家醫院目前無法設定叫號追蹤，請改選其他醫院。");
});

test("the three 403 causes never share a sentence", () => {
  const texts = ["not_an_organizer", "page_expired", "not_an_active_recipient"].map((code) => visitErrorMessage(code));
  assert.equal(new Set(texts).size, 3);
  assert.ok(texts.every((text) => text !== ""));
});

test("a visit whose state changed reads the reload text, and a refused resume has its own text", () => {
  assert.equal(
    visitErrorMessage("visit_action_not_allowed"),
    "這筆追蹤的狀態已經變了，請重新載入看最新狀態。",
  );
  assert.equal(visitErrorMessage("invalid_lifecycle_state"), "");
  assert.equal(visitErrorMessage("send_resume_refused"), "恢復發送沒有成功，發送仍然暫停，請稍後再試。");
});

test("an unreachable service has its own text and is not a backend refusal", () => {
  assert.equal(visitErrorMessage("service_unreachable"), "連不到叫號追蹤服務，請稍後再試。");
  assert.deepEqual(FRONTEND_ONLY_CODES, ["service_unreachable"]);
});
