import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import { Given, Then, When } from "../../support/fixtures";
import type { VisitRow } from "../../support/visit-list";

/** 一行的高度 and 間距 in `dsl.md` */
const ONE_LINE_HEADING_PX = 40;
const ONE_LINE_BUTTON_PX = 60;
const HINT_GAP_PX = 12;
const HOSPITAL_LINKS: Record<string, string> = {
  臺大總院: "https://registration.ntuh.gov.tw/WebReg/WebReg/ClinicCurrentLightNo?vHospCode=T0",
};

Given("有下列追蹤：", async ({ visitList }, table: DataTable) => {
  await visitList.startWith(table.hashes() as unknown as VisitRow[]);
});

Given(
  "有一筆已結束的追蹤，看診號碼是 {int}，原因是 {string}",
  async ({ visitList }, patient: number, reason: string) => {
    await visitList.startWith([{ 看診號碼: String(patient), 狀態: "已結束", 通知對象: "媽媽" }], reason);
  },
);

Given("看診號碼 {int} 的科別代碼是清單上沒有的 {string}", async ({ visitList }, patient: number, code: string) => {
  await visitList.setDepartment(patient, code);
});

Given(
  "系統在 {string} 讀到看診號碼 {int} 的已叫最大號是 {int}",
  async ({ visitList }, time: string, patient: number, highest: number) => {
    await visitList.setRead(patient, highest, time);
  },
);

Given(
  "系統最近一次讀不到看診號碼 {int} 的已叫最大號，原因是 {string}",
  async ({ visitList }, patient: number, reason: string) => {
    await visitList.failRead(patient, reason);
  },
);

Given(
  "看診號碼 {int} 發出的進度通知，LINE 收下 {int} 則，{int} 則沒有回覆",
  async ({ visitList }, patient: number, accepted: number, unanswered: number) => {
    await visitList.sendMessages(patient, accepted, unanswered);
  },
);

Given("瀏覽器的時區是 {string}", async ({ page }, zone: string) => {
  const browser = await page.context().newCDPSession(page);
  await browser.send("Emulation.setTimezoneOverride", { timezoneId: zone });
  const hour = new Intl.DateTimeFormat("en", { timeZone: zone, hour: "numeric", hourCycle: "h23" });
  expect(await page.evaluate(() => new Date(0).getHours())).toBe(Number(hour.format(new Date(0))));
});

Given("{string} 已展開 {string}", async ({ world, visitList }, _organizer: string, section: string) => {
  await world.press(visitList.toggle(section, "展開"));
  await expect(visitList.toggle(section, "收合")).toBeVisible();
});

Given("{string} 已收合 {string}", async ({ world, visitList }, _organizer: string, section: string) => {
  await world.press(visitList.toggle(section, "收合"));
  await expect(visitList.toggle(section, "展開")).toBeVisible();
});

Given("服務暫時讀不到追蹤清單", async ({ visitList }) => {
  await visitList.reads.fail();
});

Given("{string} 更新資料失敗過一次，服務已恢復", async ({ visitList }, _organizer: string) => {
  await visitList.reads.fail();
  await visitList.refresh();
  await expect(visitList.warning()).toBeVisible();
  await visitList.reads.restore();
});

When("{string} 展開 {string}", async ({ world, visitList }, _organizer: string, section: string) => {
  await world.press(visitList.toggle(section, "展開"));
});

When("{string} 收合 {string}", async ({ world, visitList }, _organizer: string, section: string) => {
  await world.press(visitList.toggle(section, "收合"));
});

Then("頁面把追蹤分成下列區塊：", async ({ visitList }, table: DataTable) => {
  for (const row of table.hashes()) {
    const heading = visitList.section(row["區塊"]).getByRole("heading", { level: 2 });
    await expect(heading).toHaveText(`${row["區塊"]} ${row["筆數"]}`);
    await expect.poll(() => visitList.numbersIn(row["區塊"])).toBe(row["看診號碼"]);
  }
});

