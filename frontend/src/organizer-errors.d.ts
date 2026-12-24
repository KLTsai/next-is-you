// The text an organizer-API failure shows, and which failures end the session.
export function errorText(error: unknown, fallback?: string): string;
// Whether the failure means the browser holds no live session.
export function sessionLapsed(error: unknown): boolean;
// Whether the failure means nothing on the dashboard can work: a lapsed
// sign-in, or a LINE account that is not an organizer.
export function endsSession(error: unknown): boolean;
// What the clinic picker says when asking for the day's clinics failed.
export function pickerFailure(error: unknown): { reason: string; text: string };
