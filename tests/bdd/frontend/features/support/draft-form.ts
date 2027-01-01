import { expect, type Locator, type Page } from "@playwright/test";

import type { World } from "./fixtures";
import { PageRequests } from "./page-requests";
import type { RecipientList } from "./recipient-list";

const SAVE_PATH = /^\/api\/organizer\/visits(\/[^/]+)?$/;
const CORRECTION_PATH = /^\/api\/organizer\/visits\/[^/]+\/correction$/;
/** What the local test hospital lists for any day, by doctor. */
const CLINICS: Record<string, { code: string; session: string }> = {
  合成醫師甲: { code: "SYN-DRAFT 診/合成醫師甲/門診約診", session: "afternoon" },
  合成醫師乙: { code: "02 診/合成醫師乙/門診約診", session: "morning" },
  合成醫師丙: { code: "11 診/合成醫師丙/門診約診", session: "afternoon" },
};
const SESSION_NAMES: Record<string, string> = { morning: "早診", afternoon: "午診" };
const DOCTOR = "醫師 / 診間";
const EMPTY = "空白";
/** 草稿的預設內容 in `dsl.md`. */
const DEFAULTS = { date: "2026-09-29", doctor: "合成醫師丙", person: "媽媽" };
const FOCUS_RING = "rgb(135, 185, 162) solid 3px";

/** One draft as the tables write it. */
export interface DraftRow {
  看診號碼: string;
  看診日期: string;
  醫師: string;
  診次: string;
  通知對象: string;
}

interface ListedDraft {
  id: string;
  state: string;
  patient_number: number;
  date: string;
  clinic_code: string;
  session: string;
  recipients: { id: string }[];
}

/** One place the keyboard focus stopped. */
interface Stop {
  onField: boolean;
  outline: string;
  fontSize: string;
}

/** The form of the organizer's page that sets up or corrects a draft. */
export class DraftForm {
  /** 送出的儲存 */
  readonly saves: PageRequests;
  /** 送出的開啟修正 */
  readonly corrections: PageRequests;
  /** 失敗的警示 */
  failure = "";
  /** 儲存前的位置 */
  private position = 0;
  /** 鍵盤停過的每一站 */
  stops: Stop[] = [];
  /** 月曆按鈕的標示 */
  calendarMark: { ring: number; highlight: number } | null = null;
  private readonly page: Page;

  constructor(
    private readonly world: World,
    private readonly recipients: RecipientList,
  ) {
    this.page = world.page;
    this.saves = new PageRequests(this.page, SAVE_PATH, ["POST", "PATCH"]);
    this.corrections = new PageRequests(this.page, CORRECTION_PATH, ["GET"]);
  }

  // The form

  form(): Locator {
    return this.page.locator("#visit-form");
  }

  heading(name: string): Locator {
    return this.page.getByRole("heading", { level: 2, name, exact: true });
  }

  field(label: string): Locator {
    return this.form().getByLabel(label, { exact: true });
  }

  people(): Locator {
    return this.form().getByRole("group", { name: "通知對象" }).getByRole("checkbox");
  }

  private person(name: string): Locator {
    return this.form().getByRole("checkbox", { name, exact: true });
  }

  saveButton(): Locator {
    return this.form().locator('button[type="submit"]');
  }

  button(name: string): Locator {
    return this.page.getByRole("button", { name, exact: true });
  }

  /** The names of the chosen people, joined as the tables join them. */
  async chosenPeople(): Promise<string> {
    const names: string[] = [];
    for (const label of await this.form().locator(".recipient-choice").all()) {
      if (await label.getByRole("checkbox").isChecked()) names.push((await label.innerText()).trim());
    }
    return names.sort().join("、");
  }

  private async chosenDoctor(): Promise<string> {
    const code = await this.field(DOCTOR).inputValue();
    return Object.keys(CLINICS).find((doctor) => CLINICS[doctor].code === code) ?? code;
  }

  async value(label: string): Promise<string> {
    if (label === "通知對象") return this.chosenPeople();
    if (label === DOCTOR) return this.chosenDoctor();
    return this.field(label).inputValue();
  }

  async contents(): Promise<DraftRow> {
    const session = await this.form().locator('input[name="session"]').inputValue();
    return {
      看診號碼: await this.value("看診號碼"),
      看診日期: await this.value("看診日期"),
      醫師: await this.chosenDoctor(),
      診次: SESSION_NAMES[session] ?? session,
      通知對象: await this.chosenPeople(),
    };
  }

  async change(label: string, text: string): Promise<void> {
    const value = text === EMPTY ? "" : text;
    if (label === "通知對象") {
      for (const label_ of await this.form().locator(".recipient-choice").all()) {
        await label_.getByRole("checkbox").setChecked((await label_.innerText()).trim() === value);
      }
    } else if (label === DOCTOR) {
      await this.field(label).selectOption(value && CLINICS[value].code);
    } else {
      await this.field(label).fill(value);
    }
  }

