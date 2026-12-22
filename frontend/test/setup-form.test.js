import test from "node:test";
import assert from "node:assert/strict";
import { clinicChoice, clinicCodePreview, hasUnsavedChanges, NO_CLINIC_LISTED, setupFormErrors } from "../src/setup-form.js";

const PAST = "看診日期已過，請選擇今天或之後的日期。";
const TODAY = "2026-11-18";

const roster = (codes, available = true) => ({
  available,
  clinics: codes.map((clinic_code) => ({ clinic_code })),
});

function errors(overrides = {}) {
  return setupFormErrors({
    date: TODAY,
    clinic: "",
    today: TODAY,
    choice: "manual",
    roster: null,
    ...overrides,
  });
}

test("a visit date before today is an error, today and later are allowed", () => {
  assert.deepEqual(errors({ date: "2026-11-17" }), { date: PAST });
  assert.deepEqual(errors({ date: "2026-11-18" }), {});
  assert.deepEqual(errors({ date: "2026-11-19" }), {});
});

test("an empty date adds no date error", () => {
  assert.deepEqual(errors({ date: "" }), {});
});

test("a picked clinic outside the listed ones is an error", () => {
  const result = errors({ choice: "pick", roster: roster(["A1"]), clinic: "ZZ" });
  assert.equal(result.clinic_code, "所選醫師當天該科沒有看診，請重新選擇。");
  const later = errors({ choice: "pick", roster: roster(["A1"]), clinic: "ZZ", date: "2026-11-19" });
  assert.equal(later.clinic_code, "所選醫師該日該科沒有排班，請重新選擇。");
});

test("a picked clinic that is listed is accepted", () => {
  assert.deepEqual(errors({ choice: "pick", roster: roster(["A1"]), clinic: "A1" }), {});
});

test("only a picked clinic is checked against the list", () => {
  for (const choice of ["manual", "keep", "to_be_chosen"]) {
    assert.deepEqual(errors({ choice, roster: roster([]), clinic: "ZZ" }), {}, choice);
  }
});

test("a day with no clinic of the department is a date error", () => {
  assert.deepEqual(errors({ choice: "no_clinic" }), { date: NO_CLINIC_LISTED });
});

const choice = (overrides = {}) => clinicChoice({
  fullSchedule: true,
  hospital: "h",
  department: "d1",
  date: TODAY,
  today: TODAY,
  roster: roster(["A1"]),
  saved: undefined,
  ...overrides,
});
const unread = (reason) => ({ available: false, reason, clinics: [] });

test("a full-schedule hospital never asks for a typed clinic code", () => {
  assert.equal(choice(), "pick");
  assert.equal(choice({ roster: null }), "loading");
  assert.equal(choice({ date: "2026-11-17" }), "past");
  for (const reason of ["timeout", "no_observation", "access_denied", "schema_drift", "visit_date_out_of_schedule_window"]) {
    assert.equal(choice({ roster: unread(reason) }), "to_be_chosen", reason);
  }
  assert.equal(choice({ roster: roster([]) }), "to_be_chosen");
  assert.equal(choice({ roster: unread("no_clinic_listed") }), "no_clinic");
  assert.equal(choice({ roster: { ...unread("x"), failure_text: "連不到" } }), "unreachable");
});

test("a hospital without a clinic schedule keeps manual entry", () => {
  assert.equal(choice({ fullSchedule: false, roster: null }), "manual");
});

test("a saved clinic stays while its own day cannot be listed", () => {
  const saved = { hospital: "h", department_code: "d1", date: TODAY, clinic_code: "A1" };
  assert.equal(choice({ saved, roster: unread("timeout") }), "keep");
  assert.equal(choice({ saved, roster: unread("no_clinic_listed") }), "keep");
  assert.equal(choice({ saved }), "pick");
  assert.equal(choice({ saved, date: "2026-11-19", roster: unread("timeout") }), "to_be_chosen");
  assert.equal(choice({ saved: { ...saved, clinic_code: null }, roster: unread("timeout") }), "to_be_chosen");
});

const LABELS = ["診間", "診別"];

test("empty input shows no preview", () => {
  assert.deepEqual(clinicCodePreview(LABELS, ""), { cls: "", html: "" });
});

test("no labels shows no preview", () => {
  assert.deepEqual(clinicCodePreview([], "12/34"), { cls: "", html: "" });
});

test("a code with as many non-empty parts as labels shows the labelled read", () => {
  const { cls, html } = clinicCodePreview(LABELS, " 12 / 34 ");
  assert.equal(cls, "");
  assert.equal(html, '系統讀到：診間 <b>12</b>｜診別 <b>34</b> <span class="ok">✓</span>');
});

