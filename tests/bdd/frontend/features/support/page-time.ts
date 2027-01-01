import { expect, type CDPSession, type Locator, type Page } from "@playwright/test";

import type { World } from "./fixtures";
import { NOW } from "./recipient-list";
import type { VisitList } from "./visit-list";

/** 防連按時間 in `dsl.md` */
const PAST_DOUBLE_PRESS_MS = 700;
/** How far the calendar button sits inside the right edge of the date. */
const CALENDAR_BUTTON_INSET = 22;
/** Longer than the page waits before it looks again whether a calendar is open. */
const AFTER_CLOSING_MS = 300;

interface Read {
  path: string;
  at: number;
  done: boolean;
}
type BddWindow = { bddRequests: Read[]; bddHidden: boolean };

/** The organizer's page with a clock only the test moves, and what it reads meanwhile. */
export class PageTime {
  /** 自動更新的要求: what the page asked for during the latest When. */
  requests: { path: string; second: number }[] = [];
  /** 原本的位置 */
  private position = 0;
  /** 沒有更新時的日期 */
  private expectedDate = "";
  private readonly page: Page;
  private ime: CDPSession | undefined;

  constructor(
    private readonly world: World,
    private readonly visits: VisitList,
  ) {
    this.page = world.page;
  }

  /** Before the page is opened. */
  async pause(): Promise<void> {
    await this.page.clock.install({ time: new Date(NOW) });
    await this.page.clock.pauseAt(new Date(NOW));
    await this.page.addInitScript(() => {
      const own = window as unknown as BddWindow;
      own.bddRequests = [];
      const send = window.fetch.bind(window);
      const nextTask = () =>
        new Promise<void>((done) => {
          const channel = new MessageChannel();
          channel.port1.onmessage = () => done();
          channel.port2.postMessage(0);
        });
      window.fetch = async (input, init) => {
        const url = new URL(input instanceof Request ? input.url : input, location.href);
        const read = { path: url.pathname, at: Date.now(), done: false };
        own.bddRequests.push(read);
        try {
          const answer = await send(input, init);
          // Not before the page itself has read the answer.
          void answer
            .clone()
            .text()
            .then(async () => {
              for (let turn = 0; turn < 5; turn += 1) await nextTask();
              read.done = true;
            });
          return answer;
        } catch (error) {
          read.done = true;
          throw error;
        }
      };
    });
  }

  /** An Example that holds an answer back has nothing to settle for that one. */
  private held = 0;

  private async log(): Promise<Read[]> {
    return this.page.evaluate(() => (window as unknown as BddWindow).bddRequests);
  }

  private async now(): Promise<number> {
    return this.page.evaluate(() => Date.now());
  }

  async settle(): Promise<void> {
    await expect.poll(async () => (await this.log()).filter((read) => !read.done).length).toBe(this.held);
  }

  /** What the page asks for while `work` goes on, by the second. */
  async watch(work: () => Promise<void>): Promise<void> {
    await this.settle();
    const before = (await this.log()).length;
    const start = await this.now();
    await work();
    this.requests = (await this.log())
      .slice(before)
      .map(({ path, at }) => ({ path, second: (at - start) / 1000 }));
  }

  /** Second by second, each answer before the next second. */
  async pass(seconds: number): Promise<void> {
    for (let second = 0; second < seconds; second += 1) {
      await this.page.clock.runFor(1_000);
      await this.settle();
    }
  }

  // Leaving the page