  /** Like `change`, once the form holds it. */
  async ensureChanged(label: string, text: string): Promise<void> {
    await this.change(label, text);
    await expect.poll(() => this.value(label)).toBe(text === EMPTY ? "" : text);
  }

  async fillNewDraft(patient: number): Promise<void> {
    await this.ensureChanged("看診日期", DEFAULTS.date);
    await this.ensureChanged(DOCTOR, DEFAULTS.doctor);
    await this.ensureChanged("看診號碼", String(patient));
    await this.ensureChanged("通知對象", DEFAULTS.person);
    await expect(this.heading("建立叫號追蹤")).toBeVisible();
    expect(this.saves.sent).toHaveLength(0);
  }

  /** Presses the button from the middle of the screen, where any jump would show. */
  async save(): Promise<void> {
    await expect(this.saveButton()).toBeEnabled();
    await this.saveButton().evaluate((button) => button.scrollIntoView({ block: "center" }));
    this.position = await this.page.evaluate(() => {
      const trail: number[] = [];
      Object.assign(window, { bddScrollTrail: trail });
      addEventListener("scroll", () => trail.push(scrollY));
      return scrollY;
    });
    await this.world.press(this.saveButton());
  }

  async failOnce(): Promise<void> {
    await this.saves.fail();
    await this.save();
    await expect(this.recipients.alerts()).toHaveCount(1);
    this.failure = (await this.recipients.alerts().innerText()).trim();
    await this.saves.restore();
    await expect(this.saveButton()).toBeEnabled();
  }

  async expectStayedInPlace(): Promise<void> {
    expect(this.position).toBeGreaterThan(0);
    const trail = await this.page.evaluate(() => [
      ...(window as unknown as { bddScrollTrail: number[] }).bddScrollTrail,
      scrollY,
    ]);
    expect(new Set(trail)).toEqual(new Set([this.position]));
  }

  async expectEmpty(): Promise<void> {
    await expect(this.heading("建立叫號追蹤")).toBeVisible();
    await expect(this.field("看診號碼")).toHaveValue("");
    await expect(this.field("看診日期")).toHaveValue("");
    await expect(this.field(DOCTOR)).toHaveCount(0);
    expect(await this.chosenPeople()).toBe("");
    await expect(this.button("清除未儲存草稿")).toHaveCount(0);
    await expect(this.button("取消修正")).toHaveCount(0);
  }

  /** A message, wholly on the screen as the organizer left it. */
  async expectInView(text: string): Promise<void> {
    await expect(this.page.getByText(text, { exact: true })).toBeInViewport({ ratio: 1 });
  }

  // The keyboard

  async tabThrough(label: string): Promise<void> {
    const date = label === "看診日期";
    await this.expectStill();
    // The field before it: the date follows 科別, which follows the hospitals.
    if (date) await this.field("科別").focus();
    else {
      await this.field(label).focus();
      await this.page.keyboard.press("Shift+Tab");
    }
    for (let stop = 0; stop < (date ? 4 : 1); stop += 1) {
      await this.page.keyboard.press("Tab");
      this.stops.push(
        await this.field(label).evaluate((field) => ({
          onField: document.activeElement === field,
          outline: getComputedStyle(field).outline,
          fontSize: getComputedStyle(field).fontSize,
        })),
      );
    }
    if (date) this.calendarMark = await this.countBlues();
  }

  get ring(): string {
    return FOCUS_RING;
  }

  /** A repaint would send the focus back to the first part of the date. */
  private async expectStill(): Promise<void> {
    await this.page.evaluate(
      () =>
        new Promise<void>((still) => {
          let timer = setTimeout(still, 500);
          new MutationObserver(() => {
            clearTimeout(timer);
            timer = setTimeout(still, 500);
          }).observe(document.querySelector("#app")!, { childList: true });
        }),
    );
  }

  /**
   * Pixels of a focus ring and of a pale highlight at the date's right end. The
   * calendar button's own mark is inside the browser, out of reach of styles.
   */
  private async countBlues(): Promise<{ ring: number; highlight: number }> {
    const box = await this.field("看診日期").boundingBox();
    if (!box) throw new Error("the date is not on the page");
    const clip = { ...box, x: box.x + box.width - 48, width: 48 };
    const png = (await this.page.screenshot({ clip })).toString("base64");
    return this.page.evaluate(async (data) => {
      const image = new Image();
      image.src = `data:image/png;base64,${data}`;
      await image.decode();
      const canvas = new OffscreenCanvas(image.width, image.height);
      const context = canvas.getContext("2d")!;
      context.drawImage(image, 0, 0);
      const pixels = context.getImageData(0, 0, image.width, image.height).data;
      const count = { ring: 0, highlight: 0 };
      for (let at = 0; at < pixels.length; at += 4) {
        const [red, green, blue] = pixels.slice(at, at + 3);
        if (red < 80 && green < 150 && blue > 170) count.ring += 1;
        if (red > 140 && red < 210 && green > 190 && blue > 235) count.highlight += 1;
      }
      return count;
    }, png);
  }

  // The saved drafts

