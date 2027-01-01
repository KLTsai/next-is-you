// 家人候診提醒 移除確認雛形：假資料存在 localStorage，兩個分頁共用；登出就回到初始狀態

const STORE_KEY = "next-is-you-015-prototype";
const ANSWER_MS = 450;
const SECOND_PRESS_AFTER_MS = 600;
const SEND_MS = 20000;
const POLL_MS = 2000;

const HOSPITAL = "示範醫院";
const SELF = "self";
const SESSION_NAMES = { morning: "早診", afternoon: "午診" };
const CLINICS = {
  "眼科": [
    { room: "03診", doctor: "示範醫師乙", session: "morning" },
    { room: "09診", doctor: "示範醫師甲", session: "morning" },
    { room: "11診", doctor: "示範醫師丙", session: "afternoon" },
  ],
  "神經部": [{ room: "05診", doctor: "示範醫師丁", session: "afternoon" }],
};

const TEXTS = {
  removed: "已從通知名單移除。",
  removedAndEnded: "已從通知名單移除，追蹤也已結束。",
  reconfirm: "會結束的追蹤已經不同了，請再確認一次。",
  removing: "正在移除並結束追蹤。有 LINE 通知正在送出時，會等它有結果才完成。",
  organizerStays: "設定者不能從通知名單移除。",
  keepReachable: "至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。",
  stoppingFixed: "停止中的追蹤不能再改通知對象。",
  draftNoRecipient: "還沒有通知對象，請按修正草稿選擇要通知的家人。",
  noRecipient: "沒有通知對象",
  removeFailed: "移除沒有完成，請再按一次「移除」。",
  unreachable: "連線失敗，請確認服務後重試。",
  stateChanged: "這筆追蹤的狀態已經變了，請重新載入看最新狀態。",
  anotherRunning: "目前已有一筆追蹤在進行中，請先停止它再開始這一筆。",
  ineligible: "通知對象已無法接收 LINE 通知，請重新選擇。",
  duplicate: "已經有一筆同一天、同診次、同門診、同看診號碼的叫號追蹤。",
  notFriend: "你目前收不到 LINE 通知，因為還沒加官方帳號為好友，或已封鎖。請加好友或解除封鎖後，重新登入。",
  withdrawn: "你已移出通知名單，不會收到 LINE 通知。",
};
const END_REASON_TEXTS = {
  organizer_stopped: "已停止追蹤，不會再發新的 LINE 通知。",
  day_over: "看診日期已過",
  recipients_removed: "移除後沒有人收得到 LINE 通知了。要通知其他家人，請新增一筆叫號追蹤。",
};

const SAMPLE_PEOPLE = [
  { id: SELF, name: "", isOrganizer: true, canSignIn: true, receives: true },
  { id: "mother", name: "媽媽", receives: true },
  { id: "father", name: "爸爸", receives: true },
  // 頁面打開後才變成可以用設定者身分登入
  { id: "aunt", name: "阿姨", receives: true, becomesOrganizer: true },
  // 小美換帳號之前的舊帳號；服務第一次移除它時沒有完成
  { id: "old-account", name: "", isOrganizer: true, receives: true, failsOnce: true },
];

const visit = (number, state, date, department, room, recipients, more = {}) => ({
  id: `v${number}`, number, state, date, department,
  ...CLINICS[department].find((clinic) => clinic.room === room),
  recipients, sent: 0, sendingUntil: 0, endReason: null, endedAt: null, ...more,
});

const SAMPLE_VISITS = [
  visit(85, "active", "2026-11-26", "眼科", "09診", ["mother"], { sent: 1 }),
  visit(90, "draft", "2026-11-27", "眼科", "03診", ["mother"]),
  visit(88, "draft", "2026-11-27", "神經部", "05診", ["mother", "father"]),
  visit(92, "draft", "2026-11-30", "眼科", "11診", ["mother", SELF]),
  visit(94, "draft", "2026-12-01", "眼科", "09診", ["old-account"]),
  visit(96, "draft", "2026-12-02", "神經部", "05診", ["father"]),
  visit(80, "ended", "2026-11-25", "眼科", "09診", ["mother"], { sent: 3, endReason: "day_over", endedAt: "2026-11-26T00:00:00+08:00" }),
];

// ---------- 狀態 ----------

function loadState() {
  const saved = localStorage.getItem(STORE_KEY);
  if (saved) return JSON.parse(saved);
  const initial = { people: structuredClone(SAMPLE_PEOPLE), visits: structuredClone(SAMPLE_VISITS), withdrawnSelf: false, putBack: false };
  saveState(initial);
  return initial;
}