  async hide(hidden: boolean): Promise<void> {
    await this.page.evaluate((value) => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
      document.dispatchEvent(new Event("visibilitychange"));
    }, hidden);
  }

  /** Coming back, and what the page does about it at once. */
  async comeBack(): Promise<void> {
    await this.watch(async () => {
      await this.hide(false);
      await this.page.evaluate(() => 0);
      await this.settle();
    });
  }

  async reopenHidden(): Promise<void> {
    await this.page.addInitScript(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    });
    await this.world.reload();
  }

  async holdNextRead(): Promise<void> {
    await this.visits.reads.hold();
    const before = this.visits.reads.sent.length;
    await this.page.clock.runFor(2_000);
    await expect.poll(() => this.visits.reads.sent.length).toBe(before + 1);
    this.held = 1;
  }

  async stop(patient: number): Promise<void> {
    await this.askToStop(patient);
    await this.page.clock.runFor(PAST_DOUBLE_PRESS_MS);
    await this.world.press(this.visits.card(patient).getByRole("button", { name: "確定停止", exact: true }));
    await expect(this.visits.section("已結束").locator(this.visits.card(patient))).toBeVisible();
  }

  async askToStop(patient: number): Promise<void> {
    await this.world.press(this.visits.card(patient).getByRole("button", { name: "停止追蹤", exact: true }));
    await expect(this.visits.card(patient).getByRole("button", { name: "取消", exact: true })).toBeFocused();
  }

  // What the organizer is doing meanwhile

  field(label: string): Locator {
    return this.page.getByLabel(label, { exact: true });
  }

  async type(label: string, text: string, caret: number): Promise<void> {
    await this.field(label).pressSequentially(text);
    await this.field(label).evaluate((field, at) => (field as HTMLInputElement).setSelectionRange(at, at), caret);
    await this.expectTyped(label, text, caret);
  }

  async expectTyped(label: string, text: string, caret: number): Promise<void> {
    await expect(this.field(label)).toHaveValue(text);
    await expect(this.field(label)).toBeFocused();
    const selection = await this.field(label).evaluate((field) => {
      const { selectionStart, selectionEnd } = field as HTMLInputElement;
      return [selectionStart, selectionEnd];
    });
    expect(selection).toEqual([caret, caret]);
  }

  async compose(label: string, sounds: string): Promise<void> {
    await this.world.press(this.field(label));
    await this.field(label).evaluate((field) => Object.assign(field, { bddComposing: true }));
    this.ime = await this.page.context().newCDPSession(this.page);
    const end = sounds.length;
    await this.ime.send("Input.imeSetComposition", { text: sounds, selectionStart: end, selectionEnd: end });
    await this.expectComposing(label, sounds);
  }

  /** The same field: a new one would have ended the composition. */
  async expectComposing(label: string, sounds: string): Promise<void> {
    await expect(this.field(label)).toHaveValue(sounds);
    await expect(this.field(label)).toBeFocused();
    expect(await this.field(label).evaluate((field) => "bddComposing" in field)).toBe(true);
  }

  async pickWord(word: string): Promise<void> {
    if (!this.ime) throw new Error("nothing is being composed");
    await this.ime.send("Input.insertText", { text: word });
    await this.page.clock.runFor(1);
  }

  async openPicker(label: string): Promise<void> {
    const field = this.field(label);
    await field.scrollIntoViewIfNeeded();
    const box = await field.boundingBox();
    if (!box) throw new Error(`${label} is not on the page`);
    await this.page.mouse.click(box.x + box.width - CALENDAR_BUTTON_INSET, box.y + box.height / 2);
    await this.expectPickerOpen(label);
  }

  async expectPickerOpen(label: string): Promise<void> {
    await expect.poll(() => this.field(label).evaluate((field) => field.matches(":open"))).toBe(true);
  }

  async closePicker(): Promise<void> {
    await this.page.keyboard.press("Escape");
    await this.page.clock.runFor(AFTER_CLOSING_MS);
  }

  private firstPart = "";

  async typeFirstPart(label: string, first: string): Promise<void> {
    this.firstPart = first;
    await this.field(label).focus();
    await this.page.keyboard.type(first);
  }

  /** The rest of the date, and the same keys in a page that never updates. */
  async typeRest(rest: string): Promise<void> {
    await this.page.keyboard.type(rest);
    const plain = await this.page.context().newPage();
    await plain.setContent('<input type="date">');
    await plain.locator("input").focus();
    await plain.keyboard.type(this.firstPart + rest);
    this.expectedDate = await plain.locator("input").inputValue();
    await plain.close();
  }

  async expectDateAsTyped(label: string): Promise<void> {
    expect(this.expectedDate).not.toBe("");
    await expect(this.field(label)).toHaveValue(this.expectedDate);
  }

  async scrollPast(label: string): Promise<void> {
    await this.field(label).focus();
    await this.field(label).evaluate((field) => window.scrollBy(0, field.getBoundingClientRect().bottom + 20));
    await expect(this.field(label)).not.toBeInViewport();
    this.position = await this.page.evaluate(() => scrollY);
    expect(this.position).toBeGreaterThan(0);
  }

  async expectNotScrolled(label: string): Promise<void> {
    await expect(this.field(label)).toBeFocused();
    expect(await this.page.evaluate(() => scrollY)).toBe(this.position);
  }
}
