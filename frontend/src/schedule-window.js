// Setup-form notices and pre-submit checks that depend on the clinic schedule
// the backend returned. The frontend never computes which days a hospital has
// published: it renders the end date and release time the backend states, and
// checks a chosen clinic against the clinic schedule it was given.

import { taipeiDay } from "./taipei-day.js";

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})/;

// "2026-11-05" -> "11/5". Reads the date as written; no calendar arithmetic.
function monthDay(iso) {
  const match = ISO_DATE.exec(String(iso ?? ""));
  return match ? `${Number(match[2])}/${Number(match[3])}` : "";
}

// An ISO timestamp -> "10/23 00:00" in Taipei time.
function taipeiMonthDayTime(iso) {
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return "";
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Taipei",
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(moment)
      .map((part) => [part.type, part.value]),
  );
  return `${parts.month}/${parts.day} ${parts.hour}:${parts.minute}`;
}

// When the stored read behind the picker's answer was made, or "" for an answer
// from no stored read. A read of another day than `today` names its day.
export function scheduleReadLabel(readAt, today) {
  const dayTime = readAt ? taipeiMonthDayTime(readAt) : "";
  if (!dayTime) return "";
  const shown = taipeiDay(new Date(readAt)) === today ? dayTime.split(" ")[1] : dayTime;
  return `門診表更新於 ${shown}`;
}

export function unpublishedDayNotice({ hospitalName, scheduleEnd, releaseTime, visitDate }) {
  const published = `${hospitalName} 目前只公布到 ${monthDay(scheduleEnd)} 的門診表。`;
  const release = releaseTime ? taipeiMonthDayTime(releaseTime) : "";
  if (!release) return `${published}院方未公布這一天門診表的確切時間，請向院方確認。`;
  return `${published}${monthDay(visitDate)} 的門診表預計 ${release} 公布，公布後系統會自動核對你存的草稿。`;
}

// The error for a chosen clinic that is not in the clinic schedule the backend
// returned, or "" when it is in it or no clinic schedule was returned.
export function rosterClinicError(roster, clinic, isToday) {
  if (!roster || !roster.available) return "";
  if (!clinic) return "請選擇醫師。";
  if (roster.clinics.some((option) => option.clinic_code === clinic)) return "";
  return isToday
    ? "所選醫師當天該科沒有看診，請重新選擇。"
    : "所選醫師該日該科沒有排班，請重新選擇。";
}

// Why the day's clinics cannot be listed, for a hospital that publishes them.
const DEGRADE_MESSAGES = Object.freeze({
  no_observation: "目前無法取得當日門診名單。",
  access_denied: "院方暫時拒絕讀取當日名單。",
  hospital_reading_stopped: "院方拒絕讀取，已停止讀取這家醫院。",
  hospital_reading_paused_today: "院方網頁轉到別的網址，今天暫停讀取這家醫院，明天自動恢復。",
  timeout: "讀取院方名單逾時。",
  schema_drift: "院方頁面格式無法辨識。",
  scope_mismatch: "此科別不在支援範圍。",
  visit_date_past: "看診日期已過，請選擇今天或之後的日期。",
  // A list that was read and has no clinic on it yet, as on a visit day.
  ok: "院方的名單上還沒有這個科的門診。",
});

export function degradeNotice(reason) {
  return DEGRADE_MESSAGES[reason] ?? "目前無法取得門診名單。";
}

// Follows the reason when a draft can still be saved without its clinic (#150).
export const TO_BE_CHOSEN_HINT = "可以先儲存草稿，門診會標示「待選門診」，院方名單讀得到時再選醫師。";

// Shown above manual entry for a hospital that publishes no clinic schedule:
// nothing failed, there is simply no clinic schedule to pick from.
export function currentNumberOnlyNotice() {
  return "這家醫院沒有公布門診表，請照院方進度頁上的診間資料手動輸入。草稿隨時可以儲存，看診當天才能開始追蹤。";
}
