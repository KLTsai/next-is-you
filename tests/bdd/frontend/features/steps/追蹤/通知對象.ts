import { expect } from "@playwright/test";

import { Given, Then } from "../../support/fixtures";

Given(
  "有一筆追蹤中追蹤，通知對象是 {string} 與 {string}",
  async ({ recipients }, first: string, second: string) => {
    await recipients.addRunningVisit([first, second]);
  },
);

Then("追蹤卡片的通知對象只有 {string}", async ({ recipients }, name: string) => {
  await expect(recipients.namesOnVisit()).toHaveText([name]);
  await expect.poll(() => recipients.savedVisitRecipientIds()).toEqual([[recipients.id(name)]]);
});
