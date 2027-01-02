import { expect, type Locator, type Page } from "@playwright/test";

import type { World } from "./fixtures";
import { PageRequests } from "./page-requests";

/** 現在時間 in `dsl.md`. */
export const NOW = "2026-09-27T21:01:00+08:00";
const REMOVE_PATH = /\/api\/organizer\/recipients\/[^/]+\/withdraw$/;
export const OWN_LABEL = "設定者（你）";
/** 防連按時間 in `dsl.md`: longer than the 0.6 s in which the page ignores a second press. */
const PAST_DOUBLE_PRESS_MS = 700;
/** 連按間隔 in `dsl.md` */
const DOUBLE_PRESS_MS = 590;
/** 按住的時間 and 重複間隔 in `dsl.md` */
const HOLD_MS = 1_200;
const REPEAT_MS = 50;
/** 另一筆的內容 in `dsl.md` */
const OTHER_VISIT = {
  date: "2026-09-29",
  department: "OPH",
  clinic: "11/合成醫師丙/門診約診",
  session: "afternoon",
};

interface Person {
  id: string;
  actions?: string[];
}

/** The recipient list on the organizer's page, and the service behind it. */
export class RecipientList {
  /** 通知對象對照: the name on screen to the recipient's ID. */
  readonly ids = new Map<string, string>();
  /** 送出的移除要求 */
  readonly removals: PageRequests;
  /** 瀏覽器詢問次數 */
  dialogs = 0;
  /** 按下的通知對象 */
  pressed = "";
  /** 舊帳號的代號 */
  formerId = "";
  /** 攔住的移除: lets it reach the service. */
  releaseRemoval = () => {};
  readonly page: Page;

  constructor(private readonly world: World) {
    this.page = world.page;
    this.removals = new PageRequests(this.page, REMOVE_PATH);
    this.page.on("dialog", (dialog) => {
      this.dialogs += 1;
      void dialog.accept();
    });
  }

  // Test setup

  /** An emptied service whose list holds exactly this family, with the time fixed. */
  async startWith(family: string[]): Promise<void> {
    const { ids, stored } = await this.world.prepare<{
      ids: Record<string, string>;
      stored: Record<string, string>;
    }>("reset", { now: NOW, family });
    for (const [label, id] of Object.entries(ids)) this.ids.set(label, id);
    expect(stored).toEqual(Object.fromEntries(family.map((label) => [ids[label], label])));
    await this.page.clock.setFixedTime(new Date(NOW));
  }

  async addOwnRecord(): Promise<void> {
    const own = await this.world.prepare<Person>("organizer-record");
    this.ids.set(OWN_LABEL, own.id);
    await this.world.reload();
    expect(await this.savedIds()).toContain(own.id);
    await expect(this.name(OWN_LABEL)).toBeVisible();
  }

  /** Another account that once signed in as an organizer and no longer may. */
  async addFormerAccount(): Promise<void> {
    const former = await this.world.prepare<Person>("former-organizer", { name: "bdd-former-organizer" });
    this.formerId = former.id;
    // The list shows it like the organizer's own record.
    if (!this.ids.has(OWN_LABEL)) this.ids.set(OWN_LABEL, former.id);
    await this.world.reload();
    expect(await this.savedIds()).toContain(former.id);
  }

  /** The service now counts this person as an organizer; the page is not told. */
  async makeOrganizer(name: string): Promise<void> {
    await this.world.prepare("make-organizer", { id: this.id(name) });
    expect((await this.saved()).find((person) => person.id === this.id(name))?.actions).toEqual([]);
    await expect(this.removeButton(name)).toBeEnabled();
  }

  async addRunningVisit(names: string[]): Promise<void> {
    await this.world.prepare("running-visit", { recipient_ids: names.map((name) => this.id(name)) });
    await this.world.reload();
    await expect(this.visitCard().locator(".state")).toHaveText("追蹤中");
    await expect(this.namesOnVisit()).toHaveText(names);
  }

  // The page

  items(): Locator {
    return this.world.recipientList().getByRole("listitem");
  }

  private name(label: string): Locator {
    return this.items().getByText(label, { exact: true });
  }

  item(label: string): Locator {
    return this.items().filter({ has: this.page.getByText(label, { exact: true }) });
  }

  removeButton(label: string): Locator {
    return this.page.getByRole("button", { name: `從通知名單移除 ${label}`, exact: true });
  }

  private visitCard(): Locator {
    return this.page.getByRole("article");
  }

  namesOnVisit(): Locator {
    return this.visitCard().locator(".recipient-summary li span");
  }

  removedNotice(): Locator {
    return this.page.getByText("已從通知名單移除。");
  }

  alerts(): Locator {
    return this.page.getByRole("alert").filter({ visible: true });
  }

  async pressRemove(label: string): Promise<void> {
    await expect(this.name(label)).toBeVisible();
    this.pressed = label;
    // 送出的移除要求 are counted from this press.
    this.removals.sent.length = 0;
    await this.world.press(this.removeButton(label));
  }

  // The question a removal asks before it ends a visit

  confirmButton(name: string): Locator {
    return this.item(name).getByRole("button", { name: "移除並結束", exact: true });
  }

  cancelButton(name: string): Locator {
    return this.item(name).getByRole("button", { name: "取消", exact: true });
  }

  /** The sentences of the question, one for each visit that would end. */
  questions(name: string): Locator {
    return this.item(name).locator("[id^='withdraw-text-'] p:not(:has(strong))");
  }

  async askRemoval(name: string): Promise<void> {
    await this.pressRemove(name);
    await expect(this.confirmButton(name)).toBeVisible();
    await expect(this.cancelButton(name)).toBeVisible();
    await this.page.waitForTimeout(PAST_DOUBLE_PRESS_MS);
    expect(await this.savedIds()).toContain(this.id(name));
  }

