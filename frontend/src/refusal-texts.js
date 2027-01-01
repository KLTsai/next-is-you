// The one map from a backend refusal code to the text the organizer reads and
// the action it suggests. It is keyed by the codes in the backend catalog
// (`src/next_is_you/refusal_catalog.py`); `tests/test_refusal_catalog.py` fails
// when either side has a code the other lacks. The recipient consent page also
// shows the few codes `recipient-consent.ts` allows, so a recipient reads those.
//
// `text` is a string, or a function of the facts the code carries that returns
// "" while those facts are missing. `action` names what the organizer should do
// next; for a Start refusal it is not shown yet (the draft card's link to the
// running visit keys off the code `another_visit_running`). An attention reason
// also carries `nextStep`, the sentence the card shows under its text.

import { unpublishedDayNotice } from "./schedule-window.js";

// Shown for a not-yet-published day when the refusal lacks the hospital name or
// end date to compose the full notice (catalog not loaded, hospital retired):
// reloading would not help, so say what is true without them.
const UNPUBLISHED_DAY_FALLBACK = "院方還沒公布這一天的門診表，公布後再開始追蹤。";

// Start refusal for a hospital that publishes no clinic schedule. The backend
// decides which one applies; the frontend only words it.
function visitDayOnlyText({ visitDate } = {}) {
  const match = /^\d{4}-(\d{2})-(\d{2})$/.exec(visitDate ?? "");
  const day = match ? `${Number(match[1])}/${Number(match[2])} ` : "";
  return `這家醫院沒有公布門診表，${day}看診當天才能開始。`;
}

function unpublishedDayText({ hospitalName, scheduleEnd, releaseTime, visitDate } = {}) {
  if (!scheduleEnd || !hospitalName) return "";
  return unpublishedDayNotice({ hospitalName, scheduleEnd, releaseTime, visitDate });
}

export const SESSION_NAMES = Object.freeze({ morning: "早診", afternoon: "午診", evening: "晚診" });

// The session and room the clinic schedule now lists the doctor in, as `午診 09 診`.
// It writes a room as `09`; a trailing 診 is not doubled. "" while a fact is missing.
function movedPlace({ room, session }) {
  const sessionName = SESSION_NAMES[session];
  if (!room || !sessionName) return "";
  return `${sessionName} ${room.replace(/\s*診$/, "")} 診`;
}

function movedText(facts = {}) {
  const place = movedPlace(facts);
  return place && `這位醫師這天改到${place}`;
}

// The Start refusal for a moved doctor. Without the facts it still says what happened.
function movedStartText(facts = {}) {
  const place = movedPlace(facts);
  if (!place || !facts.doctor) return "這位醫師那天改到其他診間或診次，所以沒有開始追蹤。請重新選擇門診。";
  return `${facts.doctor}醫師那天改到${place}，所以沒有開始追蹤。請重新選擇門診。`;
}

// The text for each source-read reason, keyed by the backend's one reason list
// (`SourceReadReason` in the same catalog); the same test fails on drift.
export const SOURCE_READ_TEXTS = Object.freeze({
  none: "來源資料已核對",
  no_observation: "尚無院方觀察",
  timeout: "院方來源逾時",
  stale_sample: "來源資料已過期",
  untrusted_source: "來源可信度尚未確認",
  scope_mismatch: "來源診次與所選診次不相符",
  empty_result: "來源沒有可用資料",
  schema_drift: "來源格式無法辨識",
  access_denied: "來源拒絕讀取",
  ambiguous_match: "有多個門診符合，系統不猜，不會發 LINE 通知。請重新選擇門診",
  invalid_data: "來源資料無效",
  card_not_found: "今天院方名單上找不到此診，系統會繼續找。請向診間確認",
  substitute_doctor: "今天由其他醫師代診，追蹤照常。請確認是否仍要前往",
  clinic_not_started: "還沒開始叫號",
});

