export const FIRST_VISIT_TEXT: string;
export const SIGNED_OUT_TEXT: string;
export const PLAIN_NOTICES: readonly string[];
export function rememberSignIn(state: "signed-in" | "signed-out", storage?: Pick<Storage, "setItem">): void;
export function signInNotice(storage?: Pick<Storage, "getItem">): string;
