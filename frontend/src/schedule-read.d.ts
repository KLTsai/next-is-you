import type { ScheduleReadTarget } from "./organizer-api.js";

export const SCHEDULE_READ_LIMIT_MS: number;

export function withScheduleRead<T extends { schedule_read?: ScheduleReadTarget }>(options: {
  ask: (scheduleRead?: "done" | "unfinished", target?: ScheduleReadTarget) => Promise<T>;
  step: (target: ScheduleReadTarget, signal: AbortSignal) => Promise<{ read: string }>;
  onReading?: () => void;
  now?: () => number;
  wait?: (ms: number) => Promise<void>;
  limitMs?: number;
}): Promise<T>;