  private drafts(): Locator {
    return this.page.getByRole("region", { name: /^已儲存草稿/ });
  }

  card(patient: number): Locator {
    const number = this.page.locator("dd").getByText(String(patient), { exact: true });
    return this.page.getByRole("article").filter({ has: number });
  }

  section(name: string): Locator {
    return this.page.getByRole("region", { name: new RegExp(`^${name}`) });
  }

  async showDrafts(): Promise<void> {
    const open = this.button("展開草稿");
    if (await open.isVisible()) await this.world.press(open);
    await expect(this.button("收合草稿")).toBeVisible();
  }

  /** The drafts the service keeps, as the tables write them. */
  async savedDrafts(): Promise<DraftRow[]> {
    const { visits } = await this.recipients.read<{ visits: ListedDraft[] }>("/api/organizer/visits");
    const names = new Map([...this.recipients.ids].map(([name, id]) => [id, name]));
    return sorted(
      visits
        .filter((visit) => visit.state === "draft")
        .map((visit) => ({
          看診號碼: String(visit.patient_number),
          看診日期: visit.date,
          醫師: Object.keys(CLINICS).find((name) => CLINICS[name].code === visit.clinic_code) ?? "",
          診次: SESSION_NAMES[visit.session],
          通知對象: visit.recipients.map((person) => names.get(person.id) ?? person.id).sort().join("、"),
        })),
    );
  }

  async expectDrafts(rows: DraftRow[]): Promise<void> {
    await expect(this.drafts().locator(".draft-count")).toHaveText(String(rows.length));
    await this.showDrafts();
    await expect(this.drafts().getByRole("article")).toHaveCount(rows.length);
    for (const row of rows) {
      const card = this.card(Number(row.看診號碼));
      await expect(card.getByRole("heading", { level: 3 })).toContainText(row.看診日期);
      await expect(card.getByRole("heading", { level: 3 })).toContainText(row.醫師);
      await expect(card.locator(".visit-session")).toHaveText(row.診次);
      const names = card.locator(".recipient-summary li span");
      await expect(names).toHaveCount(row.通知對象.split("、").length);
      expect((await names.allInnerTexts()).sort().join("、")).toBe(row.通知對象);
    }
    await expect.poll(() => this.savedDrafts()).toEqual(sorted(rows));
  }

  /** Drafts another tab saved, once this page lists them. */
  async listDrafts(rows: DraftRow[]): Promise<void> {
    for (const row of rows) {
      const clinic = CLINICS[row.醫師];
      const status = await this.send("POST", "/api/organizer/visits", {
        hospital: "ntuh-main",
        date: row.看診日期,
        department_code: "OPH",
        clinic_code: clinic.code,
        session: clinic.session,
        patient_number: Number(row.看診號碼),
        recipient_ids: row.通知對象.split("、").map((name) => this.recipients.id(name)),
      });
      expect(status).toBe(201);
    }
    await this.world.press(this.button("重新整理"));
    await this.expectDrafts(rows);
    // Those were the other tab's, not this form's.
    this.saves.sent.length = 0;
  }

  async openCorrection(patient: number): Promise<void> {
    await this.pressCorrection(patient);
    await expect(this.heading("修正草稿")).toBeInViewport();
    await expect(this.field("看診號碼")).toHaveValue(String(patient));
    await expect(this.field(DOCTOR)).toBeVisible();
  }

  async pressCorrection(patient: number): Promise<void> {
    await this.world.press(this.card(patient).getByRole("button", { name: "修正草稿", exact: true }));
  }

  async failToStart(patient: number): Promise<void> {
    await this.world.press(this.card(patient).getByRole("button", { name: "檢查並開始", exact: true }));
    await expect(this.card(patient).getByRole("alert")).toBeVisible();
    expect((await this.savedDrafts()).map((draft) => draft.看診號碼)).toContain(String(patient));
  }

  async stopElsewhere(patient: number): Promise<void> {
    const { visits } = await this.recipients.read<{ visits: ListedDraft[] }>("/api/organizer/visits");
    const [visit] = visits.filter((item) => item.patient_number === patient);
    expect(await this.send("POST", `/api/organizer/visits/${visit.id}/stop`)).toBe(200);
    await expect(this.section("進行中").getByRole("article")).toHaveCount(1);
  }

  /** Sends a request the page would send, without touching the page. */
  private async send(method: string, path: string, body?: object): Promise<number> {
    const csrf = (await this.page.context().cookies()).find((cookie) => cookie.name.endsWith("csrf"));
    if (!csrf) throw new Error("the page has no CSRF cookie");
    return this.page.evaluate(
      async ([verb, url, json, token]) => {
        const headers = { "content-type": "application/json", "x-csrf-token": token };
        return (await fetch(url, { method: verb, headers, body: json })).status;
      },
      [method, path, JSON.stringify(body ?? {}), csrf.value] as const,
    );
  }
}

function sorted(rows: DraftRow[]): DraftRow[] {
  return [...rows].sort((one, other) => Number(one.看診號碼) - Number(other.看診號碼));
}
