// What the page says is paused (#160): the header status, the summary line and
// the panel with one row per paused service. The panel is one dialog
// outside the page's repainted area, so its open state, focus and scroll
// position survive every repaint; only what it says is rewritten, and only when
// that changes. It closes only when the organizer closes it.

import type { PausedService } from "./organizer-api.js";
import { NOTICE_TEXTS } from "./refusal-texts.js";

const HEADING = "暫停中的服務";
const NOTHING_PAUSED = "目前沒有暫停中的服務";
const CAPTAIN_HANDLES = "需要恢復時，由服務負責人處理。";
const RESUME = "恢復發送 LINE 通知";
const RESUME_CONSEQUENCE = "恢復後會開始發送 LINE 通知。按錯了無法在手機上撤回；要再暫停，需要用電腦操作。";
const RESUME_PENDING = "恢復中…";
const RESUME_PENDING_SUMMARY = "LINE 通知恢復中…";
const RESUMED = "已恢復發送 LINE 通知。";
const RESUMED_HEADING = "LINE 通知";
const STATE_CHANGED = "這項狀態已改變，請重新確認。";
// The second press counts only after this, so a double tap cannot resume.
const SECOND_PRESS_AFTER_MS = 600;

export function sendingInterrupted(services: PausedService[]): boolean {
  return services.some((service) => service.notice === "send_interrupted");
}

// The header's status and class. An unreachable service says so before anything
// it said was paused. `healthy` is null before the first health check.
export function paintServiceStatus(element: HTMLElement | null, healthy: boolean | null, services: PausedService[]): void {
  if (!element || healthy === null) return;
  const [label, style] = !healthy ? ["服務不可用", "status-pending"]
    : sendingInterrupted(services) ? [NOTICE_TEXTS.send_interrupted.header.text, "status-paused"]
    : ["服務正常", "status-ok"];
  // It is a live region: written only when it changes.
  if (element.textContent !== label) element.textContent = label;
  element.className = `status ${style}`;
}

// The one line naming what is paused; it opens the panel.
export function pausedSummaryMarkup(services: PausedService[], resuming: boolean): string {
  if (!resuming && !sendingInterrupted(services)) return "";
  const label = resuming ? RESUME_PENDING_SUMMARY : NOTICE_TEXTS.send_interrupted.summary.text;
  return `<button class="paused-summary" id="paused-summary" type="button" aria-haspopup="dialog">${label}</button>`;
}

export function focusPausedSummary(): void {
  document.querySelector<HTMLButtonElement>("#paused-summary")?.focus({ preventScroll: true });
}

export interface PausedPanelView {
  services: PausedService[];
  isCaptain: boolean;
}

// How a resume ended. `signedOut` leaves the page, which says so itself.
export type ResumeOutcome = { resumed: true } | { failure: string } | { signedOut: true };

export interface PausedPanelOptions {
  // Asks the service to resume sending; never rejects.
  resume: () => Promise<ResumeOutcome>;
  // Reads the page again, which updates the panel with what is still paused.
  afterResume: () => Promise<void>;
  // A resume started or ended, which the summary line says.
  onResumeChange: () => void;
  formatTime: (value: string) => string;
  escapeHtml: (value: string) => string;
}

