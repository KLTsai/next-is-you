import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import { Given, Then, When } from "../../support/fixtures";
import type { RecipientList } from "../../support/recipient-list";

/** 觀察時間 in `dsl.md`. */
const OBSERVE_MS = 700;
/** 誤差 in `dsl.md`, in pixels. */
const LAYOUT_SLACK = 1;
const CHANGED = "會結束的追蹤已經不同了，請再確認一次。";
const ENDING = "正在移除並結束追蹤。有 LINE 通知正在送出時，會等它有結果才完成。";

const sentences = (table: DataTable) => table.hashes().map((row) => row["說明"]).sort();

async function expectQuestion(recipients: RecipientList, name: string, expected: string[]): Promise<void> {
  await expect.poll(async () => (await recipients.questions(name).allInnerTexts()).sort()).toEqual(expected);
  await expect(recipients.item(name).getByRole("button")).toHaveText(["移除並結束", "取消"]);
}

Given("{string} 已被詢問是否移除 {string} 並結束追蹤", async ({ recipients }, _organizer: string, name: string) => {
  await recipients.askRemoval(name);
});

Given("只通知 {string} 的看診號碼 {int} 已在另一個分頁開始追蹤", async ({ recipients }, name: string, patient: number) => {
  await recipients.startOtherVisit(name, patient);
});

Given("設定者 {string} 已收不到 LINE 通知，頁面還沒更新", async ({ recipients }, _organizer: string) => {
  await recipients.organizerStopsReceiving();
});

Given(
  "{string} 確認移除 {string} 時，會結束的追蹤已變成看診號碼 {int}，並已被要求重新確認",
  async ({ recipients, draftForm }, _organizer: string, name: string, patient: number) => {
    await recipients.askRemoval(name);
    const [running] = await recipients.runningPatients();
    await draftForm.stopElsewhere(running);
    await recipients.startOtherVisit(name, patient);
    await recipients.confirmRemoval(name);
    await expect(recipients.item(name).getByText(CHANGED)).toBeVisible();
    await recipients.page.waitForTimeout(OBSERVE_MS);
  },
);

When("{string} 放棄移除 {string}", async ({ recipients, world }, _organizer: string, name: string) => {
  await world.press(recipients.cancelButton(name));
});

When("{string} 確定移除 {string} 並結束追蹤", async ({ recipients }, _organizer: string, name: string) => {
  await recipients.confirmRemoval(name);
});

When("{string} 連按兩下移除 {string}", async ({ recipients }, _organizer: string, name: string) => {
  await recipients.pressRemoveTwiceQuickly(name);
});

When("{string} 在 {string} 的移除按住 Enter 鍵", async ({ recipients }, _organizer: string, name: string) => {
  await recipients.holdEnterOnRemove(name);
});

Then(
  "{string} 被詢問是否移除 {string} 並結束下列追蹤：",
  async ({ recipients }, _organizer: string, name: string, table: DataTable) => {
    const expected = sentences(table);
    await expectQuestion(recipients, name, expected);
    await recipients.page.waitForTimeout(OBSERVE_MS);
    await expectQuestion(recipients, name, expected);
    await expect(recipients.page.getByText(CHANGED)).toHaveCount(0);
    expect(await recipients.savedIds()).toContain(recipients.id(name));
    const running = await recipients.runningVisitRecipientIds();
    const hearing = running.filter((visit) => visit.ids.includes(recipients.id(name)));
    expect(hearing.length).toBeGreaterThanOrEqual(expected.length);
    expect(recipients.removals.sent).toHaveLength(1);
  },
);

Then(
  "{string} 被要求重新確認是否移除 {string} 並結束下列追蹤：",
  async ({ recipients }, _organizer: string, name: string, table: DataTable) => {
    await expect(recipients.item(name).locator("[id^='withdraw-text-'] p").first()).toHaveText(CHANGED);
    await expectQuestion(recipients, name, sentences(table));
    expect(await recipients.savedIds()).toContain(recipients.id(name));
    const running = await recipients.runningVisitRecipientIds();
    expect(running.map((visit) => visit.ids)).toContainEqual([recipients.id(name)]);
  },
);

Then("確認移除的說明與按鈕依畫面寬度排列", async ({ recipients, world }) => {
  const name = recipients.pressed;
  const box = async (locator: ReturnType<typeof recipients.item>) => {
    const found = await locator.boundingBox();
    if (!found) throw new Error("the element is not on screen");
    return found;
  };
  const text = await box(recipients.item(name).locator("[id^='withdraw-text-']"));
  const confirm = await box(recipients.confirmButton(name));
  const cancel = await box(recipients.cancelButton(name));
  for (const button of [confirm, cancel]) {
    const overlaps =
      button.x < text.x + text.width &&
      text.x < button.x + button.width &&
      button.y < text.y + text.height &&
      text.y < button.y + button.height;
    expect(overlaps, JSON.stringify({ text, button })).toBe(false);
  }
  // 移除並結束 comes before 取消, and neither label wraps.
  expect(cancel.y).toBeGreaterThanOrEqual(confirm.y + confirm.height);
  expect(Math.abs(confirm.height - cancel.height)).toBeLessThanOrEqual(LAYOUT_SLACK);
  if (world.touch) {
    expect(confirm.y).toBeGreaterThanOrEqual(text.y + text.height);
    for (const button of [confirm, cancel]) {
      expect(Math.abs(button.x - text.x)).toBeLessThanOrEqual(LAYOUT_SLACK);
      expect(Math.abs(button.width - text.width)).toBeLessThanOrEqual(LAYOUT_SLACK);
    }
  } else {
    expect(confirm.x).toBeGreaterThanOrEqual(text.x + text.width);
    expect(cancel.x).toBeGreaterThanOrEqual(text.x + text.width);
  }
});

Then("鍵盤停在 {string} 確認裡的取消", async ({ recipients }, name: string) => {
  await expect(recipients.confirmButton(name)).toBeVisible();
  await expect(recipients.cancelButton(name)).toBeFocused();
  expect(await recipients.savedIds()).toContain(recipients.id(name));
});

Then("{string} 看到已從通知名單移除，追蹤也已結束", async ({ recipients }, _organizer: string) => {
  await expect(recipients.page.getByText("已從通知名單移除，追蹤也已結束。", { exact: true })).toBeInViewport({ ratio: 1 });
  await expect.poll(() => recipients.savedIds()).not.toContain(recipients.id(recipients.pressed));
  await expect(recipients.alerts()).toHaveCount(0);
  expect(await recipients.runningPatients()).toEqual([]);
  expect(recipients.dialogs).toBe(0);
  expect(recipients.removals.sent).toHaveLength(1);
});

Then("{string} 看到正在移除 {string} 並結束追蹤", async ({ recipients }, _organizer: string, name: string) => {
  const row = recipients.item(name);
  await expect(recipients.removeButton(name)).toHaveText("移除中…");
  await expect(recipients.removeButton(name)).toBeDisabled();
  await expect(row.getByText(ENDING, { exact: true })).toBeVisible();
  await expect(row.getByRole("button", { name: /移除並結束|取消/ })).toHaveCount(0);
  await expect(recipients.page.getByText("已從通知名單移除")).toHaveCount(0);
  expect(await recipients.savedIds()).toContain(recipients.id(name));
});

Then("通知名單沒有在詢問是否移除任何人", async ({ world }) => {
  const list = world.recipientList();
  await expect(list).toBeVisible();
  await expect(list.getByRole("button", { name: /移除並結束|^取消$/ })).toHaveCount(0);
});
