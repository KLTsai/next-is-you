---
status: accepted
---

# A visit has one ended state with an end reason

A visit ends for several causes, and the organizer page must say which: the organizer stopped it, the patient number left the hospital's list (#169), the clinic showed no change for an hour (#138), removal left nobody who could receive (#244), or its day is over. The schema had two end states, `stopped` and `expired`, and the tickets assumed groundwork none of them owned: #169 and #138 "shared one end reason", and #160 wrote one sentence for every stopped card.

We decided on 2026-11-25, in the captain's grilling, that a visit's states are `draft`, `active`, `stopping` and `ended`. An ended visit records one end reason and an ended-at clock. The end reasons are `organizer_stopped`, `number_left_list`, `clinic_quiet`, `recipients_removed` and `day_over`, each with its own organizer sentence in the catalog and the frontend text map, covered by the drift test. #247 builds this.

## Considered options

- **One shared end reason for the system's ends.** Rejected: the page could not show "the number is no longer on the list" and "no change for an hour" as different sentences.
- **Keep `stopped` and `expired`, and add a reason.** Rejected: the state names would lie (`stopped` with `day_over`, or `stopped` for an end nobody pressed), and every reader would have to check two fields to know why a visit ended.
- **Reopen an ended visit for correction, as stopped and expired visits could.** Rejected (captain, 2026-11-26, #247): it only spares the reminders the visit already sent, such as a check-in reminder sent before the organizer pressed Stop by mistake, and for `day_over` the reopened visit would be on another day, a new visit in all but name. A repeated reminder is an accepted price for an ended visit that stays ended and one transition fewer.

## Rules that follow

- `ended` only ever refers to the visit. The glossary's judgment that a clinic finished stays **Clinic ended**, and its end reason is `clinic_quiet`, never `clinic_ended`. `stopped` and `expired` are retired as visit states.
- `stopping` stays only for the organizer's Stop waiting for a message already in flight. An end with nothing in flight, such as a removal that leaves nobody who may receive (#244), goes straight to `ended`.
- A visit sent back to draft because the hospital confirmed a mismatch (#148) has not ended and has no end reason; it carries an attention reason. It goes from `active` straight to `draft`, never through `stopping`.
- An ended visit is final, whatever its end reason: it is never reopened or returned to draft. To follow the clinic again, the organizer sets up a new visit (captain, 2026-11-26, #247).
- The 48-hour deletion counts from ended-at, the same for every reason.
- Ending a visit cancels its `pending` and `unknown` reminders because the visit ended. Returning it to draft for a confirmed mismatch cancels them too: an `unknown` reminder retried later could reach the family with the clinic the hospital just said is wrong (captain, 2026-11-26, #249).
- A reminder cancelled by that return no longer holds its kind, requested or not: once the draft is corrected and started again, the same kind is sent for the corrected clinic. One requested at least once still counts toward the cap of 8 (captain, 2026-12-23, #485).
- A cancelled LINE message records, when it is cancelled, the code of its cause and the time it was cancelled. The cause is one of a fixed list: the visit's end reason, the confirmed-mismatch attention reason that returned it to draft, or `read_no_longer_supports` (below). The record is for looking back at why a message was not sent; no one is shown it (captain, 2026-11-26, #249; amended 2026-12-08). Pointing to the visit's current reason instead was rejected: a draft corrected and started again no longer carries the attention reason, so the message would lose its cause.
- `read_no_longer_supports` is the only cause outside the two visit vocabularies (captain, 2026-12-08, #294). The rule first said it "reuses those two vocabularies and adds no third", because a message was cancelled only when its visit ended or returned to draft. #294 also cancels an unsent message on a visit that is still running, once the latest usable read no longer supports it: 35 號「快叫到了」 is queued at highest called 27, sending is interrupted, and on resume 38 is being called, so only 「已經叫過了」 goes out. That visit has no end reason or attention reason to record. Rejected: reusing the legacy `superseded` outcome, which migration 0011 keeps only for old rows and which carries no cause; and recording no cause for these, which would leave the one cancellation made while a visit runs unexplained. The cancel time is new too: #361 recorded none. #393's `outbound_events` rebuild adds the code and the cancelled-at column, so they cost no rebuild or Staging rehearsal of their own.
