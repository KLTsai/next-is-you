import { expect, type Locator, type Page } from "@playwright/test";

import type { World } from "./fixtures";
import { PageRequests } from "./page-requests";
import type { RecipientList } from "./recipient-list";

const LIST_PATH = /^\/api\/organizer\/visits$/;
const STATES: Record<string, string> = { 草稿: "draft", 追蹤中: "active", 停止中: "stopping", 已結束: "ended" };
const END_REASONS: Record<string, string> = {
  設定者停止: "organizer_stopped",
  看診日期已過: "day_over",
  看診號碼不在候診名單上: "number_left_list",
  門診一小時沒有變化: "clinic_quiet",
  移除後沒有人收得到通知: "recipients_removed",
};
/** What the service stores about a read: its status, then its reason. */
const READ_FAILURES: Record<string, [string, string]> = {
  還沒開始叫號: ["unavailable", "clinic_not_started"],
  醫院網站逾時: ["unavailable", "timeout"],
  資料過期: ["stale", "stale_sample"],
  來源不可信: ["untrusted", "untrusted_source"],
  診次不符: ["scope_mismatch", "scope_mismatch"],
  內容無效: ["invalid", "invalid_data"],
};
/** The button that opens or closes a section, by what it does. */
const TOGGLES: Record<string, string> = { 已儲存草稿: "草稿", 已結束: "已結束" };
const REMINDER_KINDS = ["check_in_soon", "checked_in", "getting_close", "almost_turn"];

/** One visit as the tables write it. */
export interface VisitRow {
  看診號碼: string;
  狀態: string;
  通知對象: string;
}

/** The three lists of visits on the organizer's page, and their cards. */
export class VisitList {
  /** 讀取追蹤清單的要求 */
  readonly reads: PageRequests;
  private readonly page: Page;
  /** 追蹤對照 */
  private readonly ids = new Map<number, string>();

  constructor(
    private readonly world: World,
    private readonly recipients: RecipientList,
  ) {
    this.page = world.page;
    this.reads = new PageRequests(this.page, LIST_PATH, ["GET"]);
  }

  // Test setup

  async startWith(rows: VisitRow[], endReason = "設定者停止"): Promise<void> {
    const recipientIds = (row: VisitRow) =>
      row.通知對象 === "無" ? [] : row.通知對象.split("、").map((name) => this.recipients.id(name));
    const { ids } = await this.world.prepare<{ ids: Record<string, string> }>("visits", {
      visits: rows.map((row) => ({
        number: Number(row.看診號碼),
        state: STATES[row.狀態],
        end_reason: END_REASONS[endReason],
        recipient_ids: recipientIds(row),
      })),
    });
    for (const [number, id] of Object.entries(ids)) {
      this.ids.set(Number(number), id);
      this.world.storedVisitIds.set(Number(number), id);
    }
    for (const row of rows) this.world.storedRecipientIds.set(ids[row.看診號碼], recipientIds(row));
    await this.refresh();
    for (const row of rows) await expect(this.card(Number(row.看診號碼))).toHaveCount(1);
  }

  async refresh(): Promise<void> {
    await this.world.press(this.button("重新整理"));
    await expect(this.button("重新整理")).toBeEnabled();
  }

  private id(patient: number): string {
    const id = this.ids.get(patient);
    if (!id) throw new Error(`this Example has no visit ${patient}`);
    return id;
  }

  async setRead(patient: number, highest: number, at: string): Promise<void> {
    await this.world.prepare("visit-read", {
      id: this.id(patient),
      columns: {
        near_last_current_number: highest,
        latest_observed_at: new Date(`${at.replace(" ", "T")}:00+08:00`).toISOString(),
        latest_source_read_status: "usable",
        latest_source_read_reason: "none",
      },
    });
  }

  async failRead(patient: number, reason: string): Promise<void> {
    const [status, code] = READ_FAILURES[reason];
    await this.world.prepare("visit-read", {
      id: this.id(patient),
      columns: { latest_source_read_status: status, latest_source_read_reason: code },
    });
  }

  async sendMessages(patient: number, accepted: number, unanswered: number): Promise<void> {
    const outcomes = [...Array(accepted).fill("accepted"), ...Array(unanswered).fill("unknown")];
    expect(outcomes.length).toBeLessThanOrEqual(REMINDER_KINDS.length);
    await this.world.prepare("visit-messages", {
      id: this.id(patient),
      outcomes: Object.fromEntries(outcomes.map((outcome, at) => [REMINDER_KINDS[at], outcome])),
    });
  }

  async setDepartment(patient: number, code: string): Promise<void> {
    await this.world.prepare("visit-department", { id: this.id(patient), code });
  }

  /** Stopping on the service, while the page still shows it as running. */
  async stopElsewhereUnseen(patient: number): Promise<void> {
    await this.world.prepare("stop-elsewhere", { id: this.id(patient) });
    expect((await this.world.listed(patient)).state).toBe("stopping");
    await expect(this.card(patient).locator(".state")).toHaveText("追蹤中");
  }