  async confirmRemoval(name: string): Promise<void> {
    this.pressed = name;
    this.removals.sent.length = 0;
    await this.world.press(this.confirmButton(name));
  }

  /** Two presses a fixed time apart on the page's clock, however slow the machine is. */
  async pressRemoveTwiceQuickly(name: string): Promise<void> {
    await this.page.clock.install({ time: new Date(NOW) });
    await this.page.clock.pauseAt(new Date(Date.parse(NOW) + 1_000));
    await this.pressRemove(name);
    await expect(this.confirmButton(name)).toBeVisible();
    await this.page.clock.runFor(DOUBLE_PRESS_MS);
    await this.world.press(this.confirmButton(name));
    await this.page.clock.resume();
  }

  async holdEnterOnRemove(name: string): Promise<void> {
    await expect(this.removeButton(name)).toBeEnabled();
    this.pressed = name;
    this.removals.sent.length = 0;
    await this.removeButton(name).focus();
    const keyboard = this.page.keyboard;
    await keyboard.down("Enter");
    await expect(this.confirmButton(name)).toBeVisible();
    for (let held = 0; held < HOLD_MS; held += REPEAT_MS) {
      await this.page.waitForTimeout(REPEAT_MS);
      // A second keydown without a keyup is sent as a repeat.
      await keyboard.down("Enter");
    }
    await keyboard.up("Enter");
  }

  /** A visit that only this person hears, started somewhere else. */
  async startOtherVisit(name: string, patient: number): Promise<void> {
    const { ids } = await this.world.prepare<{ ids: Record<string, string> }>("visits", {
      visits: [{ number: patient, state: "active", recipient_ids: [this.id(name)], ...OTHER_VISIT }],
    });
    this.world.storedVisitIds.set(patient, ids[patient]);
    expect(await this.runningVisitRecipientIds()).toContainEqual({ patient, ids: [this.id(name)] });
  }

  /** The visits the service still lists as 追蹤中, each with who it tells. */
  async runningVisitRecipientIds(): Promise<{ patient: number; ids: string[] }[]> {
    const { visits } = await this.read<{
      visits: { state: string; patient_number: number; recipients: Person[] }[];
    }>("/api/organizer/visits");
    return visits
      .filter((visit) => visit.state === "active")
      .map((visit) => ({ patient: visit.patient_number, ids: visit.recipients.map((person) => person.id) }));
  }

  /** The patient numbers the service still lists as 追蹤中. */
  async runningPatients(): Promise<number[]> {
    return (await this.runningVisitRecipientIds()).map((visit) => visit.patient);
  }

  /** The service counts the signed-in organizer as no longer a friend. */
  async organizerStopsReceiving(): Promise<void> {
    await this.world.prepare("organizer-not-friend");
    expect(await this.savedIds()).not.toContain(this.id(OWN_LABEL));
    await expect(this.name(OWN_LABEL)).toBeVisible();
  }

  // What the service keeps, read with the page's session

  id(name: string): string {
    const id = this.ids.get(name);
    if (!id) throw new Error(`this Example has no recipient ${name}`);
    return id;
  }

  async read<T>(path: string): Promise<T> {
    const { status, body } = await this.page.evaluate(async (url) => {
      const response = await fetch(url);
      return { status: response.status, body: await response.text() };
    }, path);
    expect(status, `${path}: ${body}`).toBe(200);
    return JSON.parse(body) as T;
  }

  async saved(): Promise<Person[]> {
    return (await this.read<{ recipients: Person[] }>("/api/organizer/recipients")).recipients;
  }

  async savedIds(): Promise<string[]> {
    return (await this.saved()).map((person) => person.id).sort();
  }

  async savedVisitRecipientIds(): Promise<string[][]> {
    const { visits } = await this.read<{ visits: { recipients: Person[] }[] }>("/api/organizer/visits");
    return visits.map((visit) => visit.recipients.map((person) => person.id).sort());
  }

  // The removal request

  async removeFromAnotherTab(name: string): Promise<void> {
    const path = `/api/organizer/recipients/${this.id(name)}/withdraw`;
    let answer = await this.sendFromAnotherTab(path);
    if (answer.status === 409) {
      const { error } = JSON.parse(answer.body) as { error: { code: string; visits?: { visit_id: string }[] } };
      expect(error.code, answer.body).toBe("removal_needs_confirmation");
      const confirmed = (error.visits ?? []).map((visit) => visit.visit_id);
      answer = await this.sendFromAnotherTab(path, { confirmed_visit_ids: confirmed });
    }
    expect(answer.status, answer.body).toBe(200);
  }

  /** Sends a request the page would send, without touching the page. */
  async postFromAnotherTab(path: string): Promise<void> {
    const { status, body } = await this.sendFromAnotherTab(path);
    expect(status, body).toBe(204);
  }

  private async sendFromAnotherTab(path: string, json?: object): Promise<{ status: number; body: string }> {
    const csrf = (await this.page.context().cookies()).find((cookie) => cookie.name.endsWith("csrf"));
    if (!csrf) throw new Error("the page has no CSRF cookie");
    return this.page.evaluate(
      async ([url, token, body]) => {
        const response = await fetch(url, {
          method: "POST",
          headers: { "x-csrf-token": token, ...(body ? { "content-type": "application/json" } : {}) },
          ...(body ? { body } : {}),
        });
        return { status: response.status, body: await response.text() };
      },
      [path, csrf.value, json ? JSON.stringify(json) : ""] as const,
    );
  }
}
