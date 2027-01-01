import { expect } from "@playwright/test";

import { Given, Then, When } from "../../support/fixtures";

/** 觀察時間 in `dsl.md`. */
const OBSERVE_MS = 500;

Given("服務還沒回覆移除結果", async ({ recipients }) => {
  await recipients.removals.hold();
  expect(recipients.removals.sent).toHaveLength(0);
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
});

Then("{string} 看到移除沒有完成的警示", async ({ recipients }, _organizer: string) => {
  await expect(recipients.alerts()).toHaveCount(1);
  await expect(recipients.alerts()).not.toBeEmpty();
  await expect(recipients.removeButton(recipients.pressed)).toBeEnabled();
  await expect(recipients.removedNotice()).toHaveCount(0);
  await expect(recipients.page.getByText("移除中…")).toHaveCount(0);
  expect(await recipients.savedIds()).toEqual([...recipients.ids.values()].sort());
});
