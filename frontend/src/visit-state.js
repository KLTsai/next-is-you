import { END_REASON_TEXTS, SOURCE_READ_TEXTS } from "./refusal-texts.js";

export const VISIT_STATES = Object.freeze(["draft", "active", "stopping", "ended"]);
export const SOURCE_STATUSES = Object.freeze(["usable", "unavailable", "stale", "untrusted", "scope_mismatch", "invalid"]);

const STATE_LABELS = Object.freeze({
  draft: "草稿",
  active: "追蹤中",
  stopping: "停止中",
  ended: "已結束",
});
const SOURCE_LABELS = Object.freeze({
  usable: "資料已核對",
  unavailable: "來源暫不可用",
  stale: "資料已過期",
  untrusted: "來源尚未驗證",
  scope_mismatch: "診次資料不相符",
  invalid: "資料格式無效",
});
// The fallback is for a reason the page has no sentence for, such as a newer one.
export function endReasonSentence(reason) {
  return Object.prototype.hasOwnProperty.call(END_REASON_TEXTS, reason) ? END_REASON_TEXTS[reason] : "這筆追蹤已結束。";
}
export function endReasonText(visit) {
  return visit?.state === "ended" ? endReasonSentence(visit.end_reason) : null;
}

export function formatVisitState(state) {
  return STATE_LABELS[state] ?? "狀態未知";
}

export function formatSourceStatus(status) {
  return SOURCE_LABELS[status] ?? "來源狀態未知";
}

// A usable read with no reason would say the same thing twice, so it is said once.
export function formatSourceRead(status, reason) {
  const label = formatSourceStatus(status);
  if (status === "usable" && reason === "none") return label;
  return `${label} · ${SOURCE_READ_TEXTS[reason] ?? "來源狀態尚未提供"}`;
}

export function visitStatusKey(visit) {
  if (visit?.state === "draft" && visit.source_read?.status !== "usable") return "source-unavailable";
  if (visit?.state === "ended") return "terminal";
  return visit?.state ?? "terminal";
}

export function canRequestStart(visit) {
  if (!visit || visit.state !== "draft") return false;
  if (!Array.isArray(visit.recipients) || visit.recipients.length === 0) return false;
  if (!visit.hospital || !visit.date || !visit.department_code || !visit.session) return false;
  // A null clinic is one to be chosen (#150): Start is offered and answers why not.
  if (visit.clinic_code !== null && !visit.clinic_code) return false;
  // Start performs a new gate-mediated source read. A cached projection may be
  // unavailable or stale; only the server can authorize the state transition.
  return true;
}

// Not an attention reason: it is the environment's state, so it never clears a
// visit's own reasons and disappears the moment sending resumes.
const SEND_INTERRUPTION_NOTICE = "LINE 通知暫停發送";

export function sendInterruptionNotice(visit, sendingInterrupted) {
  return sendingInterrupted === true && visit?.state === "active" ? SEND_INTERRUPTION_NOTICE : null;
}