function saveState(state) {
  localStorage.setItem(STORE_KEY, JSON.stringify(state));
}

function updateState(mutate) {
  const state = loadState();
  const result = mutate(state);
  saveState(state);
  return result;
}

// ---------- 共用工具 ----------

const $ = (sel, root = document) => root.querySelector(sel);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const labelOf = (person) => (person.isOrganizer ? "設定者（你）" : person.name);

class Refusal extends Error {
  constructor(text, more = {}) {
    super(text);
    Object.assign(this, more);
  }
}

// ---------- 假的服務 ----------

async function answer(work) {
  await sleep(ANSWER_MS);
  if (!navigator.onLine) throw new Refusal(TEXTS.unreachable);
  settle();
  return work();
}

// 假資料的今天是 2026-11-26；照結束的先後往後排
function end(item, reason) {
  const endedAt = new Date(Date.parse("2026-11-26T09:45:00+08:00") + (Date.now() % 1e9) / 1000).toISOString();
  Object.assign(item, { state: "ended", endReason: reason, endedAt });
}

// 正在送出的進度通知有結果了：停止中的追蹤這時才結束
function settle() {
  updateState((state) => {
    for (const item of state.visits) {
      if (!item.sendingUntil || Date.now() < item.sendingUntil) continue;
      item.sendingUntil = 0;
      item.sent += 1;
      if (item.state === "stopping") end(item, "organizer_stopped");
    }
  });
}

const receives = (state, id) => state.people.some((person) => person.id === id && person.receives);
const othersReceive = (state, item, id) => item.recipients.some((other) => other !== id && receives(state, other));

// 移除這個人之後，會因為沒有人收得到 LINE 通知而結束的追蹤
function endingVisits(state, id) {
  return state.visits.filter((item) => item.state === "active" && item.recipients.includes(id) && !othersReceive(state, item, id));
}

function readDashboard() {
  return answer(() => {
    const state = loadState();
    return {
      people: state.people.filter((person) => person.receives).map((person) => ({ ...person, removable: !person.canSignIn })),
      withdrawnSelf: state.withdrawnSelf,
      notFriend: state.people.some((person) => person.id === SELF && !person.receives),
      visits: state.visits.map((item) => ({
        ...item,
        recipients: item.recipients.map((id) => ({
          id,
          label: labelOf(state.people.find((person) => person.id === id)),
          removable: item.state === "active" && othersReceive(state, item, id),
        })),
      })),
    };
  });
}

function checkRemoval(id, confirmed) {
  return updateState((state) => {
    const person = state.people.find((one) => one.id === id);
    if (!person) return { done: true };
    if (person.becomesOrganizer) person.canSignIn = true;
    if (person.canSignIn) return { refused: TEXTS.organizerStays };
    const ending = endingVisits(state, id);
    if (ending.some((item) => !confirmed.includes(item.id))) {
      return { ending: ending.map((item) => ({
        id: item.id, date: item.date, department: item.department, room: item.room,
        sole: item.recipients.length === 1,
      })) };
    }
    if (person.failsOnce) {
      person.failsOnce = false;
      return { refused: TEXTS.removeFailed };
    }
    return null;
  });
}

async function removeFromList(id, confirmed) {
  for (;;) {
    const early = await answer(() => checkRemoval(id, confirmed));
    if (early?.refused) throw new Refusal(early.refused);
    if (early) return early;
    const until = Math.max(0, ...loadState().visits
      .filter((item) => ["active", "stopping"].includes(item.state) && item.recipients.includes(id))
      .map((item) => item.sendingUntil));
    if (until <= Date.now()) break;
    await sleep(until - Date.now());
  }
  settle();
  return updateState((state) => {
    const ending = endingVisits(state, id);
    ending.forEach((item) => end(item, "recipients_removed"));
    state.visits.forEach((item) => { item.recipients = item.recipients.filter((other) => other !== id); });
    state.people = state.people.filter((person) => person.id !== id);
    return { done: true, ended: ending.length };
  });
}

function removeFromVisit(visitId, id) {
  return answer(() => updateState((state) => {
    const item = state.visits.find((one) => one.id === visitId);
    if (!item || item.state === "ended") throw new Refusal(TEXTS.stateChanged);
    if (item.state === "stopping") throw new Refusal(TEXTS.stoppingFixed);
    if (!othersReceive(state, item, id)) throw new Refusal(TEXTS.keepReachable);
    item.recipients = item.recipients.filter((other) => other !== id);
  }));
}

