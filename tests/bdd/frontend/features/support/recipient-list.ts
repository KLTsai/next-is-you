import { expect, type Locator, type Page, type Request, type Route } from "@playwright/test";

import type { World } from "./fixtures";

/** 現在時間 in `dsl.md`. */
const NOW = "2026-09-27T21:01:00+08:00";
const REMOVE_ROUTE = "**/api/organizer/recipients/*/withdraw";
const REMOVE_PATH = /\/api\/organizer\/recipients\/[^/]+\/withdraw$/;
const OWN_LABEL = "設定者（你）";

interface Person {
  id: string;
}

/** The recipient list on the organizer's page, and the service behind it. */
export class RecipientList {
  /** 通知對象對照: the name on screen to the recipient's ID. */
  readonly ids = new Map<string, string>();
  /** 送出的移除要求 */
  readonly removals: Request[] = [];
  /** 瀏覽器詢問次數 */
  dialogs = 0;
  /** 按下的通知對象 */
  pressed = "";
  readonly page: Page;

  constructor(private readonly world: World) {
    this.page = world.page;
    this.page.on("request", (sent) => {
      if (sent.method() === "POST" && REMOVE_PATH.test(new URL(sent.url()).pathname)) this.removals.push(sent);
    });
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
    await this.world.press(this.removeButton(label));
  }

  // What the service keeps, read with the page's session

  id(name: string): string {
    const id = this.ids.get(name);
    if (!id) throw new Error(`this Example has no recipient ${name}`);
    return id;
  }

  private async read<T>(path: string): Promise<T> {
    const { status, body } = await this.page.evaluate(async (url) => {
      const response = await fetch(url);
      return { status: response.status, body: await response.text() };
    }, path);
    expect(status, `${path}: ${body}`).toBe(200);
    return JSON.parse(body) as T;
  }

  async savedIds(): Promise<string[]> {
    const { recipients } = await this.read<{ recipients: Person[] }>("/api/organizer/recipients");
    return recipients.map((person) => person.id).sort();
  }

  async savedVisitRecipientIds(): Promise<string[][]> {
    const { visits } = await this.read<{ visits: { recipients: Person[] }[] }>("/api/organizer/visits");
    return visits.map((visit) => visit.recipients.map((person) => person.id).sort());
  }

  // The removal request

  /** Sends the request the page would send, without touching the page. */
  async removeFromAnotherTab(name: string): Promise<void> {
    const csrf = (await this.page.context().cookies()).find((cookie) => cookie.name.endsWith("csrf"));
    if (!csrf) throw new Error("the page has no CSRF cookie");
    const status = await this.page.evaluate(
      async ([url, token]) =>
        (await fetch(url, { method: "POST", headers: { "x-csrf-token": token } })).status,
      [`/api/organizer/recipients/${this.id(name)}/withdraw`, csrf.value] as const,
    );
    expect(status).toBe(204);
  }

  /** The requests held here are never answered. */
  async holdRemovals(): Promise<void> {
    await this.page.route(REMOVE_ROUTE, () => {});
  }

  async failRemovals(): Promise<void> {
    await this.page.route(REMOVE_ROUTE, (route: Route) =>
      route.fulfill({ status: 500, contentType: "text/plain", body: "Internal Server Error" }),
    );
  }

  async cutRemovals(): Promise<void> {
    await this.page.route(REMOVE_ROUTE, (route: Route) => route.abort("connectionfailed"));
  }

  async restoreRemovals(): Promise<void> {
    await this.page.unroute(REMOVE_ROUTE);
  }
}
