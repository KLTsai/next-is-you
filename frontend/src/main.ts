import "./style.css";
import {
  OrganizerApiError,
  acknowledgeAttentionReason,
  createInvitation,
  createVisit,
  getSchedulerStatus,
  getVisitCorrection,
  listClinics,
  listHospitals,
  listRecipients,
  listVisits,
  removeVisitRecipient,
  resumeSending,
  signOut,
  startPreLiveRead,
  startVisit,
  stepScheduleRead,
  stopVisit,
  updateVisit,
  putBackOrganizer, withdrawMember,
  type VisitEndedByRemoval,
} from "./organizer-api.js";
import type {
  AttentionReason,
  ClinicRoster,
  Hospital,
  HospitalCatalogEntry,
  OrganizerVisit,
  PausedService,
  PreLiveRead,
  PreLiveReadChoice,
  PreLiveReadRecord,
  Recipient, OwnRecordProblem, WithdrawnOrganizer,
  VisitInput,
} from "./organizer-api.js";
import { canRequestStart, endReasonSentence, endReasonText, formatDeletionTime, formatSourceRead, formatVisitState, visitStatusKey } from "./visit-state.js";
import { sourceLinkMarkup } from "./source-link.js";
import { taipeiDay } from "./taipei-day.js";
import { clinicChoice, clinicCodePreview, hasUnsavedChanges, NO_CLINIC_LISTED, SETUP_FIELDS, setupFormErrors, type ClinicChoice } from "./setup-form.js";
import { projectDashboardVisits } from "./dashboard-projection.js";
import { createVisitsPoller } from "./visits-poller.js";
import {
  currentNumberOnlyNotice,
  degradeNotice,
  TO_BE_CHOSEN_HINT,
  unpublishedDayNotice,
  scheduleReadLabel,
} from "./schedule-window.js";
import { END_REASON_TEXTS, NOTICE_TEXTS, PRE_LIVE_OUTCOME_TEXTS, REFUSAL_TEXTS, SESSION_NAMES as sessionNames, SOURCE_READ_TEXTS, startRefusalMessage as scheduleStartRefusalMessage, visitErrorMessage } from "./refusal-texts.js";
import { endsSession, errorText, pickerFailure, sessionLapsed } from "./organizer-errors.js";
import { PLAIN_NOTICES, rememberSignIn, signInNotice, SIGNED_OUT_TEXT } from "./sign-in-notice.js";
import { withScheduleRead } from "./schedule-read.js";
import { runPreLiveScheduleRead } from "./pre-live-schedule.js";
import { createTwoPress } from "./two-press.js";
import { createPausedPanel, focusPausedSummary, paintServiceStatus, pausedSummaryMarkup, sendingInterrupted } from "./paused-panel.js";
import { ownRecordNotice, withdrawnOrganizerRows, type OwnRecordView } from "./own-record.js";

const app = document.querySelector<HTMLElement>("#app");
const serviceStatus = document.querySelector<HTMLSpanElement>("#service-status");

let recipients: Recipient[] = [];
// Why the signed-in organizer's own record needs attention, or null (#488).
let ownRecord: OwnRecordProblem | null = null;
// The organizers the captain may put back; empty for anyone else.
let withdrawnOrganizers: WithdrawnOrganizer[] = [];
const pendingPutBacks = new Set<string>();
let visits: OrganizerVisit[] = [];
// Services the server has paused, as the visits list says.
let pausedServices: PausedService[] = [];
let isCaptain = false;
// Whether the latest health check answered; null before the first one.
let serviceHealthy: boolean | null = null;
// An alert link asks for the panel open (#425); asked once per page load.
let panelAsked = new URLSearchParams(window.location.search).get("panel") === "paused-service";
let hospitals: HospitalCatalogEntry[] = [];
let roster: ClinicRoster | null = null;
let rosterLoading = false;
let rosterKey = "";
let formErrors: Record<string, string> = {};
let authorized = false;
let localTestMode = false;
let loading = false;
let message = "";
let refreshWarning = "";
let formSaving = false;
let editing: { visit: OrganizerVisit } | null = null;
let formValues: Record<string, string | string[]> | null = null;
let initialPatientNumber: string | null = null;
let discardFormOnNextRender = false;
// What the organizer has typed in 稱呼. Every re-render rebuilds the field, so
// the text lives here and is written back into it.
let memberLabelDraft = "";
const pendingStops = new Set<string>();
// Running visits whose 停止追蹤 was pressed once and waits for 確定停止.
const confirmingStops = new Set<string>();
const stopPresses = createTwoPress();
// Why a Stop did not happen, on the card that still offers it.
const stopFailures = new Map<string, string>();
const pendingStarts = new Set<string>();
// Pending Starts that are waiting for the clinic schedule read (#368).
const readingClinicSchedules = new Set<string>();
const REMOVING_RECIPIENT = "正在移除通知對象…";
const STARTED_MESSAGE = "服務已回覆啟動成功。";
const startFailures = new Map<string, { text: string; code: string; duplicateId: string }>();
// A refused Start whose draft card left the list with the reload (the visit was
// deleted, or is no longer a draft). Shown above the drafts, naming the visit,
// until the organizer's next action.
let departedStartFailure: { visit: string; text: string } | null = null;
const pendingRecipientRemovals = new Set<string>();
const pendingAcknowledgements = new Set<string>();
let backgroundRepaintTimer: number | null = null;
let paintedServerState = "";
let lastDateKeyAt = Number.NEGATIVE_INFINITY;
let draftsCollapsed = true;
let endedCollapsed = false;
let invitationUrl: string | null = null;
let invitationCreating = false;
let invitationError = "";
let signingOut = false;
let signOuts = 0;
// What the last failed action says, in the warning style; the next action clears it.
let actionError = "";
// The visit that action duplicates, linked after its text.
let actionErrorDuplicate = "";
let copyFeedback = "";
const pendingMemberWithdrawals = new Set<string>();
// The rows asking whether to end the visits the removal would leave unheard, and
// the ones removing after that was agreed to.
const removalConfirms = new Map<string, { visits: VisitEndedByRemoval[]; changed: boolean }>();
const endingRemovals = new Set<string>();
const removalPresses = createTwoPress();
// The captain's pre-live read (#426); null for every other organizer.
let preLive: PreLiveRead | null = null;
let preLivePending = false;
const preLiveChoice: PreLiveReadChoice = { department_code: "", session: "morning" };
let preLivePage: "detail" | "schedule" = "detail";

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char] || char);
}

function text(value: string | number | null | undefined): string {
  return value === null || value === undefined || value === "" ? "尚無資料" : String(value);
}

function recipientLabel(recipient: Recipient): string {
  if (recipient.is_organizer) return "設定者（你）";
  const label = recipient.display_name.trim();
  return label || `未命名 · ${recipient.id.slice(0, 6)}`;
}

function hospitalEntry(hospital: string): HospitalCatalogEntry | undefined {
  return hospitals.find((entry) => entry.hospital === hospital);
}

function hospitalDisplayName(hospital: string): string {
  return hospitalEntry(hospital)?.display_name ?? hospital;
}

// A department the hospital list no longer has is shown by its stored code.
function departmentName(item: OrganizerVisit): string {
  const listed = hospitalEntry(item.hospital)?.departments.find((department) => department.code === item.department_code);
  return listed?.display_name ?? item.department_code;
}

function firstHospital(): string {
  return hospitals[0]?.hospital ?? "";
}

function todayTaipei(): string {
  return taipeiDay();
}

function selectionKey(hospital: string, department: string, date: string): string {
  return `${hospital}\u0000${department}\u0000${date}`;
}

