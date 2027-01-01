import { Given, When } from "../../support/fixtures";

Given("{string} 已登入叫號追蹤頁面", async ({ world }, _name: string) => {
  await world.signIn();
});

Given("服務負責人 {string} 已登入叫號追蹤頁面", async ({ world, putBack }, _captain: string) => {
  await putBack.makeCaptain();
  await world.signIn();
  await putBack.expectSignedInAsCaptain(true);
});

Given("服務負責人是另一位設定者 {string}", async ({ putBack }, name: string) => {
  await putBack.makeCaptain(name);
  await putBack.expectSignedInAsCaptain(false);
});

When("{string} 重新整理頁面", async ({ world }, _name: string) => {
  await world.reload();
});