function stopVisit(visitId) {
  return answer(() => updateState((state) => {
    const item = state.visits.find((one) => one.id === visitId);
    if (item.state === "active") {
      if (item.sendingUntil) item.state = "stopping";
      else end(item, "organizer_stopped");
    }
    return item;
  }));
}

function startVisit(visitId) {
  return answer(() => updateState((state) => {
    const running = state.visits.find((item) => ["active", "stopping"].includes(item.state));
    if (running) throw new Refusal(TEXTS.anotherRunning, { runningId: running.id });
    const item = state.visits.find((one) => one.id === visitId);
    if (!item.recipients.length || !item.recipients.every((id) => receives(state, id))) throw new Refusal(TEXTS.ineligible);
    item.state = "active";
    item.sendingUntil = Date.now() + SEND_MS;
  }));
}

function saveDraft(input, visitId) {
  return answer(() => updateState((state) => {
    const same = state.visits.find((item) => item.id !== visitId && item.state !== "ended"
      && ["date", "department", "room", "session", "number"].every((key) => item[key] === input[key]));
    if (same) throw new Refusal(TEXTS.duplicate, { duplicateId: same.id });
    const item = state.visits.find((one) => one.id === visitId);
    if (item && item.state !== "draft") throw new Refusal(TEXTS.stateChanged);
    if (item) Object.assign(item, input);
    else state.visits.push({ id: `v${Date.now()}`, state: "draft", sent: 0, sendingUntil: 0, endReason: null, endedAt: null, ...input });
  }));
}

function putBack() {
  return answer(() => updateState((state) => {
    state.withdrawnSelf = false;
    state.putBack = true;
  }));
}

// ---------- 叫號追蹤頁 ----------

let data = null;
let loading = false;
let message = "";
let actionError = null;
let refreshWarning = "";
let editing = null;
let form = null;
let saving = false;
let puttingBack = false;
let draftsCollapsed = true;
let endedCollapsed = false;
let pollTimer = null;
const removals = new Map(); // 通知名單：id -> { step: "sending" | "confirming" | "ending", ending, again }
const cardRemovals = new Set();
const stops = new Map(); // id -> "confirming" | "pending"
const stopFailures = new Map();
const starting = new Set();
const startFailures = new Map();
let armedAt = -Infinity;

const tooSoon = () => performance.now() - armedAt < SECOND_PRESS_AFTER_MS;

function clearOutcome() {
  message = "";
  actionError = null;
  stopFailures.clear();
}

async function refresh() {
  loading = true;
  try {
    data = await readDashboard();
    refreshWarning = "";
    for (const id of removals.keys()) if (!data.people.some((person) => person.id === id)) removals.delete(id);
    for (const [id, step] of stops) if (step === "confirming" && !isActive(id)) stops.delete(id);
  } catch (error) {
    refreshWarning = error.message;
  }
  loading = false;
  render();
  clearTimeout(pollTimer);
  if (data?.visits.some((item) => item.state === "stopping")) pollTimer = setTimeout(refresh, POLL_MS);
}

const isActive = (id) => data.visits.some((item) => item.id === id && item.state === "active");
const visitName = ({ date, department, room }) => `${Number(date.slice(5, 7))}/${Number(date.slice(8))} ${department} ${room}`;

function confirmSentence(person, item) {
  const name = labelOf(person);
  const ending = "這筆追蹤會結束，不會再發任何 LINE 通知，也不能再加人。";
  return item.sole
    ? `${name}是 ${visitName(item)} 唯一的通知對象。移除後，${ending}`
    : `${visitName(item)} 的其他通知對象都收不到 LINE 通知。移除${name}後，${ending}`;
}