function formatCheckedAt(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "尚無資料";
  const checkedAt = new Date(value);
  if (Number.isNaN(checkedAt.getTime())) return "時間格式無效";
  return new Intl.DateTimeFormat("zh-TW", {
    timeZone: "Asia/Taipei",
    calendar: "gregory",
    numberingSystem: "latn",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(checkedAt);
}

// No sign-in, or a LINE account that is not an organizer: nothing on the
// dashboard can work, so the page goes back to the login screen with the reason
// beside the LINE login button. What was typed and not saved is dropped; saved
// drafts live on the server and are listed again after the next sign-in.
function endSessionOnAccessError(error: unknown): boolean {
  if (!endsSession(error)) return false;
  if (sessionLapsed(error) && pausedPanel.confirming()) {
    endSessionDuringResume();
    return true;
  }
  showLoginScreen(sessionLapsed(error) ? signInNotice() : errorText(error));
  return true;
}

const RESUME_NOT_SENT = "登入已過期，恢復沒有送出，請重新登入後再按一次。";
const RESUME_UNANSWERED = "沒有收到回應，發送可能已經恢復。再按一次是安全的。";

// The login screen says the resume was not sent, and signing in again opens the
// panel: the address asks for it, as the alert link's does (#425).
function endSessionDuringResume(): void {
  const address = new URL(window.location.href);
  address.searchParams.set("panel", "paused-service");
  window.history.replaceState(null, "", address);
  panelAsked = true;
  showLoginScreen(RESUME_NOT_SENT);
}

// A sign-out that failed with no catalog text: still signed in, so say to try again.
const SIGN_OUT_NOT_FINISHED = "登出未完成，請再按一次登出。";

// Show a failed action in the warning style, where the organizer reads it as
// a failure; the success banner (`message`) never carries one. An access error
// ends the session instead. `fallback` is the sentence for an answer with no
// catalog text, naming the next step of the action that failed.
function reportFailure(error: unknown, fallback?: string): void {
  if (endSessionOnAccessError(error)) return;
  actionError = errorText(error, fallback);
  actionErrorDuplicate = duplicateIdOf(error);
}

function duplicateIdOf(error: unknown): string {
  return error instanceof OrganizerApiError && error.code === "duplicate_visit" ? error.visitId ?? "" : "";
}

// The visit, or the save of it, was refused because it changed since the page
// showed it (or its state no longer allows the action).
function isOutOfDate(error: unknown): error is OrganizerApiError {
  return error instanceof OrganizerApiError && error.code === "visit_action_not_allowed";
}

// What the refusal says needs attention now, as a sentence to add, or "".
function currentReasons(error: OrganizerApiError): string {
  const texts = (error.attentionReasons ?? []).flatMap(({ code, detail }) => visitErrorMessage(code, detail ?? {}) || []);
  return texts.length ? ` 目前需要處理：${texts.join("；")}。` : "";
}

// The link from a duplicate refusal to the visit that already exists, or "" when
// that visit is not on the page.
function existingVisitLink(id: string): string {
  if (!visits.some((visit) => visit.id === id)) return "";
  return ` <a class="existing-visit-link" href="#visit-${escapeHtml(id)}" data-show-visit="${escapeHtml(id)}">前往那一筆叫號追蹤</a>`;
}

// Back to the login screen, dropping what only a signed-in page holds. `reason`
// is the text beside the LINE login button.
function showLoginScreen(reason: string): void {
  authorized = false;
  message = reason;
  editing = null;
  formValues = null;
  initialPatientNumber = null;
  formErrors = {};
  memberLabelDraft = "";
  invitationUrl = null;
  invitationError = "";
  actionError = "";
  actionErrorDuplicate = "";
  confirmingStops.clear();
  stopFailures.clear();
  removalConfirms.clear();
  recipients = [];
  ownRecord = null;
  withdrawnOrganizers = [];
  visits = [];
  pausedServices = [];
  isCaptain = false;
  preLive = null;
}

function startFailureText(error: unknown, item: OrganizerVisit): string {
  if (error instanceof OrganizerApiError) {
    const refusal = scheduleStartRefusalMessage({
      code: error.code,
      hospitalName: hospitalEntry(item.hospital)?.display_name,
      scheduleEnd: error.scheduleEnd,
      releaseTime: error.releaseTime,
      // The backend names the day Start opens when it refuses a start-day-only
      // hospital; otherwise the draft's own visit date is the day in question.
      visitDate: error.visitDate ?? item.date,
      doctor: error.doctor,
      room: error.room,
      session: error.session,
    });
    if (refusal) return `${refusal}${currentReasons(error)}`;
  }
  return errorText(error);
}

// Signing in keeps the panel an alert link asked for (#425). Both addresses are
// fixed text: nothing from the page's address is copied into the link.
function loginPath(): string {
  return new URLSearchParams(window.location.search).get("panel") === "paused-service"
    ? "/auth/line?panel=paused-service"
    : "/auth/line";
}

function renderLogin(): string {
  return `<section class="panel login-panel" aria-labelledby="login-heading">
    <p class="eyebrow">設定者登入</p><h1 id="login-heading">登入以管理家人提醒</h1>
    <p class="intro">只有已授權的設定者能查看或修改叫號追蹤。請使用已設定的 LINE Login。</p>
    ${message ? `<p class="message${PLAIN_NOTICES.includes(message) ? "" : " message-warning"}" role="status">${escapeHtml(message)}</p>` : ""}
    <div class="login-actions"><a class="primary-button link-button" href="${loginPath()}">使用 LINE Login</a>${localTestMode ? '<button class="secondary-button" id="synthetic-login" type="button">本機合成測試登入</button>' : ""}</div>
    ${localTestMode ? '<p class="gate-note">本機合成測試登入不會呼叫 LINE。</p>' : ""}
  </section>`;
}

function recipientChoices(selected: string[]): string {
  if (!recipients.length) return `<p class="empty-inline">目前沒有已同意且可用的通知對象。</p>`;
  return recipients.map((recipient) => `<label class="recipient-choice"><input type="checkbox" name="recipient_ids" value="${escapeHtml(recipient.id)}" ${selected.includes(recipient.id) ? "checked" : ""}><span>${escapeHtml(recipientLabel(recipient))}</span></label>`).join("");
}

function rememberFormValues(): void {
  const form = document.querySelector<HTMLFormElement>("#visit-form");
  if (!form) return;
  const data = new FormData(form);
  const prev = formValues ?? {};
  const item = editing?.visit;
  // A cascading form hides fields that the current mode does not use; keep the
  // previous value for any field absent from the DOM instead of clearing it.
  const keep = (name: string, fallback: string): string => {
    if (form.elements.namedItem(name)) return String(data.get(name) ?? "");
    const stored = prev[name];
    return typeof stored === "string" ? stored : fallback;
  };
  formValues = {
    hospital: keep("hospital", item?.hospital ?? firstHospital()),
    date: keep("date", item?.date ?? ""),
    patient_number: keep("patient_number", initialPatientNumber ?? ""),
    department_code: keep("department_code", item?.department_code ?? ""),
    clinic_code: keep("clinic_code", item?.clinic_code ?? ""),
    session: keep("session", item?.session ?? "morning"),
    recipient_ids: form.elements.namedItem("recipient_ids")
      ? data.getAll("recipient_ids").map(String)
      : Array.isArray(prev.recipient_ids)
        ? prev.recipient_ids
        : [],
  };
}

function formValue(name: string, fallback: string): string {
  const value = formValues?.[name];
  return typeof value === "string" ? value : fallback;
}

function hasUnsavedFormChanges(): boolean {
  const form = document.querySelector<HTMLFormElement>("#visit-form");
  if (!form) return false;
  const data = new FormData(form);
  const current: Record<string, string | string[]> = {};
  for (const name of SETUP_FIELDS) {
    if (form.elements.namedItem(name)) current[name] = String(data.get(name) ?? "");
  }
  if (form.elements.namedItem("recipient_ids")) current.recipient_ids = data.getAll("recipient_ids").map(String);
  return hasUnsavedChanges({
    current,
    saved: editing?.visit,
    firstHospital: firstHospital(),
    firstDepartmentOf: (hospital) => hospitalEntry(hospital)?.departments[0]?.code,
    initialPatientNumber,
  });
}

function blockNavigationWithUnsavedChanges(): boolean {
  if (!hasUnsavedFormChanges()) return false;
  clearActionOutcome();
  message = "目前設定尚未儲存。請先儲存或取消修正，再開啟其他追蹤。";
  renderDashboard();
  return true;
}

// A setup form field named by its visible label alone. The label wraps nothing
// else, so neither `afterControl` (a preview or a detail list) nor an inline
// error joins the field's name. The helper text and the error, when shown,
// describe the field instead, and the error is also announced as an alert.
function fieldMarkup(
  name: string,
  label: string,
  control: (attributes: string) => string,
  { help = "", afterControl = "" }: { help?: string; afterControl?: string } = {},
): string {
  const id = `field-${name}`;
  const helpId = `${id}-help`;
  const errorId = `${id}-error`;
  const error = formErrors[name];
  const describedBy = [help ? helpId : "", error ? errorId : ""].filter(Boolean).join(" ");
  const attributes = `id="${id}" name="${name}"${describedBy ? ` aria-describedby="${describedBy}"` : ""}`;
  const helpMarkup = help ? `<small id="${helpId}">${help}</small>` : "";
  const errorMarkup = error ? `<p class="inline-error" id="${errorId}" role="alert">${escapeHtml(error)}</p>` : "";
  return `<div class="field"><label for="${id}">${label}</label>${control(attributes)}${afterControl}${helpMarkup}${errorMarkup}</div>`;
}

// The manual clinic-code parse preview, labelled from the catalog so it carries
// no hard-coded hospital format. Returned separately so it can be patched in
// place on input without re-rendering (and destroying) the whole form.
function clinicPreviewMarkup(labels: readonly string[], value: string): string {
  const { cls, html } = clinicCodePreview(labels, value);
  return `<div class="parse-preview ${cls}" id="clinic-preview"${html ? "" : " hidden"}>${html}</div>`;
}

/** The picker's answer, if it is the one for this hospital, department and date. */
function rosterFor(hospital: string, department: string, date: string) {
  return rosterKey === selectionKey(hospital, department, date) ? roster : null;
}

function clinicChoiceFor(
  entry: HospitalCatalogEntry,
  department: string,
  date: string,
): ClinicChoice {
  return clinicChoice({
    fullSchedule: entry.capability === "full_schedule",
    hospital: entry.hospital,
    department,
    date,
    today: todayTaipei(),
    roster: rosterFor(entry.hospital, department, date),
    saved: editing?.visit,
  });
}

// Only sessions the hospital offers: the catalog's, plus any the published
// schedule lists for this day. A saved draft keeps its own session in the list
// so editing never swaps it silently; saving it is refused with the reason.
function sessionFieldMarkup(
  entry: HospitalCatalogEntry,
  listed: readonly string[],
  selectedSession: string,
): string {
  const savedSession = editing?.visit?.session;
  const options = (Object.keys(sessionNames) as OrganizerVisit["session"][])
    .filter((value) => entry.sessions.includes(value) || listed.includes(value) || value === savedSession)
    .map((value) => `<option value="${value}" ${selectedSession === value ? "selected" : ""}>${sessionNames[value]}</option>`)
    .join("");
  return fieldMarkup("session", "診次", (attributes) => `<select ${attributes} required>${options}</select>`);
}

// A submitted date gets its error under the date field; the notice would only
// repeat the same sentence, so it gives way.
function clinicNoticeMarkup(notice: string): string {
  return formErrors.date === notice ? "" : `<p class="edit-notice">${escapeHtml(notice)}</p>`;
}

function clinicSectionMarkup(
  entry: HospitalCatalogEntry,
  selectedDept: string,
  selectedDate: string,
  selectedClinic: string,
  selectedSession: string,
): string {
  const selectionReady = Boolean(selectedDept) && Boolean(selectedDate);
  if (!selectionReady) {
    return `<p class="gate-note">請先選擇科別與看診日期。</p>`;
  }
  const choice = clinicChoiceFor(entry, selectedDept, selectedDate);
  const answer = rosterFor(entry.hospital, selectedDept, selectedDate);
  if (choice === "loading") {
    return `<div class="loading-row"><span class="spinner" aria-hidden="true"></span><span role="status">正在讀取臺大門診表…</span></div>`;
  }
  const readLabel = scheduleReadLabel(answer?.schedule_read_at, todayTaipei());
  const readTime = readLabel ? `<p class="gate-note schedule-read-at">${readLabel}</p>` : "";
  if (choice === "pick" && answer) {
    const options = answer.clinics
      .map((clinic) => `<option value="${escapeHtml(clinic.clinic_code)}" ${selectedClinic === clinic.clinic_code ? "selected" : ""}>${escapeHtml(clinic.label)}</option>`)
      .join("");
    const chosen = answer.clinics.find((clinic) => clinic.clinic_code === selectedClinic);
    const rosterHelp = selectedDate === todayTaipei()
      ? "只列出當天該科實際看診的醫師；診間與診次自動帶入。來源吻合不代表號碼已與現場燈號核實。"
      : "只列出該日該科排班的醫師；診間與診次自動帶入。院方可能調整排班，系統每天會重新核對，按開始時也會再核對一次。";
    // A clinic of the day did not read, so the list may lack its doctor.
    const helper = answer.incomplete
      ? `${rosterHelp}院方這天的門診表有門診讀不出來，名單可能少了醫師；找不到時請稍後再試。`
      : rosterHelp;
    const detailRows = (chosen?.details ?? [])
      .map((detail) => `<div><dt>${escapeHtml(detail.label)}</dt><dd>${escapeHtml(detail.value)}</dd></div>`)
      .join("");
    const detailList = detailRows ? `<dl class="clinic-details" role="group" aria-label="院方公布的此診的資料">${detailRows}</dl>` : "";
    return readTime + fieldMarkup(
      "clinic_code",
      "醫師 / 診間",
      (attributes) => `<select ${attributes} required><option value="" ${selectedClinic ? "" : "selected"}>請選擇醫師</option>${options}</select><input type="hidden" name="session" value="${escapeHtml(chosen?.session ?? "")}">`,
      { help: helper, afterControl: detailList },
    );
  }

  if (choice === "unreachable") {
    return `<div class="inline-state inline-error picker-unreachable" role="alert"><p>${escapeHtml(answer?.failure_text ?? "")}</p><button class="secondary-button" id="retry-clinics" type="button">再試一次</button></div>`;
  }
  if (choice === "past") return clinicNoticeMarkup(degradeNotice("visit_date_past"));
  if (choice === "no_clinic") return readTime + clinicNoticeMarkup(NO_CLINIC_LISTED);
  if (choice === "keep") {
    const saved = editing?.visit;
    return `${readTime}<p class="edit-notice">${escapeHtml(degradeNotice(answer?.reason ?? ""))}已選的門診「${escapeHtml(saved ? clinicName(saved) : "")}」保留不變。</p>
    <input type="hidden" name="clinic_code" value="${escapeHtml(saved?.clinic_code ?? "")}"><input type="hidden" name="session" value="${escapeHtml(saved?.session ?? "")}">`;
  }
  if (choice === "to_be_chosen") {
    const reason = answer?.reason === "visit_date_out_of_schedule_window" && answer.schedule_end
      ? unpublishedDayNotice({
        hospitalName: entry.display_name,
        scheduleEnd: answer.schedule_end,
        releaseTime: answer.release_time,
        visitDate: selectedDate,
      })
      : degradeNotice(answer?.reason ?? "");
    return `${readTime}<p class="edit-notice">${escapeHtml(reason)}${TO_BE_CHOSEN_HINT}</p>
    <input type="hidden" name="clinic_to_be_chosen" value="1">
    ${sessionFieldMarkup(entry, answer?.offered_sessions ?? [], selectedSession)}`;
  }
  // Manual entry: a hospital that publishes no clinic schedule. The part labels
  // come from the catalog, so the preview carries no hard-coded hospital
  // format. A mismatch is only a hint, never a submit gate.
  const labels = entry.clinic_code_labels;
  const preview = clinicPreviewMarkup(labels, selectedClinic);
  const formatHint = labels.length
    ? `照院方進度頁上顯示的「${escapeHtml(labels.join(" / "))}」文字填寫。`
    : "照院方進度頁上顯示的資訊填寫。";
  const codeField = fieldMarkup(
    "clinic_code",
    "診間代碼",
    (attributes) => `<input ${attributes} maxlength="64" value="${escapeHtml(selectedClinic)}" autocomplete="off" required>`,
    { help: "比對忽略大小寫、空白、標點；上面的即時預覽顯示系統讀到的內容供你核對。", afterControl: preview },
  );
  return `${clinicNoticeMarkup(currentNumberOnlyNotice())}
    <p class="source-ref">${sourceLinkMarkup(entry.source_url)}<small>${formatHint}</small></p>
    ${codeField}
    ${sessionFieldMarkup(entry, [], selectedSession)}`;
}

function formMarkup(): string {
  const item = editing?.visit;
  const storedRecipients = item?.recipients.map((recipient) => recipient.id) ?? [];
  const draftRecipients = formValues?.recipient_ids;
  const selectedRecipients = Array.isArray(draftRecipients) ? draftRecipients : storedRecipients;

  const selectedHospital = formValue("hospital", item?.hospital ?? firstHospital());
  const entry = hospitalEntry(selectedHospital);
  const capability = entry?.capability ?? "unsupported";
  const departments = entry?.departments ?? [];
  const selectedDept = formValue("department_code", item?.department_code ?? departments[0]?.code ?? "");
  const selectedDate = formValue("date", item?.date ?? "");
  const selectedClinic = formValue("clinic_code", item?.clinic_code ?? "");
  const selectedSession = formValue("session", item?.session ?? "morning");

  const formTitle = item ? "修正草稿" : "建立叫號追蹤";
  const submitLabel = formSaving ? "儲存中…" : item ? "儲存草稿" : "建立草稿";
  const showCancel = Boolean(item) || (!item && formValues !== null && hasUnsavedFormChanges());
  const cancelLabel = item ? "取消修正" : "清除未儲存草稿";

  const hospitalRadios = hospitals.length
    ? hospitals.map((hospital) => {
      const disabled = hospital.capability === "unsupported";
      return `<label class="choice"><input type="radio" name="hospital" value="${escapeHtml(hospital.hospital)}" ${selectedHospital === hospital.hospital ? "checked" : ""} ${disabled ? "disabled" : ""} required><span>${escapeHtml(hospital.display_name)}</span>${disabled ? `<span class="choice-note">尚未支援</span>` : ""}</label>`;
    }).join("")
    : `<p class="empty-inline">正在載入醫院清單…</p>`;

  let body: string;
  if (!entry || capability === "unsupported") {
    body = `<div class="state-off" role="status"><p class="state-off-title">此醫院尚未支援叫號追蹤</p><p>目前無法取得這家醫院的即時候診進度，待來源確認後開通。</p></div>`;
  } else {
    const deptOptions = departments
      .map((dept) => `<option value="${escapeHtml(dept.code)}" ${selectedDept === dept.code ? "selected" : ""}>${escapeHtml(dept.display_name)}</option>`)
      .join("");
    const deptPrompt = departments.length > 1 ? `<option value="" ${selectedDept ? "" : "selected"}>請選擇科別</option>` : "";
    const departmentField = fieldMarkup(
      "department_code",
      "科別",
      (attributes) => `<select ${attributes} required>${deptPrompt}${deptOptions}</select>`,
    );
    const dateField = fieldMarkup(
      "date",
      "看診日期",
      (attributes) => `<input ${attributes} type="date" value="${escapeHtml(selectedDate)}" required>`,
    );
    const clinicSection = clinicSectionMarkup(entry, selectedDept, selectedDate, selectedClinic, selectedSession);
    const patientField = fieldMarkup(
      "patient_number",
      "看診號碼",
      (attributes) => `<input ${attributes} type="text" inputmode="numeric" pattern="[1-9][0-9]{0,5}" maxlength="6" title="請輸入 1 到 999999 的數字" value="${escapeHtml(formValue("patient_number", initialPatientNumber ?? ""))}" required>`,
      { help: "僅供這筆追蹤使用；已儲存草稿會顯示看診號碼，方便辨識。" },
    );
    body = `<div class="form-grid">${departmentField}${dateField}</div>${clinicSection}${patientField}`;
  }

  const rosterPending = Boolean(entry) && capability === "full_schedule" && Boolean(selectedDept) && Boolean(selectedDate)
    && selectedDate >= todayTaipei()
    && !(roster !== null && rosterKey === selectionKey(selectedHospital, selectedDept, selectedDate));
  const rosterFailed = roster !== null && Boolean(roster.failure_text) && rosterKey === selectionKey(selectedHospital, selectedDept, selectedDate);
  const submitDisabled = formSaving || rosterPending || rosterFailed || !entry || capability === "unsupported" || hospitals.length === 0;

  return `<section class="panel" aria-labelledby="setup-heading">
    <div class="panel-heading"><div><p class="eyebrow">草稿設定</p><h2 id="setup-heading">${formTitle}</h2></div><span class="step-count">${item ? formatVisitState(item.state) : "新草稿"}</span></div>
    ${item ? `<p class="edit-notice" role="status">你正在修改已儲存的草稿。畫面上的變更尚未儲存；取消會捨棄這次編輯，儲存後仍須檢查才能開始追蹤。</p>` : `<p class="intro">先建立草稿，再在已儲存草稿檢查並開始。建立或儲存草稿不會開始追蹤，也不會傳送通知。</p>`}
    <form id="visit-form" novalidate>
      <fieldset class="hospital-options"><legend>醫院</legend>${hospitalRadios}</fieldset>
      ${body}
      <fieldset class="recipient-panel"><legend>通知對象</legend><div class="recipient-list">${recipientChoices(selectedRecipients)}</div></fieldset>
      <div class="action-row"><button class="primary-button" type="submit" ${submitDisabled ? "disabled" : ""}>${submitLabel}</button>${showCancel ? `<button class="secondary-button" id="cancel-edit" type="button" ${formSaving ? "disabled" : ""}>${cancelLabel}</button>` : ""}</div>
      ${formSaving ? `<p class="inline-state" role="status">正在儲存草稿…</p>` : ""}
    </form>
    <p class="gate-note">儲存只會建立或更新草稿。連結不代表已查詢院方資料。</p>
  </section>`;
}

// The link from a draft refused for "another visit is running" to that visit's
// card, or "" when the refusal is something else or the running card is gone.
function runningVisitLink(item: OrganizerVisit): string {
  if (startFailures.get(item.id)?.code !== "another_visit_running") return "";
  const running = visits.find((visit) => visit.id !== item.id && ["active", "stopping"].includes(visit.state));
  if (!running) return "";
  // Stop on a visit with a send in flight leaves it `stopping` until the send
  // settles, and that still blocks Start: say so instead of a bare retry.
  const stoppingNote = running.state === "stopping" ? " 它正在停止中，確認關閉後即可再開始。" : "";
  return `${stoppingNote} <a class="running-visit-link" href="#visit-${escapeHtml(running.id)}">前往進行中的叫號追蹤</a>`;
}

// The glossary's words for a draft whose clinic has not been picked yet.
function clinicName(item: OrganizerVisit): string {
  return item.clinic_picker_name ?? item.clinic_code ?? "待選門診";
}

function acknowledgeButton(item: OrganizerVisit, { code, detail, actions }: AttentionReason): string {
  if (!actions.includes("acknowledge")) return "";
  const pending = pendingAcknowledgements.has(`${item.id}\u0000${code}`);
  return `<button class="secondary-button acknowledge-button" type="button" data-acknowledge-visit="${escapeHtml(item.id)}" data-acknowledge-reason="${escapeHtml(code)}" data-acknowledge-detail="${escapeHtml(JSON.stringify(detail))}" ${pending ? "disabled" : ""}>${pending ? "處理中…" : "知道了"}</button>`;
}

// What was found wrong with a visit, each reason with its next step. A draft
// shows every reason; a running visit shows the delivery problems and what the
// visit-day reads found, and any other visit past draft only the delivery
// problems, since the rest speak of a setup it can no longer correct. An ended
// visit keeps only
// those still waiting for 知道了: there is nothing else left to do about it.
function attentionNotice(item: OrganizerVisit): string {
  const reasons = (item.attention_reasons ?? []).flatMap((reason) => {
    const { code, detail, actions } = reason;
    const found = visitErrorMessage(code, detail ?? {});
    if (!found) return [];
    const shown = item.state === "draft" || REFUSAL_TEXTS[code].delivery
      || (item.state === "active" && REFUSAL_TEXTS[code].running);
    if (!shown || (item.state === "ended" && !actions.includes("acknowledge"))) return [];
    return [`<li><strong>${escapeHtml(found)}</strong><span>${escapeHtml(REFUSAL_TEXTS[code].nextStep ?? "")}</span>${acknowledgeButton(item, reason)}</li>`];
  });
  if (reasons.length === 0) return "";
  return `<div class="attention" role="group" aria-label="需要處理"><p>需要處理</p><ul>${reasons.join("")}</ul></div>`;
}

// The reasons a running visit's source-read line speaks for (#544): they have no
// text of their own under 需要處理.
function unworded(item: OrganizerVisit): AttentionReason[] {
  if (item.state !== "active") return [];
  return (item.attention_reasons ?? []).filter(({ code }) => REFUSAL_TEXTS[code]?.running && !visitErrorMessage(code));
}

// A later read may say something else while a substitute is still to be
// acknowledged, so the line keeps saying it beside the button.
function sourceLine(item: OrganizerVisit, status: string): string {
  const reason = item.source_read?.reason;
  const own = item.state === "active" && reason === "ambiguous_match"
    ? (item.attention_reasons ?? []).map(({ code }) => REFUSAL_TEXTS[code]?.sourceLine).find(Boolean)
    : undefined;
  const latest = own ?? formatSourceRead(status, reason);
  const substitute = SOURCE_READ_TEXTS.substitute_doctor;
  return unworded(item).some(({ actions }) => actions.includes("acknowledge")) && !latest.includes(substitute)
    ? `${latest} · ${substitute}`
    : latest;
}

function sourceLineButton(item: OrganizerVisit): string {
  return unworded(item).map((reason) => acknowledgeButton(item, reason)).join("");
}

// The next action makes the last one's outcome old news.
function clearActionOutcome(): void {
  message = "";
  actionError = "";
  actionErrorDuplicate = "";
  departedStartFailure = null;
  stopFailures.clear();
}

// The heading every card shares; a running or draft card adds its state.
function visitHeading(item: OrganizerVisit, badge = ""): string {
  return `<div class="visit-heading"><div><p class="eyebrow">${escapeHtml(hospitalDisplayName(item.hospital))}</p><h3 id="visit-${escapeHtml(item.id)}">${escapeHtml(item.date)} · ${escapeHtml(departmentName(item))} · <span class="heading-clinic">${escapeHtml(clinicName(item))}</span></h3><p class="visit-session">${escapeHtml(sessionNames[item.session])}</p></div>${badge}</div>`;
}

// The recipients, each with 移除 where the backend offers it.
function recipientsSummaryMarkup(item: OrganizerVisit): string {
  if (!item.recipients.length) {
    // Everyone it told was removed from the recipient list.
    return item.state === "draft" ? "還沒有通知對象，請按修正草稿選擇要通知的家人。" : "沒有通知對象";
  }
  // A running visit offers no 移除 on someone it would leave nobody without: say why.
  const lastRecipientNote = item.state === "active" && item.recipients.some((recipient) => !recipient.actions?.includes("remove"))
    ? `<p class="gate-note">至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。</p>` : "";
  return `<div><ul class="recipient-summary">${item.recipients.map((recipient) => {
    const pendingRemoval = pendingRecipientRemovals.has(`${item.id}\u0000${recipient.id}`);
    const label = recipientLabel(recipient);
    const remove = recipient.actions?.includes("remove")
      ? `<button class="recipient-remove-button" type="button" data-remove-visit="${escapeHtml(item.id)}" data-remove-recipient="${escapeHtml(recipient.id)}" aria-label="移除通知對象 ${escapeHtml(label)}" ${pendingStops.has(item.id) || pendingRemoval ? "disabled" : ""}>${pendingRemoval ? "移除中…" : "移除"}</button>`
      : "";
    return `<li><span>${escapeHtml(label)}</span>${remove}</li>`;
  }).join("")}</ul>${lastRecipientNote}</div>`;
}

function patientNumberMarkup(item: OrganizerVisit): string {
  return typeof item.patient_number === "number"
    ? `<div><dt>看診號碼</dt><dd>${escapeHtml(String(item.patient_number))}</dd></div>`
    : "";
}

// An ended visit is final: what it was, why it ended and when it is deleted.
// 知道了, when a reason still offers it, comes with the attention notice.
function endedCard(item: OrganizerVisit): string {
  return `<article class="visit-card" aria-labelledby="visit-${escapeHtml(item.id)}">
    ${visitHeading(item)}
    <p class="inline-state" role="status">${escapeHtml(endReasonText(item) ?? "")}</p>
    ${attentionNotice(item)}
    <dl class="details">
      ${patientNumberMarkup(item)}
      <div><dt>通知對象</dt><dd>${recipientsSummaryMarkup(item)}</dd></div>
    </dl>
    <p class="deletion-time">${escapeHtml(formatDeletionTime(item.delete_after))}</p>
  </article>`;
}

// 停止追蹤 and, once pressed, the step that confirms it.
function stopRowMarkup(item: OrganizerVisit, sentence: string, note: string): string {
  const id = escapeHtml(item.id);
  const pendingStop = pendingStops.has(item.id);
  const action = confirmingStops.has(item.id)
    ? `<small id="stop-hint-${id}">停止後無法恢復，要再追蹤得重新設定一筆。</small><button class="stop-button" type="button" id="stop-confirm-${id}" data-stop-confirm="${id}" data-keep-focus aria-describedby="stop-hint-${id}">確定停止</button><button class="secondary-button" type="button" id="stop-cancel-${id}" data-stop-cancel="${id}" data-keep-focus>取消</button>`
    : `<button class="stop-button" type="button" data-stop="${id}" aria-describedby="stop-hint-${id}" ${pendingStop ? "disabled" : ""}>${pendingStop ? "停止中" : "停止追蹤"}</button><small id="stop-hint-${id}">看完診或不需要時按，停止後無法恢復。</small>`;
  const failure = stopFailures.get(item.id);
  return `<div class="stop-row"><div><p>${sentence}</p><small>${note}</small></div><div class="stop-action">${action}</div></div>
    ${failure ? `<p class="inline-state inline-error" role="alert">${escapeHtml(failure)}</p>` : ""}`;
}

function visitCard(item: OrganizerVisit): string {
  const stateKey = visitStatusKey(item);
  const pendingStop = pendingStops.has(item.id);
  const displayStateKey = pendingStop ? "stopping" : stateKey;
  const pendingStart = pendingStarts.has(item.id);
  // During a send interruption a card's state sentence gives way to the notice.
  const paused = sendingInterrupted(pausedServices) ? NOTICE_TEXTS.send_interrupted : null;
  const stopSentence = pendingStop ? "停止請求處理中…" : paused?.active_card.text ?? "追蹤中。停止確認後，系統會停止後續檢查與通知。";
  const stopNote = (!pendingStop && paused?.active_card.note) || "停止完成前，狀態仍以服務回覆為準。";
  const draftSentence = item.state !== "draft" ? ""
    : editing?.visit.id === item.id ? "清單仍顯示已儲存的草稿。先儲存或取消修正，再檢查並開始。"
    : !canRequestStart(item) ? "開始前請填妥醫院、日期、科別、診間、診次，並選擇至少一位通知對象。"
    : !paused ? "服務會重新檢查來源資料。只有取得新鮮、可信且完全符合診次的觀察後，服務才會回覆啟動成功；失敗時維持草稿。"
    : pendingStart || startFailures.has(item.id) ? "" : paused.draft_card.text;
  const notification = item.notification;
  const sourceStatus = item.source_read?.status ?? "unavailable";
  return `<article class="visit-card" aria-labelledby="visit-${escapeHtml(item.id)}">
    ${visitHeading(item, `<span class="state state-${displayStateKey}">${pendingStop ? "停止中" : stateKey === "source-unavailable" ? "來源暫不可用 · 草稿" : formatVisitState(item.state)}</span>`)}
    ${attentionNotice(item)}
    <dl class="details">
      <div><dt>科別・診間・診次</dt><dd>${escapeHtml(departmentName(item))}・${escapeHtml(clinicName(item))}・${escapeHtml(sessionNames[item.session])}</dd></div>
      ${patientNumberMarkup(item)}
      <div><dt>院方資料來源</dt><dd>${sourceLinkMarkup(item.source_url)}</dd></div>
      <div><dt>通知對象</dt><dd>${recipientsSummaryMarkup(item)}</dd></div>
      <div><dt>最近檢查</dt><dd>${escapeHtml(formatCheckedAt(item.observation?.checked_at))}</dd></div>
      <div><dt>院方觀察</dt><dd>${item.observation?.highest_called ? `已叫最大號 ${escapeHtml(String(item.observation.highest_called))}` : "尚無可用的號碼觀察"}</dd></div>
      <div><dt>來源狀態</dt><dd>${escapeHtml(sourceLine(item, sourceStatus))}${sourceLineButton(item)}</dd></div>
      <div><dt>訊息傳送結果</dt><dd>共 ${notification.count} 則；已接受 ${notification.accepted} 則；需留意 ${notification.issues} 則</dd></div>
    </dl>
    ${item.actions.includes("stop") ? stopRowMarkup(item, stopSentence, stopNote) : ""}
    ${item.state === "stopping" ? `<p class="inline-state" role="status">${END_REASON_TEXTS.organizer_stopped}</p>` : ""}
    ${pendingStart ? `<p class="inline-state" role="status">${readingClinicSchedules.has(item.id) ? "正在確認門診表…" : "正在檢查可信院方觀察…"}</p>` : ""}
    ${startFailures.has(item.id) && !pendingStart && item.state === "draft" ? `<p class="inline-state inline-error" role="alert">${escapeHtml(startFailures.get(item.id)?.text ?? "")}${runningVisitLink(item)}${existingVisitLink(startFailures.get(item.id)?.duplicateId ?? "")}</p>` : ""}
    <div class="visit-actions">
      ${item.actions.includes("edit") ? `<button class="secondary-button" type="button" data-edit="${escapeHtml(item.id)}" ${formSaving ? "disabled" : ""}>修正草稿</button>` : ""}
      ${item.actions.includes("start") ? `<button class="primary-button" type="button" data-start="${escapeHtml(item.id)}" ${canRequestStart(item) && !pendingStart && !formSaving && editing?.visit.id !== item.id ? "" : "disabled"}>${pendingStart ? "檢查中…" : "檢查並開始"}</button>` : ""}
    </div>
    ${draftSentence ? `<p class="gate-note">${draftSentence}</p>` : ""}
  </article>`;
}

function ownRecordView(): OwnRecordView {
  return { problem: ownRecord, withdrawn: withdrawnOrganizers, isCaptain, pending: pendingPutBacks, escapeHtml };
}

const REMOVAL_NOT_FINISHED = "移除沒有完成，請再按一次「移除」。";
const REMOVAL_CHANGED = "會結束的追蹤已經不同了，請再確認一次。";
const REMOVAL_ENDING = "正在移除並結束追蹤。有 LINE 通知正在送出時，會等它有結果才完成。";

function removalSentence(name: string, visit: VisitEndedByRemoval): string {
  const [, month, day] = visit.date.split("-").map(Number);
  const where = `${month}/${day} ${visit.department_name} ${visit.room}`;
  const ending = "這筆追蹤會結束，不會再發任何 LINE 通知，也不能再加人。";
  return visit.reason === "only_recipient"
    ? `${name}是 ${where} 唯一的通知對象。移除後，${ending}`
    : `${where} 的其他通知對象都收不到 LINE 通知。移除${name}後，${ending}`;
}

function memberRow(recipient: Recipient): string {
  const id = escapeHtml(recipient.id);
  const label = recipientLabel(recipient);
  const name = `<span>${escapeHtml(label)}</span>`;
  const confirm = removalConfirms.get(recipient.id);
  if (confirm) {
    const changed = confirm.changed ? `<p><strong>${REMOVAL_CHANGED}</strong></p>` : "";
    const sentences = confirm.visits.map((visit) => `<p>${escapeHtml(removalSentence(label, visit))}</p>`).join("");
    const button = (kind: string, style: string, text: string) =>
      `<button class="${style}" type="button" id="withdraw-${kind}-${id}" data-withdraw-${kind}="${id}" data-keep-focus aria-describedby="withdraw-text-${id}">${text}</button>`;
    return `<li class="is-confirming">${name}<div class="stop-row"><div id="withdraw-text-${id}">${changed}${sentences}</div><div class="stop-action">${button("confirm", "stop-button", "移除並結束")}${button("cancel", "secondary-button", "取消")}</div></div></li>`;
  }
  if (!recipient.actions?.includes("remove")) return `<li>${name}</li>`;
  const pending = pendingMemberWithdrawals.has(recipient.id);
  const remove = `<button class="recipient-remove-button" type="button" data-withdraw-member="${id}" aria-label="從通知名單移除 ${escapeHtml(label)}" ${pending ? "disabled" : ""}>${pending ? "移除中…" : "移除"}</button>`;
  return endingRemovals.has(recipient.id)
    ? `<li class="is-confirming">${name}${remove}<div class="stop-row"><p role="status">${REMOVAL_ENDING}</p></div></li>`
    : `<li>${name}${remove}</li>`;
}

// `confirmed` is the visits the organizer agreed to end, none on the first press.
async function removeFromList(id: string, confirmed?: string[]): Promise<void> {
  if (pendingMemberWithdrawals.has(id)) return;
  pendingMemberWithdrawals.add(id);
  if (confirmed) endingRemovals.add(id);
  removalConfirms.delete(id);
  clearActionOutcome();
  renderDashboard();
  // Whether the organizer went somewhere else while the answer was on its way.
  let movedAway = false;
  const noteMove = () => { movedAway = true; };
  document.addEventListener("focusin", noteMove);
  let asked = false;
  try {
    const { ended_visit_ids: ended } = await withdrawMember(id, { confirmedVisitIds: confirmed });
    message = ended.length ? "已從通知名單移除，追蹤也已結束。" : "已從通知名單移除。";
  } catch (error) {
    if (error instanceof OrganizerApiError && error.code === "removal_needs_confirmation" && error.visitsEnded) {
      asked = true;
      removalConfirms.set(id, { visits: error.visitsEnded, changed: Boolean(confirmed) });
      removalPresses.arm();
    } else {
      reportFailure(error, REMOVAL_NOT_FINISHED);
    }
  } finally {
    pendingMemberWithdrawals.delete(id);
    endingRemovals.delete(id);
    if (asked) {
      document.removeEventListener("focusin", noteMove);
      renderDashboard();
      // A held Enter key repeats: it must land on 取消, never on 移除並結束.
      if (!movedAway) document.getElementById(`withdraw-cancel-${id}`)?.focus({ preventScroll: true });
      await loadDashboard();
    } else {
      await loadDashboard();
      document.removeEventListener("focusin", noteMove);
      if (!movedAway) focusAfterRemoval(id);
    }
  }
}

// The button that was pressed is repainted away: the keyboard goes back to it,
// or to the list's heading once the person is off the list.
function focusAfterRemoval(id: string): void {
  const target = document.querySelector<HTMLElement>(`[data-withdraw-member="${CSS.escape(id)}"]`)
    ?? document.getElementById("members-heading");
  target?.focus({ preventScroll: true });
}

function membersPanel(): string {
  return `<section class="panel members-panel" aria-labelledby="members-heading">
    <div class="panel-heading"><h2 id="members-heading" tabindex="-1">通知名單</h2><div class="invite-controls"><label class="invite-label" for="member-label">稱呼</label><input id="member-label" type="text" maxlength="40" placeholder="例如：媽媽" value="${escapeHtml(memberLabelDraft)}"><button class="primary-button" id="invite-member" type="button" ${invitationCreating ? "disabled" : ""}>${invitationCreating ? "建立邀請中…" : "邀請家人"}</button></div></div>
    ${invitationError ? `<p class="message message-warning" role="alert">${escapeHtml(invitationError)}</p>` : ""}
    ${invitationUrl ? `<div class="invitation-link"><label for="invitation-url-input">邀請連結（限一次使用）</label><div class="invitation-link-row"><input id="invitation-url-input" type="text" readonly value="${escapeHtml(invitationUrl)}"><button class="secondary-button" id="copy-invitation" type="button">${copyFeedback || "複製連結"}</button></div><p class="gate-note">請自行透過你的 LINE 將這個連結傳送給家人；連結限一次使用，使用後即失效。</p></div>` : ""}
    ${recipients.length ? "" : `<p class="empty-inline">通知名單目前沒有人。</p>`}
    ${recipients.length || withdrawnOrganizers.length
      ? `<ul class="member-list">${recipients.map(memberRow).join("")}${withdrawnOrganizerRows(ownRecordView())}</ul>`
      : ""}
  </section>`;
}

// The captain's own section: one read of one real detail page, only before the
// environment is live (#426).
function preLivePanel(): string {
  if (!preLive?.available) return "";
  const { departments, sessions, schedule_department: scheduleDepartment, last } = preLive;
  if (!preLiveChoice.department_code) preLiveChoice.department_code = departments[0]?.code ?? "";
  const option = (value: string, label: string, selected: string) =>
    `<option value="${escapeHtml(value)}" ${value === selected ? "selected" : ""}>${escapeHtml(label)}</option>`;
  const departmentOptions = departments
    .map((department) => option(department.code, department.display_name, preLiveChoice.department_code))
    .join("");
  const sessionOptions = sessions.map((session) => option(session, sessionNames[session], preLiveChoice.session)).join("");
  const running = preLivePending || last?.outcome === "running";
  let result = "";
  if (preLivePending) {
    result = `<p class="message message-warning" role="status">${PRE_LIVE_OUTCOME_TEXTS.running}</p>`;
  } else if (last) {
    result = preLiveResult(last, departments);
  }
  return `<section class="panel pre-live-panel" aria-labelledby="pre-live-heading">
    <div class="panel-heading"><div><p class="eyebrow">服務負責人</p><h2 id="pre-live-heading">上線前試讀</h2></div></div>
    <p class="intro">開通前讀一次臺大的一頁看診進度或一張門診表，用來量測系統負擔。不會發 LINE 通知，也不會建立追蹤。</p>
    <div class="form-grid"><div class="field"><label for="pre-live-page">試讀頁面</label><select id="pre-live-page">${option("detail", "看診進度詳細頁", preLivePage)}${option("schedule", `${scheduleDepartment.display_name}門診表`, preLivePage)}</select></div>${
      preLivePage === "detail"
        ? `<div class="field"><label for="pre-live-department">試讀科別</label><select id="pre-live-department">${departmentOptions}</select></div><div class="field"><label for="pre-live-session">試讀診次</label><select id="pre-live-session">${sessionOptions}</select></div>`
        : ""
    }</div>
    <div class="action-row"><button class="primary-button" id="pre-live-start" type="button" ${running ? "disabled" : ""}>${running ? "讀取中…" : "開始試讀"}</button></div>
    ${result}
  </section>`;
}

function preLiveResult(last: PreLiveReadRecord, departments: PreLiveRead["departments"]): string {
  const department = departments.find((item) => item.code === last.department_code)?.display_name ?? last.department_code;
  const read = last.session ? sessionNames[last.session] : "門診表";
  // Green once the page was read, amber while running or when it was not.
  const tone = last.outcome === "read" || last.outcome === "schedule_read" ? "" : " message-warning";
  // A schedule refusal stops the whole page, which has no session.
  const outcome = last.page === "schedule" && last.outcome === "refused"
    ? "院方拒絕讀取，今天不再讀這張門診表。"
    : PRE_LIVE_OUTCOME_TEXTS[last.outcome] ?? "";
  const { total_ms: total, steps, median_ms: median, slowest_ms: slowest } = last;
  const figures = total === undefined ? "" : `<br>總時間 ${(total / 1000).toFixed(1)} 秒・${steps} 步<br>單步中位數 ${median} 毫秒・最慢 ${slowest} 毫秒`;
  return `<p class="message${tone}" role="status">上次試讀：${escapeHtml(department)}・${read}（${escapeHtml(formatCheckedAt(last.started_at))}）<br>${outcome}${figures}</p>`;
}

async function refreshPreLive(): Promise<void> {
  // Without an answer the section stays as it was.
  preLive = await getSchedulerStatus().then((status) => status.pre_live_read ?? null, () => preLive);
}

const PRE_LIVE_RECHECK_MS = 3000;
let preLiveRecheck: number | null = null;

// A read still running that this page is not waiting for, such as after a
// reload: ask until it ends.
function followRunningPreLiveRead(): void {
  if (preLiveRecheck !== null || preLivePending || preLive?.last?.outcome !== "running") return;
  preLiveRecheck = window.setTimeout(async () => {
    preLiveRecheck = null;
    if (!authorized) return;
    await refreshPreLive();
    repaintInBackground();
  }, PRE_LIVE_RECHECK_MS);
}

type FieldFocus = { selector: string; start: number | null; end: number | null };

// The dashboard repaints wholesale (polling, fetches, button actions), which
// drops the focused field. Remember it and put the cursor back after the paint
// so typing or keyboard navigation is not interrupted.
function captureFieldFocus(): FieldFocus | null {
  const active = document.activeElement as HTMLInputElement | HTMLSelectElement | HTMLButtonElement | null;
  const keeps = active instanceof HTMLInputElement || active instanceof HTMLSelectElement
    || (active instanceof HTMLButtonElement && active.dataset.keepFocus !== undefined);
  if (!keeps || !app?.contains(active)) return null;
  let selector = "";
  if (active.id) selector = `#${CSS.escape(active.id)}`;
  else if (active.name) {
    selector = `${active.tagName.toLowerCase()}[name="${CSS.escape(active.name)}"]`;
    if (active instanceof HTMLInputElement && (active.type === "checkbox" || active.type === "radio")) {
      selector += `[value="${CSS.escape(active.value)}"]`;
    }
  }
  if (!selector) return null;
  const textual = active instanceof HTMLInputElement && ["text", "search", "url", "tel", "password"].includes(active.type);
  return { selector, start: textual ? active.selectionStart : null, end: textual ? active.selectionEnd : null };
}

function restoreFieldFocus(focus: FieldFocus | null): void {
  if (!focus) return;
  const field = app?.querySelector<HTMLInputElement | HTMLSelectElement>(focus.selector);
  if (!field) return;
  // preventScroll: a repaint while the organizer scrolls must not drag the
  // page back to this field.
  const { scrollX, scrollY } = window;
  field.focus({ preventScroll: true });
  // Chrome ignores preventScroll on a date field, so put the page back if it moved.
  if (field.type === "date" && (window.scrollX !== scrollX || window.scrollY !== scrollY)) {
    window.scrollTo({ left: scrollX, top: scrollY, behavior: "instant" });
  }
  if (field instanceof HTMLInputElement && focus.start !== null && focus.end !== null) {
    field.setSelectionRange(focus.start, focus.end);
  }
}

// While an input method is composing a word (Chinese, Japanese, Korean), a
// repaint would replace the field and end the composition: the sounds typed so
// far land in the field as plain text and the candidates cannot be picked.
// The repaint waits until the word is committed.
let composing = false;
let repaintAfterComposition = false;

document.addEventListener("compositionstart", () => {
  composing = true;
});
function endComposition(): void {
  composing = false;
  if (!repaintAfterComposition) return;
  repaintAfterComposition = false;
  // After the committed text has reached the field.
  window.setTimeout(() => renderDashboard(), 0);
}

document.addEventListener("compositionend", endComposition);
// A field that loses focus ends its composition; never wait for an end that
// does not come.
document.addEventListener("focusout", endComposition);

const pausedPanel = createPausedPanel({
  resume: async () => {
    const signOutsBefore = signOuts;
    try {
      await resumeSending();
      // Signed out while it was on its way: the login screen already says so.
      return signOuts !== signOutsBefore ? { signedOut: true } : { resumed: true };
    } catch (error) {
      if (signOuts !== signOutsBefore) return { signedOut: true };
      const code = error instanceof OrganizerApiError ? error.code : "request_failed";
      // Refused before anything was done: the page or its sign-in is too old.
      if (sessionLapsed(error) || code === "page_expired") endSessionDuringResume();
      else if (!endSessionOnAccessError(error)) {
        // With no answer of ours, the resume may have gone through.
        return { failure: code === "request_failed" ? RESUME_UNANSWERED : errorText(error) };
      }
      renderDashboard();
      return { signedOut: true };
    }
  },
  afterResume: () => loadDashboard(),
  onResumeChange: () => repaintInBackground(),
  formatTime: formatCheckedAt,
  escapeHtml,
});

function paintPausedPanel(): void {
  pausedPanel.update({ services: pausedServices, isCaptain });
}

// Everything a refresh can change on the page.
function serverState(): string {
  return JSON.stringify([
    authorized, loading, localTestMode, message, refreshWarning,
    recipients, ownRecord, withdrawnOrganizers, visits, pausedServices, isCaptain, hospitals, preLive,
  ]);
}

// Whether the organizer has a native calendar or dropdown open. A repaint
// replaces its field, which closes it. Browsers without :open answer false.
function nativePickerIsOpen(): boolean {
  const active = document.activeElement;
  if (!(active instanceof HTMLInputElement || active instanceof HTMLSelectElement)) return false;
  try {
    return active.matches(":open");
  } catch {
    return false;
  }
}

// A date field reports a change after the first digit that makes a whole date,
// so the rest of that day or year is still to come.
const DATE_TYPING_PAUSE_MS = 1000;

function dateIsBeingTyped(): boolean {
  const active = document.activeElement;
  return active instanceof HTMLInputElement && active.type === "date"
    && performance.now() - lastDateKeyAt < DATE_TYPING_PAUSE_MS;
}

// A repaint the organizer did not ask for: it waits for an open calendar or
// dropdown to close and for a date to be typed, and never drops what is in the
// form.
function repaintInBackground(): void {
  if (!nativePickerIsOpen() && !dateIsBeingTyped()) {
    renderDashboard();
    return;
  }
  backgroundRepaintTimer ??= window.setTimeout(() => {
    backgroundRepaintTimer = null;
    repaintInBackground();
  }, 250);
}

function endedSectionMarkup(ended: OrganizerVisit[]): string {
  if (!ended.length) return "";
  return `<section class="visits ended-visits" aria-labelledby="ended-heading"><div class="section-heading"><h2 id="ended-heading">已結束 <span class="draft-count">${ended.length}</span></h2><button class="secondary-button drafts-toggle" type="button" data-ended-toggle aria-expanded="${!endedCollapsed}" aria-controls="ended-visits-list">${endedCollapsed ? "展開已結束" : "收合已結束"}</button></div><div id="ended-visits-list" class="draft-list" ${endedCollapsed ? "hidden" : ""}>${ended.map(endedCard).join("")}</div></section>`;
}

function renderDashboard(preserveCurrentForm = true): void {
  if (!app) return;
  // First, so that nothing is marked as painted while the repaint waits.
  // A login page has no field to compose in, and the composition cannot end.
  if (!authorized) composing = false;
  if (composing) {
    repaintAfterComposition = true;
    return;
  }
  if (backgroundRepaintTimer !== null) {
    window.clearTimeout(backgroundRepaintTimer);
    backgroundRepaintTimer = null;
  }
  paintedServerState = serverState();
  if (preserveCurrentForm && !discardFormOnNextRender) rememberFormValues();
  discardFormOnNextRender = false;
  paintServiceStatus(serviceStatus, serviceHealthy, pausedServices);
  if (!authorized) {
    pausedPanel.close();
    app.innerHTML = renderLogin();
    document.querySelector<HTMLButtonElement>("#synthetic-login")?.addEventListener("click", voidSyntheticLogin);
    return;
  }
  const { drafts, running, ended } = projectDashboardVisits(visits);
  const fieldFocus = captureFieldFocus();
  const summaryFocused = document.activeElement?.id === "paused-summary";
  // One box for both, so that neither covers the other where they stick.
  const outcomes = [
    actionError ? `<p class="message message-warning" role="alert">${escapeHtml(actionError)}${existingVisitLink(actionErrorDuplicate)}</p>` : "",
    message ? `<p class="message" role="status">${escapeHtml(message)}</p>` : "",
  ].join("");
  app.innerHTML = `<div class="dashboard-top"><h1>叫號追蹤</h1><div class="dashboard-actions"><button class="secondary-button refresh-button" id="refresh" type="button" ${loading ? "disabled" : ""}>重新整理</button><button class="secondary-button sign-out-button" id="sign-out" type="button" ${signingOut ? "disabled" : ""}>${signingOut ? "登出中…" : "登出"}</button></div></div>
    ${pausedSummaryMarkup(pausedServices, pausedPanel.resuming())}
    ${ownRecordNotice(ownRecordView())}
    ${outcomes ? `<div class="outcomes">${outcomes}</div>` : ""}
    ${refreshWarning ? `<p class="message message-warning" role="status">${escapeHtml(refreshWarning)}</p>` : ""}
    ${membersPanel()}
    ${formMarkup()}
    <section class="visits saved-drafts" aria-labelledby="drafts-heading"><div class="section-heading"><div><p class="eyebrow">草稿設定</p><h2 id="drafts-heading">已儲存草稿 <span class="draft-count">${drafts.length}</span></h2></div><button class="secondary-button drafts-toggle" type="button" data-drafts-toggle aria-expanded="${!draftsCollapsed}" aria-controls="saved-drafts-list">${draftsCollapsed ? "展開草稿" : "收合草稿"}</button></div>${departedStartFailure ? `<p class="inline-state inline-error departed-start-failure" role="alert">${escapeHtml(departedStartFailure.visit)}<br>${escapeHtml(departedStartFailure.text)}</p>` : ""}<div id="saved-drafts-list" class="draft-list" ${draftsCollapsed ? "hidden" : ""}>${drafts.length ? drafts.map(visitCard).join("") : `<div class="empty-state"><h3>尚無已儲存草稿</h3><p>建立草稿後，會顯示在這裡。</p></div>`}</div></section>
    <section class="visits" aria-labelledby="visits-heading"><div class="section-heading"><div><p class="eyebrow">狀態與控制</p><h2 id="visits-heading">進行中 <span class="draft-count">${running.length}</span></h2></div></div>${running.length ? running.map(visitCard).join("") : `<div class="empty-state"><h3>目前沒有進行中的叫號追蹤</h3><p>開始追蹤後會顯示在這裡。</p></div>`}</section>
    ${endedSectionMarkup(ended)}
    ${preLivePanel()}`;
  bindActions();
  restoreFieldFocus(fieldFocus);
  if (summaryFocused) focusPausedSummary();
  paintPausedPanel();
  if (panelAsked) {
    panelAsked = false;
    pausedPanel.open();
  }
  followRunningPreLiveRead();
}

// What the poller needs to know about the latest answer.
function pollAnswer(): { stopping: boolean; interrupted: boolean } {
  return {
    stopping: authorized && visits.some((visit) => visit.state === "stopping"),
    interrupted: sendingInterrupted(pausedServices),
  };
}

const OUT_OF_DATE_NOTICE = "畫面可能不是最新狀態，將自動重試。";

function takeVisits(projection: Awaited<ReturnType<typeof listVisits>>): void {
  visits = projection.visits;
  pausedServices = projection.paused_services ?? [];
  isCaptain = projection.is_captain === true;
  for (const id of confirmingStops) {
    if (!offersStop(id)) confirmingStops.delete(id);
  }
}

function offersStop(id: string): boolean {
  return visits.some((visit) => visit.id === id && visit.actions.includes("stop"));
}

// One poll is one request: the visits list. The recipient list, the hospital
// list and the health check are read when the page opens and after the
// organizer's own actions (loadDashboard).
async function pollVisits(): Promise<{ stopping: boolean; interrupted: boolean } | null> {
  if (!authorized) return null;
  const signOutsBefore = signOuts;
  try {
    const projection = await listVisits();
    if (signOuts !== signOutsBefore) return null;
    takeVisits(projection);
    refreshWarning = "";
  } catch (error) {
    if (signOuts !== signOutsBefore) return null;
    if (endSessionOnAccessError(error)) {
      renderDashboard();
      // Signed out: nothing is left to poll for.
      return { stopping: false, interrupted: false };
    }
    refreshWarning = OUT_OF_DATE_NOTICE;
    if (serverState() !== paintedServerState) repaintInBackground();
    return null;
  }
  if (serverState() !== paintedServerState) repaintInBackground();
  return pollAnswer();
}

const visitsPoller = createVisitsPoller({
  poll: pollVisits,
  isHidden: () => document.hidden,
  setTimer: (callback, ms) => window.setTimeout(callback, ms),
  clearTimer: (id) => window.clearTimeout(id),
});
document.addEventListener("visibilitychange", () => visitsPoller.visibilityChanged());

async function maybeFetchRoster(): Promise<void> {
  if (!authorized || rosterLoading) return;
  const item = editing?.visit;
  const hospital = formValue("hospital", item?.hospital ?? firstHospital());
  const entry = hospitalEntry(hospital);
  if (!entry || entry.capability !== "full_schedule") return;
  const department = formValue("department_code", item?.department_code ?? entry.departments[0]?.code ?? "");
  const date = formValue("date", item?.date ?? "");
  // Ask for the day's clinics whenever department and date are set and the
  // date is not past; the backend says which days the hospital has published.
  if (!department || !date || date < todayTaipei()) return;
  const key = selectionKey(hospital, department, date);
  if (roster !== null && rosterKey === key) return;
  rosterLoading = true;
  try {
    roster = await withScheduleRead({
      ask: (scheduleRead, target) => listClinics(hospital, department, date, { scheduleRead, since: target?.since }),
      step: (target, signal) => stepScheduleRead(target, { signal }),
    });
  } catch (error) {
    if (endSessionOnAccessError(error)) {
      rosterLoading = false;
      renderDashboard();
      return;
    }
    // Our own service failed: say how. The hospital had no say, and saving
    // would fail too, so there is no manual-entry fallback (#431).
    const failure = pickerFailure(error);
    roster = { available: false, reason: failure.reason, clinics: [], failure_text: failure.text };
  }
  rosterKey = key;
  rosterLoading = false;
  repaintInBackground();
}

async function loadDashboard(preserveSaveConfirmation = false): Promise<void> {
  loading = true;
  const signOutsBefore = signOuts;
  try {
    const health = await fetch("/api/healthz", { headers: { accept: "application/json" } });
    if (!health.ok) throw new Error("service unavailable");
    localTestMode = (await health.json()).mode === "local-test";
    serviceHealthy = true;
    const [recipientRoster, projection, catalog] = await Promise.all([
      listRecipients(),
      listVisits(),
      listHospitals(),
    ]);
    if (signOuts !== signOutsBefore) return;
    recipients = recipientRoster.recipients;
    // Nothing is left to ask about someone who is already off the list.
    for (const id of removalConfirms.keys()) {
      if (!recipients.some((recipient) => recipient.id === id)) removalConfirms.delete(id);
    }
    ownRecord = recipientRoster.own_record ?? null;
    withdrawnOrganizers = recipientRoster.withdrawn_organizers ?? [];
    takeVisits(projection);
    hospitals = catalog.hospitals;
    authorized = true;
    rememberSignIn("signed-in");
    refreshWarning = "";
    // Only the captain has the section.
    if (projection.is_captain) await refreshPreLive();
    else preLive = null;
  } catch (error) {
    if (signOuts !== signOutsBefore || endSessionOnAccessError(error)) {
      // The login screen shows the reason.
    } else {
      serviceHealthy = false;
      if (preserveSaveConfirmation && authorized) {
        refreshWarning = "草稿已儲存，但清單更新失敗。請重新整理確認狀態。";
      } else if (authorized) {
        // A stopping visit keeps being polled, so the page says it will retry.
        refreshWarning = visits.some((visit) => visit.state === "stopping")
          ? OUT_OF_DATE_NOTICE
          : errorText(error);
      } else {
        message = errorText(error);
      }
    }
  } finally {
    loading = false;
    renderDashboard();
    visitsPoller.answered(pollAnswer());
  }
}

async function voidSyntheticLogin(): Promise<void> {
  const button = document.querySelector<HTMLButtonElement>("#synthetic-login");
  if (button) button.disabled = true;
  try {
    const response = await fetch("/__niy006_test/organizer-session", { method: "POST", headers: { accept: "application/json" } });
    if (!response.ok) throw new Error("local synthetic login is not enabled");
    message = "已建立本機合成設定者工作階段。";
    await loadDashboard();
  } catch {
    message = "本機合成登入未啟用。請只在 wrangler.niy006.test.jsonc 本機測試綁定中使用。";
    renderDashboard();
  }
}

function readForm(form: HTMLFormElement): VisitInput | null {
  const data = new FormData(form);
  const hospital = data.get("hospital");
  const date = data.get("date");
  const department = data.get("department_code");
  const clinic = data.get("clinic_code");
  const session = data.get("session");
  const patientNumber = Number(data.get("patient_number"));
  const selectedRecipients = data.getAll("recipient_ids").filter((item): item is string => typeof item === "string");
  const toBeChosen = data.has("clinic_to_be_chosen");
  if (typeof hospital !== "string" || !hospital || typeof date !== "string" || !date
    || typeof department !== "string" || !department.trim()
    || (!toBeChosen && (typeof clinic !== "string" || !clinic.trim()))
    || (session !== "morning" && session !== "afternoon" && session !== "evening")
    || !Number.isSafeInteger(patientNumber) || patientNumber < 1 || selectedRecipients.length === 0) return null;
  return {
    hospital: hospital as Hospital, date, department_code: department.trim(),
    clinic_code: toBeChosen ? null : String(clinic).trim(),
    session, patient_number: patientNumber, recipient_ids: selectedRecipients,
  };
}

// Pre-submit validation for the mistake classes that must be caught before a
// draft can be started. Authoritative identity/freshness checks still run in
// the backend Start (fail-closed); this only improves the setup experience.
function validateForm(form: HTMLFormElement): boolean {
  const data = new FormData(form);
  const hospital = String(data.get("hospital") ?? "");
  const department = String(data.get("department_code") ?? "");
  const date = String(data.get("date") ?? "");
  const entry = hospitalEntry(hospital);
  formErrors = setupFormErrors({
    date,
    clinic: String(data.get("clinic_code") ?? "").trim(),
    today: todayTaipei(),
    choice: entry ? clinicChoiceFor(entry, department, date) : "manual",
    roster,
  });
  return Object.keys(formErrors).length === 0;
}

// A refusal is shown on its draft card. When the reload after Start took that
// card away, say it where the drafts are and bring it into view.
function showDepartedStartFailure(item: OrganizerVisit): void {
  const failure = startFailures.get(item.id);
  if (!failure || visits.some((visit) => visit.id === item.id && visit.state === "draft")) return;
  startFailures.delete(item.id);
  departedStartFailure = {
    visit: `${item.date} · ${departmentName(item)} · ${clinicName(item)} · ${sessionNames[item.session]}`,
    text: failure.text,
  };
  renderDashboard();
  document.querySelector(".departed-start-failure")?.scrollIntoView({ block: "nearest" });
}

function bindActions(): void {
  const preLivePageChoice = document.querySelector<HTMLSelectElement>("#pre-live-page");
  preLivePageChoice?.addEventListener("change", () => {
    preLivePage = preLivePageChoice.value as typeof preLivePage;
    renderDashboard();
    document.querySelector<HTMLSelectElement>("#pre-live-page")?.focus({ preventScroll: true });
  });
  const preLiveDepartment = document.querySelector<HTMLSelectElement>("#pre-live-department");
  preLiveDepartment?.addEventListener("change", () => {
    preLiveChoice.department_code = preLiveDepartment.value;
  });
  const preLiveSession = document.querySelector<HTMLSelectElement>("#pre-live-session");
  preLiveSession?.addEventListener("change", () => {
    preLiveChoice.session = preLiveSession.value as PreLiveReadChoice["session"];
  });
  document.querySelector<HTMLButtonElement>("#pre-live-start")?.addEventListener("click", async () => {
    if (preLivePending) return;
    preLivePending = true;
    clearActionOutcome();
    renderDashboard();
    try {
      const last = preLivePage === "schedule"
        ? await runPreLiveScheduleRead()
        : await startPreLiveRead({ ...preLiveChoice });
      // Shown even when the status request below gets no answer.
      if (preLive) preLive = { ...preLive, last };
    } catch (error) {
      reportFailure(error);
    } finally {
      preLivePending = false;
      // The status says how it went, also when the answer was lost on the way.
      await loadDashboard();
    }
  });
  document.querySelector<HTMLInputElement>("#member-label")?.addEventListener("input", (event) => {
    memberLabelDraft = (event.target as HTMLInputElement).value;
  });
  document.querySelector<HTMLButtonElement>("#invite-member")?.addEventListener("click", async () => {
    if (invitationCreating) return;
    const memberLabel = memberLabelDraft.trim();
    invitationCreating = true;
    clearActionOutcome();
    invitationError = "";
    renderDashboard();
    try {
      const result = await createInvitation(memberLabel);
      invitationUrl = result.invitation_url;
      memberLabelDraft = "";
    } catch (error) {
      if (!endSessionOnAccessError(error)) invitationError = errorText(error);
    } finally {
      invitationCreating = false;
      renderDashboard();
    }
  });
  document.querySelector<HTMLButtonElement>("#copy-invitation")?.addEventListener("click", async () => {
    if (!invitationUrl) return;
    clearActionOutcome();
    try {
      await navigator.clipboard.writeText(invitationUrl);
      copyFeedback = "已複製";
    } catch {
      copyFeedback = "複製失敗，請手動選取連結文字";
    }
    renderDashboard();
    window.setTimeout(() => {
      copyFeedback = "";
      repaintInBackground();
    }, 2000);
  });
  document.querySelectorAll<HTMLButtonElement>("[data-withdraw-member]").forEach((button) => button.addEventListener("click", () => {
    const id = button.dataset.withdrawMember;
    if (id) void removeFromList(id);
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-withdraw-confirm], [data-withdraw-cancel]").forEach((button) => {
    // A held Enter key repeats: no repeat counts as a press.
    button.addEventListener("keydown", (event) => { if (event.repeat) event.preventDefault(); });
  });
  document.querySelectorAll<HTMLButtonElement>("[data-withdraw-confirm]").forEach((button) => button.addEventListener("click", () => {
    const id = button.dataset.withdrawConfirm;
    const confirm = id ? removalConfirms.get(id) : undefined;
    if (!id || !confirm || removalPresses.tooSoon()) return;
    void removeFromList(id, confirm.visits.map((visit) => visit.visit_id));
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-withdraw-cancel]").forEach((button) => button.addEventListener("click", () => {
    const id = button.dataset.withdrawCancel;
    if (!id || removalPresses.tooSoon()) return;
    removalConfirms.delete(id);
    renderDashboard();
    focusAfterRemoval(id);
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-put-back]").forEach((button) => button.addEventListener("click", async () => {
    const key = button.dataset.putBack;
    if (!key || pendingPutBacks.has(key)) return;
    pendingPutBacks.add(key);
    clearActionOutcome();
    renderDashboard();
    try {
      await putBackOrganizer(key);
      message = "已加回通知名單，下次登入後生效。";
    } catch (error) {
      reportFailure(error);
    } finally {
      pendingPutBacks.delete(key);
      await loadDashboard();
    }
  }));
  // Signing in again leaves the page, so typed changes are asked about first.
  document.querySelector<HTMLAnchorElement>("[data-sign-in-again]")?.addEventListener("click", (event) => {
    if (blockNavigationWithUnsavedChanges()) event.preventDefault();
  });
  // The visit may be in a collapsed list, so that list opens first.
  document.querySelectorAll<HTMLAnchorElement>("[data-show-visit]").forEach((link) => link.addEventListener("click", (event) => {
    event.preventDefault();
    const id = link.dataset.showVisit;
    const state = visits.find((visit) => visit.id === id)?.state;
    if (state === "draft" || state === "ended") {
      if (state === "draft") draftsCollapsed = false;
      else endedCollapsed = false;
      renderDashboard();
    }
    document.getElementById(`visit-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }));
  document.querySelector<HTMLButtonElement>("[data-ended-toggle]")?.addEventListener("click", () => {
    endedCollapsed = !endedCollapsed;
    renderDashboard();
    document.querySelector<HTMLButtonElement>("[data-ended-toggle]")?.focus();
  });
  document.querySelector<HTMLButtonElement>("[data-drafts-toggle]")?.addEventListener("click", () => {
    draftsCollapsed = !draftsCollapsed;
    renderDashboard();
    document.querySelector<HTMLButtonElement>("[data-drafts-toggle]")?.focus();
  });
  document.querySelector<HTMLButtonElement>("#sign-out")?.addEventListener("click", async () => {
    if (signingOut) return;
    signingOut = true;
    clearActionOutcome();
    renderDashboard();
    try {
      await signOut();
      signOuts += 1;
      rememberSignIn("signed-out");
      showLoginScreen(SIGNED_OUT_TEXT);
      // Signed out: nothing is left to poll for.
      visitsPoller.answered({ stopping: false, interrupted: false });
    } catch (error) {
      // Still signed in, so the page stays as it was and says what to do, also
      // when the request got no answer at all.
      if (error instanceof OrganizerApiError) reportFailure(error, SIGN_OUT_NOT_FINISHED);
      else actionError = SIGN_OUT_NOT_FINISHED;
    } finally {
      signingOut = false;
      renderDashboard();
    }
  });
  document.querySelector<HTMLButtonElement>("#paused-summary")?.addEventListener("click", () => pausedPanel.open());
  document.querySelector<HTMLButtonElement>("#refresh")?.addEventListener("click", () => {
    clearActionOutcome();
    refreshWarning = "";
    void loadDashboard();
  });
  document.querySelector<HTMLButtonElement>("#retry-clinics")?.addEventListener("click", () => {
    rememberFormValues();
    roster = null;
    rosterKey = "";
    clearActionOutcome();
    renderDashboard(false);
  });
  document.querySelector<HTMLButtonElement>("#cancel-edit")?.addEventListener("click", () => {
    editing = null;
    formValues = null;
    initialPatientNumber = null;
    formErrors = {};
    clearActionOutcome();
    renderDashboard(false);
  });
  // Reveal-drivers re-render so dependent fields appear and the roster is
  // fetched once hospital + department + date are complete. A clinic *select*
  // also re-renders, to refresh its derived hidden session.
  const rerenderOnChange = (selector: string): void => {
    document.querySelectorAll<HTMLInputElement | HTMLSelectElement>(selector).forEach((element) => {
      element.addEventListener("change", () => {
        rememberFormValues();
        formErrors = {};
        if (dateIsBeingTyped()) repaintInBackground();
        else renderDashboard(false);
      });
    });
  };
  document.querySelector<HTMLInputElement>('#visit-form input[name="date"]')?.addEventListener("keydown", () => {
    lastDateKeyAt = performance.now();
  });
  rerenderOnChange('#visit-form [name="hospital"]');
  rerenderOnChange('#visit-form select[name="department_code"]');
  rerenderOnChange('#visit-form input[name="date"]');
  rerenderOnChange('#visit-form select[name="clinic_code"]');
  // A free-text clinic code must NOT re-render on every edit: that would drop
  // focus mid-typing and destroy the submit button on blur (losing the click).
  // Patch only the parse preview in place; its value is read from the DOM on
  // submit and captured by rememberFormValues on the next real render.
  const clinicInput = document.querySelector<HTMLInputElement>('#visit-form input[name="clinic_code"]');
  const previewNode = document.querySelector<HTMLElement>("#clinic-preview");
  if (clinicInput && previewNode) {
    clinicInput.addEventListener("input", () => {
      rememberFormValues();
      const hospital = formValue("hospital", editing?.visit.hospital ?? firstHospital());
      const labels = hospitalEntry(hospital)?.clinic_code_labels ?? [];
      const { cls, html } = clinicCodePreview(labels, clinicInput.value);
      previewNode.className = `parse-preview ${cls}`;
      previewNode.innerHTML = html;
      previewNode.hidden = !html;
    });
  }
  document.querySelector<HTMLFormElement>("#visit-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!(form instanceof HTMLFormElement) || formSaving) return;
    clearActionOutcome();
    document.querySelector(".outcomes")?.remove();
    if (!form.reportValidity()) return;
    if (!validateForm(form)) {
      renderDashboard();
      return;
    }
    const input = readForm(form);
    if (!input) {
      message = "請輸入完整診次資料並選擇至少一位通知對象。";
      renderDashboard();
      return;
    }
    formErrors = {};
    formSaving = true;
    refreshWarning = "";
    renderDashboard();
    try {
      const previous = editing;
      if (!previous) await createVisit(input);
      else await updateVisit(previous.visit.id, { ...input, version: previous.visit.version });
      if (previous) startFailures.delete(previous.visit.id);
      editing = null;
      formValues = null;
      initialPatientNumber = null;
      discardFormOnNextRender = true;
      message = previous ? "草稿修改已儲存。請在已儲存草稿按「檢查並開始」。"
        : "草稿已建立。建立草稿不會開始追蹤或傳送通知。";
      renderDashboard(false);
      await loadDashboard(true);
      formSaving = false;
      renderDashboard(false);
    } catch (error) {
      formSaving = false;
      reportFailure(error);
      if (editing && isOutOfDate(error) && error.attentionReasons) {
        // The form was filled from what is now out of date: show the visit as
        // it is, so saving again cannot overwrite what changed.
        actionError += `${currentReasons(error)} 剛才的修改沒有儲存。`;
        editing = null;
        formValues = null;
        initialPatientNumber = null;
        discardFormOnNextRender = true;
        await loadDashboard();
      } else if (duplicateIdOf(error)) {
        // The other visit may be newer than this page's list.
        await loadDashboard();
      } else {
        renderDashboard();
      }
    }
  });

  document.querySelectorAll<HTMLButtonElement>("[data-edit]").forEach((button) => button.addEventListener("click", async () => {
    const item = visits.find((visit) => visit.id === button.dataset.edit);
    if (!item) return;
    if (blockNavigationWithUnsavedChanges()) return;
    clearActionOutcome();
    button.disabled = true;
    try {
      const correction = await getVisitCorrection(item.id, item.version);
      initialPatientNumber = String(correction.patient_number);
      formValues = null;
      editing = { visit: item };
      // Ask again for a list that did not read: the draft may say it has since.
      if (roster && !roster.available) {
        roster = null;
        rosterKey = "";
      }
      renderDashboard(false);
      document.querySelector("#setup-heading")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      reportFailure(error);
      if (isOutOfDate(error)) {
        actionError += currentReasons(error);
        await loadDashboard();
      } else {
        renderDashboard();
      }
    }
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-start]").forEach((button) => button.addEventListener("click", async () => {
    const id = button.dataset.start;
    const item = visits.find((visit) => visit.id === id);
    if (!id || !item || !canRequestStart(item)) return;
    pendingStarts.add(id);
    startFailures.delete(id);
    clearActionOutcome();
    renderDashboard();
    // No answer reached the page, so the reloaded list says whether it started.
    let answerLost = false;
    try {
      const result = await withScheduleRead({
        ask: (scheduleRead) => startVisit(id, item.version, { scheduleRead }),
        step: (target, signal) => stepScheduleRead(target, { signal }),
        onReading: () => {
          readingClinicSchedules.add(id);
          repaintInBackground();
        },
      });
      message = result.state === "active" ? STARTED_MESSAGE : "服務尚未確認啟動，請查看清單狀態。";
    } catch (error) {
      answerLost = !(error instanceof OrganizerApiError);
      startFailures.set(id, {
        text: startFailureText(error, item),
        code: error instanceof OrganizerApiError ? error.code : "",
        duplicateId: duplicateIdOf(error),
      });
    } finally {
      pendingStarts.delete(id);
      readingClinicSchedules.delete(id);
      await loadDashboard();
      if (answerLost && visits.find((visit) => visit.id === id)?.state === "active") {
        startFailures.delete(id);
        message = STARTED_MESSAGE;
        renderDashboard();
      }
      showDepartedStartFailure(item);
    }
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-acknowledge-visit]").forEach((button) => button.addEventListener("click", async () => {
    const visitId = button.dataset.acknowledgeVisit;
    const code = button.dataset.acknowledgeReason;
    const detail = button.dataset.acknowledgeDetail;
    if (!visitId || !code || !detail) return;
    const key = `${visitId}\u0000${code}`;
    if (pendingAcknowledgements.has(key)) return;
    pendingAcknowledgements.add(key);
    clearActionOutcome();
    renderDashboard();
    try {
      await acknowledgeAttentionReason(visitId, code, JSON.parse(detail));
    } catch (error) {
      reportFailure(error);
    } finally {
      pendingAcknowledgements.delete(key);
      await loadDashboard();
    }
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-stop]").forEach((button) => button.addEventListener("click", () => {
    const id = button.dataset.stop;
    if (!id || pendingStops.has(id)) return;
    clearActionOutcome();
    confirmingStops.add(id);
    stopPresses.arm();
    renderDashboard();
    // A held Enter key repeats: it must land on 取消, never on 確定停止.
    document.getElementById(`stop-cancel-${id}`)?.focus({ preventScroll: true });
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-stop-cancel]").forEach((button) => button.addEventListener("click", () => {
    const id = button.dataset.stopCancel;
    if (!id || stopPresses.tooSoon()) return;
    confirmingStops.delete(id);
    renderDashboard();
    document.querySelector<HTMLButtonElement>(`[data-stop="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
  }));
  document.querySelectorAll<HTMLButtonElement>("[data-stop-confirm]").forEach((button) => button.addEventListener("click", async () => {
    const id = button.dataset.stopConfirm;
    if (!id || pendingStops.has(id) || stopPresses.tooSoon()) return;
    confirmingStops.delete(id);
    pendingStops.add(id);
    clearActionOutcome();
    renderDashboard();
    let ended = false;
    let failure = "";
    try {
      const result = await stopVisit(id);
      // Until the list is read again, the card offers nothing it may no longer allow.
      visits = visits.map((visit) => visit.id === id
        ? {
          ...visit,
          state: result.state,
          actions: [],
          recipients: result.state === "ended" ? visit.recipients.map((recipient) => ({ ...recipient, actions: [] })) : visit.recipients,
        }
        : visit);
      ended = result.state === "ended";
      // Stopping and stopped by the organizer read the same (#160).
      if (!ended) message = END_REASON_TEXTS.organizer_stopped;
    } catch (error) {
      if (!endSessionOnAccessError(error)) failure = errorText(error);
    } finally {
      pendingStops.delete(id);
      visitsPoller.stopPressed();
      await loadDashboard();
    }
    if (failure && authorized) {
      // On the card while it can still be pressed again, else where its outcome is read.
      if (offersStop(id)) stopFailures.set(id, failure);
      else actionError = failure;
      renderDashboard();
    }
    if (ended && authorized) {
      message = endReasonSentence(visits.find((visit) => visit.id === id)?.end_reason);
      renderDashboard();
    }
  }));

  document.querySelectorAll<HTMLButtonElement>("[data-remove-visit]").forEach((button) => button.addEventListener("click", async () => {
    const visitId = button.dataset.removeVisit;
    const recipientId = button.dataset.removeRecipient;
    const item = visits.find((visit) => visit.id === visitId);
    if (!visitId || !recipientId || !item
      || !item.recipients.some((recipient) => recipient.id === recipientId && recipient.actions?.includes("remove"))) return;
    if (blockNavigationWithUnsavedChanges()) return;
    const removalKey = `${visitId}\u0000${recipientId}`;
    if (pendingRecipientRemovals.has(removalKey)) return;
    pendingRecipientRemovals.add(removalKey);
    clearActionOutcome();
    message = REMOVING_RECIPIENT;
    renderDashboard();
    try {
      await removeVisitRecipient(visitId, recipientId);
      message = "已移除通知對象。";
    } catch (error) {
      // The pending text ends with the action; another action's outcome stays.
      if (message === REMOVING_RECIPIENT) message = "";
      reportFailure(error);
    } finally {
      pendingRecipientRemovals.delete(removalKey);
      await loadDashboard();
    }
  }));

  void maybeFetchRoster();
}

void loadDashboard();

export { canRequestStart, readForm };
