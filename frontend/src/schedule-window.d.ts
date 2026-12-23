import type { ClinicRoster } from "./organizer-api.js";

export function scheduleReadLabel(readAt: string | undefined, today: string): string;

export function unpublishedDayNotice(input: {
  hospitalName: string;
  scheduleEnd: string;
  releaseTime: string | null | undefined;
  visitDate: string;
}): string;

export function rosterClinicError(
  roster: ClinicRoster | null,
  clinic: string,
  isToday: boolean,
): string;

export function currentNumberOnlyNotice(): string;

export function degradeNotice(reason: string): string;

export const TO_BE_CHOSEN_HINT: string;