// Codes only the frontend raises: our own service could not be reached, so no
// response carries a code. The catalog test leaves them out of "every text has
// a backend code" and fails when one equals a backend code, or has no text here.
export const SERVICE_UNREACHABLE = "service_unreachable";
export const FRONTEND_ONLY_CODES = Object.freeze([SERVICE_UNREACHABLE]);

export const REFUSAL_TEXTS = Object.freeze({
  // Request errors: any organizer API call can answer with these.
  login_not_configured: { text: "登入服務尚未設定，請聯絡服務負責人。", action: "contact_captain" },
  session_expired: { text: "登入已過期，請重新登入。", action: "sign_in_again" },
  not_an_organizer: {
    text: "這個 LINE 帳號不是設定者，請聯絡服務負責人。",
    action: "contact_captain",
  },
  page_expired: { text: "頁面已過期，請重新載入。", action: "reload" },
  not_an_active_recipient: {
    text: "這個 LINE 帳號不在通知名單上，請聯絡服務負責人。",
    action: "contact_captain",
  },
  invalid_request: { text: "資料不完整或格式不正確，請檢查後再試。", action: "check_input" },
  clinic_code_unreadable: {
    text: "讀不懂填寫的診間代碼，所以沒有儲存。請照院方進度頁的格式重新填寫。",
    action: "check_clinic_code",
  },
  hospital_unsupported: {
    text: "這家醫院目前無法設定叫號追蹤，請改選其他醫院。",
    action: "pick_again",
  },
  not_captain: {
    text: "只有服務負責人可以執行這項操作。",
    action: "contact_captain",
  },
  captain_not_configured: {
    text: "尚未設定服務負責人，目前沒有人可以執行這項操作。",
    action: "contact_captain",
  },
  service_unavailable: { text: "目前無法使用提醒服務。", action: "retry_later" },
  // Frontend-only (FRONTEND_ONLY_CODES): the request got no response at all.
  [SERVICE_UNREACHABLE]: { text: "連不到叫號追蹤服務，請稍後再試。", action: "retry_later" },
  visit_not_found: { text: "找不到這筆追蹤，請重新載入。", action: "reload" },
  duplicate_visit: {
    text: "已經有一筆同一天、同診次、同門診、同看診號碼的叫號追蹤。",
    action: "open_existing_visit",
  },
  organizer_not_removable: {
    text: "設定者不能從通知名單移除。",
    action: "reload",
  },
  removal_needs_confirmation: {
    text: "移除後會有追蹤結束，請確認。",
    action: "reload",
  },
  last_reachable_recipient: {
    text: "至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。",
    action: "reload",
  },
  visit_stopping: {
    text: "停止中的追蹤不能再改通知對象。",
    action: "reload",
  },
  visit_action_not_allowed: {
    text: "這筆追蹤的狀態已經變了，請重新載入看最新狀態。",
    action: "reload",
  },
  // The panel's sending row shows it when resuming sending fails (#241).
  send_resume_refused: {
    text: "恢復發送沒有成功，發送仍然暫停，請稍後再試。",
    action: "retry_later",
  },
  pre_live_read_unavailable: {
    text: "這個環境不能執行上線前試讀。",
    action: "reload",
  },
  pre_live_read_running: {
    text: "上一次試讀還沒結束，請稍後再試。",
    action: "retry_later",
  },
  another_visit_running: {
    text: "目前已有一筆追蹤在進行中，請先停止它再開始這一筆。",
    action: "stop_running_visit",
  },
  ineligible_recipients: {
    text: "通知對象已無法接收 LINE 通知，請重新選擇。",
    action: "pick_recipients",
  },
  observation_unavailable: {
    text: "目前沒有可用的可信院方觀察，維持草稿。",
    action: "retry_later",
  },
  observation_stale: { text: "院方觀察已過期，維持草稿。", action: "retry_later" },
  observation_scope_mismatch: {
    text: "院方觀察與所選診次不符，維持草稿。",
    action: "retry_later",
  },
  observation_untrusted: {
    text: "院方資料尚未通過可信度檢查，維持草稿。",
    action: "retry_later",
  },
  observation_invalid: { text: "院方資料無效，維持草稿。", action: "retry_later" },
  clinic_ambiguous: {
    text: "院方今天有多個門診符合，系統不猜，不會發 LINE 通知。請重新選擇門診。",
    action: "pick_again",
  },
  visit_date_past: { text: "看診日期已過，請選擇今天或之後的日期。", action: "pick_date" },
  clinic_not_chosen: {
    text: "還沒選擇門診，所以沒有開始追蹤。請按「修正草稿」選擇醫師。",
    action: "pick_again",
  },
  doctor_not_scheduled: {
    text: "所選醫師在那天並沒有看診，請重新選擇醫師或日期。",
    action: "pick_again",
  },
  session_not_offered: {
    text: "臺大公布的門診表上，這個科別這天沒有夜間門診。",
    action: "pick_again",
  },
  clinic_combo_mismatch: { text: movedStartText, action: "pick_again" },
  clinic_cancelled_at_start: {
    text: "此診那天停診，所以沒有開始追蹤。",
    action: "book_another_day",
  },
  schedule_unavailable: {
    text: "暫時無法驗證醫師排班（院方頁回應異常），請稍後再試。",
    action: "retry_later",
  },
  schedule_read_unfinished: {
    text: "門診表還沒讀完，請再按一次檢查並開始。",
    action: "retry_later",
  },
  visit_date_out_of_schedule_window: { text: unpublishedDayText, action: "wait_for_schedule" },
  start_on_visit_day_only: { text: visitDayOnlyText, action: "start_on_visit_day" },
  clinic_looks_ended: {
    text: "此診今天看起來已經看完了，所以沒有開始追蹤。",
    action: "book_another_day",
  },
  hospital_cannot_find_clinic: {
    text: "院方目前查不到此診。如果還沒開診，請開診後再試；否則請核對診間代碼。",
    action: "check_clinic_code",
  },
  hospital_reading_stopped: {
    text: "院方拒絕讀取，已停止讀取這家醫院。請聯絡服務負責人。",
    action: "contact_captain",
  },
  hospital_reading_paused_today: {
    text: "院方網頁轉到別的網址，今天暫停讀取這家醫院。明天再試。",
    action: "retry_later",
  },
  hospital_page_unreachable: {
    text: "暫時讀不到院方資料，請稍後再試。",
    action: "retry_later",
  },
  // Attention reasons: what the daily recheck found about a draft (#394).
  clinic_to_be_chosen: {
    text: "門診表已公布，請選擇醫師",
    action: "pick_again",
    nextStep: "按「修正草稿」選擇醫師後儲存。",
  },
  // What the visit-day reads cannot be sure of (#544), on a running visit's card.
  // The source-read line already says a missing card and a substitute, so those
  // have no text here; the substitute keeps its 知道了 beside that line.
  clinic_cards_ambiguous: {
    text: "今天有多個門診符合，系統不猜，不會發進度通知",
    action: "pick_again",
    nextStep: "請停止這筆追蹤，重新建立並選擇門診。",
    running: true,
    // The card's source-read line, whose own words for this speak to a draft.
    sourceLine: "有多個門診符合",
  },
  clinic_card_missing: { text: "", action: "retry_later", running: true },
  clinic_substitute_doctor: { text: "", action: "acknowledge", running: true },
  // Delivery problems (#137): shown on a visit in any state.
  line_monthly_limit: {
    text: "本月 LINE 訊息額度已用完",
    action: "tell_recipients",
    nextStep: "下個月 1 日前可能收不到 LINE 通知，請直接告訴家人叫號進度。",
    delivery: true,
  },
  line_may_not_have_delivered: {
    text: ({ recipient } = {}) => (recipient ? `LINE 通知可能沒有送到 ${recipient}` : ""),
    action: "acknowledge",
    nextStep: "請直接向對方確認，再按「知道了」。",
    delivery: true,
  },
  clinic_not_scheduled: {
    text: "院方門診表上，這天沒有這位醫師的此診",
    action: "pick_again",
    nextStep: "請核對掛號資料，再重新選擇門診。",
  },
  clinic_cancelled: {
    text: "院方公告此診停診",
    action: "book_another_day",
    nextStep: "請改掛其他日期的門診。",
  },
  doctor_moved: {
    text: movedText,
    action: "pick_again",
    nextStep: "請核對掛號資料，再重新選擇門診。",
  },
});