Then("{string} 看到沒有已儲存草稿，也沒有進行中的追蹤", async ({ world, visitList }, _organizer: string) => {
  await world.press(visitList.toggle("已儲存草稿", "展開"));
  await expect(visitList.section("已儲存草稿").getByText("尚無已儲存草稿", { exact: true })).toBeVisible();
  await expect(visitList.section("進行中").getByText("目前沒有進行中的叫號追蹤", { exact: true })).toBeVisible();
  await expect(world.page.locator("article")).toHaveCount(0);
});

Then("頁面沒有已結束的區塊", async ({ visitList }) => {
  await expect(visitList.section("進行中")).toBeVisible();
  await expect(visitList.section("已結束")).toHaveCount(0);
});

Then("{string} 是展開的，標題寫著 {int} 筆", async ({ visitList }, section: string, count: number) => {
  await visitList.expectToggled(section, true, count);
});

Then("{string} 是收合的，標題寫著 {int} 筆", async ({ visitList }, section: string, count: number) => {
  await visitList.expectToggled(section, false, count);
});

Then("看診號碼 {int} 的卡片列出：", async ({ visitList }, patient: number, table: DataTable) => {
  await expect(visitList.card(patient)).toBeVisible();
  for (const row of table.hashes()) {
    const item = visitList.cardItem(patient, row["項目"]);
    await expect(item).toHaveCount(1);
    // With recipients the item is a list of names; without, it is one sentence.
    if (row["項目"] === "通知對象" && (await item.locator("li").count()) > 0) {
      await expect(item.locator("li span")).toHaveText(row["內容"].split("、"));
    }
    else await expect(item).toHaveText(row["內容"]);
  }
});

Then("不論看診號碼 {int} 的卡片標題多寬，都把 {string} 寫在同一行", async ({ visitList }, patient: number, text: string) => {
  await expect(visitList.card(patient)).toBeVisible();
  const { wrapped, lines } = await visitList.linesByHeadingWidth(patient, text);
  expect(wrapped).toBe(true);
  expect([...new Set(lines)]).toEqual([1]);
});

Then(
  "看診號碼 {int} 的卡片有連到 {string} 官方網頁的連結，會開在新分頁",
  async ({ visitList }, patient: number, hospital: string) => {
    const link = visitList.card(patient).getByRole("link");
    await expect(link).toHaveCount(1);
    await expect(link).toHaveText("開啟院方官方來源（新分頁）");
    await expect(link).toHaveAttribute("href", HOSPITAL_LINKS[hospital]);
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", /noreferrer/);
  },
);

Then("看診號碼 {int} 的卡片剛好有按鈕 {string}", async ({ visitList }, patient: number, names: string) => {
  const buttons = visitList.card(patient).getByRole("button");
  await expect(buttons).toHaveText(names.split("、"));
  for (const button of await buttons.all()) await expect(button).toBeEnabled();
});

Then("看診號碼 {int} 的卡片沒有任何按鈕", async ({ visitList }, patient: number) => {
  await expect(visitList.card(patient)).toBeVisible();
  await expect(visitList.card(patient).getByRole("button")).toHaveCount(0);
});

Then(
  "看診號碼 {int} 的卡片只說明 {string}，沒有狀態標示與按鈕",
  async ({ visitList }, patient: number, reason: string) => {
    const card = visitList.section("已結束").locator(visitList.card(patient));
    await expect(card.getByRole("status")).toHaveText(reason);
    await expect(card.getByRole("alert")).toHaveCount(0);
    await expect(card.locator(".state, .gate-note")).toHaveCount(0);
    await expect(card.getByRole("button")).toHaveCount(0);
  },
);

Then("{string} 看到更新沒有完成，服務不可用", async ({ visitList }, _organizer: string) => {
  await expect(visitList.serviceStatus()).toHaveText("服務不可用");
  await expect(visitList.warning()).toHaveCount(1);
  await expect(visitList.warning()).not.toBeEmpty();
});

