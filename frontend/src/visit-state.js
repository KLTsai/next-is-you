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

// When an ended visit is deleted, in Taipei time: 「11/28 14:30 清除」.
export function formatDeletionTime(deleteAfter) {
  const at = new Date(deleteAfter ?? "");
  if (Number.isNaN(at.getTime())) return "";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("zh-TW", {
    timeZone: "Asia/Taipei",
    calendar: "gregory",
    numberingSystem: "latn",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at).map((part) => [part.type, part.value]));
  return `${parts.month}/${parts.day} ${parts.hour}:${parts.minute} 清除`;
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
  if (visit.state === "draft" && visit.source_read?.status !== "usable") return "source-unavailable";
  return visit.state;
}

export function canRequestStart(visit) {
  if (!visit?.actions?.includes("start")) return false;
  if (!Array.isArray(visit.recipients) || visit.recipients.length === 0) return false;
  if (!visit.hospital || !visit.date || !visit.department_code || !visit.session) return false;
  // A null clinic is one to be chosen (#150): Start is offered and answers why not.
  if (visit.clinic_code !== null && !visit.clinic_code) return false;
  // Start performs a new gate-mediated source read. A cached projection may be
  // unavailable or stale; only the server can authorize the state transition.
  return true;
}
