import type { ScheduleReadTarget, StartResult } from "./organizer-api.js";

export const SCHEDULE_READ_LIMIT_MS: number;

export function startWithScheduleRead(options: {
  start: (scheduleRead?: "done" | "unfinished") => Promise<StartResult>;
  step: (target: ScheduleReadTarget, signal: AbortSignal) => Promise<{ read: string }>;
  onReading: () => void;
  now?: () => number;
  wait?: (ms: number) => Promise<void>;
  limitMs?: number;
}): Promise<StartResult>;
