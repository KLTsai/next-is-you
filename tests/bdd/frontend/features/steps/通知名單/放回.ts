import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import { Given, Then, When } from "../../support/fixtures";
import { OWN_LABEL } from "../../support/recipient-list";

/** 觀察時間 in `dsl.md`. */
const OBSERVE_MS = 500;

Given("設定者 {string} 自己已被移出通知名單", async ({ putBack }, _organizer: string) => {
  await putBack.removeOwnRecord();
});

Given("其他設定者 {string} 已被移出通知名單", async ({ putBack }, name: string) => {
  await putBack.removeOtherOrganizer(name);
});

Given("服務還沒回覆放回結果", async ({ putBack }) => {
  await putBack.requests.hold();
  expect(putBack.requests.sent).toHaveLength(0);
});

Given("{string} 已在另一個分頁被放回", async ({ putBack }, _organizer: string) => {
  await putBack.putBackFromAnotherTab();
});

Given("服務放回時會回覆內部錯誤", async ({ putBack }) => {
  await putBack.requests.fail();
});

Given("放回的要求會連不到服務", async ({ putBack }) => {
  await putBack.requests.cut();
});

Given(
  "{string} 放回 {string} 失敗過一次，服務已恢復",
  async ({ putBack }, _organizer: string, label: string) => {
    await putBack.requests.fail();
    await putBack.press(label);
    await expect(putBack.recipients.alerts()).toHaveCount(1);
    await putBack.requests.restore();
    await expect(putBack.row(label)).toHaveCount(1);
  },
);

When("{string} 按下 {string} 的加回", async ({ putBack }, _organizer: string, label: string) => {
  await putBack.press(label);
});

When("{string} 按下移出提示裡的加回", async ({ putBack }, _organizer: string) => {
  await putBack.pressInOwnNotice();
});

Then("通知名單剛好列出下列已移出的設定者，每一位都可以加回：", async ({ putBack }, table: DataTable) => {
  const names = table.hashes().map((row) => row["畫面上的名稱"]);
  await expect(putBack.rows()).toHaveCount(names.length);
  for (const name of names) {
    await expect(putBack.row(name)).toHaveCount(1);
    await expect(putBack.button(name)).toBeVisible();
    await expect(putBack.button(name)).toBeEnabled();
    await expect(putBack.button(name)).toHaveText("加回通知名單");
  }
  await expect.poll(async () => (await putBack.offered()).length).toBe(names.length);
  const own = names.filter((name) => name === OWN_LABEL).length;
  expect((await putBack.offered()).filter((item) => item.is_self)).toHaveLength(own);
});

Then("通知名單沒有已移出的設定者", async ({ world, putBack }) => {
  await expect(world.recipientList()).toBeVisible();
  // The list has arrived once it names the family.
  await expect(putBack.recipients.item("媽媽")).toHaveCount(1);
  await expect(putBack.rows()).toHaveCount(0);
  await expect.poll(() => putBack.offered()).toEqual([]);
});

Then("頁面沒有任何加回按鈕", async ({ putBack }) => {
  await expect(putBack.ownNotice()).toBeVisible();
  await expect(putBack.anyButton()).toHaveCount(0);
  expect(await putBack.offered()).toEqual([]);
});

Then("{string} 的加回沒有詢問就送出", async ({ putBack }, label: string) => {
  await expect(putBack.doneNotice()).toBeVisible();
  await expect.poll(() => putBack.offeredAs(label)).toBe(0);
  expect(putBack.recipients.dialogs).toBe(0);
});

Then("{string} 的按鈕顯示正在加回", async ({ putBack }, label: string) => {
  await expect(putBack.button(label)).toHaveText("加回中…");
  if (label === OWN_LABEL) {
    await expect(putBack.ownNoticeButton()).toHaveText("加回中…");
    await expect(putBack.ownNoticeButton()).toBeDisabled();
  }
  expect(await putBack.offeredAs(label)).toBe(1);
  await expect(putBack.doneNotice()).toHaveCount(0);
});

Then("只有 {string} 的加回不能按", async ({ world, putBack }, label: string) => {
  await expect(putBack.button(label)).toBeDisabled();
  if (label === OWN_LABEL) await expect(putBack.ownNoticeButton()).toBeDisabled();
  const rows = await putBack.rows().count();
  expect(rows).toBeGreaterThan(1);
  const others = putBack.rows().filter({ hasNotText: label });
  await expect(others).toHaveCount(rows - 1);
  for (const other of await others.all()) await expect(other.getByRole("button")).toBeEnabled();
  await world.page.waitForTimeout(OBSERVE_MS);
  expect(putBack.requests.sent).toHaveLength(1);
});

Then("{string} 看到已加回，下次登入後生效", async ({ putBack }, _organizer: string) => {
  await expect(putBack.doneNotice()).toBeVisible();
  await expect.poll(() => putBack.offeredAs(putBack.pressed)).toBe(0);
  await expect(putBack.recipients.alerts()).toHaveCount(0);
});

Then("{string} 看到放回沒有完成的警示", async ({ world, putBack }, _organizer: string) => {
  await expect(putBack.recipients.alerts()).toHaveCount(1);
  await expect(putBack.recipients.alerts()).not.toBeEmpty();
  await expect(putBack.button(putBack.pressed)).toBeEnabled();
  await expect(putBack.doneNotice()).toHaveCount(0);
  await expect(world.page.getByText("加回中…")).toHaveCount(0);
  expect(await putBack.offeredAs(putBack.pressed)).toBe(1);
});
