# Pre-live checklist

An environment is made **live** once, after its own gates below pass, and is
never made not live again (`GLOSSARY.md`). Staging goes live first. Production
goes live only after every Staging gate has passed. Decided in the #129
grilling (2026-11-19/20).

## How an environment is made live

Each environment's live state is `vars.NIY_LIVE` in its own committed config,
`wrangler.staging.jsonc` or `wrangler.production.jsonc` (#237). It is `"false"`
until that environment's gates below pass. No dashboard variable or secret
decides it, and every deploy writes the committed value.

Before the environment's restore rehearsal, and so before it is live, the
captain alert needs three things; it is the only message an environment that is
not live sends (#240):

- the `LINE_CHANNEL_ACCESS_TOKEN` secret of the environment's own Official
  Account ([SECRETS.md](SECRETS.md));
- `"LINE_BOT_BASIC_ID"` in the environment's config, the bot basic ID of that
  account (LINE Developers console, Messaging API tab, for example `@123abcde`),
  merged through its own pull request and deployed;
- the captain has added that Official Account as a friend (organizer sign-in
  offers this since #257).

If the alert does not go out, `captain_alert_failure` on the status endpoint
says why.

1. Open a pull request that sets `"NIY_LIVE": "true"` in that environment's
   config, which already holds `"LINE_BOT_BASIC_ID"` (above). A test refuses a
   live config without it. Open it only once no
   CI or Promote run created before #237 merged can still be re-run (GitHub
   allows re-runs for 30 days after a run first ran), or the captain confirms
   none will be re-run.
2. The captain merges it. Staging deploys it on its own. Production gets it when
   the captain promotes the first version that carries it.
3. On the status endpoint (`/api/organizer/scheduler/status`), `live` is `true`
   and `line_unavailable_reason` is `null`. While it names a reason, nothing is
   read or sent, and Start is refused: `line_token_missing` (no `LINE_CHANNEL_ACCESS_TOKEN` secret),
   `line_token_other_account` (the token belongs to another Official Account,
   such as the other environment's), `line_account_not_committed` (no
   `LINE_BOT_BASIC_ID`) or `line_account_unverified` (LINE did not say which
   account the token belongs to; asked again on the next tick).

**It cannot be undone.** Once live, the environment reads the hospital and sends
LINE messages together. To stop sending, use a send interruption. The promote
guard and the Staging deploy refuse any version older than the environment's
first live one (`scripts/delivery_state.py live-check`), so a rollback cannot
make it not live again. Rolling back past that point is not possible through
Promote or CI runs created after #237 merged. Three paths are not guarded and
must not be used for this: Cloudflare's native rollback
([CI-CD.md](CI-CD.md#rollback)); editing `NIY_LIVE` in the Cloudflare dashboard,
which lasts until the next deploy writes the committed value back; and
re-running a CI or Promote run created before #237 merged. A re-run uses the
workflow of its own commit, and those workflows have no live check.

Use [HTTPS-SERVICE.md](HTTPS-SERVICE.md) for provisioning and the interruption
procedures, and [CI-CD.md](CI-CD.md) for deployment and rollback. This checklist
owns the gates for making an environment live. Tick a gate only with a pointer
to its evidence and its label (fixture/mock, local integration, deployed, live
provider).

## Before Staging goes live

Staging is used by the captain alone. No family member is invited to it.
#399 makes Staging live: it owns the Staging LINE setup, the restore rehearsal,
the switch itself and the checks right after it (split from #129, 2026-12-08).

- [x] #134: an invitee who does not confirm within a minute is no longer deleted.
  Evidence: PR #161; live provider on Staging, 2026-11-22 (#134).
- [x] #135: a visit started before its day sends on the visit day. Evidence: PR
  #158, fixture/mock; migration 0008 rehearsed on Staging, deployed, 2026-11-21
  (#135). Its organizer-page criterion moved to #154.
**CPU rule** (captain, 2026-12-28, #546), for every hospital read, scheduler tick
and request on the Free plan: an invocation passes when it ends with outcome `ok`
and no `exceededCpu`, and its CPU figure is recorded, over 10 ms or not. This is an
accepted risk, not proof of fit: Cloudflare may terminate a Worker that is
consistently over its limit. #543 makes the usage check report a stopped
invocation; one reopens the choice of splitting the reads and ticks.

- [ ] #136's sub-issues closed except #180 (#399): the new reminder rules, with the
  clinic and patient number in every message. #180, more departments than
  ophthalmology, is for #22's pilot and is not a Staging gate. Its first step, the CPU measurements, is done (#162,
  #170). #136's own live-provider criterion is checked in #22, after the switch,
  so it is not part of this gate.
- [x] The held tick's CPU on Staging, measured again after #163 is deployed (it adds
  a cleanup of reader state to every tick): every Durable Object invocation passes the
  CPU rule above under `wrangler tail`. #242 owns this gate and measures it.
  Evidence label deployed.
  The detail page read is started from the captain's 上線前試讀 section of the
  organizer page (#426); filter `wrangler tail` or Workers Logs for
  `niy_pre_live_read` to find its invocation.
  Evidence (deployed, 2026-12-28, #242): 52 `SystemSendGate` alarm invocations at
  `be90f30`, 5 to 17 ms CPU (8 over 10 ms), every one `ok`, none `exceededCpu`.
- [x] #179: a refusal stops the whole hospital, and Start and the picker follow it.
  Evidence: PR #538, fixture/mock (#529).
- [x] #181: scheduled reads begin one hour before the session's published start.
  Evidence: PR #194, fixture/mock (#181).
- [ ] #188: a clinic schedule read passes the CPU rule above and stays within the
  reader's size limit, for the picker, Start and the daily recheck. The reader runs in its
  own Worker ([ADR 0008](adr/0008-clinic-schedule-reader-runs-in-its-own-worker.md)).
  Evidence label live provider: the captain's pre-live read (#242) of the internal
  medicine (`MED`) clinic schedule page, with every reader invocation recorded
  against the CPU rule above. `MED` is the heaviest
  page the pre-live read measures, though not offered (captain, 2026-12-24).
  A reader forced over its memory limit leaves a running tick untouched: fixture/mock
  (#342, #355). Its deployed check was waived by the captain on 2026-12-04, because
  Staging is not live (#352); the waiver covers the isolation check only. From #365
  to #395 the Staging reader read a copy of the 內科 capture through a service
  binding, and the store step's CPU was measured on it.
  #340 (local workerd) measured the single streamed read at 25 to 48.5 ms on 眼科
  and 81.1 to 152.5 ms on 內科, so the read needs bounded steps (#346, decided
  2026-12-03: the organizer page drives each step for Start and the picker, an
  alarm drives the daily recheck). The CPU rule applies to each bounded step and to
  the main Worker's request for one page-driven step (#380 found a Durable Object
  RPC on the Free plan not stopped up to about 4.6 s of CPU). A page-driven 內科 read completes within
  Start's 30 s, measured end to end (#368 local, #242 Staging).
- [x] #365: before Staging goes live, the deployed Staging has neither the copy
  source nor the reader's cron, because otherwise Start would check against a
  stale copy. Evidence label deployed (captain, 2026-12-08, #395): the
  `next-is-you-staging-copy-source` Worker is deleted, the Staging reader shows no
  cron trigger, and its logs show no `schedule_page_read` after the deploy.
- [x] #192: an open organizer page stays within the Free plan's daily limits
  around the clock, for Staging and Production together. Evidence: PR #322,
  fixture/mock (at most 1,500 requests in 24 hours from one open page; the daily
  budget in [HTTPS-SERVICE.md](HTTPS-SERVICE.md) keeps every limit under 50%). Its
  deployed check was waived by the captain on 2026-11-30, because Staging is not
  live (#192), and for good on 2026-12-08: a long `stopping` can hardly be
  produced by hand (#129).
- [ ] #163's CPU condition ([HTTPS-SERVICE.md](HTTPS-SERVICE.md), #170 verdict),
  evidence label live provider: before Staging's reading is turned on for use, one
  synthetic visit reads a real NTUH detail page under `wrangler tail`, and every
  Durable Object invocation passes the CPU rule above, including the one that finds
  the card on the list and the 30-minute list check. If one does not, stop and
  bring the choice to the captain. Staging reads no hospital until it is live, so
  the captain allows this one read before Staging is live: run by the captain,
  time-boxed, one page, no LINE message (2026-11-22, #142).
- [x] #137: at most 5 tries of a message with an unknown LINE outcome, and the
  monthly-limit `429` handled. Evidence: PR #510, fixture/mock and local
  integration (#137, closed 2026-12-24).
- [x] #138: a visit ends when its clinic ends. Evidence: PR #517, fixture/mock
  and local integration.
- [ ] #130, organizer side: the real reason a Start or daily recheck fails
  (built through #144 and its slices). The family per-reason wording is a gate
  before Production (#400, captain 2026-12-08).
- [x] #143: every organizer action has a specific error text and a browser
  journey, slices A, B and C (captain, 2026-12-08). Evidence: PR #440, fixture/mock
  and local integration (#143, closed 2026-12-10).
- [x] #139: the agreed words on screen. Here because #160, and through it #142,
  builds on its texts. Evidence: PR #268 and PR #275, fixture/mock and local
  integration (#139).
- [ ] #142: the live switch, captain-only interrupt and resume (the two-press
  恢復發送 LINE 通知 on the paused-service panel, #160 and #241), the
  interruption alert and the last tick time.
- [x] Hospital access rules are written in
  [ADDING-A-HOSPITAL.md](ADDING-A-HOSPITAL.md#source-access-rules). The
  hospital is not contacted. Evidence: that section, as amended by #181
  (2026-11-23); what the rules require of the reader is built by #529.
- [ ] Staging has its own LINE provider, Official Account, Login channel (in
  Developing mode, with the captain as a tester) and Messaging API channel
  ([ADR 0004](adr/0004-staging-has-its-own-line-provider.md)). Its organizer
  allowlist and captain LINE ID are set for that provider.
- [ ] **Restore rehearsal on Staging, part 1** (#399), evidence label deployed.
  It starts from a send gate that already holds state and a manual interruption,
  as production's has since 2026-10-27. An interruption already in force sends
  no alert, then or later, so it cannot prove one:
  1. with token, `LINE_BOT_BASIC_ID` and friendship set
     ([above](#how-an-environment-is-made-live)), the captain resumes sending,
     interrupts it again, and the interruption alert reaches the captain;
  2. the captain resumes sending.

  Steps 3 to 7 run right after the switch (below): while Staging is not live,
  every visit stays a draft, the ledger fingerprint leaves drafts out, and a
  draft cannot be stopped, so a restore changes nothing the gate checks.
- [ ] Only NTUH Main (`ntuh-main`) can be chosen in the picker; 新光 may be listed
  as a disabled option marked 「尚未支援」, which is not offered (captain,
  2026-12-25, #526).

## Right after Staging goes live

These need a running visit, a send in flight or a visit `stopping`, so they
cannot run before the switch. They run while the captain is still the only
recipient, and #399 closes when they pass (captain, 2026-12-08).

- [ ] **Restore rehearsal on Staging, part 2** (#399), evidence label deployed:
  3. a restore point is recorded;
  4. a synthetic visit is started, with the captain as the only recipient;
  5. D1 is restored with Time Travel;
  6. sending is interrupted automatically, a second alert arrives, and the
     captain resumes again; still-valid running visits carry on from a fresh
     read;
  7. a visit is stopped and its deletion 48 hours later is confirmed.
- [ ] **Organizer page walkthrough on Staging**, evidence label live provider.
  By hand on desktop Chrome, iPhone Safari and Android Chrome: real devices, not
  emulation, which cannot reproduce Safari scrolling or the on-screen keyboard
  resizing the page. Stop a visit while a send is in flight, so the page repaints
  every second while the visit is stopping. A send can settle within seconds:
  repeat until every step was done while a visit was stopping. On each device:
  1. type in the member label and in every visit form field, with the on-screen
     keyboard open on the phones: no character or cursor position is lost, and a
     date typed to the end comes out whole;
  2. scroll slowly, by wheel on desktop and by touch on the phones, with each
     field focused: the page is never pulled back;
  3. scroll until the focused field is off screen and wait 3 seconds: the page
     does not move;
  4. open the date calendar and a dropdown, and wait 5 seconds: each stays open;
  5. on a phone, type Chinese with the input method in use (bopomofo): another
     candidate can still be picked after 5 seconds;
  6. on the captain's phone, open the page from a LINE alert inside LINE's own
     browser (#240): sign in, the paused-service panel opens, its buttons are
     not covered by LINE's toolbar, and a resume takes two presses.

  Record for each: browser and version, device and OS version, date.
- [ ] A first organizer notice, sent on Staging, read on the captain's handset
  without awkward wraps at LINE's Medium and Large font sizes (#399, moved from
  #152), evidence label live provider.

## While Staging is live

- On days when visits are watched for evidence, pause automatic deployment
  (`STAGING_DEPLOY_PAUSED`, [CI-CD.md](CI-CD.md)), so no merge restarts the
  Worker mid-visit.
- The staging deploy records a D1 restore point before it applies migrations.
- Before each run, the captain checks the month's remaining messages in LINE
  Official Account Manager. The free plan allows 200 a month per official
  account.
- After each run, the one who ran it reads the Worker's log for
  `ntuh_unobserved_situation` the same day, and writes what was seen on #136 with no
  clinic, doctor or number. Nothing else tells anyone.
- Every merge to `main` reaches a live Staging. A production rollback re-runs an
  earlier pipeline run, which also puts that version on Staging. A run created
  after #237 merged refuses a version from before Staging went live; an older
  run has no check.
- No CI or Promote run created before #237 merged can still be re-run, or the
  captain confirms none will be re-run.

## Before Production goes live

- [ ] Every Staging gate above has passed.
- [ ] No CI or Promote run created before #237 merged can still be re-run, or
  the captain confirms none will be re-run.
- [ ] #22, the live pilot on Staging, evidence label live provider:
  - Claude Code on the captain's Mac drives the captain's own account through at
    least 3 visits on real NTUH clinics, morning and afternoon, with a patient
    number chosen ahead of the highest called. Only one visit runs at a time
    (#172), so the 3 visits go one after another: stop each before starting the
    next, and record CPU and request headroom for each run.
  - At least one visit uses a real appointment (the captain's, or a consenting
    relative's with the captain as the only recipient; only the patient number
    is stored, and it is deleted 48 hours after the visit ends), so reminders (d)
    and (e) of #329 are seen: 8 or fewer people ahead, and 5 or fewer people
    ahead or listed in 預計叫號. The captain chose an ophthalmology appointment
    with a different doctor (#180, 2026-11-23), and is reminded before that run
    starts.
  - At the real appointment, the page's current light is compared with the room's
    light at least once, with the result recorded and no number kept.
  - The real appointment receives the expected reminders (LINE screenshots and
    the visit's event log). The captain reads every message and confirms a
    family member would understand it; wording changes from that review are made
    before Production (#136).
  - For each run, the CPU per invocation of the main Worker's calls to the clinic
    schedule reader (picker, a Start before the visit day or a visit-day evening
    Start, daily recheck; a visit-day morning or afternoon Start reads no schedule
    since #339) and of
    the scheduled reads (selector, list and detail page in one read) is read from
    Workers Logs and passes the CPU rule above; external
    subrequests per invocation
    stay under 50 and D1 queries under 1,000; the day's total requests stay under
    the Free plan's 100,000.
  - If a detail link stops working, what it answered (status, and for a redirect
    whether it stays on the same host and path) is recorded before its rule changes.
  - If the real appointment does not show both reminders, #22 is verified again
    on an appointment in 內科 `MED` or 骨科 `ORTH` (#180), because ophthalmology
    can call too far out of number order to show them. Both clinic schedule
    pages read whole since #341, 內科 included. In both, the page's 已叫最大號
    is usually a number still waiting rather than the last number called, so
    the reader then reports no highest called (#248), and reminders that need
    it are not sent.
  - Edge cases (passed, check-in order, unavailable source, number gone from the
    list) are covered by fixtures.
- [ ] #400: each visit-day problem has its own family message wording (captain,
  2026-12-08).
- [ ] #131: the security baseline, grilled after #22 passes and finished before
  Production goes live, because release day invites family members.
- [ ] Production's LINE setup: its Official Account and Messaging API channel
  under the same provider as its Login channel, the Login channel Published, and
  Staging's callback removed from it.
- [ ] Production configuration: secrets, captain LINE ID, organizer allowlist,
  HTTPS callback, and local test mode off, checked without exposing values in
  logs or repository files ([SECRETS.md](SECRETS.md)).
- [ ] A one-page guide for the family in Traditional Chinese: add the official
  account as a friend, accept the invitation, and what reminders look like.

## Release day for Production

1. Record a restore point if the version applies migrations (#111).
2. Promote.
3. The captain checks production's send interruption (in place since
   2026-10-27) on the organizer page's paused-service panel and resumes sending
   with 恢復發送 LINE 通知, pressed twice.
4. The captain sets up the first visit with themself as a recipient and
   confirms it reaches the handset.
5. **Organizer page walkthrough on Production** (#129), evidence label live
   provider: the Staging walkthrough repeated with the Production setup and a
   real LINE sign-in, while the captain is still the only recipient. It needs a
   visit `stopping` while a send is in flight, so it runs only once Production
   is live, as Staging's does. Record the same: browser and version, device and
   OS version, date.
6. The captain invites family members as recipients. The captain stays the only
   organizer; family members become organizers only after #140.

## Known limitations

- Nothing alerts anyone when the Worker itself stops running. The status page
  shows the last scheduler run time, but a family member who notices missing
  reminders has usually already missed the call.
- A doctor change after the clinic has called is not noticed (`docs/NTUH-READER.md`).
- If the reader's state is lost while a clinic is calling, the clinic reads as not
  started until the page moves or its card shows a number.
- An evening session follows the same rules as any other (#183), but no capture has
  an evening clinic, so its reads are proven on synthetic pages only. The first
  real evening visit is the first live evidence; read the Worker's log for
  `ntuh_unobserved_situation` and the visit's source status after it.
- There is no backup outside Cloudflare. D1 Time Travel (7 days) is the only
  restore path, and it does not roll back the send gate Durable Object, so any
  restore is followed by a send interruption.
- The browser tests (`tests/test_organizer_page.py`, `tests/test_background_repaint.py`)
  run in Chromium and cannot show how a real phone behaves. The page waits for an
  open calendar or dropdown only where the browser reports it open (`:open`), and
  an input method is simulated, not real: both are checked by hand in the
  walkthrough above.
