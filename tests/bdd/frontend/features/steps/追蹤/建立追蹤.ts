import { expect } from "@playwright/test";

import { Given, Then } from "../../support/fixtures";

Given("看診號碼 {int} 正在追蹤中", async ({ world }, patient: number) => {
  await world.seedRunningVisit(patient);
});

Given(
  "{string} 已被移除，頁面已更新，看診號碼 {int} 的草稿沒有通知對象",
  async ({ recipients, visitList, world }, name: string, patient: number) => {
    await recipients.removeFromAnotherTab(name);
    await visitList.refresh();
    const card = world.page.getByRole("article").filter({
      has: world.page.locator(`dt:text-is("看診號碼") + dd:text-is("${patient}")`),
    });
    await expect(card).toContainText("還沒有通知對象，請按修正草稿選擇要通知的家人。");
  },
);

Then(
  "{string} 看到已經有相同的追蹤，可以前往看診號碼 {int} 那一筆",
  async ({ recipients }, _organizer: string, patient: number) => {
    const alert = recipients.alerts();
    await expect(alert).toContainText("已經有一筆同一天、同診次、同門診、同看診號碼的叫號追蹤。");
    const { visits } = await recipients.read<{ visits: { id: string; patient_number: number }[] }>(
      "/api/organizer/visits",
    );
    const same = visits.filter((visit) => visit.patient_number === patient);
    expect(same).toHaveLength(1);
    const link = alert.getByRole("link", { name: "前往那一筆叫號追蹤" });
    await expect(link).toHaveAttribute("href", `#visit-${same[0].id}`);
    await expect(recipients.page.getByText("草稿已建立")).toHaveCount(0);
  },
);
