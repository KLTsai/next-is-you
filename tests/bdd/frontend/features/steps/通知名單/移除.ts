import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import { Given, Then, When } from "../../support/fixtures";

/** 觀察時間 in `dsl.md`. */
const OBSERVE_MS = 500;

Given("服務還沒回覆移除結果", async ({ recipients }) => {
  await recipients.removals.hold();
  recipients.removals.sent.length = 0;
});

Given("{string} 已在另一個分頁被移出通知名單", async ({ recipients }, name: string) => {
  await recipients.removeFromAnotherTab(name);
  await expect(recipients.item(name)).toHaveCount(1);
});

Given("服務移除時會回覆內部錯誤", async ({ recipients }) => {
  await recipients.removals.fail();
});

Given("移除的要求會連不到服務", async ({ recipients }) => {
  await recipients.removals.cut();
});

Given(
  "{string} 移除 {string} 失敗過一次，服務已恢復",
  async ({ recipients }, _organizer: string, name: string) => {
    await recipients.removals.fail();
    await recipients.pressRemove(name);
    await expect(recipients.alerts()).toHaveCount(1);
    await recipients.removals.restore();
    expect(await recipients.savedIds()).toContain(recipients.id(name));
    await expect(recipients.item(name)).toHaveCount(1);
  },
);

When("{string} 按下 {string} 的移除", async ({ recipients }, _organizer: string, name: string) => {
  await recipients.pressRemove(name);
});

Then("{string} 的移除沒有詢問就送出", async ({ recipients }, name: string) => {
  await expect(recipients.removedNotice()).toBeVisible();
  await expect(recipients.page.getByRole("button", { name: /確認|確定|再按/ })).toHaveCount(0);
  await expect.poll(() => recipients.savedIds()).not.toContain(recipients.id(name));
  expect(recipients.dialogs).toBe(0);
});

Then("{string} 的按鈕顯示正在移除", async ({ recipients }, name: string) => {
  await expect(recipients.removeButton(name)).toHaveText("移除中…");
  expect(await recipients.savedIds()).toContain(recipients.id(name));
  await expect(recipients.removedNotice()).toHaveCount(0);
});

Then("只有 {string} 的移除不能按", async ({ recipients }, name: string) => {
  await expect(recipients.removeButton(name)).toBeDisabled();
  const others = [...recipients.ids.keys()].filter((other) => other !== name);
  expect(others.length).toBeGreaterThan(0);
  for (const other of others) await expect(recipients.removeButton(other)).toBeEnabled();
  await recipients.page.waitForTimeout(OBSERVE_MS);
  expect(recipients.removals.sent).toHaveLength(1);
});

Then("{string} 看到已從通知名單移除", async ({ recipients }, _organizer: string) => {
  await expect(recipients.removedNotice()).toBeVisible();
  await expect.poll(() => recipients.savedIds()).not.toContain(recipients.id(recipients.pressed));
  await expect(recipients.alerts()).toHaveCount(0);
  await expect(recipients.page.getByText("追蹤也已結束")).toHaveCount(0);
});

/** 一樣高 may differ by this much, in pixels. */
const HEIGHT_SLACK = 1;

Given("設定者 {string} 的舊帳號也在通知名單上", async ({ recipients }, _organizer: string) => {
  await recipients.addFormerAccount();
});

Given("{string} 已變成可以用設定者身分登入，頁面還沒更新", async ({ recipients }, name: string) => {
  await recipients.makeOrganizer(name);
});

Given(
  "{string} 已按下 {string} 的移除，服務還沒回覆，鍵盤移到了 {string}",
  async ({ recipients }, _organizer: string, name: string, field: string) => {
    recipients.releaseRemoval = await recipients.removals.holdUntilReleased();
    await recipients.pressRemove(name);
    const target = recipients.page.getByLabel(field, { exact: true });
    await target.click();
    await expect.poll(() => recipients.removals.sent.length).toBe(1);
    await expect(recipients.removeButton(name)).toHaveText("移除中…");
    await expect(target).toBeFocused();
  },
);

When("服務回覆移除的結果", async ({ recipients }) => {
  recipients.releaseRemoval();
  await expect(recipients.removedNotice()).toBeVisible();
});

