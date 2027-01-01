import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import type { DraftRow } from "../../support/draft-form";
import { Given, Then, When } from "../../support/fixtures";

/** 觀察時間 in `dsl.md`. */
const OBSERVE_MS = 500;
const SAVING = "正在儲存草稿…";
const PAST_DATE = "看診日期已過，請選擇今天或之後的日期。";
const NOT_SAVED_YET = "目前設定尚未儲存。請先儲存或取消修正，再開啟其他追蹤。";

const rowsOf = (table: DataTable) => table.hashes() as unknown as DraftRow[];

Given(
  "{string} 已在表單填好看診號碼 {int} 的新草稿，還沒儲存",
  async ({ draftForm }, _organizer: string, patient: number) => {
    await draftForm.fillNewDraft(patient);
  },
);

Given(
  "{string} 已把表單的 {string} 改成 {string}",
  async ({ draftForm }, _organizer: string, label: string, text: string) => {
    await draftForm.ensureChanged(label, text);
  },
);

Given("{string} 已改好表單的下列欄位：", async ({ draftForm }, _organizer: string, table: DataTable) => {
  for (const row of table.hashes()) await draftForm.ensureChanged(row["欄位"], row["內容"]);
});

Given("頁面列出下列已儲存草稿：", async ({ draftForm }, table: DataTable) => {
  await draftForm.listDrafts(rowsOf(table));
});

Given(
  "{string} 已開啟看診號碼 {int} 的修正",
  async ({ draftForm }, _organizer: string, patient: number) => {
    await draftForm.openCorrection(patient);
  },
);

Given(
  "{string} 開始看診號碼 {int} 的追蹤失敗過一次",
  async ({ draftForm }, _organizer: string, patient: number) => {
    await draftForm.failToStart(patient);
  },
);

Given("看診號碼 {int} 的追蹤已在另一個分頁停止", async ({ draftForm }, patient: number) => {
  await draftForm.stopElsewhere(patient);
});

Given("服務還沒回覆儲存的結果", async ({ draftForm }) => {
  await draftForm.saves.hold();
  expect(draftForm.saves.sent).toHaveLength(0);
});

Given("服務儲存時會回覆內部錯誤", async ({ draftForm }) => {
  await draftForm.saves.fail();
});

Given("儲存的要求會連不到服務", async ({ draftForm }) => {
  await draftForm.saves.cut();
});

Given("{string} 儲存草稿失敗過一次，服務已恢復", async ({ draftForm }, _organizer: string) => {
  await draftForm.failOnce();
});

Given("服務開啟修正時會回覆內部錯誤", async ({ draftForm }) => {
  await draftForm.corrections.fail();
});

When("{string} 儲存草稿", async ({ draftForm }, _organizer: string) => {
  await draftForm.save();
});

When(
  "{string} 把表單的 {string} 改成 {string}",
  async ({ draftForm }, _organizer: string, label: string, text: string) => {
    await draftForm.change(label, text);
  },
);

When("{string} 清除未儲存草稿", async ({ world, draftForm }, _organizer: string) => {
  await world.press(draftForm.button("清除未儲存草稿"));
});

When("{string} 取消修正", async ({ world, draftForm }, _organizer: string) => {
  await world.press(draftForm.button("取消修正"));
});

When(
  "{string} 按下看診號碼 {int} 的修正草稿",
  async ({ draftForm }, _organizer: string, patient: number) => {
    await draftForm.pressCorrection(patient);
  },
);

When("{string} 按下重新登入", async ({ world }, _organizer: string) => {
  await world.press(world.page.getByRole("link", { name: "重新登入", exact: true }));
});

When("{string} 用鍵盤依序移過 {string}", async ({ draftForm }, _organizer: string, label: string) => {
  await draftForm.tabThrough(label);
});

