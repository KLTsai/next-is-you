import { expect, type Locator, type Page, type Route } from "@playwright/test";

import type { World } from "./fixtures";

const STOP_ROUTE = "**/api/organizer/visits/*/stop";
/** 防連按時間 in `dsl.md`: longer than the 0.6 s in which the page ignores a second press. */
const PAST_DOUBLE_PRESS_MS = 700;
/** 連按間隔 in `dsl.md` */
const DOUBLE_PRESS_MS = 590;
/** 目前燈號 and 前面人數 in `dsl.md` */
const CURRENT_NUMBER = 40;
const PEOPLE_AHEAD = 12;
/** 等待上限 in `dsl.md` */
const LINE_WAIT_MS = 5_000;
const TICK_WAIT_MS = 15_000;

/** What `promise` settles to, or an error once `ms` have passed. */
async function within<T>(promise: Promise<T>, ms: number, what: string): Promise<T> {
  let timer: NodeJS.Timeout | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error(`${what} took more than ${ms} ms`)), ms);
  });
  try {
    return await Promise.race([promise, late]);
  } finally {
    clearTimeout(timer);
  }
}

/** Stopping a visit on the organizer's page, and the LINE message it may wait for. */
export class VisitStop {
  /** 背景中的檢查 */
  private backgroundTick: Promise<unknown> | undefined;
  readonly page: Page;

  constructor(private readonly world: World) {
    this.page = world.page;
  }

  // The page

  async ask(patient: number): Promise<void> {
    const sentBefore = this.world.stopsSent;
    await this.world.press(this.world.button(patient, "停止追蹤"));
    await this.page.waitForTimeout(PAST_DOUBLE_PRESS_MS);
    await expect(this.world.button(patient, "確定停止")).toBeVisible();
    await expect(this.world.button(patient, "取消")).toBeVisible();
    expect(this.world.stopsSent).toBe(sentBefore);
  }

  async confirm(patient: number): Promise<void> {
    await this.world.press(this.world.button(patient, "確定停止"));
  }

  /** Two presses a fixed time apart on the page's clock, however slow the machine is. */
  async pressTwiceQuickly(patient: number): Promise<void> {
    await this.page.clock.install({ time: Date.now() });
    await this.page.clock.pauseAt(Date.now() + 1_000);
    await this.world.press(this.world.button(patient, "停止追蹤"));
    await this.page.clock.runFor(DOUBLE_PRESS_MS);
    await this.world.press(this.world.button(patient, "確定停止"));
    await this.page.clock.resume();
  }

  async updateData(): Promise<void> {
    const read = this.page.waitForResponse(
      (answer) => answer.request().method() === "GET" && new URL(answer.url()).pathname === "/api/organizer/visits",
    );
    await this.world.press(this.page.getByRole("button", { name: "重新整理", exact: true }));
    await read;
  }

  state(patient: number): Locator {
    return this.world.card(patient).locator(".state");
  }

  alert(patient: number): Locator {
    return this.world.card(patient).getByRole("alert").filter({ visible: true });
  }

  // The stop request

  /** The requests held here are never answered. */
  async hold(): Promise<void> {
    await this.page.route(STOP_ROUTE, () => {});
  }

  async fail(): Promise<void> {
    await this.page.route(STOP_ROUTE, (route: Route) =>
      route.fulfill({ status: 503, contentType: "text/plain", body: "Service Unavailable" }),
    );
  }

  async restore(): Promise<void> {
    await this.page.unroute(STOP_ROUTE);
  }

  // LINE

  private async lineRequests(): Promise<number> {
    const answer = await this.world.control("snapshot");
    return ((await answer.json()) as { line_requests: unknown[] }).line_requests.length;
  }

  /** A tick in the background whose one LINE request gets no answer yet. */
  async startSending(patient: number): Promise<void> {
    const before = await this.lineRequests();
    const first = patient - PEOPLE_AHEAD;
    await this.world.control("line-mode", { mode: "wait" });
    await this.world.control("observation", {
      current_number: CURRENT_NUMBER,
      trustworthy: true,
      progress: {
        called_in_session: true,
        numbers: Array.from({ length: PEOPLE_AHEAD + 1 }, (_, index) => [first + index, "checked_in", null]),
      },
    });
    this.backgroundTick = this.world.control("alarm");
    await within(this.world.control("wait-request"), LINE_WAIT_MS, "the LINE request");
    expect(await this.lineRequests()).toBe(before + 1);
  }

  /** LINE accepts the message it holds, if any, and the tick around it ends. */
  async releaseLine(): Promise<void> {
    const tick = this.backgroundTick;
    if (!tick) return;
    this.backgroundTick = undefined;
    await this.world.control("release-request");
    await within(tick, TICK_WAIT_MS, "the tick");
    await this.world.control("line-mode", { mode: "accepted" });
  }
}
