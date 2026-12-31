import { Given, When } from "../../support/fixtures";

Given("{string} 已登入叫號追蹤頁面", async ({ world }, _name: string) => {
  await world.signIn();
});

When("{string} 重新整理頁面", async ({ world }, _name: string) => {
  await world.reload();
});