  async stopElsewhere(patient: number): Promise<void> {
    await this.world.prepare("stop-elsewhere", { id: this.id(patient) });
    await this.refresh();
    await expect(this.card(patient).locator(".state")).toHaveText("停止中");
  }

  async finishStop(patient: number): Promise<void> {
    await this.world.prepare("finish-stop", { id: this.id(patient) });
    await expect(this.card(patient).locator(".state")).toHaveText("停止中");
  }

  // The lists

  section(name: string): Locator {
    return this.page.getByRole("region", { name: new RegExp(`^${name}( |$)`) });
  }

  button(name: string): Locator {
    return this.page.getByRole("button", { name, exact: true });
  }

  toggle(name: string, action: "展開" | "收合"): Locator {
    return this.section(name).getByRole("button", { name: `${action}${TOGGLES[name]}`, exact: true });
  }

  async expectToggled(name: string, open: boolean, count: number): Promise<void> {
    const section = this.section(name);
    await expect(section.getByRole("heading", { level: 2 })).toHaveText(`${name} ${count}`);
    await expect(this.toggle(name, open ? "收合" : "展開")).toBeVisible();
    await expect(section.locator("article")).toHaveCount(count);
    for (const card of await section.locator("article").all()) await expect(card).toBeVisible({ visible: open });
  }

  /** The patient numbers of a section's cards, open or not. */
  async numbersIn(name: string): Promise<string> {
    const numbers = this.section(name).locator("article").locator('dt:text-is("看診號碼") + dd');
    return (await numbers.allTextContents()).sort().join("、");
  }

  // One card

  card(patient: number): Locator {
    return this.page.locator(`article[aria-labelledby="visit-${this.id(patient)}"]`);
  }

  cardItem(patient: number, name: string): Locator {
    const card = this.card(patient);
    const places: Record<string, string> = {
      醫院: ".eyebrow",
      標題: "h3",
      診次: ".visit-session",
      清除時間: ".deletion-time",
    };
    if (places[name]) return card.locator(places[name]);
    return card.locator(`dt:text-is("${name}") + dd`);
  }

  /** How many lines `text` takes as the heading grows from its clinic's width to its own. */
  async linesByHeadingWidth(patient: number, text: string): Promise<{ wrapped: boolean; lines: number[] }> {
    return this.cardItem(patient, "標題").evaluate((element, words) => {
      const heading = element as HTMLElement;
      const walker = document.createTreeWalker(heading, NodeFilter.SHOW_TEXT);
      let node = walker.nextNode() as Text | null;
      while (node && !node.data.includes(words)) node = walker.nextNode() as Text | null;
      if (!node?.parentElement) return { wrapped: false, lines: [] };
      const range = document.createRange();
      const size = (from: number, to: number) => {
        range.setStart(node, from);
        range.setEnd(node, to);
        return range;
      };
      const full = heading.getBoundingClientRect();
      heading.style.whiteSpace = "nowrap";
      const oneLine = heading.getBoundingClientRect().height;
      const narrowest = Math.ceil(size(0, node.data.length).getBoundingClientRect().width) + 1;
      heading.style.whiteSpace = "";
      const at = node.data.indexOf(words);
      const lines: number[] = [];
      let wrapped = false;
      for (let width = narrowest; width <= full.width; width += 4) {
        heading.style.width = `${width}px`;
        wrapped ||= heading.getBoundingClientRect().height > oneLine;
        lines.push(size(at, at + words.length).getClientRects().length);
      }
      heading.style.width = "";
      return { wrapped, lines };
    }, text);
  }

  // The page

  serviceStatus(): Locator {
    return this.page.locator("#service-status");
  }

  pausedSummary(): Locator {
    return this.page.locator("#paused-summary");
  }

  /** 更新失敗的說明, apart from the notice about the organizer's own record. */
  warning(): Locator {
    return this.page.locator("#app > p.message-warning:not(.own-record)").filter({ visible: true });
  }

  /** What the page pushes past the screen's width. */
  async overflow(): Promise<{ scroll: number; clipped: string[] }> {
    return this.page.evaluate(() => {
      const root = document.documentElement;
      const slack = 0.5;
      const clipped: string[] = [];
      const controls = document.querySelectorAll('button, a[href], input:not([type="hidden"]), select, summary');
      for (const control of controls) {
        const box = control.getBoundingClientRect();
        if (!box.width || !box.height) continue;
        let left = 0;
        let right = root.clientWidth;
        for (let up = control.parentElement; up && up !== root; up = up.parentElement) {
          if (getComputedStyle(up).overflowX === "visible") continue;
          const edge = up.getBoundingClientRect();
          left = Math.max(left, edge.left);
          right = Math.min(right, edge.right);
        }
        if (box.left < left - slack || box.right > right + slack) clipped.push(control.outerHTML.slice(0, 80));
      }
      return { scroll: root.scrollWidth - root.clientWidth, clipped };
    });
  }
}
