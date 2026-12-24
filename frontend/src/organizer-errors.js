// What the organizer's page says about a failed call to our own service. The
// backend sends a catalog code and `refusal-texts.js` holds its text; this
// module chooses between that text, a fallback the caller names, and the
// frontend-only "unreachable" text, and says which failures end the session.

import { OrganizerApiError } from "./organizer-api.js";
import { SERVICE_UNREACHABLE, visitErrorMessage } from "./refusal-texts.js";

const NOT_FINISHED = "操作未完成，請重新載入後再試。";

// `fallback` is the sentence for an answer with no catalog text; it should name
// the next step of the action that failed.
export function errorText(error, fallback = NOT_FINISHED) {
  if (!(error instanceof OrganizerApiError)) return "連線失敗，請確認服務後重試。";
  const refusalText = visitErrorMessage(error.code, { visitDate: error.visitDate });
  if (refusalText) return refusalText;
  // A 401 that carries no code (from a proxy, say) still means the sign-in lapsed.
  if (error.status === 401) return visitErrorMessage("session_expired");
  return fallback;
}

// The browser holds no live session: which text that is depends on how it got here.
export function sessionLapsed(error) {
  if (!(error instanceof OrganizerApiError)) return false;
  return error.status === 401 || error.code === "session_expired";
}

export function endsSession(error) {
  if (!(error instanceof OrganizerApiError)) return false;
  return sessionLapsed(error) || error.code === "not_an_organizer";
}

// Only a request that got no response says the service is unreachable. The
// schedule read makes its own `schedule_read_unfinished` when the last ask drops
// at the connection (the backend never answers the picker with it), so it counts
// as no response. An answer with a catalog code shows that code's text.
export function pickerFailure(error) {
  if (!(error instanceof OrganizerApiError) || error.code === "schedule_read_unfinished") {
    return { reason: SERVICE_UNREACHABLE, text: visitErrorMessage(SERVICE_UNREACHABLE) };
  }
  return { reason: error.code, text: errorText(error) };
}
