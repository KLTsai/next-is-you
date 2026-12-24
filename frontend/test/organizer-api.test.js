import test from "node:test";
import assert from "node:assert/strict";
import {
  OrganizerApiError,
  createInvitation,
  createVisit,
  getVisitCorrection,
  listClinics,
  listRecipients,
  listVisits,
  acknowledgeAttentionReason,
  removeVisitRecipient,
  signOut,
  startVisit,
  stopVisit,
  updateVisit,
  withdrawMember,
} from "../src/organizer-api.js";

const draftInput = {
  hospital: "ntuh-main",
  date: "2026-09-28",
  department_code: "MED",
  clinic_code: "MED-101",
  session: "afternoon",
  patient_number: 85,
  recipient_ids: ["synthetic-recipient"],
};

function response(payload, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

test("GET clients use the approved organizer list routes and response envelopes", async () => {
  const calls = [];
  const fetcher = async (path, options) => {
    calls.push([path, options]);
    return response(path.endsWith("recipients")
      ? { recipients: [{ id: "r1", display_name: "Family" }] }
      : { visits: [{ id: "v1", state: "draft", source_read: { status: "unavailable", reason: "no_observation" } }] });
  };
  assert.deepEqual(await listRecipients({ fetcher }), { recipients: [{ id: "r1", display_name: "Family" }] });
  assert.deepEqual(await listVisits({ fetcher }), { visits: [{ id: "v1", state: "draft", source_read: { status: "unavailable", reason: "no_observation" } }] });
  assert.deepEqual(calls.map(([path, options]) => [path, options.method, options.headers.accept]), [
    ["/api/organizer/recipients", "GET", "application/json"],
    ["/api/organizer/visits", "GET", "application/json"],
  ]);
});

test("the clinics request says how the read ended and since when only after one", async () => {
  const sent = [];
  const fetcher = async (path) => {
    sent.push(Object.fromEntries(new URL(path, "https://organizer.example").searchParams));
    return response({ available: false, reason: "no_observation", clinics: [] });
  };
  await listClinics("ntuh-main", "OPH", "2026-11-26", { fetcher });
  await listClinics("ntuh-main", "OPH", "2026-11-26", { fetcher, scheduleRead: "done", since: "2026-11-25T02:15:00+00:00" });
  assert.deepEqual(sent, [
    { department: "OPH", date: "2026-11-26" },
    { department: "OPH", date: "2026-11-26", schedule_read: "done", since: "2026-11-25T02:15:00+00:00" },
  ]);
});

test("visit projection preserves trusted source links for both supported hospitals", async () => {
  const sourceUrls = [
    "https://registration.ntuh.gov.tw/WebReg/WebReg/ClinicCurrentLightNo?vHospCode=T0",
    "https://reg.skh.org.tw/",
  ];
  const visits = ["ntuh-main", "shin-kong-taipei"].map((hospital, index) => ({
    id: `v${index}`, hospital, source_url: sourceUrls[index],
  }));
  const projection = await listVisits({ fetcher: async () => response({ visits }) });
  assert.deepEqual(projection.visits.map(({ hospital, source_url }) => [hospital, source_url]), [
    ["ntuh-main", sourceUrls[0]],
    ["shin-kong-taipei", sourceUrls[1]],
  ]);
});

test("correction initialization uses a single-visit route with CSRF", async () => {
  let call;
  const result = await getVisitCorrection("draft/one", 3, {
    fetcher: async (path, options) => {
      call = [path, options];
      return response({ patient_number: 85 });
    },
    csrfToken: "csrf-local",
  });
  assert.deepEqual(result, { patient_number: 85 });
  assert.equal(call[0], "/api/organizer/visits/draft%2Fone/correction?version=3");
  assert.equal(call[1].method, "GET");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
});

test("recipient removal uses the existing ordered route with CSRF", async () => {
  let call;
  await removeVisitRecipient("visit/one", "recipient one", {
    fetcher: async (path, options) => {
      call = [path, options];
      return response(null, 204);
    },
    csrfToken: "csrf-local",
  });
  assert.equal(call[0], "/api/organizer/visits/visit%2Fone/recipients/recipient%20one");
  assert.equal(call[1].method, "DELETE");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
});

test("acknowledging sends the detail the page showed with CSRF", async () => {
  let call;
  await acknowledgeAttentionReason("visit/one", "line_may_not_have_delivered", { recipient: "媽媽" }, {
    fetcher: async (path, options) => {
      call = [path, options];
      return response({ attention_reasons: [] }, 200);
    },
    csrfToken: "csrf-local",
  });
  assert.equal(call[0], "/api/organizer/visits/visit%2Fone/attention-reasons/line_may_not_have_delivered/acknowledge");
  assert.equal(call[1].method, "POST");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
  assert.deepEqual(JSON.parse(call[1].body), { detail: { recipient: "媽媽" } });
});

test("draft create, edit, Start, and Stop use approved routes and CSRF", async () => {
  const calls = [];
  const fetcher = async (path, options) => {
    calls.push([path, options]);
    return response(path.endsWith("/start") ? { state: "active" } : path.endsWith("/stop") ? { state: "ended" } : { id: "v1", state: "draft" }, path === "/api/organizer/visits" ? 201 : 200);
  };
  await createVisit(draftInput, { fetcher, csrfToken: "csrf-local" });
  await updateVisit("v1", draftInput, { fetcher, csrfToken: "csrf-local" });
  await startVisit("v1", 1, { fetcher, csrfToken: "csrf-local" });
  await stopVisit("v1", { fetcher, csrfToken: "csrf-local" });

  assert.deepEqual(calls.map(([path, options]) => [path, options.method]), [
    ["/api/organizer/visits", "POST"],
    ["/api/organizer/visits/v1", "PATCH"],
    ["/api/organizer/visits/v1/start", "POST"],
    ["/api/organizer/visits/v1/stop", "POST"],
  ]);
  for (const [, options] of calls) assert.equal(options.headers["x-csrf-token"], "csrf-local");
  assert.deepEqual(JSON.parse(calls[0][1].body), draftInput);
  assert.deepEqual(JSON.parse(calls[2][1].body), { version: 1 });
});

test("invitation creation uses the approved route with CSRF", async () => {
  let call;
  const result = await createInvitation("媽媽", {
    fetcher: async (path, options) => {
      call = [path, options];
      return response({ invitation_url: "https://family.example/auth/line?invite=t", expires_at: "2026-09-29T00:00:00Z" }, 201);
    },
    csrfToken: "csrf-local",
  });
  assert.deepEqual(result, { invitation_url: "https://family.example/auth/line?invite=t", expires_at: "2026-09-29T00:00:00Z" });
  assert.equal(call[0], "/api/organizer/invitations");
  assert.equal(call[1].method, "POST");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
  assert.deepEqual(JSON.parse(call[1].body), { member_label: "媽媽" });
});

test("member withdrawal uses the organizer removal route with CSRF", async () => {
  let call;
  await withdrawMember("recipient one", {
    fetcher: async (path, options) => {
      call = [path, options];
      return response(null, 204);
    },
    csrfToken: "csrf-local",
  });
  assert.equal(call[0], "/api/organizer/recipients/recipient%20one/withdraw");
  assert.equal(call[1].method, "POST");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
});

test("typed API failures expose only the approved error code", async () => {
  const fetcher = async () => response({ error: { code: "observation_unavailable" } }, 503);
  await assert.rejects(startVisit("v1", 1, { fetcher, csrfToken: "csrf-local" }), (error) => {
    assert.ok(error instanceof OrganizerApiError);
    assert.equal(error.status, 503);
    assert.equal(error.code, "observation_unavailable");
    return true;
  });
});

test("a refused Start for an unpublished day exposes the end date and release time", async () => {
  const fetcher = async () => response({
    error: {
      code: "visit_date_out_of_schedule_window",
      schedule_end: "2026-12-01",
      release_time: "2026-11-21T00:00:00+08:00",
    },
  }, 409);
  await assert.rejects(startVisit("v1", 1, { fetcher, csrfToken: "csrf-local" }), (error) => {
    assert.equal(error.code, "visit_date_out_of_schedule_window");
    assert.equal(error.scheduleEnd, "2026-12-01");
    assert.equal(error.releaseTime, "2026-11-21T00:00:00+08:00");
    return true;
  });
});

test("a refusal without a release time leaves it null", async () => {
  const fetcher = async () => response({ error: { code: "visit_date_out_of_schedule_window", schedule_end: "2026-12-01" } }, 409);
  await assert.rejects(startVisit("v1", 1, { fetcher, csrfToken: "csrf-local" }), (error) => {
    assert.equal(error.releaseTime, null);
    return true;
  });
});

test("the visit-day refusal exposes the visit date the backend names", async () => {
  const fetcher = async () =>
    response({ error: { code: "start_on_visit_day_only", visit_date: "2026-11-20" } }, 409);
  await assert.rejects(startVisit("v1", 1, { fetcher, csrfToken: "csrf-local" }), (error) => {
    assert.ok(error instanceof OrganizerApiError);
    assert.equal(error.code, "start_on_visit_day_only");
    assert.equal(error.visitDate, "2026-11-20");
    return true;
  });
});

test("sign-out posts to the logout route with the CSRF token and resolves on 204", async () => {
  let call;
  const result = await signOut({
    fetcher: async (path, options) => {
      call = [path, options];
      return response(null, 204);
    },
    csrfToken: "csrf-local",
  });
  assert.equal(result, null);
  assert.equal(call[0], "/auth/logout");
  assert.equal(call[1].method, "POST");
  assert.equal(call[1].headers["x-csrf-token"], "csrf-local");
});

test("a refused sign-out throws the code the backend sent", async () => {
  await assert.rejects(
    signOut({
      fetcher: async () => response({ error: { code: "page_expired" } }, 403),
      csrfToken: "stale",
    }),
    (error) => error instanceof OrganizerApiError && error.status === 403 && error.code === "page_expired",
  );
});
