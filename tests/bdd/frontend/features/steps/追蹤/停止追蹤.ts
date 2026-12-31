import { expect } from "@playwright/test";

import { Given, LONG_WAIT, Then, When } from "../../support/fixtures";

/** 觀察時間 in `dsl.md` */
const OBSERVE_MS = 700;
/** 觀察時間 of a visit that is stopping: longer than the page's first poll, at 2 s. */
const OBSERVE_STOPPING_MS = 3_000;
const STOPPED = "已停止追蹤，不會再發新的 LINE 通知。";
const PENDING = "停止請求處理中…";
const END_REASONS: Record<string, string> = { [STOPPED]: "organizer_stopped", "看診日期已過": "day_over" };

Given("{string} 已要求停止看診號碼 {int} 的追蹤", async ({ stopping }, _name: string, patient: number) => {
  await stopping.ask(patient);
});

Given("{string} 已確定停止看診號碼 {int} 的追蹤", async ({ world, stopping }, _name: string, patient: number) => {
  await stopping.ask(patient);
  await stopping.confirm(patient);
  await expect(stopping.state(patient)).toHaveText("停止中");
  await expect.poll(async () => (await world.listed(patient)).state).toBe("stopping");
});

Given("看診號碼 {int} 的追蹤已因看診日期已過而結束", async ({ world }, patient: number) => {
  await world.control("tick", { now: world.afterToday() });
  expect(await world.listed(patient)).toMatchObject({ state: "ended", end_reason: "day_over" });
});

Given("看診號碼 {int} 的追蹤已結束滿 48 小時並刪除", async ({ world }, patient: number) => {
  await world.control("tick", { now: world.afterToday() });
  await world.control("tick", { now: world.afterToday(48) });
  expect(await world.findListed(patient)).toBeUndefined();
  await expect(world.card(patient)).toBeVisible();
});

Given("服務還沒回覆停止的結果", async ({ world, stopping }) => {
  await stopping.hold();
  expect(world.stopsSent).toBe(0);
});

Given(
  "{string} 已送出停止看診號碼 {int} 的追蹤，服務還沒回覆",
  async ({ world, stopping }, _name: string, patient: number) => {
    await stopping.hold();
    await stopping.ask(patient);
    await stopping.confirm(patient);
    await expect(world.card(patient).getByText(PENDING, { exact: true })).toBeVisible();
    await expect.poll(() => world.stopsSent).toBe(1);
  },
);

Given("服務暫時無法處理停止", async ({ world, stopping }) => {
  await stopping.fail();
  expect(world.stopsSent).toBe(0);
});

Given(
  "{string} 停止看診號碼 {int} 的追蹤失敗過一次，服務已恢復",
  async ({ world, stopping }, _name: string, patient: number) => {
    await stopping.fail();
    await stopping.ask(patient);
    await stopping.confirm(patient);
    await expect(stopping.alert(patient)).toHaveCount(1);
    await stopping.restore();
    expect((await world.listed(patient)).state).toBe("active");
  },
);

When("{string} 要求停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await world.press(world.button(patient, "停止追蹤"));
});

When("{string} 連按兩下停止看診號碼 {int} 的追蹤", async ({ stopping }, _name: string, patient: number) => {
  await stopping.pressTwiceQuickly(patient);
});

When("{string} 直接按 Enter 鍵", async ({ page }, _name: string) => {
  await page.keyboard.press("Enter");
});

When("{string} 放棄停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await world.press(world.button(patient, "取消"));
});

When("{string} 確定停止看診號碼 {int} 的追蹤", async ({ stopping }, _name: string, patient: number) => {
  await stopping.confirm(patient);
});

When("{string} 更新叫號追蹤的資料", async ({ stopping }, _name: string) => {
  await stopping.updateData();
});