test("too few parts show the format hint built from the labels", () => {
  const hint = { cls: "warn", html: "格式通常為「診間/診別」，請對照院方進度頁。" };
  assert.deepEqual(clinicCodePreview(LABELS, "12"), hint);
});

test("the last part keeps any further slashes", () => {
  const { cls, html } = clinicCodePreview(LABELS, "12/風濕病 / 關節炎");
  assert.equal(cls, "");
  assert.equal(html, '系統讀到：診間 <b>12</b>｜診別 <b>風濕病 / 關節炎</b> <span class="ok">✓</span>');
});

test("an empty part shows the format hint", () => {
  const hint = { cls: "warn", html: "格式通常為「診間/診別」，請對照院方進度頁。" };
  assert.deepEqual(clinicCodePreview(LABELS, "12/"), hint);
  assert.deepEqual(clinicCodePreview(LABELS, "12/ "), hint);
});

test("the preview escapes labels and parts", () => {
  const { html } = clinicCodePreview(["<a>"], "<b>");
  assert.equal(html, '系統讀到：&lt;a&gt; <b>&lt;b&gt;</b> <span class="ok">✓</span>');
});

const SAVED = {
  hospital: "h",
  date: "2026-11-18",
  department_code: "d1",
  clinic_code: "A1",
  session: "afternoon",
  recipients: [{ id: "r2" }, { id: "r1" }],
};

function unsaved(overrides = {}) {
  return hasUnsavedChanges({
    current: {},
    saved: undefined,
    firstHospital: "h",
    firstDepartmentOf: (hospital) => (hospital === "h" ? "d1" : "x1"),
    initialPatientNumber: undefined,
    ...overrides,
  });
}

const SAVED_FIELDS = {
  hospital: "h",
  date: "2026-11-18",
  department_code: "d1",
  clinic_code: "A1",
  session: "afternoon",
  recipient_ids: ["r1", "r2"],
};

test("a form identical to the saved draft has no changes", () => {
  assert.equal(unsaved({ saved: SAVED, current: SAVED_FIELDS }), false);
});

test("a new draft with only the automatic defaults has no changes", () => {
  assert.equal(
    unsaved({
      current: { hospital: "h", department_code: "d1", date: "", clinic_code: "", session: "", recipient_ids: [] },
    }),
    false,
  );
});

test("the default department follows the selected hospital", () => {
  const base = { firstHospital: "g", firstDepartmentOf: (hospital) => (hospital === "g" ? "x1" : "d1") };
  assert.equal(unsaved({ ...base, current: { hospital: "g", department_code: "x1" } }), false);
  assert.equal(unsaved({ ...base, current: { hospital: "g", department_code: "x2" } }), true);
});

test("a changed field is an edit", () => {
  for (const [name, value] of [
    ["date", "2026-11-19"],
    ["department_code", "d2"],
    ["clinic_code", "B2"],
    ["session", "morning"],
    ["hospital", "g"],
  ]) {
    assert.equal(unsaved({ saved: SAVED, current: { ...SAVED_FIELDS, [name]: value } }), true, name);
  }
});

test("recipients in a different order are not an edit", () => {
  assert.equal(unsaved({ saved: SAVED, current: { ...SAVED_FIELDS, recipient_ids: ["r2", "r1"] } }), false);
});

test("a different recipient set is an edit", () => {
  assert.equal(unsaved({ saved: SAVED, current: { ...SAVED_FIELDS, recipient_ids: ["r1"] } }), true);
  assert.equal(unsaved({ current: { recipient_ids: ["r1"] } }), true);
});

test("an empty derived session is not an edit, a different one is", () => {
  assert.equal(unsaved({ saved: SAVED, current: { ...SAVED_FIELDS, session: "" } }), false);
  assert.equal(unsaved({ current: { session: "morning" } }), false);
  assert.equal(unsaved({ current: { session: "evening" } }), true);
});

test("a field absent from the form is not an edit", () => {
  const { clinic_code: _clinic, session: _session, ...visible } = SAVED_FIELDS;
  assert.equal(unsaved({ saved: SAVED, current: visible }), false);
});

test("the patient number is compared with the initial one", () => {
  assert.equal(unsaved({ current: { patient_number: "" }, initialPatientNumber: undefined }), false);
  assert.equal(unsaved({ current: { patient_number: "12" }, initialPatientNumber: "12" }), false);
  assert.equal(unsaved({ current: { patient_number: "13" }, initialPatientNumber: "12" }), true);
});

test("a hidden recipient list is not an edit, even when the saved draft has recipients", () => {
  const { recipient_ids: _recipients, ...visible } = SAVED_FIELDS;
  assert.equal(unsaved({ saved: SAVED, current: visible }), false);
});