export function createPausedPanel({ resume, afterResume, onResumeChange, formatTime, escapeHtml }: PausedPanelOptions) {
  let view: PausedPanelView = { services: [], isCaptain: false };
  let step: "idle" | "confirm" | "pending" | "done" = "idle";
  // The sending row the captain pressed on: its interruption's row while the
  // resume is pending, and how a later interruption is told apart from it.
  let pressed: PausedService | undefined;
  let pressedAt = 0;
  let failure = "";
  let changed = false;
  const dialog = document.createElement("dialog");
  dialog.id = "paused-panel";
  dialog.className = "paused-panel";
  dialog.setAttribute("aria-labelledby", "paused-panel-heading");
  dialog.innerHTML = `<div class="paused-panel-head"><h2 id="paused-panel-heading">${HEADING}</h2><button class="secondary-button" id="paused-panel-close" type="button">關閉</button></div><div class="paused-panel-body"></div>`;
  document.body.append(dialog);
  const body = dialog.querySelector<HTMLElement>(".paused-panel-body")!;
  const closeButton = dialog.querySelector<HTMLButtonElement>("#paused-panel-close")!;
  let painted = "";

  const isSending = (service: PausedService) => service.notice === "send_interrupted";
  const sendingService = () => view.services.find(isSending);
  // Whether this is an interruption other than the one the captain pressed on.
  const isAnother = (service: PausedService) => service.started_at !== pressed?.started_at;

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (step !== "pending") step = "idle";
    failure = "";
    changed = false;
    paint();
    focusPausedSummary();
  });
  body.addEventListener("click", (event) => {
    const button = (event.target as HTMLElement).closest("button");
    if (button?.id === "paused-resume") askToConfirm();
    else if (performance.now() - pressedAt < SECOND_PRESS_AFTER_MS) return;
    else if (button?.id === "paused-confirm") void pressConfirm();
    else if (button?.id === "paused-cancel") {
      step = "idle";
      paint();
    }
  });
  // A modal dialog still lets Tab leave for the browser's own controls.
  dialog.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const stops = [...dialog.querySelectorAll<HTMLElement>("button:not(:disabled), a[href]")];
    const edge = event.shiftKey ? stops[0] : stops[stops.length - 1];
    if (document.activeElement !== edge && stops.includes(document.activeElement as HTMLElement)) return;
    event.preventDefault();
    (event.shiftKey ? stops[stops.length - 1] : stops[0])?.focus();
  });

  function resumeControls(): string {
    if (step === "pending") {
      return `<button class="primary-button" id="paused-resume" type="button" disabled>${RESUME_PENDING}</button>`;
    }
    if (step === "confirm") {
      return `<p class="paused-consequence">${RESUME_CONSEQUENCE}</p><button class="primary-button" id="paused-confirm" type="button">確定</button><button class="secondary-button" id="paused-cancel" type="button">取消</button>`;
    }
    return `<button class="primary-button" id="paused-resume" type="button">${RESUME}</button>`;
  }

  // What the last press came to, when it was not success.
  function pressResult(): string {
    if (failure) return `<p class="inline-state inline-error" role="alert">${escapeHtml(failure)}</p>`;
    return changed ? `<p class="inline-state" role="status">${STATE_CHANGED}</p>` : "";
  }

  function sendingRow(service: PausedService): string {
    const texts = NOTICE_TEXTS[service.notice];
    let forCaptain = `<p class="paused-note">${CAPTAIN_HANDLES}</p>`;
    if (view.isCaptain) {
      const since = service.started_at
        ? `<span class="paused-since">開始時間：${escapeHtml(formatTime(service.started_at))}</span>`
        : "";
      forCaptain = `<p class="paused-reason">${escapeHtml(service.reason_text ?? "")}${since}</p>${resumeControls()}`;
    }
    return `<li><h3>${texts.summary.text}</h3><p>${texts.panel_row.text}</p>${forCaptain}${pressResult()}</li>`;
  }

  function rows(): string[] {
    const others = view.services.filter((service) => !isSending(service));
    if (step === "done") {
      return [`<li class="paused-done"><h3>${RESUMED_HEADING}</h3><p role="status">${RESUMED}</p></li>`, ...others.map(sendingRow)];
    }
    // The row stays while the resume is pending, even once a poll finds it ended.
    const sending = sendingService() ?? (step === "pending" ? pressed : undefined);
    return (sending ? [sending, ...others] : others).map(sendingRow);
  }

  function paint(): void {
    const listed = rows();
    const markup = listed.length
      ? `<ul class="paused-rows">${listed.join("")}</ul>`
      : `<p class="paused-nothing">${NOTHING_PAUSED}</p>${pressResult()}`;
    if (markup === painted) return;
    painted = markup;
    const held = body.contains(document.activeElement);
    body.innerHTML = markup;
    // The control that had focus was rewritten: keep focus in the panel.
    if (held) (body.querySelector<HTMLButtonElement>("button:not(:disabled)") ?? closeButton).focus({ preventScroll: true });
  }

  function askToConfirm(): void {
    if (step !== "idle") return;
    step = "confirm";
    pressed = sendingService();
    pressedAt = performance.now();
    failure = "";
    changed = false;
    paint();
    // A held Enter key repeats: it must land on 取消, never on 確定.
    body.querySelector<HTMLButtonElement>("#paused-cancel")?.focus({ preventScroll: true });
  }

  // What a press came to holds only for the interruption it was pressed on. A
  // failed resume whose interruption is gone shows as resumed: its answer may
  // have been lost on the way.
  function matchPressToView(): void {
    const sending = sendingService();
    if (sending && !isAnother(sending)) return;
    if (step === "confirm" || (sending && (step === "done" || failure))) {
      step = "idle";
      changed = true;
    } else if (failure && dialog.open) {
      step = "done";
    }
    failure = "";
  }

  async function pressConfirm(): Promise<void> {
    if (step !== "confirm") return;
    step = "pending";
    paint();
    onResumeChange();
    const outcome = await resume();
    if ("signedOut" in outcome) {
      step = "idle";
      return;
    }
    await afterResume();
    step = "resumed" in outcome && dialog.open ? "done" : "idle";
    if ("failure" in outcome) failure = outcome.failure;
    matchPressToView();
    paint();
    onResumeChange();
  }

  return {
    open(): void {
      if (!dialog.open) dialog.showModal();
    },
    close(): void {
      if (dialog.open) dialog.close();
    },
    confirming: (): boolean => step === "confirm",
    resuming: (): boolean => step === "pending",
    update(next: PausedPanelView): void {
      view = next;
      matchPressToView();
      paint();
    },
  };
}