Then("{string} 看到草稿已建立，還不會開始追蹤", async ({ draftForm, recipients }, _organizer: string) => {
  await draftForm.expectInView("草稿已建立。建立草稿不會開始追蹤或傳送通知。");
  await expect(recipients.alerts()).toHaveCount(0);
  await expect(recipients.page.getByText(SAVING)).toHaveCount(0);
  expect(draftForm.saves.sent.at(-1)?.method()).toBe("POST");
  expect(await draftForm.savedDrafts()).toHaveLength(1);
});

Then("{string} 看到草稿修改已儲存，還要檢查並開始", async ({ draftForm, recipients }, _organizer: string) => {
  await draftForm.expectInView("草稿修改已儲存。請在已儲存草稿按「檢查並開始」。");
  await expect(recipients.alerts()).toHaveCount(0);
  await expect(recipients.page.getByText(SAVING)).toHaveCount(0);
  await expect(draftForm.button("建立草稿")).toBeVisible();
});

Then("已儲存草稿剛好列出：", async ({ draftForm }, table: DataTable) => {
  await draftForm.expectDrafts(rowsOf(table));
});

Then(
  "表單的 {string} 只留下前 6 位數 {string}",
  async ({ draftForm }, label: string, text: string) => {
    await expect(draftForm.field(label)).toHaveValue(text);
    expect(draftForm.saves.sent).toHaveLength(0);
  },
);

Then("表單已清空，可以填新的草稿", async ({ draftForm }) => {
  await draftForm.expectEmpty();
  await expect(draftForm.button("建立草稿")).toBeEnabled();
});

Then("畫面停在儲存前的位置", async ({ world, draftForm }) => {
  await expect(draftForm.button("建立草稿")).toBeEnabled();
  await draftForm.expectInView("草稿已建立。建立草稿不會開始追蹤或傳送通知。");
  await world.page.waitForTimeout(OBSERVE_MS);
  await draftForm.expectStayedInPlace();
});

Then("{string} 看到正在儲存草稿", async ({ world, draftForm }, _organizer: string) => {
  await expect(draftForm.saveButton()).toHaveText("儲存中…");
  await expect(world.page.getByText(SAVING)).toBeVisible();
  expect(await draftForm.savedDrafts()).toEqual([]);
});

Then("{string} 不能再儲存一次", async ({ world, draftForm }, _organizer: string) => {
  await expect(draftForm.saveButton()).toBeDisabled();
  await world.page.waitForTimeout(OBSERVE_MS);
  expect(draftForm.saves.sent).toHaveLength(1);
});

Then("草稿沒有送出，畫面停在還要填的 {string}", async ({ world, draftForm }, label: string) => {
  await expect(draftForm.field(label)).toBeFocused();
  await world.page.waitForTimeout(OBSERVE_MS);
  expect(draftForm.saves.sent).toHaveLength(0);
});

Then(
  "草稿沒有送出，{string} 看到要選擇至少一位通知對象",
  async ({ draftForm }, _organizer: string) => {
    await draftForm.expectInView("請輸入完整診次資料並選擇至少一位通知對象。");
    expect(draftForm.saves.sent).toHaveLength(0);
  },
);

Then("草稿沒有送出，{string} 標示日期已過", async ({ draftForm }, label: string) => {
  await expect(draftForm.field(label)).toHaveAccessibleDescription(PAST_DATE);
  await expect(draftForm.form().getByText(PAST_DATE)).toHaveCount(1);
  await expect(draftForm.form().getByRole("alert")).toHaveText(PAST_DATE);
  expect(draftForm.saves.sent).toHaveLength(0);
});

Then("{string} 看到看診日期已過的說明，只說一次", async ({ draftForm }, _organizer: string) => {
  await expect(draftForm.form().getByText(PAST_DATE)).toBeVisible();
  await expect(draftForm.form().getByText(PAST_DATE)).toHaveCount(1);
  expect(draftForm.saves.sent).toHaveLength(0);
});

Then("表單的通知對象剛好可以選 {string}", async ({ draftForm, recipients }, name: string) => {
  await expect(draftForm.form().locator(".recipient-choice")).toHaveText([name]);
  expect(await recipients.savedIds()).toEqual([recipients.id(name)]);
});