Then(
  "{string} 看到看診號碼 {int} 可以停止追蹤，並說明停止後無法恢復",
  async ({ world }, _name: string, patient: number) => {
    await expect(world.button(patient, "停止追蹤")).toBeVisible();
    await expect(world.button(patient, "停止追蹤")).toBeEnabled();
    await expect(
      world.card(patient).getByText("看完診或不需要時按，停止後無法恢復。", { exact: true }),
    ).toBeVisible();
    expect((await world.listed(patient)).state).toBe("active");
  },
);

Then("{string} 被詢問是否確定停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  const asked = async () => {
    await expect(
      world.card(patient).getByText("停止後無法恢復，要再追蹤得重新設定一筆。", { exact: true }),
    ).toBeVisible();
    await expect(world.button(patient, "確定停止")).toBeVisible();
    await expect(world.button(patient, "取消")).toBeVisible();
  };
  await asked();
  await world.page.waitForTimeout(OBSERVE_MS);
  await asked();
  expect((await world.listed(patient)).state).toBe("active");
  expect(world.stopsSent).toBe(0);
});

Then("{string} 看到看診號碼 {int} 仍在追蹤中", async ({ world, stopping }, _name: string, patient: number) => {
  const running = async () => {
    await expect(stopping.state(patient)).toHaveText("追蹤中");
    await expect(world.button(patient, "停止追蹤")).toBeEnabled();
    await expect(world.button(patient, "確定停止")).toHaveCount(0);
  };
  await running();
  await world.page.waitForTimeout(OBSERVE_MS);
  await running();
  expect((await world.listed(patient)).state).toBe("active");
  expect(world.stopsSent).toBe(0);
});

Then("{string} 看到看診號碼 {int} 的停止正在處理", async ({ world, stopping }, _name: string, patient: number) => {
  await expect(stopping.state(patient)).toHaveText("停止中");
  await expect(world.card(patient).getByText(PENDING, { exact: true })).toBeVisible();
  await expect(world.page.getByText(STOPPED)).toHaveCount(0);
});

Then("{string} 不能再次停止看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await expect(world.button(patient, "停止中")).toBeDisabled();
  await expect(world.button(patient, "確定停止")).toHaveCount(0);
  await world.page.waitForTimeout(OBSERVE_MS);
  expect(world.stopsSent).toBe(1);
});

Then("{string} 看到看診號碼 {int} 停止中", async ({ world, stopping }, _name: string, patient: number) => {
  const card = world.section("進行中").locator(world.card(patient));
  const waiting = async () => {
    await expect(stopping.state(patient)).toHaveText("停止中");
    await expect(card.getByText(STOPPED, { exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: /停止追蹤|確定停止/ })).toHaveCount(0);
  };
  await waiting();
  await world.page.waitForTimeout(OBSERVE_STOPPING_MS);
  await waiting();
  expect((await world.listed(patient)).state).toBe("stopping");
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

Then("{string} 在頁面上方看到停止的結果 {string}", async ({ page, world }, _name: string, note: string) => {
  const outcomes = page.locator(".outcomes");
  await expect(outcomes.getByRole("status")).toHaveText(note);
  await expect(outcomes.getByRole("alert")).toHaveCount(0);
  expect(world.stopsSent).toBe(1);
});

Then("{string} 看到看診號碼 {int} 的停止沒有完成", async ({ world, stopping }, _name: string, patient: number) => {
  await expect(stopping.alert(patient)).toHaveCount(1);
  await expect(stopping.alert(patient)).not.toBeEmpty();
  await expect(stopping.state(patient)).toHaveText("追蹤中");
  await expect(world.page.getByText(PENDING)).toHaveCount(0);
  await expect(world.page.getByText(STOPPED)).toHaveCount(0);
  expect((await world.listed(patient)).state).toBe("active");
});

Then("{string} 看到找不到看診號碼 {int} 的追蹤", async ({ world }, _name: string, patient: number) => {
  await expect(world.page.getByRole("alert").filter({ hasText: "找不到這筆追蹤" })).toBeVisible();
  await expect(world.card(patient)).toHaveCount(0);
  expect(await world.findListed(patient)).toBeUndefined();
});
