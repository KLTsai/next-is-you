import { expect, type Locator } from "@playwright/test";

import type { World } from "./fixtures";
import { PageRequests } from "./page-requests";
import { OWN_LABEL, type RecipientList } from "./recipient-list";

const PUT_BACK_PATH = /\/api\/organizer\/withdrawn-organizers\/[^/]+\/put-back$/;
const PUT_BACK = "加回通知名單";
const OTHER_LABEL = "其他設定者";

interface Withdrawn {
  key: string;
  is_self: boolean;
}

/** Organizers taken off the recipient list, and putting them back. */
export class PutBack {
  /** 送出的放回要求 */
  readonly requests: PageRequests;
  /** 按下的名稱 */
  pressed = "";

  constructor(
    private readonly world: World,
    readonly recipients: RecipientList,
  ) {
    this.requests = new PageRequests(world.page, PUT_BACK_PATH);
  }

  // Test setup

  /** Without a name, the local organizer account is the captain. */
  async makeCaptain(name: string | null = null): Promise<void> {
    expect(await this.world.prepare("captain", { name })).toEqual({ configured: true });
  }

  async expectSignedInAsCaptain(expected: boolean): Promise<void> {
    const { is_captain } = await this.recipients.read<{ is_captain: boolean }>("/api/organizer/visits");
    expect(is_captain).toBe(expected);
  }

  async removeOwnRecord(): Promise<void> {
    await this.world.prepare("removed-organizer", { name: null });
    await this.world.reload();
    await expect(this.ownNotice()).toBeVisible();
  }

  async removeOtherOrganizer(name: string): Promise<void> {
    const { id } = await this.world.prepare<{ id: string }>("removed-organizer", { name });
    await this.world.reload();
    expect(await this.recipients.savedIds()).not.toContain(id);
  }

  async putBackFromAnotherTab(): Promise<void> {
    const others = (await this.offered()).filter((organizer) => !organizer.is_self);
    expect(others).toHaveLength(1);
    await this.recipients.postFromAnotherTab(`/api/organizer/withdrawn-organizers/${others[0].key}/put-back`);
    await expect(this.row(OTHER_LABEL)).toHaveCount(1);
  }

  // The page

  /** What the top of the page tells an organizer who is off the list. */
  ownNotice(): Locator {
    return this.world.page.getByRole("status").filter({ hasText: "你已移出通知名單" });
  }

  ownNoticeButton(): Locator {
    return this.ownNotice().getByRole("button");
  }

  anyButton(): Locator {
    return this.world.page.getByRole("button", { name: PUT_BACK });
  }

  rows(): Locator {
    return this.recipients.items().filter({ has: this.world.page.getByText("已移出", { exact: true }) });
  }

  row(label: string): Locator {
    return this.rows().filter({ hasText: label });
  }

  button(label: string): Locator {
    return this.world.page.getByRole("button", { name: `${PUT_BACK} ${label}`, exact: true });
  }

  doneNotice(): Locator {
    return this.world.page.getByText("已加回通知名單，下次登入後生效。");
  }

  async press(label: string): Promise<void> {
    await expect(this.row(label)).toHaveCount(1);
    this.pressed = label;
    await this.world.press(this.button(label));
  }

  async pressInOwnNotice(): Promise<void> {
    await expect(this.ownNotice()).toBeVisible();
    this.pressed = OWN_LABEL;
    await this.world.press(this.ownNotice().getByRole("button", { name: PUT_BACK, exact: true }));
  }

  // What the service keeps, read with the page's session

  async offered(): Promise<Withdrawn[]> {
    const list = await this.recipients.read<{ withdrawn_organizers: Withdrawn[] }>("/api/organizer/recipients");
    return list.withdrawn_organizers;
  }

  /** How many the service still offers to put back under this name on screen. */
  async offeredAs(label: string): Promise<number> {
    expect([OWN_LABEL, OTHER_LABEL]).toContain(label);
    return (await this.offered()).filter((organizer) => organizer.is_self === (label === OWN_LABEL)).length;
  }
}