Then("{string} 看到服務正常，沒有更新失敗的說明", async ({ world, visitList }, _organizer: string) => {
  await expect(visitList.serviceStatus()).toHaveText("服務正常");
  await expect(visitList.warning()).toHaveCount(0);
  await world.expectNotReloaded();
});

Then("看診號碼 {int} 的卡片仍在 {string}", async ({ world, visitList }, patient: number, section: string) => {
  await expect(visitList.section(section).locator(visitList.card(patient))).toBeVisible();
  await world.expectNotReloaded();
});

Then("表單的 {string} 仍是 {string}", async ({ draftForm }, label: string, text: string) => {
  expect(await draftForm.value(label)).toBe(text);
  expect(draftForm.saves.sent).toHaveLength(0);
});

Then("頁面不會左右捲動，每個按鈕、連結與欄位都完整留在畫面內", async ({ visitList }) => {
  await expect(visitList.section("已儲存草稿").locator("article").first()).toBeVisible();
  expect(await visitList.overflow()).toEqual({ scroll: 0, clipped: [] });
});

Then("頁面下方說明本服務非醫院官方服務，以院方網頁與診間現場資訊為準", async ({ page }) => {
  const footer = page.locator("footer");
  await expect(footer).toBeVisible();
  await expect(footer).toContainText("本服務非醫院官方服務");
  await expect(footer).toContainText("院方網頁與診間現場資訊為準");
});

Then("{string} 的標題只有一行", async ({ page }, name: string) => {
  const box = await page.getByRole("heading", { level: 2, name, exact: true }).boundingBox();
  expect(box?.height).toBeLessThanOrEqual(ONE_LINE_HEADING_PX);
});

Then("看診號碼 {int} 的停止追蹤只有一行，說明緊接在下方", async ({ visitList }, patient: number) => {
  const card = visitList.card(patient);
  const button = await card.getByRole("button", { name: "停止追蹤", exact: true }).boundingBox();
  const hint = await card.getByText("看完診或不需要時按，停止後無法恢復。", { exact: true }).boundingBox();
  if (!button || !hint) throw new Error("the button or its hint is not on the page");
  expect(button.height).toBeLessThanOrEqual(ONE_LINE_BUTTON_PX);
  const gap = hint.y - (button.y + button.height);
  expect(gap).toBeGreaterThanOrEqual(0);
  expect(gap).toBeLessThanOrEqual(HINT_GAP_PX);
});

Then("看診號碼 {int} 的卡片在通知對象上方沒有多出分隔線與空白", async ({ visitList }, patient: number) => {
  const people = visitList.cardItem(patient, "通知對象").locator("> div");
  await expect(people).toHaveCSS("border-top-width", "0px");
  await expect(people).toHaveCSS("padding-top", "0px");
});

Given("服務還沒回覆頁面要讀的資料", async ({ visitList }) => {
  await visitList.reads.hold();
  expect(visitList.reads.sent).toHaveLength(0);
});

When("{string} 打開頁面，不等資料讀完", async ({ page }, _organizer: string) => {
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator("#service-status")).toBeVisible();
});

Then("{string} 看到連線檢查中，還沒有任何內容", async ({ page, world }, _organizer: string) => {
  await expect(page.locator("#service-status")).toHaveText("連線檢查中");
  await expect(world.recipientList()).toHaveCount(0);
  await expect(page.getByRole("article")).toHaveCount(0);
});

Then("看診號碼 {int} 的卡片只有修正草稿可以按，檢查並開始不能按", async ({ visitList }, patient: number) => {
  const card = visitList.card(patient);
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { name: "修正草稿", exact: true })).toBeEnabled();
  await expect(card.getByRole("button", { name: "檢查並開始", exact: true })).toBeDisabled();
  await expect(card.getByRole("button")).toHaveCount(2);
});
