import type { PreLiveReadFigures, PreLiveReadRecord } from "./organizer-api.js";

export const PRE_LIVE_SCHEDULE_LIMIT_MS: number;
export function stepFigures(totalMs: number, roundTrips: number[]): PreLiveReadFigures;
export function runPreLiveScheduleRead(): Promise<PreLiveReadRecord>;
