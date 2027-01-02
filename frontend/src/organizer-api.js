export class OrganizerApiError extends Error {
  constructor(status, code, details = {}) {
    super(code);
    this.scheduleEnd = details.scheduleEnd ?? null;
    this.releaseTime = details.releaseTime ?? null;
    this.name = "OrganizerApiError";
    this.status = status;
    this.code = code;
    // Set only for the refusal that tells the organizer which day Start opens.
    this.visitDate = details.visitDate ?? null;
    // Set only for a Start refused because the doctor moved.
    this.doctor = details.doctor ?? null;
    this.room = details.room ?? null;
    this.session = details.session ?? null;
    // The visit a duplicate refusal names.
    this.visitId = details.visitId ?? null;
    // The visits a removal would end, on the refusal that asks to confirm it.
    this.visitsEnded = details.visitsEnded ?? null;
    // Why the visit needs attention now, on the refusal of an out-of-date one.
    this.attentionReasons = details.attentionReasons ?? null;
  }
}

function csrfFromCookie() {
  if (typeof document === "undefined") return "";
  const item = document.cookie.split(";").map((cookie) => cookie.trim())
    .find((cookie) => cookie.startsWith("__Host-ny_csrf="));
  return item ? decodeURIComponent(item.slice("__Host-ny_csrf=".length)) : "";
}

async function request(path, { method = "GET", body, fetcher = fetch, csrfToken = csrfFromCookie(), csrf = method !== "GET", signal } = {}) {
  const headers = { accept: "application/json" };
  if (body !== undefined) headers["content-type"] = "application/json";
  if (csrf && csrfToken) headers["x-csrf-token"] = csrfToken;
  const response = await fetcher(path, {
    method,
    headers,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    ...(signal ? { signal } : {}),
  });
  let payload = null;
  if (response.status !== 204) {
    try { payload = await response.json(); } catch { payload = null; }
  }
  if (!response.ok) {
    throw new OrganizerApiError(response.status, payload?.error?.code || "request_failed", {
      scheduleEnd: payload?.error?.schedule_end ?? null,
      releaseTime: payload?.error?.release_time ?? null,
      visitDate: payload?.error?.visit_date ?? null,
      doctor: payload?.error?.doctor ?? null,
      room: payload?.error?.room ?? null,
      session: payload?.error?.session ?? null,
      visitId: payload?.error?.visit_id ?? null,
      visitsEnded: payload?.error?.visits ?? null,
      attentionReasons: payload?.error?.attention_reasons ?? null,
    });
  }
  return payload;
}

export function listRecipients(options) {
  return request("/api/organizer/recipients", options);
}

export function listVisits(options) {
  return request("/api/organizer/visits", options);
}

// The captain ends a send interruption (#238).
export function resumeSending(options = {}) {
  return request("/api/organizer/scheduler/resume", { ...options, method: "POST", body: { reconciled: true } });
}

export function listHospitals(options) {
  return request("/api/organizer/hospitals", options);
}

// `scheduleRead` is sent by a page that drove the read: "done" or "unfinished",
// with `since`, the read target's own.
export function listClinics(hospital, department, date, { scheduleRead, since, ...options } = {}) {
  const query = new URLSearchParams({ department, date, ...(scheduleRead ? { schedule_read: scheduleRead, since } : {}) }).toString();
  return request(`/api/organizer/hospitals/${encodeURIComponent(hospital)}/clinics?${query}`, options);
}

// `version` is the visit's version as the organizer saw it (#151).
export function getVisitCorrection(id, version, options = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(id)}/correction?version=${encodeURIComponent(version)}`, { ...options, csrf: true });
}

export function createVisit(input, options = {}) {
  return request("/api/organizer/visits", { ...options, method: "POST", body: input });
}

export function updateVisit(id, input, options = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(id)}`, { ...options, method: "PATCH", body: input });
}

// `version` is the visit's version as the organizer saw it (#151).
// `scheduleRead` is sent by a Start that waited for the read: "done" or "unfinished".
export function startVisit(id, version, { scheduleRead, ...options } = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(id)}/start`, {
    ...options,
    method: "POST",
    body: { version, ...(scheduleRead ? { schedule_read: scheduleRead } : {}) },
  });
}

export function stepScheduleRead(target, options = {}) {
  return request("/api/organizer/schedule-read", { ...options, method: "POST", body: target });
}

export function getSchedulerStatus(options = {}) {
  return request("/api/organizer/scheduler/status", options);
}

// The captain's one read of a real detail page (#426); answers when the read ends.
export function startPreLiveRead(choice, options = {}) {
  return request("/api/organizer/pre-live-read", { ...options, method: "POST", body: choice });
}

export function finishPreLiveRead(since, figures, options = {}) {
  return request("/api/organizer/pre-live-read/finish", { ...options, method: "POST", body: { since, ...figures } });
}

export function stopVisit(id, options = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(id)}/stop`, { ...options, method: "POST" });
}

// 知道了 on one informational attention reason, with the `detail` the page showed;
// answers those that remain, this one too when it reads otherwise by now.
export function acknowledgeAttentionReason(visitId, code, detail, options = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(visitId)}/attention-reasons/${encodeURIComponent(code)}/acknowledge`, { ...options, method: "POST", body: { detail } });
}

export function removeVisitRecipient(visitId, recipientId, options = {}) {
  return request(`/api/organizer/visits/${encodeURIComponent(visitId)}/recipients/${encodeURIComponent(recipientId)}`, {
    ...options,
    method: "DELETE",
  });
}

export function createInvitation(memberLabel, options = {}) {
  return request("/api/organizer/invitations", { ...options, method: "POST", body: { member_label: memberLabel } });
}

// `confirmedVisitIds` are the visits the organizer agreed this removal may end.
export function withdrawMember(recipientId, { confirmedVisitIds, ...options } = {}) {
  return request(`/api/organizer/recipients/${encodeURIComponent(recipientId)}/withdraw`, {
    ...options,
    method: "POST",
    ...(confirmedVisitIds ? { body: { confirmed_visit_ids: confirmedVisitIds } } : {}),
  });
}

// The captain lets an organizer's next sign-in add them to the list again (#488).
export function putBackOrganizer(key, options = {}) {
  return request(`/api/organizer/withdrawn-organizers/${encodeURIComponent(key)}/put-back`, { ...options, method: "POST" });
}

// Ends the organizer's own session (the backend clears both cookies). A refusal
// carries the request error code the page words, like any other call.
export function signOut(options = {}) {
  return request("/auth/logout", { ...options, method: "POST" });
}
