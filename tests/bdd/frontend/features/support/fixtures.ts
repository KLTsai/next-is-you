// One Example's world. Fixture/mock evidence: the built page and the real service
// code over a fake LINE and hospital. Steps never ask which environment they run in.
import { randomUUID } from "node:crypto";

import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { createBdd, test as base } from "playwright-bdd";

import { DraftForm } from "./draft-form";
import { PageTime } from "./page-time";
import { PutBack } from "./put-back";
import { RecipientList } from "./recipient-list";
import { VisitList } from "./visit-list";
import { VisitStop } from "./visit-stop";

const CONTROL = "/__niy006_test";
export const WAIT = { timeout: 5_000 };
export const LONG_WAIT = { timeout: 15_000 };

export interface ListedVisit {
  id: string;
  state: string;
  end_reason: string | null;
}

export class World {
  private readonly visitIds = new Map<number, string>();
  /** Visits this Example stored without starting them here, for finding cards. */
  readonly storedVisitIds = new Map<number, string>();
  /** Who each of those visits was stored with, by the visit's id. */
  readonly storedRecipientIds = new Map<string, string[]>();
  /** How many Stops the page has sent. */
  stopsSent = 0;

  constructor(
    readonly page: Page,
    private readonly request: APIRequestContext,
    private readonly resettable: boolean,
    readonly touch: boolean,
  ) {
    page.on("request", (sent) => {
      if (sent.method() === "POST" && new URL(sent.url()).pathname.endsWith("/stop")) this.stopsSent += 1;
    });
  }

  /** Today in Taipei, as YYYY-MM-DD. */
  private today(): string {
    return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei" }).format(Date.now());
  }

  /** Tomorrow at 00:00 in Taipei, when a visit of today is over, plus some hours. */
  afterToday(hours = 0): string {
    const midnight = Date.parse(`${this.today()}T00:00:00+08:00`);
    return new Date(midnight + (24 + hours) * 3_600_000).toISOString();
  }

  /** The control route that the product itself answers in local test mode. */
  async control(operation: string, data: object = {}) {
    const response = await this.request.post(`${CONTROL}/${operation}`, { data, timeout: LONG_WAIT.timeout });
    expect(response.ok(), `${operation}: ${response.status()}`).toBe(true);
    return response;
  }

  /** Test setup that only the resettable environment offers. */
  async prepare<T>(operation: string, data: object = {}): Promise<T> {
    const response = await this.request.post(`/__bdd/${operation}`, { data });
    expect(response.ok(), `${operation}: ${response.status()}`).toBe(true);
    return (await response.json()) as T;
  }

  /** Empties the resettable environment; the local service keeps its data. */
  async reset(): Promise<void> {
    if (this.resettable) await this.prepare("reset");
  }

  async seedRunningVisit(patient: number): Promise<void> {
    await this.control("line-mode", { mode: "accepted" });
    // The hospital answers, and nobody needs a reminder yet.
    await this.control("observation", {
      current_number: 40,
      trustworthy: true,
      progress: { called_in_session: false },
    });
    const id = `bdd-${randomUUID()}`;
    const response = await this.control("seed", {
      visit_id: id,
      recipient_id: `bdd-family-${randomUUID()}`,
      visit_day: this.today(),
      patient_number: patient,
      now: new Date().toISOString(),
    });
    expect(response.status()).toBe(201);
    this.visitIds.set(patient, id);
  }

  private id(patient: number): string {
    const id = this.visitIds.get(patient) ?? this.storedVisitIds.get(patient);
    if (!id) throw new Error(`this Example has no visit ${patient}`);
    return id;
  }

  card(patient: number): Locator {
    return this.page.locator(`article[aria-labelledby="visit-${this.id(patient)}"]`);
  }

  section(name: "進行中" | "已結束"): Locator {
    return this.page.getByRole("region", { name: new RegExp(`^${name}`) });
  }

  button(patient: number, name: string): Locator {
    return this.card(patient).getByRole("button", { name, exact: true });
  }

  /** The visit as the organizer's own session reads it from the API. */
  async listed(patient: number): Promise<ListedVisit> {
    const found = await this.findListed(patient);
    if (!found) throw new Error(`visit ${patient} is not listed`);
    return found;
  }

  /** Like `listed`, or undefined once the service has deleted the visit. */
  async findListed(patient: number): Promise<ListedVisit | undefined> {
    const visits = await this.page.evaluate(async () => {
      const response = await fetch("/api/organizer/visits");
      if (!response.ok) throw new Error(`list: ${response.status}`);
      return ((await response.json()) as { visits: ListedVisit[] }).visits;
    });
    return visits.find((visit) => visit.id === this.id(patient));
  }

  async signIn(): Promise<void> {
    await this.page.goto("/");
    await this.page.getByRole("button", { name: "本機合成測試登入" }).click();
    await expect(this.page.getByRole("heading", { level: 1, name: "叫號追蹤" })).toBeVisible(LONG_WAIT);
    await expect(this.recipientList()).toBeVisible(LONG_WAIT);
    // A reload of the page would lose this mark.
    await this.page.evaluate(() => Object.assign(window, { bddLoadedOnce: true }));
    for (const patient of this.visitIds.keys()) {
      const card = this.section("進行中").locator(this.card(patient));
      await expect(card.getByText("追蹤中", { exact: true })).toBeVisible(LONG_WAIT);
      await expect(this.button(patient, "停止追蹤")).toBeEnabled();
    }
  }

  recipientList(): Locator {
    return this.page.getByRole("region", { name: "通知名單" });
  }

  async reload(): Promise<void> {
    await this.page.reload();
    await expect(this.recipientList()).toBeVisible();
  }

  /** Taps on the phone, clicks on the desktop. */
  async press(target: Locator): Promise<void> {
    if (this.touch) await target.tap();
    else await target.click();
  }

  async expectNotReloaded(): Promise<void> {
    expect(await this.page.evaluate(() => "bddLoadedOnce" in window)).toBe(true);
  }

  /** Only one visit may run at a time, so stop what this Example left running. */
  async close(): Promise<void> {
    if (this.resettable) return;
    for (const id of this.visitIds.values()) {
      await this.control("stop", { visit_id: id, now: new Date().toISOString() });
    }
  }
}

export const test = base.extend<{
  resettable: boolean;
  world: World;
  recipients: RecipientList;
  putBack: PutBack;
  draftForm: DraftForm;
  stopping: VisitStop;
  visitList: VisitList;
  pageTime: PageTime;
}>({
  resettable: [false, { option: true }],
  world: async ({ page, request, resettable, hasTouch }, use) => {
    const world = new World(page, request, resettable, Boolean(hasTouch));
    await world.reset();
    await use(world);
    await world.close();
  },
  recipients: async ({ world, page }, use) => {
    await use(new RecipientList(world));
    await page.unrouteAll({ behavior: "ignoreErrors" });
  },
  // `recipients` takes down the routes of those below that use it.
  putBack: async ({ world, recipients }, use) => {
    await use(new PutBack(world, recipients));
  },
  draftForm: async ({ world, recipients }, use) => {
    await use(new DraftForm(world, recipients));
  },
  stopping: async ({ world, page }, use) => {
    const stopping = new VisitStop(world);
    await use(stopping);
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await stopping.releaseLine();
  },
  visitList: async ({ world, recipients }, use) => {
    await use(new VisitList(world, recipients));
  },
  pageTime: async ({ world, visitList }, use) => {
    await use(new PageTime(world, visitList));
  },
});

export const { Given, When, Then } = createBdd(test);