function memberRow(person) {
  const label = escapeHtml(labelOf(person));
  const removal = removals.get(person.id);
  const id = person.id;
  if (!person.removable) return `<li><span>${label}</span></li>`;
  if (removal?.step === "confirming") {
    return `<li class="is-confirming"><span>${label}</span><div class="stop-row"><div id="removal-text-${id}">${removal.again ? `<p><strong>${TEXTS.reconfirm}</strong></p>` : ""}${removal.ending.map((item) => `<p>${escapeHtml(confirmSentence(person, item))}</p>`).join("")}</div><div class="stop-action"><button class="stop-button" type="button" id="removal-confirm-${id}" data-removal-confirm="${id}" aria-describedby="removal-text-${id}">移除並結束</button><button class="secondary-button" type="button" id="removal-cancel-${id}" data-removal-cancel="${id}" aria-describedby="removal-text-${id}">取消</button></div></div></li>`;
  }
  const button = `<button class="recipient-remove-button" type="button" id="removal-${id}" data-removal="${id}" aria-label="從通知名單移除 ${label}" ${removal ? "disabled" : ""}>${removal ? "移除中…" : "移除"}</button>`;
  return removal?.step === "ending"
    ? `<li class="is-confirming"><span>${label}</span>${button}<div class="stop-row"><p role="status">${TEXTS.removing}</p></div></li>`
    : `<li><span>${label}</span>${button}</li>`;
}

function membersPanel() {
  const withdrawn = data.withdrawnSelf ? `<li class="withdrawn-organizer"><span>設定者（你） <b>已移出</b></span>${putBackButton()}</li>` : "";
  return `<section class="panel members-panel" aria-labelledby="members-heading">
    <div class="panel-heading"><h2 id="members-heading" tabindex="-1">通知名單</h2><div class="invite-controls"><label class="invite-label" for="member-label">稱呼</label><input id="member-label" type="text" maxlength="40" placeholder="例如：媽媽"><button class="primary-button" type="button">邀請家人</button></div></div>
    ${data.people.length ? "" : `<p class="empty-inline">通知名單目前沒有人。</p>`}
    ${data.people.length || withdrawn ? `<ul class="member-list">${data.people.map(memberRow).join("")}${withdrawn}</ul>` : ""}
  </section>`;
}

function putBackButton() {
  return `<button class="secondary-button put-back-button" type="button" data-put-back ${puttingBack ? "disabled" : ""}>${puttingBack ? "加回中…" : "加回通知名單"}</button>`;
}

function ownNotice() {
  if (data.withdrawnSelf) return `<div class="message message-warning own-record" role="status"><p>${TEXTS.withdrawn}</p>${putBackButton()}</div>`;
  if (!data.notFriend) return "";
  return `<div class="message message-warning own-record" role="status"><p>${TEXTS.notFriend}</p><a class="secondary-button sign-in-link" href="login.html">重新登入</a></div>`;
}

function blankForm() {
  return { department: "眼科", date: "", clinic: "", number: "", recipients: [] };
}

function formMarkup() {
  form ??= blankForm();
  const option = (value, text, selected) => `<option value="${escapeHtml(value)}" ${value === selected ? "selected" : ""}>${escapeHtml(text)}</option>`;
  const people = data.people.map((person) => `<label class="recipient-choice"><input type="checkbox" name="recipients" value="${person.id}" ${form.recipients.includes(person.id) ? "checked" : ""}><span>${escapeHtml(labelOf(person))}</span></label>`).join("");
  return `<section class="panel" aria-labelledby="setup-heading">
    <div class="panel-heading"><div><p class="eyebrow">草稿設定</p><h2 id="setup-heading">${editing ? "修正草稿" : "建立叫號追蹤"}</h2></div><span class="step-count">${editing ? "草稿" : "新草稿"}</span></div>
    ${editing ? `<p class="edit-notice" role="status">你正在修改已儲存的草稿。畫面上的變更尚未儲存；取消會捨棄這次編輯，儲存後仍須檢查才能開始追蹤。</p>` : `<p class="intro">先建立草稿，再在已儲存草稿檢查並開始。建立或儲存草稿不會開始追蹤，也不會傳送通知。</p>`}
    <form id="visit-form" novalidate>
      <fieldset class="hospital-options"><legend>醫院</legend><label class="choice"><input type="radio" name="hospital" checked><span>${HOSPITAL}</span></label></fieldset>
      <div class="form-grid"><div class="field"><label for="f-department">科別</label><select id="f-department" name="department">${Object.keys(CLINICS).map((name) => option(name, name, form.department)).join("")}</select></div>
      <div class="field"><label for="f-date">看診日期</label><input id="f-date" name="date" type="date" value="${form.date}"></div></div>
      <div class="field"><label for="f-clinic">醫師 / 診間</label><select id="f-clinic" name="clinic">${option("", "請選擇醫師", form.clinic)}${CLINICS[form.department].map((clinic) => option(clinic.room, `${clinic.room} · ${clinic.doctor}（${SESSION_NAMES[clinic.session]}）`, form.clinic)).join("")}</select></div>
      <div class="field"><label for="f-number">看診號碼</label><input id="f-number" name="number" type="text" inputmode="numeric" maxlength="6" value="${escapeHtml(form.number)}"><small>僅供這筆追蹤使用；已儲存草稿會顯示看診號碼，方便辨識。</small></div>
      <fieldset class="recipient-panel"><legend>通知對象</legend><div class="recipient-list">${people || `<p class="empty-inline">目前沒有已同意且可用的通知對象。</p>`}</div></fieldset>
      <div class="action-row"><button class="primary-button" type="submit" ${saving ? "disabled" : ""}>${saving ? "儲存中…" : editing ? "儲存草稿" : "建立草稿"}</button>${editing ? `<button class="secondary-button" type="button" id="cancel-edit">取消修正</button>` : ""}</div>
    </form>
    <p class="gate-note">儲存只會建立或更新草稿。連結不代表已查詢院方資料。</p>
  </section>`;
}

