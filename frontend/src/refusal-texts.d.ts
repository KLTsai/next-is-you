import type { OwnRecordProblem } from "./organizer-api.js";

export interface RefusalFacts {
  hospitalName?: string;
  scheduleEnd?: string | null;
  releaseTime?: string | null;
  visitDate?: string | null;
  // The detail of a `doctor_moved` attention reason and of the Start refusal
  // `clinic_combo_mismatch`, which also names the doctor.
  doctor?: string | null;
  room?: string | null;
  session?: string | null;
  // Who reason `line_may_not_have_delivered` names.
  recipient?: string | null;
}

export interface RefusalText {
  text: string | ((facts?: RefusalFacts) => string);
  action: string;
  // Only attention reasons have one.
  nextStep?: string;
  // A delivery problem: shown on a visit in any state, not only on a draft.
  delivery?: boolean;
  // Found by the visit-day reads: shown on a running visit's card.
  running?: boolean;
  // Said on the source-read line in place of that read's own text.
  sourceLine?: string;
}

export const REFUSAL_TEXTS: Readonly<Record<string, RefusalText>>;

// The roster reason when the request to our own service got no response.
export const SERVICE_UNREACHABLE: "service_unreachable";

export const FRONTEND_ONLY_CODES: readonly string[];

export const SESSION_NAMES: Readonly<Record<"morning" | "afternoon" | "evening", string>>;

export const SOURCE_READ_TEXTS: Readonly<Record<string, string>>;

export const END_REASON_TEXTS: Readonly<Record<string, string>>;

export const NOTICE_TEXTS: Readonly<
  Record<
    string,
    Readonly<
      Record<
        "header" | "summary" | "panel_row" | "active_card" | "draft_card",
        { text: string; note?: string }
      >
    >
  >
>;

export const OWN_RECORD_TEXTS: Readonly<
  Record<OwnRecordProblem, { text: string; nonCaptainText?: string }>
>;

export const PRE_LIVE_OUTCOME_TEXTS: Readonly<Record<string, string>>;

export function visitErrorMessage(code: string, facts?: RefusalFacts): string;

export function startRefusalMessage(input: { code: string } & RefusalFacts): string;
