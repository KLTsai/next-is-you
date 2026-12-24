export const FIRST_VISIT_TEXT: string;
export const SIGNED_OUT_TEXT: string;
export const PLAIN_NOTICES: readonly string[];
export function rememberSignIn(state: "signed-in" | "signed-out"): void;
export function signInNotice(): string;
