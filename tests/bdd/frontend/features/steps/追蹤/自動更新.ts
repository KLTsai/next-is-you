import { expect } from "@playwright/test";

import { Given, Then, When } from "../../support/fixtures";

const VISITS = "/api/organizer/visits";
const OUT_OF_DATE = "畫面可能不是最新狀態，將自動重試。";

Given("頁面的時間停在 21:01，由測試往後推", async ({ pageTime }) => {
  await pageTime.pause();
});

Given("看診號碼 {int} 的停止已經完成，頁面還沒更新", async ({ visitList }, patient: number) => {
  await visitList.finishStop(patient);
});

Given("看診號碼 {int} 停止中，停止會在第 2 秒更新時完成", async ({ visitList }, patient: number) => {
  await visitList.startWith([{ 看診號碼: String(patient), 狀態: "停止中", 通知對象: "媽媽" }]);
  await visitList.finishStop(patient);
});

Given(
  "頁面過了 {int} 秒後，{string} 已停止看診號碼 {int} 的追蹤",
  async ({ pageTime }, seconds: number, _organizer: string, patient: number) => {
    await pageTime.pass(seconds);
    await pageTime.stop(patient);
  },
);

Given(
  "{string} 已停止看診號碼 {int} 的追蹤，{string} 更新後看到停止中",
  async ({ visitList }, _other: string, patient: number, _organizer: string) => {
    await visitList.stopElsewhere(patient);
  },
);

Given("頁面已經過了 {int} 秒", async ({ pageTime }, seconds: number) => {
  await pageTime.pass(seconds);
});

Given("LINE 通知已暫停發送", async ({ world }) => {
  await world.control("hold");
});

Given("{string} 已切到其他分頁", async ({ pageTime }, _organizer: string) => {
  await pageTime.hide(true);
});

Given("{string} 在背景分頁重新打開了頁面", async ({ pageTime }, _organizer: string) => {
  await pageTime.reopenHidden();
});

Given("第 2 秒的自動更新還沒有結果", async ({ pageTime }) => {
  await pageTime.holdNextRead();
});

Given("第 2 秒的自動更新失敗，服務已恢復", async ({ page, pageTime, visitList }) => {
  await visitList.reads.fail();
  await pageTime.pass(2);
  await expect(page.getByText(OUT_OF_DATE, { exact: true })).toBeVisible();
  await visitList.reads.restore();
});

Given("{string} 的登入已過期", async ({ page }, _organizer: string) => {
  await page.context().clearCookies();
});

Given(
  "正在 {string} 輸入 {string}，輸入位置在第 {int} 個字後面",
  async ({ pageTime }, label: string, text: string, caret: number) => {
    await pageTime.type(label, text, caret);
  },
);

Given(
  "{string} 正在 {string} 用注音輸入 {string}，還沒選字",
  async ({ pageTime }, _organizer: string, label: string, sounds: string) => {
    await pageTime.compose(label, sounds);
  },
);

Given(/^"([^"]*)" 已打開 "([^"]*)" 的(?:月曆|選單)$/, async ({ pageTime }, _organizer: string, label: string) => {
  await pageTime.openPicker(label);
});

Given("{string} 在 {string} 先打了 {string}", async ({ pageTime }, _organizer: string, label: string, text: string) => {
  await pageTime.typeFirstPart(label, text);
});

Given("{string} 已按下看診號碼 {int} 的停止追蹤，還沒確定", async ({ pageTime }, _organizer: string, patient: number) => {
  await pageTime.askToStop(patient);
});

Given(
  "{string} 的鍵盤停在 {string}，畫面已往下捲到看不到它",
  async ({ pageTime }, _organizer: string, label: string) => {
    await pageTime.scrollPast(label);
  },
);

When("頁面過了 {int} 秒", async ({ pageTime }, seconds: number) => {
  await pageTime.watch(() => pageTime.pass(seconds));
});

When("{string} 回到頁面", async ({ pageTime }, _organizer: string) => {
  await pageTime.comeBack();
});

When("{string} 選好字 {string}", async ({ pageTime }, _organizer: string, word: string) => {
  await pageTime.pickWord(word);
});

When("{string} 關上打開的月曆", async ({ pageTime }, _organizer: string) => {
  await pageTime.closePicker();
});

When("{string} 接著打完 {string}", async ({ pageTime }, _organizer: string, text: string) => {
  await pageTime.typeRest(text);
});

Then("頁面在第 {string} 秒自動更新，每次只讀取一次追蹤清單", async ({ pageTime }, seconds: string) => {
  const expected = seconds.split("、").map((second) => ({ path: VISITS, second: Number(second) }));
  expect(pageTime.requests).toEqual(expected);
});

Then("頁面沒有自動更新", async ({ pageTime }) => {
  expect(pageTime.requests).toEqual([]);
});

Then("頁面立刻更新，只讀取一次追蹤清單", async ({ pageTime }) => {
  expect(pageTime.requests).toEqual([{ path: VISITS, second: 0 }]);
});

Then("頁面沒有再讀取一次追蹤清單", async ({ pageTime }) => {
  expect(pageTime.requests).toEqual([]);
});

Then("看診號碼 {int} 的卡片已經在 {string}", async ({ world, visitList }, patient: number, section: string) => {
  await expect(visitList.section(section).locator(visitList.card(patient))).toBeVisible();
  await world.expectNotReloaded();
});

Then("{string} 看到畫面可能不是最新狀態，將自動重試", async ({ page }, _organizer: string) => {
  await expect(page.getByRole("status").getByText(OUT_OF_DATE, { exact: true })).toBeVisible();
});

Then("畫面可能不是最新狀態的說明已經消失", async ({ page }) => {
  await expect(page.getByText(OUT_OF_DATE)).toHaveCount(0);
});

Then("{string} 看到登入已過期，要重新登入", async ({ page }, _organizer: string) => {
  await expect(page.getByText("登入已過期，請重新登入。", { exact: true })).toBeVisible();
  await expect(page.locator("#visit-form")).toHaveCount(0);
  await expect(page.locator("article")).toHaveCount(0);
});

Then("{string} 看到 LINE 通知暫停發送", async ({ visitList }, _organizer: string) => {
  await expect(visitList.serviceStatus()).toHaveText("LINE 通知暫停發送");
  await expect(visitList.pausedSummary()).toBeVisible();
});

Then("{string} 仍是 {string}，輸入位置仍在第 {int} 個字後面", async ({ pageTime }, label: string, text: string, caret: number) => {
  await pageTime.expectTyped(label, text, caret);
});

Then("{string} 仍在選字，內容是 {string}", async ({ pageTime }, label: string, sounds: string) => {
  await pageTime.expectComposing(label, sounds);
});

Then("{string} 仍然打開著", async ({ pageTime }, label: string) => {
  await pageTime.expectPickerOpen(label);
});

Then("{string} 的內容和沒有更新時打出來的一樣", async ({ pageTime }, label: string) => {
  await pageTime.expectDateAsTyped(label);
});

Then("看診號碼 {int} 仍在詢問是否確定停止，鍵盤停在 {string}", async ({ visitList }, patient: number, name: string) => {
  const card = visitList.card(patient);
  await expect(card.getByRole("button", { name: "確定停止", exact: true })).toBeVisible();
  await expect(card.getByRole("button", { name, exact: true })).toBeFocused();
});

Then("畫面停在原本的位置，鍵盤仍停在 {string}", async ({ pageTime }, label: string) => {
  await pageTime.expectNotScrolled(label);
});
