import type { ClinicRoster } from "./organizer-api.js";

export const NO_CLINIC_LISTED: string;

export type ClinicChoice =
  | "manual" | "past" | "loading" | "pick" | "unreachable" | "keep" | "no_clinic" | "to_be_chosen";

export function clinicChoice(input: {
  fullSchedule: boolean;
  hospital: string;
  department: string;
  date: string;
  today: string;
  roster: ClinicRoster | null;
  saved: { hospital: string; date: string; department_code: string; clinic_code: string | null } | undefined;
}): ClinicChoice;

export function setupFormErrors(input: {
  date: string;
  clinic: string;
  today: string;
  choice: ClinicChoice;
  roster: ClinicRoster | null;
}): Record<string, string>;

export function clinicCodePreview(
  labels: readonly string[],
  value: string,
): { cls: string; html: string };

export const SETUP_FIELDS: readonly string[];

export function hasUnsavedChanges(input: {
  current: {
    hospital?: string;
    date?: string;
    patient_number?: string;
    department_code?: string;
    clinic_code?: string;
    session?: string;
    recipient_ids?: readonly string[];
  };
  saved: {
    hospital: string;
    date: string;
    department_code: string;
    clinic_code: string | null;
    session: string;
    recipients: readonly { id: string }[];
  } | undefined;
  firstHospital: string;
  firstDepartmentOf: (hospital: string) => string | undefined;
  initialPatientNumber: string | null | undefined;
}): boolean;