Then("通知名單剛好列出下列通知對象，並標出可不可以移除：", async ({ recipients }, table: DataTable) => {
  const expected = table.hashes().map((row) => `${row["畫面上的名稱"]} ${row["可以移除"]}`);
  await expect(recipients.items()).toHaveCount(expected.length);
  await expect
    .poll(async () => {
      const rows = await recipients.items().all();
      const shown = await Promise.all(
        rows.map(async (row) => {
          const name = await row.locator("span").first().innerText();
          const button = row.getByRole("button", { name: `從通知名單移除 ${name}`, exact: true });
          const text = (await row.innerText()).replace(/\s+/g, "");
          const offered = (await button.count()) === 1 && (await button.isVisible()) && (await button.isEnabled());
          // A row without 移除 says nothing else either.
          expect(text).toBe(offered ? `${name}移除`.replace(/\s+/g, "") : name.replace(/\s+/g, ""));
          return `${name} ${offered ? "是" : "否"}`;
        }),
      );
      return shown.sort();
    })
    .toEqual([...expected].sort());
  const saved = await recipients.saved();
  expect(saved).toHaveLength(expected.length);
  const removable = saved.filter((person) => person.actions?.includes("remove"));
  expect(removable).toHaveLength(expected.filter((row) => row.endsWith(" 是")).length);
  if (recipients.formerId) expect(removable.map((person) => person.id)).toContain(recipients.formerId);
});

Then("通知名單的每一列都一樣高", async ({ recipients }) => {
  const rows = await recipients.items().all();
  expect(rows.length).toBeGreaterThanOrEqual(2);
  expect(await recipients.items().getByRole("button").count()).toBeLessThan(rows.length);
  const heights = await Promise.all(rows.map(async (row) => (await row.boundingBox())?.height ?? 0));
  expect(Math.max(...heights) - Math.min(...heights), heights.join(", ")).toBeLessThanOrEqual(HEIGHT_SLACK);
});

Then("通知名單說明目前沒有人", async ({ recipients, world }) => {
  await expect(world.recipientList().getByText("通知名單目前沒有人。")).toBeVisible();
  expect(await recipients.savedIds()).toEqual([]);
});

Then("鍵盤停在 {string} 的標題", async ({ recipients }, section: string) => {
  await expect(recipients.removedNotice()).toBeVisible();
  await expect(recipients.page.getByRole("heading", { name: section, exact: true })).toBeFocused();
  expect(await recipients.savedIds()).not.toContain(recipients.id(recipients.pressed));
});

Then("鍵盤停在 {string} 的移除按鈕", async ({ recipients }, name: string) => {
  await expect(recipients.removeButton(name)).toBeEnabled();
  await expect(recipients.item(name).getByRole("button", { name: "移除並結束" })).toHaveCount(0);
  await expect(recipients.removeButton(name)).toBeFocused();
  expect(await recipients.savedIds()).toContain(recipients.id(name));
});

Then("鍵盤仍停在 {string}", async ({ recipients }, field: string) => {
  await expect(recipients.removedNotice()).toBeVisible();
  await recipients.page.waitForTimeout(OBSERVE_MS);
  await expect(recipients.page.getByLabel(field, { exact: true })).toBeFocused();
  expect(await recipients.savedIds()).not.toContain(recipients.id(recipients.pressed));
});

Then(
  "{string} 看到移除沒有完成，說明是 {string}",
  async ({ recipients }, _organizer: string, explanation: string) => {
    await expect(recipients.alerts()).toHaveText(explanation);
    await expect(recipients.removeButton(recipients.pressed)).toBeEnabled();
    await expect(recipients.removeButton(recipients.pressed)).toHaveText("移除");
    await expect(recipients.page.getByText("移除中…")).toHaveCount(0);
    await expect(recipients.removedNotice()).toHaveCount(0);
    expect(await recipients.savedIds()).toEqual([...recipients.ids.values()].sort());
  },
);

Then("{string} 看到設定者不能從通知名單移除", async ({ recipients }, _organizer: string) => {
  await expect(recipients.alerts()).toHaveText("設定者不能從通知名單移除。");
  expect(await recipients.savedIds()).toContain(recipients.id(recipients.pressed));
  await expect(recipients.removedNotice()).toHaveCount(0);
});