function rememberForm() {
  const element = $("#visit-form");
  if (!element) return;
  const values = new FormData(element);
  form = { department: values.get("department"), date: values.get("date"), clinic: values.get("clinic"), number: values.get("number"), recipients: values.getAll("recipients") };
}

function recipientsMarkup(item) {
  if (!item.recipients.length) return item.state === "draft" ? TEXTS.draftNoRecipient : TEXTS.noRecipient;
  const rows = item.recipients.map((recipient) => {
    const pending = cardRemovals.has(`${item.id} ${recipient.id}`);
    const button = recipient.removable
      ? `<button class="recipient-remove-button" type="button" data-card-removal="${recipient.id}" data-visit="${item.id}" aria-label="移除通知對象 ${escapeHtml(recipient.label)}" ${pending || stops.get(item.id) === "pending" ? "disabled" : ""}>${pending ? "移除中…" : "移除"}</button>` : "";
    return `<li><span>${escapeHtml(recipient.label)}</span>${button}</li>`;
  }).join("");
  const note = item.state === "active" && item.recipients.some((recipient) => !recipient.removable)
    ? `<p class="gate-note">${TEXTS.keepReachable}</p>` : "";
  return `<div><ul class="recipient-summary">${rows}</ul>${note}</div>`;
}

function headingMarkup(item, badge = "") {
  return `<div class="visit-heading"><div><p class="eyebrow">${HOSPITAL}</p><h3 id="visit-${item.id}">${item.date} · ${item.department} · <span class="heading-clinic">${item.room} · ${item.doctor}</span></h3><p class="visit-session">${SESSION_NAMES[item.session]}</p></div>${badge}</div>`;
}

function deletionTime(endedAt) {
  const at = new Date(new Date(endedAt).getTime() + 48 * 3600 * 1000);
  const parts = Object.fromEntries(new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(at).map((part) => [part.type, part.value]));
  return `${parts.month}/${parts.day} ${parts.hour}:${parts.minute} 清除`;
}

function endedCard(item) {
  return `<article class="visit-card" aria-labelledby="visit-${item.id}">${headingMarkup(item)}
    <p class="inline-state" role="status">${END_REASON_TEXTS[item.endReason]}</p>
    <dl class="details"><div><dt>看診號碼</dt><dd>${item.number}</dd></div><div><dt>通知對象</dt><dd>${recipientsMarkup(item)}</dd></div></dl>
    <p class="deletion-time">${deletionTime(item.endedAt)}</p></article>`;
}

function stopRow(item) {
  const step = stops.get(item.id);
  const action = step === "confirming"
    ? `<small id="stop-hint-${item.id}">停止後無法恢復，要再追蹤得重新設定一筆。</small><button class="stop-button" type="button" id="stop-confirm-${item.id}" data-stop-confirm="${item.id}" aria-describedby="stop-hint-${item.id}">確定停止</button><button class="secondary-button" type="button" id="stop-cancel-${item.id}" data-stop-cancel="${item.id}">取消</button>`
    : `<button class="stop-button" type="button" id="stop-${item.id}" data-stop="${item.id}" ${step ? "disabled" : ""}>${step ? "停止中" : "停止追蹤"}</button><small>看完診或不需要時按，停止後無法恢復。</small>`;
  const failure = stopFailures.get(item.id);
  return `<div class="stop-row"><div><p>${step === "pending" ? "停止請求處理中…" : "追蹤中。停止確認後，系統會停止後續檢查與通知。"}</p><small>停止完成前，狀態仍以服務回覆為準。</small></div><div class="stop-action">${action}</div></div>${failure ? `<p class="inline-state inline-error" role="alert">${failure}</p>` : ""}`;
}

