# End reasons

A visit's states are `draft`, `active`, `stopping` and `ended`. An ended visit
records one end reason and the time it ended, is never reopened, and is deleted
with its data 48 hours after that time. [ADR 0009](adr/0009-one-ended-state-with-an-end-reason.md)
holds the decision and [GLOSSARY.md](../GLOSSARY.md) defines **End reason**.

This is the one list of end reasons. The ticket that builds a reason fills in its
trigger and sentence here.

| End reason | Trigger | Organizer sentence |
|---|---|---|
| `organizer_stopped` | The organizer presses 停止追蹤. The visit is `stopping` while a LINE request is still in flight, then ends. | 已停止追蹤，不會再發新的 LINE 通知。 |
| `day_over` | An `active` visit reaches 23:59 Taipei time on its date. The next scheduled run ends it, and records the cutoff as the time it ended. | 看診日期已過 |
| `number_left_list` | The patient number, listed by an earlier read, is missing from 2 reads in a row of this session's numbers. Skipped reads of a page not seen calling, list reads, failed reads and unobserved situations do not count, and one fetch handed out twice counts once. As the visit ends, each recipient LINE has not accepted (e) 快輪到了 for is told once: 已經不在候診名單上, with (g) after a check-in and (h) without one. That message is tried at most 5 times, and never after 23:59 of the visit date; the visit is not deleted while it is still owed. | 看診號碼已不在候診名單上。 |
| `clinic_quiet` | Not built yet ([#138](https://github.com/KLTsai/next-is-you/issues/138)). | Not built yet. |
| `recipients_removed` | Not built yet ([#244](https://github.com/KLTsai/next-is-you/issues/244)). | Not built yet. |

During a send interruption no visit is ended or deleted by a scheduled run; both
wait until sending resumes. A visit whose day ended meanwhile still records the
cutoff.

The sentences on screen come from `END_REASON_TEXTS` in
[`frontend/src/refusal-texts.js`](../frontend/src/refusal-texts.js), and the
codes with a sentence from `EndReason` in
[`src/next_is_you/refusal_catalog.py`](../src/next_is_you/refusal_catalog.py).
The card's badge reads 已停止 for `organizer_stopped` and 已結束 for every other
reason. That is on-screen text; the state is `ended` either way.

A draft never ends. It has no end reason, and is deleted 48 hours after 23:59
Taipei time on its date.
