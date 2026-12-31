import { Given, When } from "../../support/fixtures";

Given("系統正在送出看診號碼 {int} 的進度通知", async ({ stopping }, patient: number) => {
  await stopping.startSending(patient);
});

When("LINE 收下正在送出的進度通知", async ({ stopping }) => {
  await stopping.releaseLine();
});