function visitCard(item) {
  const state = stops.get(item.id) === "pending" ? "stopping" : item.state;
  const pending = starting.has(item.id);
  const failure = startFailures.get(item.id);
  const beingEdited = editing === item.id;
  const note = beingEdited ? "清單仍顯示已儲存的草稿。先儲存或取消修正，再檢查並開始。"
    : !item.recipients.length ? "開始前請填妥醫院、日期、科別、診間、診次，並選擇至少一位通知對象。"
    : "服務會重新檢查來源資料。只有取得新鮮、可信且完全符合診次的觀察後，服務才會回覆啟動成功；失敗時維持草稿。";
  const count = item.sent + (item.sendingUntil ? 1 : 0);
  return `<article class="visit-card" aria-labelledby="visit-${item.id}">
    ${headingMarkup(item, `<span class="state state-${state}">${{ draft: "草稿", active: "追蹤中", stopping: "停止中" }[state]}</span>`)}
    <dl class="details">
      <div><dt>科別・診間・診次</dt><dd>${item.department}・${item.room} · ${item.doctor}・${SESSION_NAMES[item.session]}</dd></div>
      <div><dt>看診號碼</dt><dd>${item.number}</dd></div>
      <div><dt>院方資料來源</dt><dd>來源連結尚未提供</dd></div>
      <div><dt>通知對象</dt><dd>${recipientsMarkup(item)}</dd></div>
      <div><dt>最近檢查</dt><dd>${item.state === "draft" ? "尚無資料" : "2026/11/26 09:40"}</dd></div>
      <div><dt>院方觀察</dt><dd>${item.state === "draft" ? "尚無可用的號碼觀察" : "已叫最大號 40"}</dd></div>
      <div><dt>來源狀態</dt><dd>資料已核對</dd></div>
      <div><dt>訊息傳送結果</dt><dd>共 ${count} 則；已接受 ${item.sent} 則；需留意 0 則</dd></div>
    </dl>
    ${item.state === "active" ? stopRow(item) : ""}
    ${item.state === "stopping" ? `<p class="inline-state" role="status">${END_REASON_TEXTS.organizer_stopped}</p>` : ""}
    ${pending ? `<p class="inline-state" role="status">正在檢查可信院方觀察…</p>` : ""}
    ${failure && !pending && item.state === "draft" ? `<p class="inline-state inline-error" role="alert">${failure.message}${failure.runningId ? ` <a class="running-visit-link" href="#visit-${failure.runningId}">前往進行中的叫號追蹤</a>` : ""}</p>` : ""}
    ${item.state === "draft" ? `<div class="visit-actions"><button class="secondary-button" type="button" data-edit="${item.id}">修正草稿</button><button class="primary-button" type="button" data-start="${item.id}" ${item.recipients.length && !pending && !beingEdited ? "" : "disabled"}>${pending ? "檢查中…" : "檢查並開始"}</button></div><p class="gate-note">${note}</p>` : ""}
  </article>`;
}

