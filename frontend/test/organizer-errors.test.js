import test from "node:test";
import assert from "node:assert/strict";
import { OrganizerApiError } from "../src/organizer-api.js";
import { SERVICE_UNREACHABLE } from "../src/refusal-texts.js";
import { endsSession, errorText, pickerFailure } from "../src/organizer-errors.js";

test("a request that got no response reads as the service being unreachable", () => {
  assert.deepEqual(pickerFailure(new TypeError("Failed to fetch")), {
    reason: SERVICE_UNREACHABLE,
    text: "連不到叫號追蹤服務，請稍後再試。",
  });
});

test("a schedule read that could not report itself unfinished reads as unreachable", () => {
  // The connection dropped on the last ask, so the page made this error itself.
  const failure = pickerFailure(new OrganizerApiError(503, "schedule_read_unfinished"));
  assert.equal(failure.reason, SERVICE_UNREACHABLE);
  assert.equal(failure.text, "連不到叫號追蹤服務，請稍後再試。");
});

test("an answer that carries a catalog code shows its own text", () => {
  assert.deepEqual(pickerFailure(new OrganizerApiError(503, "service_unavailable")), {
    reason: "service_unavailable",
    text: "目前無法使用提醒服務。",
  });
  assert.deepEqual(pickerFailure(new OrganizerApiError(400, "invalid_request")), {
    reason: "invalid_request",
    text: "資料不完整或格式不正確，請檢查後再試。",
  });
});

test("an answer without a catalog code says the action did not finish", () => {
  const failure = pickerFailure(new OrganizerApiError(500, "request_failed"));
  assert.equal(failure.reason, "request_failed");
  assert.equal(failure.text, "操作未完成，請重新載入後再試。");
});

test("errorText takes the caller's fallback for an answer with no catalog text", () => {
  const error = new OrganizerApiError(500, "request_failed");
  assert.equal(errorText(error), "操作未完成，請重新載入後再試。");
  assert.equal(errorText(error, "登出未完成，請再按一次登出。"), "登出未完成，請再按一次登出。");
  assert.equal(errorText(new OrganizerApiError(409, "visit_action_not_allowed"), "x"), "這筆追蹤的狀態已經變了，請重新載入看最新狀態。");
  assert.equal(errorText(new TypeError("Failed to fetch"), "x"), "連線失敗，請確認服務後重試。");
});

test("a 401 without a code still reads as a lapsed sign-in", () => {
  assert.equal(errorText(new OrganizerApiError(401, "request_failed")), "登入已過期，請重新登入。");
});

test("a lapsed sign-in and a non-organizer account end the session, nothing else does", () => {
  assert.equal(endsSession(new OrganizerApiError(401, "session_expired")), true);
  assert.equal(endsSession(new OrganizerApiError(401, "request_failed")), true);
  assert.equal(endsSession(new OrganizerApiError(403, "not_an_organizer")), true);
  assert.equal(endsSession(new OrganizerApiError(403, "page_expired")), false);
  assert.equal(endsSession(new OrganizerApiError(409, "visit_action_not_allowed")), false);
  assert.equal(endsSession(new TypeError("Failed to fetch")), false);
});
