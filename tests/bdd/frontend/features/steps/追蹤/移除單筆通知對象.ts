import { expect } from "@playwright/test";

import { Given, Then, When } from "../../support/fixtures";
import type { RecipientList } from "../../support/recipient-list";

const NOTE = "至少保留一位收得到 LINE 通知的通知對象，才能繼續追蹤。";

interface ListedRecipients {
  id: string;
  patient_number: number;
  state: string;
  recipients: { id: string; actions?: string[] }[];
}

async function listedVisit(recipients: RecipientList, patient: number): Promise<ListedRecipients> {
  const { visits } = await recipients.read<{ visits: ListedRecipients[] }>("/api/organizer/visits");
  const [found] = visits.filter((visit) => visit.patient_number === patient);
  if (!found) throw new Error(`visit ${patient} is not listed`);
  return found;
}

Given("看診號碼 {int} 已在另一個分頁變成停止中，頁面還沒更新", async ({ visitList }, patient: number) => {
  await visitList.stopElsewhereUnseen(patient);
});

When(
  "{string} 從看診號碼 {int} 的卡片移除 {string}",
  async ({ world }, _organizer: string, patient: number, name: string) => {
    await world.press(world.card(patient).getByRole("button", { name: `移除通知對象 ${name}`, exact: true }));
  },
);

Then(
  "看診號碼 {int} 的卡片上，可以移除的通知對象剛好是 {string}",
  async ({ world, recipients }, patient: number, names: string) => {
    const expected = names === "無" ? [] : names.split("、");
    const card = world.card(patient);
    const buttons = card.getByRole("button", { name: /^移除通知對象 / });
    await expect(buttons).toHaveCount(expected.length);
    await expect
      .poll(async () =>
        (await Promise.all((await buttons.all()).map((button) => button.getAttribute("aria-label"))))
          .map((label) => label?.replace("移除通知對象 ", ""))
          .sort(),
      )
      .toEqual([...expected].sort());
    for (const button of await buttons.all()) await expect(button).toBeEnabled();
    const visit = await listedVisit(recipients, patient);
    const removable = visit.recipients.filter((person) => person.actions?.includes("remove"));
    expect(removable.map((person) => person.id).sort()).toEqual(expected.map((name) => recipients.id(name)).sort());
    // The note is for a running card with someone who stays.
    if (visit.state !== "active" || removable.length === visit.recipients.length) {
      await expect(card.getByText(NOTE)).toHaveCount(0);
    }
  },
);

Then("看診號碼 {int} 的卡片說明至少保留一位收得到 LINE 通知的人", async ({ world, recipients }, patient: number) => {
  await expect(world.card(patient).getByText(NOTE, { exact: true })).toHaveCount(1);
  await expect(world.card(patient).getByText(NOTE, { exact: true })).toBeVisible();
  expect((await listedVisit(recipients, patient)).state).toBe("active");
});

Then("{string} 看到不能從追蹤移除，說明是 {string}", async ({ recipients, world }, _organizer: string, explanation: string) => {
  await expect(recipients.alerts()).toHaveText(explanation);
  await expect(recipients.page.getByText("已移除通知對象。")).toHaveCount(0);
  // The request was refused, so everyone it told is still on the visit.
  const { visits } = await recipients.read<{ visits: ListedRecipients[] }>("/api/organizer/visits");
  const saved = visits.map((visit) => [visit.id, visit.recipients.map((person) => person.id).sort()]);
  expect(saved).toEqual([...world.storedRecipientIds].map(([id, people]) => [id, [...people].sort()]));
});
