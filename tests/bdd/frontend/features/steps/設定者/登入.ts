import { Given } from "../../support/fixtures";

Given("{string} 已登入叫號追蹤頁面", async ({ world }, _name: string) => {
  await world.signIn();
});