// The text for a code, or "" when the code has none or its facts are missing.
export function visitErrorMessage(code, facts = {}) {
  const entry = Object.prototype.hasOwnProperty.call(REFUSAL_TEXTS, code)
    ? REFUSAL_TEXTS[code]
    : undefined;
  if (!entry) return "";
  return typeof entry.text === "function" ? entry.text(facts) : entry.text;
}

// The text for a refused Start. A not-yet-published day uses a hospital-free
// fallback when its facts are missing; any other code uses its map text, and ""
// means the caller has no specific text for it.
export function startRefusalMessage({ code, ...facts }) {
  const message = visitErrorMessage(code, facts);
  if (message === "" && code === "visit_date_out_of_schedule_window") {
    return UNPUBLISHED_DAY_FALLBACK;
  }
  return message;
}

// What the organizer's page says about an ended visit, one sentence per end
// reason and no action (#363). `tests/test_refusal_catalog.py` fails when this
// map and the backend's END_REASONS drift apart.
export const END_REASON_TEXTS = Object.freeze({
  organizer_stopped: "已停止追蹤，不會再發新的 LINE 通知。",
  day_over: "看診日期已過",
  number_left_list: "看診號碼已不在候診名單上。",
  clinic_quiet: "門診看起來已結束（一小時沒有變化）。",
  recipients_removed: "移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。",
});