function render(keepForm = true) {
  const app = $("#app");
  const status = $("#service-status");
  const healthy = !refreshWarning;
  status.textContent = healthy ? "服務正常" : "服務不可用";
  status.className = `status ${healthy ? "status-ok" : "status-pending"}`;
  if (!data) {
    app.innerHTML = `<p class="message message-warning" role="status">${refreshWarning}</p>`;
    return;
  }
  if (keepForm) rememberForm();
  const focusedId = app.contains(document.activeElement) ? document.activeElement.id : "";
  const lists = (...states) => data.visits.filter((item) => states.includes(item.state));
  const drafts = lists("draft");
  const running = lists("active", "stopping");
  const ended = lists("ended").sort((a, b) => b.endedAt.localeCompare(a.endedAt));
  const outcomes = [
    actionError ? `<p class="message message-warning" role="alert">${actionError.message}${actionError.duplicateId ? ` <a class="existing-visit-link" href="#visit-${actionError.duplicateId}" data-show-draft>前往那一筆叫號追蹤</a>` : ""}</p>` : "",
    message ? `<p class="message" role="status">${message}</p>` : "",
  ].join("");
  app.innerHTML = `<div class="dashboard-top"><h1>叫號追蹤</h1><div class="dashboard-actions"><button class="secondary-button" id="refresh" type="button" ${loading ? "disabled" : ""}>重新整理</button><button class="secondary-button" id="sign-out" type="button">登出</button></div></div>
    ${ownNotice()}
    ${outcomes ? `<div class="outcomes">${outcomes}</div>` : ""}
    ${refreshWarning && actionError?.message !== refreshWarning ? `<p class="message message-warning" role="status">${refreshWarning}</p>` : ""}
    ${membersPanel()}
    ${formMarkup()}
    <section class="visits saved-drafts" aria-labelledby="drafts-heading"><div class="section-heading"><div><p class="eyebrow">草稿設定</p><h2 id="drafts-heading">已儲存草稿 <span class="draft-count">${drafts.length}</span></h2></div><button class="secondary-button drafts-toggle" type="button" id="drafts-toggle" aria-expanded="${!draftsCollapsed}">${draftsCollapsed ? "展開草稿" : "收合草稿"}</button></div><div class="draft-list" ${draftsCollapsed ? "hidden" : ""}>${drafts.map(visitCard).join("") || `<div class="empty-state"><h3>尚無已儲存草稿</h3><p>建立草稿後，會顯示在這裡。</p></div>`}</div></section>
    <section class="visits" aria-labelledby="visits-heading"><div class="section-heading"><div><p class="eyebrow">狀態與控制</p><h2 id="visits-heading">進行中 <span class="draft-count">${running.length}</span></h2></div></div>${running.map(visitCard).join("") || `<div class="empty-state"><h3>目前沒有進行中的叫號追蹤</h3><p>開始追蹤後會顯示在這裡。</p></div>`}</section>
    ${ended.length ? `<section class="visits ended-visits" aria-labelledby="ended-heading"><div class="section-heading"><h2 id="ended-heading">已結束 <span class="draft-count">${ended.length}</span></h2><button class="secondary-button drafts-toggle" type="button" id="ended-toggle" aria-expanded="${!endedCollapsed}">${endedCollapsed ? "展開已結束" : "收合已結束"}</button></div><div class="draft-list" ${endedCollapsed ? "hidden" : ""}>${ended.map(endedCard).join("")}</div></section>` : ""}`;
  if (focusedId) focusOn(focusedId);
}

function focusOn(id) {
  document.getElementById(id)?.focus({ preventScroll: true });
}

// 焦點已經移到別處時，不搶走
function focusIfLost(id) {
  if (document.activeElement === document.body) focusOn(id);
}

async function sendRemoval(id, confirmed) {
  const again = confirmed.length > 0;
  removals.set(id, { step: again ? "ending" : "sending" });
  clearOutcome();
  render();
  try {
    const result = await removeFromList(id, confirmed);
    if (result.ending) {
      removals.set(id, { step: "confirming", ending: result.ending, again });
      await refresh();
      armedAt = performance.now();
      focusIfLost(`removal-cancel-${id}`);
      return;
    }
    message = result.ended ? TEXTS.removedAndEnded : TEXTS.removed;
  } catch (error) {
    actionError = error;
  }
  removals.delete(id);
  await refresh();
  focusIfLost(document.getElementById(`removal-${id}`) ? `removal-${id}` : "members-heading");
}

const ACTIONS = {
  removal: (button) => sendRemoval(button.dataset.removal, []),
  removalCancel(button) {
    if (tooSoon()) return;
    const id = button.dataset.removalCancel;
    removals.delete(id);
    render();
    focusOn(`removal-${id}`);
  },
  removalConfirm(button) {
    if (tooSoon()) return;
    const id = button.dataset.removalConfirm;
    sendRemoval(id, removals.get(id).ending.map((item) => item.id));
  },
  async cardRemoval(button) {
    const { cardRemoval: id, visit: visitId } = button.dataset;
    cardRemovals.add(`${visitId} ${id}`);
    clearOutcome();
    message = "正在移除通知對象…";
    render();
    try {
      await removeFromVisit(visitId, id);
      message = "已移除通知對象。";
    } catch (error) {
      message = "";
      actionError = error;
    }
    cardRemovals.delete(`${visitId} ${id}`);
    await refresh();
  },
  stop(button) {
    const id = button.dataset.stop;
    clearOutcome();
    stops.set(id, "confirming");
    armedAt = performance.now();
    render();
    focusOn(`stop-cancel-${id}`);
  },
  stopCancel(button) {
    if (tooSoon()) return;
    const id = button.dataset.stopCancel;
    stops.delete(id);
    render();
    focusOn(`stop-${id}`);
  },
  async stopConfirm(button) {
    if (tooSoon()) return;
    const id = button.dataset.stopConfirm;
    stops.set(id, "pending");
    clearOutcome();
    render();
    try {
      const item = await stopVisit(id);
      message = END_REASON_TEXTS[item.endReason ?? "organizer_stopped"];
    } catch (error) {
      stopFailures.set(id, error.message);
    }
    stops.delete(id);
    await refresh();
  },
  async start(button) {
    const id = button.dataset.start;
    starting.add(id);
    startFailures.delete(id);
    clearOutcome();
    render();
    try {
      await startVisit(id);
      message = "服務已回覆啟動成功。";
    } catch (error) {
      startFailures.set(id, error);
    }
    starting.delete(id);
    await refresh();
  },
  edit(button) {
    const item = data.visits.find((one) => one.id === button.dataset.edit);
    editing = item.id;
    form = { department: item.department, date: item.date, clinic: item.room, number: String(item.number), recipients: item.recipients.map((one) => one.id) };
    clearOutcome();
    render(false);
    $("#setup-heading").scrollIntoView({ behavior: "smooth", block: "start" });
  },
  async putBack() {
    puttingBack = true;
    clearOutcome();
    render();
    try {
      await putBack();
      message = "已加回通知名單，下次登入後生效。";
    } catch (error) {
      actionError = error;
    }
    puttingBack = false;
    await refresh();
  },
  showDraft() {
    draftsCollapsed = false;
    render();
  },
};

