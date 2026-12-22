// Pure decisions behind the setup form: pre-submit validation, the manual
// clinic-code parse preview and the unsaved-change check. main.ts reads the
// form and renders; the rules live here so node --test can cover them. The
// frontend knows no hospital: labels, capability and the clinic schedule all
// arrive from the served catalog and the backend.

import { rosterClinicError } from "./schedule-window.js";

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] || char);
}

export const NO_CLINIC_LISTED = "院方門診表上這一天這個科沒有門診，請確認日期。";

// How the form asks for the clinic once hospital, department and date are set.
// `roster` is the answer for that same selection, or null while it is awaited.
// `saved` is the stored draft being corrected.
//   manual       the hospital publishes no clinic schedule: type the code
//   past         nothing to ask for a date that has passed
//   loading      the day's clinics are being read
//   pick         choose from the listed clinics
//   unreachable  our own service did not answer, so saving would fail too
//   keep         the list cannot be read; the stored clinic stays as it is
//   no_clinic    the department has no clinic that day, so the date is wrong
//   to_be_chosen save without a clinic and pick it once it can be listed (#150)
export function clinicChoice({ fullSchedule, hospital, department, date, today, roster, saved }) {
  if (!fullSchedule) return "manual";
  if (date < today) return "past";
  if (!roster) return "loading";
  if (roster.available && roster.clinics.length > 0) return "pick";
  if (roster.failure_text) return "unreachable";
  const unchanged = saved?.hospital === hospital
    && saved.department_code === department
    && saved.date === date;
  if (unchanged && saved.clinic_code) return "keep";
  return roster.reason === "no_clinic_listed" ? "no_clinic" : "to_be_chosen";
}

// Field errors for a setup form about to be saved. A visit date before today in
// Taipei is an error; today is allowed. A clinic is checked only when it is
// picked from a list; the backend Start stays the authoritative check.
export function setupFormErrors({ date, clinic, today, choice, roster }) {
  const errors = {};
  if (date && date < today) {
    errors.date = "看診日期已過，請選擇今天或之後的日期。";
  } else if (choice === "no_clinic") {
    errors.date = NO_CLINIC_LISTED;
  }
  if (choice === "pick") {
    const clinicError = rosterClinicError(roster, clinic, date === today);
    if (clinicError) errors.clinic_code = clinicError;
  }
  return errors;
}

// The manual clinic-code parse preview, labelled from the catalog. `cls` is the
// preview's extra class and `html` its escaped content; empty html means hidden.
export function clinicCodePreview(labels, value) {
  if (!labels.length || !value) return { cls: "", html: "" };
  // The last part keeps any further slashes: a 門診別 such as 風濕病/關節炎 has one.
  const split = value.split("/");
  const parts = split.length > labels.length
    ? [...split.slice(0, labels.length - 1), split.slice(labels.length - 1).join("/")]
    : split;
  parts.forEach((part, index) => { parts[index] = part.trim(); });
  if (parts.length === labels.length && parts.every(Boolean)) {
    const read = labels.map((label, index) => `${escapeHtml(label)} <b>${escapeHtml(parts[index])}</b>`).join("｜");
    return { cls: "", html: `系統讀到：${read} <span class="ok">✓</span>` };
  }
  return { cls: "warn", html: `格式通常為「${escapeHtml(labels.join("/"))}」，請對照院方進度頁。` };
}

// The single-value form fields hasUnsavedChanges compares, by input name.
export const SETUP_FIELDS = ["hospital", "date", "patient_number", "department_code", "clinic_code", "session"];

// Whether the form differs from what was saved. `current` holds only the fields
// present in the form (hidden cascade fields are absent); `recipient_ids` is
// absent when the recipient list is not shown. Automatically selected defaults
// are not edits: the only hospital, its first department, and an empty derived
// session. Recipient order does not matter.
export function hasUnsavedChanges({
  current,
  saved,
  firstHospital,
  firstDepartmentOf,
  initialPatientNumber,
}) {
  const has = (name) => current[name] !== undefined;
  const changed = (name, savedValue) => has(name) && current[name] !== savedValue;
  const baselineRecipients = saved?.recipients.map((recipient) => recipient.id).sort() ?? [];
  const currentRecipients = has("recipient_ids")
    ? [...current.recipient_ids].sort()
    : baselineRecipients;
  const currentHospital = current.hospital ?? firstHospital;
  const defaultDept = firstDepartmentOf(currentHospital) ?? "";
  const session = current.session ?? "";
  return changed("hospital", saved?.hospital ?? firstHospital)
    || changed("date", saved?.date ?? "")
    || (has("patient_number") && current.patient_number !== (initialPatientNumber ?? ""))
    || changed("department_code", saved?.department_code ?? defaultDept)
    || changed("clinic_code", saved?.clinic_code ?? "")
    || (has("session") && session !== "" && session !== (saved?.session ?? "morning"))
    || currentRecipients.join("\u0000") !== baselineRecipients.join("\u0000");
}