// Environment state the organizer's page shows while it lasts (#160), one text
// per place and no action. `tests/test_refusal_catalog.py` fails when a code or
// place in the backend's NOTICE_PLACES and this map drift apart. `note` is the
// small print under a card's sentence.
export const NOTICE_TEXTS = Object.freeze({
  send_interrupted: Object.freeze({
    header: { text: "LINE 通知暫停發送" },
    summary: { text: "LINE 通知暫停發送" },
    panel_row: {
      text: "家人暫時收不到 LINE 通知。恢復後，系統會重新讀取院方進度，再接著發 LINE 通知。",
    },
    active_card: {
      text: "LINE 通知暫停發送中，這筆追蹤暫時不會發通知。恢復後會先重新讀取院方進度。",
      note: "仍可按停止追蹤。",
    },
    draft_card: { text: "現在可以開始，但要等恢復發送後才會發 LINE 通知。" },
  }),
});

// What the signed-in organizer is told about their own record, keyed by the
// backend's `OwnRecordProblem` (#488); the same test fails on drift. `nonCaptainText`
// is what an organizer who is not the captain reads about being off the list.
export const OWN_RECORD_TEXTS = Object.freeze({
  check_failed: { text: "剛才查不到你的 LINE 好友狀態，請重新登入再試一次。" },
  not_friend: { text: "你目前收不到 LINE 通知，因為還沒加官方帳號為好友，或已封鎖。請加好友或解除封鎖後，重新登入。" },
  never_verified: { text: "你目前收不到 LINE 通知，因為查不到你的好友狀態。請重新登入再試一次。" },
  withdrawn: {
    text: "你已移出通知名單，不會收到 LINE 通知。",
    nonCaptainText: "你已移出通知名單，不會收到 LINE 通知。要加回請聯絡服務負責人。",
  },
});

// How the captain's pre-live read went, keyed by the backend's
// `PreLiveReadOutcome` (#426); the same test fails on drift.
export const PRE_LIVE_OUTCOME_TEXTS = Object.freeze({
  running: "讀取中，最多 60 秒。",
  read: "已讀到詳細頁。",
  schedule_read: "已讀完整張門診表。",
  no_detail_link: "今天所選診次的名單沒有可讀的詳細頁。",
  failed: "讀取失敗。",
  refused: "院方拒絕讀取，今天不再讀同一科別與診次。",
  timed_out: "超過 60 秒，已停止讀取。",
});
