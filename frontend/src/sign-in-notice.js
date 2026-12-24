// What the login screen says to someone who is not signed in. The server cannot
// tell a first visit, a sign-out and a lapsed sign-in apart (a lapsed session
// cookie is gone from the browser like a cleared one), so the browser remembers
// which of them it saw last. Only that one word is stored.

import { visitErrorMessage } from "./refusal-texts.js";

const KEY = "next-is-you.organizer-sign-in";

export const FIRST_VISIT_TEXT = "請用 LINE 登入。";
export const SIGNED_OUT_TEXT = "你已登出。";
// Neither is a failure, so the login screen shows them without the warning style.
export const PLAIN_NOTICES = Object.freeze([FIRST_VISIT_TEXT, SIGNED_OUT_TEXT]);

// A browser that refuses storage reads as a first visit every time.
export function rememberSignIn(state, storage) {
  try {
    (storage ?? globalThis.localStorage).setItem(KEY, state);
  } catch {
    // Nothing to remember it with.
  }
}

export function signInNotice(storage) {
  let state = null;
  try {
    state = (storage ?? globalThis.localStorage).getItem(KEY);
  } catch {
    // Read as a first visit.
  }
  if (state === "signed-in") return visitErrorMessage("session_expired");
  return state === "signed-out" ? SIGNED_OUT_TEXT : FIRST_VISIT_TEXT;
}