Then("表單說明目前沒有可以選的通知對象", async ({ draftForm }) => {
  await expect(draftForm.form().getByText("目前沒有已同意且可用的通知對象。")).toBeVisible();
  await expect(draftForm.people()).toHaveCount(0);
});

Then("{string} 看到儲存沒有完成的警示", async ({ draftForm, recipients }, _organizer: string) => {
  await expect(recipients.alerts()).toHaveCount(1);
  await expect(recipients.alerts()).not.toBeEmpty();
  await expect(recipients.page.getByText(SAVING)).toHaveCount(0);
  await expect(recipients.page.getByText(/^草稿(已建立|修改已儲存)/)).toHaveCount(0);
  await expect(draftForm.saveButton()).toBeEnabled();
});

Then("上一次儲存失敗的警示已經消失", async ({ world, draftForm }) => {
  expect(draftForm.failure).not.toBe("");
  await expect(world.page.getByText(draftForm.failure)).toHaveCount(0);
});

Then("表單的內容是：", async ({ world, draftForm }, table: DataTable) => {
  const [row] = rowsOf(table);
  await expect.poll(() => draftForm.contents()).toEqual(row);
  await expect(draftForm.saveButton()).toBeEnabled();
  await world.page.waitForTimeout(OBSERVE_MS);
  expect(await draftForm.contents()).toEqual(row);
});

Then("停在 {string} 的每一站都只有一個外框", async ({ draftForm }, label: string) => {
  const stops = label === "看診日期" ? 4 : 1;
  const stop = { onField: true, outline: draftForm.ring, fontSize: "16px" };
  expect(draftForm.stops).toEqual(Array(stops).fill(stop));
  const mark = draftForm.calendarMark;
  if (mark) {
    expect(mark.ring).toBe(0);
    expect(mark.highlight).toBeGreaterThan(50);
  }
});

Then("{string} 看到正在修正草稿，變更還沒有儲存", async ({ draftForm }, _organizer: string) => {
  await expect(draftForm.heading("修正草稿")).toBeInViewport();
  await expect(
    draftForm.section("修正草稿").getByRole("status").getByText("畫面上的變更尚未儲存"),
  ).toBeVisible();
  await expect(draftForm.button("取消修正")).toBeVisible();
  expect(draftForm.saves.sent).toHaveLength(0);
});

Then("{string} 看到開啟修正沒有完成的警示", async ({ draftForm, recipients }, _organizer: string) => {
  await expect(recipients.alerts()).toHaveCount(1);
  await expect(recipients.alerts()).not.toBeEmpty();
  await expect(draftForm.heading("建立叫號追蹤")).toBeVisible();
  await expect(draftForm.heading("修正草稿")).toHaveCount(0);
});

Then(
  "{string} 看到目前設定尚未儲存，表單的 {string} 仍是 {string}",
  async ({ world, draftForm }, _organizer: string, label: string, text: string) => {
    await draftForm.expectInView(NOT_SAVED_YET);
    expect(await draftForm.value(label)).toBe(text);
    await world.expectNotReloaded();
    expect(draftForm.corrections.sent.length).toBeLessThanOrEqual(1);
  },
);

Then("看診號碼 {int} 的草稿沒有開始失敗的說明", async ({ draftForm }, patient: number) => {
  await expect(draftForm.card(patient)).toBeVisible();
  await expect(draftForm.card(patient).getByRole("alert")).toHaveCount(0);
});

Then(
  "看診號碼 {int} 的追蹤在 {string}，沒有修正草稿可以按",
  async ({ draftForm }, patient: number, section: string) => {
    const card = draftForm.section(section).getByRole("article");
    await expect(card).toHaveCount(1);
    await expect(card).toContainText(String(patient));
    await expect(card.getByRole("button", { name: /修正/ })).toHaveCount(0);
  },
);
