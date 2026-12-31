import { expect } from "@playwright/test";

import { Given, LONG_WAIT, Then, WAIT, When } from "../../support/fixtures";

// Longer than the 0.6 s in which the page ignores a second press.
const PAST_DOUBLE_PRESS_MS = 700;
const END_REASONS: Record<string, string> = {
  "已停止追蹤，不會再發新的 LINE 通知。": "organizer_stopped",
};

Given("{string} 已要求停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await world.button(patient, "停止追蹤").click();
  await world.page.waitForTimeout(PAST_DOUBLE_PRESS_MS);
  await expect(world.button(patient, "確定停止")).toBeVisible(WAIT);
  await expect(world.button(patient, "取消")).toBeVisible(WAIT);
  expect(world.stopsSent).toBe(0);
});

When("{string} 確定停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await world.button(patient, "確定停止").click();
});

Then(
  "{string} 看到看診號碼 {int} 已結束，說明是 {string}",
  async ({ world }, _name: string, patient: number, note: string) => {
    const card = world.section("已結束").locator(world.card(patient));
    await expect(card.getByText(note, { exact: true })).toBeVisible(LONG_WAIT);
    // An ended card has no state label.
    await expect(card.locator(".state")).toHaveCount(0);
    await expect(card.getByRole("button", { name: /停止追蹤|確定停止|移除/ })).toHaveCount(0);
    await world.expectNotReloaded();
    expect(await world.listed(patient)).toMatchObject({ state: "ended", end_reason: END_REASONS[note] });
  },
);
