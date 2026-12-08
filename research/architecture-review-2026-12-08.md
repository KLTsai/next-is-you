# Architecture review verdicts, 2026-12-08

Review completed 2026-12-08. An architecture review of the hot spots in the last 80 commits, read through the lens of [#394](https://github.com/KLTsai/next-is-you/issues/394) (attention reasons on the draft card) and [#400](https://github.com/KLTsai/next-is-you/issues/400) (family wording per visit-day problem), proposed six deepening candidates. Two reviewers checked each candidate against `origin/main` at `5470694`. This page records the verdicts, the evidence, the factual corrections to the review, and when to reconsider. Not implementation authority; the issues named below carry the adopted work.

Labels: **Observed, code** (read from `origin/main` at `5470694`), **Inference** (reviewer judgment).

## Summary

| # | Candidate | Verdict | Where the work lives |
|---|---|---|---|
| C1 | One owner for what a clinic schedule answer means | Rejected as a module; one pure function instead | #394, reused by #148 |
| C2 | Give needs attention an owner and a visit view | Do, as the first commit of #394 | #394, reused by #151 |
| C3 | Move Start out of the send gate | Rejected | None |
| C4 | Pass the judged read into the reminder decision | Do, as the first refactor-only PR of #166 | #166, then #167, #168, #169, #294 |
| C5 | Typed visits out of `VisitRepository` | Rejected repository-wide; one small test fix | #409 |
| C6 | Choose the gate's adapters once per environment | Rejected | #240 part B keeps its branch in `_line_sender` |

## C1: one owner for what a clinic schedule answer means

**Proposal.** One module turns a `ClinicMatch` plus the asker (Start or the daily recheck) into the visit's consequence, and both callers apply it.

**Verdict: rejected as a module.** Most consequences are specific to the asker. Under #394, Start raises no attention reason and keeps its refusal codes, while the daily recheck raises attention reasons; the two also differ on `session_not_offered`. A shared consequence table would mostly be two tables behind one name.

**What to do instead.** #394 writes one pure function, `confirmed_mismatch(match)`, that returns the code and detail of a confirmed mismatch (the GLOSSARY term), with table tests. #148 reuses it for running visits. This gives the confirmed mismatch its one home without forcing the asker-specific parts together.

**Evidence (Observed, code).** `_preflight_validate` in `src/next_is_you/send_gate.py` (from line 522) and the daily recheck in `src/next_is_you/scheduler.py` (window check at line 261) each switch on the match kind and write their own source-read status.

**Reconsider when** a third caller needs the same asker-specific consequences, or #394 and #148 end up with the same consequence table in both callers.

## C2: give needs attention an owner and a visit view

**Proposal.** A visit view module owns the organizer view of a visit, including attention reasons, and attention storage owns the replace-within-class rule.

**Verdict: do, as the first commit inside #394** (no new ticket).

- Move the organizer visit row-to-JSON grouping out of `src/worker.py` (the `/api/organizer/visits` handler, about lines 431 to 492) into a pure module.
- Add `VisitRepository` methods for attention reasons that own replace-within-class and clear-on-setup-change; the clear happens inside `update_draft`'s write.
- Keep the priority order next to `ATTENTION_REASONS` in `src/next_is_you/refusal_catalog.py` (line 76, an empty set today).
- #151's stale-version refusal reuses the same attention reasons read.

**Latent bug (Observed, code).** `src/worker.py:452` builds `"clinic_code": str(row["clinic_code"])`. Migration 0012 already lets a draft's clinic code be NULL (a clinic still to be chosen, #150), so such a draft would render the string `"None"`. #394 adds a fixture/mock check that the organizer view renders such a draft without it.

**Reconsider when** not applicable; this is adopted work.

## C3: move Start out of the send gate

**Proposal.** A plain Start module over the repository, `ScheduleCheck`, the paused service and the progress reader; the gate keeps only the lock, ledger and alarm.

**Verdict: rejected.**

- The cited Start bugs were not ordering bugs inside `_start_visit`. `b70e454` (#386) added an already-active answer through `visit_lifecycle.py`; `f278756` (#396) removed the clinic schedule read from draft save and edit; `d233d40` (#158) added visit-day clinic matching in the reader and a migration.
- The upcoming Start edits are small.
- Moving the ledger check (ADR 0007) out of the order it has today would change which refusal wins when several apply.
- 22 test files call `start_visit`; the move would touch all of them for no behavior gain.

**Reconsider when** #151's checks break Start's order in practice.

## C4: pass the judged read into the reminder decision

**Proposal.** The scheduler stops stripping the read verdict before the reminder decision, so the module that owns the unavailable message knows why a read was unusable.

**Verdict: do, as the first refactor-only PR of #166** (refs #166, no behavior change).

- Start with a characterization test that pins today's tick behavior for a stale read: the tick stores `stale`, yet the read is still usable for reminders, because `decide_reminders` (`src/next_is_you/reminder_decision.py:179`) re-judges the observation with `reads_current_number` (`src/next_is_you/read_verdict.py:41`).
- Target flow: observe, judge, decide, commit. The decision takes the observation or page facts, the verdict, the visit facts, now, and the reminder memory.

**Evidence (Observed, code).** In the per-visit tick body in `src/next_is_you/scheduler.py` (about lines 156 to 221), `ReadSkipped` takes its own commit path, `ReadFailed` and `SourceRefused` become `observation = None`, and a stale read reaches `decide_reminders` as a plain observation.

**Leverage.** #166, #167, #168 (which needs `card_not_found`, `ambiguous_match` and `card_not_listed` inside the decision), #169, #294, and #400 through #168.

**Reconsider when** not applicable; this is adopted work. The open question of which "usable" #294 means is on #294.

## C5: typed visits out of VisitRepository

**Proposal.** The repository returns a typed visit that knows its clinic scope and match query, and fault injection targets repository operations instead of SQL text.

**Verdict: rejected repository-wide.**

- The raw row access counts were overstated (see corrections).
- The reminder memory is already typed.
- Fault injection by SQL statement is deliberate: ADR 0007 fails a send at a named database step.

**Separate small fix.** In `tests/test_send_record_failed_step.py`, the six direct `database.at(...)` cases (lines 317, 339, 367, 385, 400 and 412) do not assert `database.hooks == {}` after the call, so none of them states that its hook fired; at most some show it indirectly through a later assertion. Only the shared `failing_request` path asserts it (line 468). A renamed column could make those six pass without reaching the step they test. Tracked as [#409](https://github.com/KLTsai/next-is-you/issues/409).

**Reconsider when** a schema change breaks several fault-injection tests at once, or a caller bug traces back to re-parsing a raw row.

## C6: choose the gate's adapters once per environment

**Proposal.** Pick the hospital reader, schedule readers and LINE transport once per environment, and move test controls out of the gate.

**Verdict: rejected.**

- Test support is about 14% of `src/next_is_you/send_gate.py`, not about 25%.
- The local adapters already live in `local_test_runtime.py`.
- The LINE token is checked on every call by design (#237), so choosing the LINE transport once would undo that.

#240 part B keeps its local branch in `_line_sender` (`send_gate.py:902`).

**Reconsider when** a third environment needs its own adapter set.

## Corrections to the review

| Review claim | Checked on `origin/main` at `5470694` |
|---|---|
| The Start bugs `b70e454`, `f278756`, `d233d40` were in the order of calls inside `_start_visit` | None was an ordering bug inside `_start_visit` (see C3) |
| `isinstance(reader, RegistryHospitalReader)` ×4 in `_start_visit` | 2 inside `_start_visit` (lines 389 and 408); the others are in other methods |
| 4 `lifecycle.start` paths in `_start_visit` | 3 (lines 424, 472 and 490); the fourth, line 1079, is outside it |
| Raw row access: `worker.py` ×42, `scheduler.py` ×34, `send_gate.py` ×30 | About 25, 35 and 20 |
| Fault injection keyed on SQL prefixes | Keyed on a substring of the SQL statement |
| About a quarter of `send_gate.py` is test support | About 14% |

## Checked and left alone

The review also found `schedule_wire.py`, `schedule_recheck.py`, `paused_service.py` and the reader cluster (store, scan, recheck, client, worker) already deep, with the split following ADR 0008's bounded steps. The reviewers agreed.
