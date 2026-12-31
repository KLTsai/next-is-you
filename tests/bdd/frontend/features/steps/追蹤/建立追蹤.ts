import { Given } from "../../support/fixtures";

Given("看診號碼 {int} 正在追蹤中", async ({ world }, patient: number) => {
  await world.seedRunningVisit(patient);
});
