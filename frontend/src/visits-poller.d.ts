export type PollAnswer = { stopping: boolean; interrupted: boolean };

export type VisitsPoller = {
  /** Tell the poller what the latest answer from the server showed. */
  answered(answer: PollAnswer): void;
  /** The organizer pressed Stop: the waits start again at 2 seconds. */
  stopPressed(): void;
  /** The page was hidden or shown. */
  visibilityChanged(): void;
};

export function createVisitsPoller(deps: {
  /** One visits-list request. Resolves with its answer, or null when it failed. */
  poll: () => Promise<PollAnswer | null>;
  isHidden: () => boolean;
  setTimer: (callback: () => void, ms: number) => number;
  clearTimer: (id: number) => void;
}): VisitsPoller;
