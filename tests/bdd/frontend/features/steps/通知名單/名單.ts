import { expect } from "@playwright/test";
import type { DataTable } from "playwright-bdd";

import { Given, Then } from "../../support/fixtures";

Given("通知名單上有下列家人：", async ({ recipients }, table: DataTable) => {
  await recipients.startWith(table.hashes().map((row) => row["稱呼"]));
});

Given("設定者 {string} 自己的紀錄在通知名單上", async ({ recipients }, _organizer: string) => {
  await recipients.addOwnRecord();
});

Then("通知名單剛好列出下列通知對象，每一位都可以移除：", async ({ recipients }, table: DataTable) => {
  const names = table.hashes().map((row) => row["畫面上的名稱"]);
  await expect(recipients.items()).toHaveCount(names.length);
  for (const name of names) {
    await expect(recipients.item(name)).toHaveCount(1);
    await expect(recipients.removeButton(name)).toBeVisible();
    await expect(recipients.removeButton(name)).toBeEnabled();
    await expect(recipients.removeButton(name)).toHaveText("移除");
  }
  const expected = names.map((name) => recipients.id(name)).sort();
  await expect.poll(() => recipients.savedIds()).toEqual(expected);
});
