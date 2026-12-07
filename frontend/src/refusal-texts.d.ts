export interface RefusalFacts {
  hospitalName?: string;
  scheduleEnd?: string | null;
  releaseTime?: string | null;
  visitDate?: string | null;
}

export interface RefusalText {
  text: string | ((facts?: RefusalFacts) => string);
  action: string;
}

export const REFUSAL_TEXTS: Readonly<Record<string, RefusalText>>;

export const SOURCE_READ_TEXTS: Readonly<Record<string, string>>;

export const END_REASON_TEXTS: Readonly<Record<string, string>>;

export function visitErrorMessage(code: string, facts?: RefusalFacts): string;

export function startRefusalMessage(input: { code: string } & RefusalFacts): string;