const PAGE_BUTTONS = {
  refresh() {
    clearOutcome();
    refresh();
  },
  "sign-out"() {
    localStorage.removeItem(STORE_KEY);
    location.href = "login.html";
  },
  "drafts-toggle"() {
    draftsCollapsed = !draftsCollapsed;
    render();
  },
  "ended-toggle"() {
    endedCollapsed = !endedCollapsed;
    render();
  },
  "cancel-edit"() {
    editing = null;
    form = blankForm();
    clearOutcome();
    render(false);
  },
};

async function submitForm(event) {
  event.preventDefault();
  if (saving) return;
  rememberForm();
  clearOutcome();
  const clinic = CLINICS[form.department].find((one) => one.room === form.clinic);
  if (!form.date || !clinic || !/^[1-9]\d{0,5}$/.test(form.number) || !form.recipients.length) {
    message = "請輸入完整診次資料並選擇至少一位通知對象。";
    render();
    return;
  }
  saving = true;
  render();
  try {
    await saveDraft({ department: form.department, date: form.date, ...clinic, number: Number(form.number), recipients: form.recipients }, editing);
    message = editing ? "草稿修改已儲存。請在已儲存草稿按「檢查並開始」。" : "草稿已建立。建立草稿不會開始追蹤或傳送通知。";
    startFailures.delete(editing);
    editing = null;
    form = blankForm();
    saving = false;
    render(false);
  } catch (error) {
    actionError = error;
    saving = false;
  }
  await refresh();
}

function initDashboard() {
  const app = $("#app");
  app.addEventListener("click", (event) => {
    const button = event.target.closest("button, a");
    if (!button) return;
    PAGE_BUTTONS[button.id]?.();
    const action = Object.keys(ACTIONS).find((name) => name in button.dataset);
    if (action) ACTIONS[action](button);
  });
  // 按住 Enter 會一直重複送出：必須放開再按，才算另一次
  app.addEventListener("keydown", (event) => {
    if (event.repeat && event.key === "Enter" && event.target.closest("button")) event.preventDefault();
  });
  app.addEventListener("submit", submitForm);
  app.addEventListener("change", (event) => {
    if (event.target.id === "f-department") render();
  });
  refresh();
}

// ---------- 登入替身頁 ----------

function initLogin() {
  document.querySelectorAll("[data-sign-in]").forEach((button) => button.addEventListener("click", () => {
    const choice = button.dataset.signIn;
    if (choice === "withdrawn") {
      saveState({ people: [], visits: [], withdrawnSelf: true, putBack: false });
    } else {
      updateState((state) => {
        if (state.putBack) {
          state.people.push(structuredClone(SAMPLE_PEOPLE[0]));
          state.putBack = false;
        }
        const self = state.people.find((person) => person.id === SELF);
        if (self) self.receives = choice === "friend";
      });
    }
    location.href = "index.html";
  }));
}

// ---------- 啟動 ----------

const PAGES = { dashboard: initDashboard, login: initLogin };

document.addEventListener("DOMContentLoaded", () => {
  PAGES[document.body.dataset.page]?.();
});
