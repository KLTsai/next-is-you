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
const RESUME_PENDING = "恢復中…";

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
export function pausedSummaryMarkup(services: PausedService[]): string {
  if (!sendingInterrupted(services)) return "";
  return `<button class="paused-summary" id="paused-summary" type="button" aria-haspopup="dialog">${NOTICE_TEXTS.send_interrupted.summary.text}</button>`;
}

export function focusPausedSummary(): void {
  document.querySelector<HTMLButtonElement>("#paused-summary")?.focus({ preventScroll: true });
}

export interface PausedPanelView {
  services: PausedService[];
  isCaptain: boolean;
  // Resuming from the page works in local test mode only until #241.
  canResume: boolean;
}

export interface PausedPanelOptions {
  // Asks the service to resume sending; answers the text of a refusal, or "".
  resume: () => Promise<string>;
  // Reads the page again, which updates the panel with what is still paused.
  afterResume: () => Promise<void>;
  formatTime: (value: string) => string;
  escapeHtml: (value: string) => string;
}

export function createPausedPanel({ resume, afterResume, formatTime, escapeHtml }: PausedPanelOptions) {
  let view: PausedPanelView = { services: [], isCaptain: false, canResume: false };
  let resuming = false;
  let resumeError = "";
  const dialog = document.createElement("dialog");
  dialog.id = "paused-panel";
  dialog.className = "paused-panel";
  dialog.setAttribute("aria-labelledby", "paused-panel-heading");
  dialog.innerHTML = `<div class="paused-panel-head"><h2 id="paused-panel-heading">${HEADING}</h2><button class="secondary-button" id="paused-panel-close" type="button">關閉</button></div><div class="paused-panel-body"></div>`;
  document.body.append(dialog);
  const body = dialog.querySelector<HTMLElement>(".paused-panel-body")!;
  const closeButton = dialog.querySelector<HTMLButtonElement>("#paused-panel-close")!;
  let painted = "";

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    resumeError = "";
    focusPausedSummary();
  });
  body.addEventListener("click", (event) => {
    if ((event.target as HTMLElement).closest("#paused-resume")) void pressResume();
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

  function sendingRow(service: PausedService): string {
    const texts = NOTICE_TEXTS[service.notice];
    let forCaptain = `<p class="paused-note">${CAPTAIN_HANDLES}</p>`;
    if (view.isCaptain) {
      const since = service.started_at
        ? `<span class="paused-since">開始時間：${escapeHtml(formatTime(service.started_at))}</span>`
        : "";
      const button = view.canResume
        ? `<button class="primary-button" id="paused-resume" type="button" ${resuming ? "disabled" : ""}>${resuming ? RESUME_PENDING : RESUME}</button>`
        : "";
      forCaptain = `<p class="paused-reason">${escapeHtml(service.reason_text ?? "")}${since}</p>${button}`;
    }
    const error = resumeError
      ? `<p class="inline-state inline-error" role="alert">${escapeHtml(resumeError)}</p>`
      : "";
    return `<li><h3>${texts.summary.text}</h3><p>${texts.panel_row.text}</p>${forCaptain}${error}</li>`;
  }

  function paint(): void {
    const markup = view.services.length
      ? `<ul class="paused-rows">${view.services.map(sendingRow).join("")}</ul>`
      : `<p class="paused-nothing">${NOTHING_PAUSED}</p>`;
    if (markup === painted) return;
    painted = markup;
    const held = body.contains(document.activeElement);
    body.innerHTML = markup;
    // The control that had focus was rewritten: keep focus in the panel.
    if (held) (body.querySelector<HTMLButtonElement>("button:not(:disabled)") ?? closeButton).focus({ preventScroll: true });
  }

  async function pressResume(): Promise<void> {
    if (resuming) return;
    resuming = true;
    resumeError = "";
    paint();
    try {
      resumeError = await resume();
    } finally {
      resuming = false;
      await afterResume();
    }
  }

  return {
    open(): void {
      if (!dialog.open) dialog.showModal();
    },
    close(): void {
      if (dialog.open) dialog.close();
    },
    update(next: PausedPanelView): void {
      view = next;
      paint();
    },
  };
}
