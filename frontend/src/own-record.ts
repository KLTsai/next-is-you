// The signed-in organizer's own record and the organizers the captain may put
// back (#488): what the page says about them and the buttons it offers.

import type { OwnRecordProblem, WithdrawnOrganizer } from "./organizer-api.js";
import { OWN_RECORD_TEXTS } from "./refusal-texts.js";

export interface OwnRecordView {
  problem: OwnRecordProblem | null;
  // Empty for anyone but the captain.
  withdrawn: WithdrawnOrganizer[];
  isCaptain: boolean;
  // The keys whose put-back is on its way.
  pending: ReadonlySet<string>;
  escapeHtml: (value: string) => string;
}

function putBackButton(view: OwnRecordView, organizer: WithdrawnOrganizer, name: string): string {
  const pending = view.pending.has(organizer.key);
  return `<button class="secondary-button put-back-button" type="button" data-put-back="${view.escapeHtml(organizer.key)}"${name ? ` aria-label="加回通知名單 ${name}"` : ""} ${pending ? "disabled" : ""}>${pending ? "加回中…" : "加回通知名單"}</button>`;
}

// Why messages may not be reaching the signed-in organizer, and what to do.
export function ownRecordNotice(view: OwnRecordView): string {
  if (!view.problem) return "";
  const texts = OWN_RECORD_TEXTS[view.problem];
  let text = texts.text;
  let action = `<a class="secondary-button link-button" href="/auth/line" data-sign-in-again>重新登入</a>`;
  if (view.problem === "withdrawn") {
    const own = view.withdrawn.find((organizer) => organizer.is_self);
    action = own ? putBackButton(view, own, "") : "";
    if (!view.isCaptain) text = texts.nonCaptainText ?? text;
  }
  return `<div class="message message-warning own-record" role="status"><p>${text}</p>${action}</div>`;
}

export function withdrawnOrganizerRows(view: OwnRecordView): string {
  return view.withdrawn.map((organizer) => {
    const name = organizer.is_self ? "設定者（你）" : "其他設定者";
    return `<li class="withdrawn-organizer"><span>${name} <b>已移出</b></span>${putBackButton(view, organizer, name)}</li>`;
  }).join("");
}
