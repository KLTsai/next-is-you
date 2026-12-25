# Issue tracker: GitHub

Issues and specs for this repo live as GitHub issues in `KLTsai/next-is-you`. Use `gh-axi` for GitHub operations.

## Conventions

Commands below match the installed `gh-axi issue --help`. Pass `-R KLTsai/next-is-you` explicitly. Use a body file for multi-line text; do not interpolate issue or comment bodies into shell code.

- Create an issue: `gh-axi issue create -R KLTsai/next-is-you --title "..." --body-file <path>`.
- Read an issue and its comments: `gh-axi issue view <number> -R KLTsai/next-is-you --comments --full`.
- List issues: `gh-axi issue list -R KLTsai/next-is-you --state open --limit 100`. Add supported `--label`, `--assignee`, or `--state` filters as needed. Increase `--limit` or use `gh-axi api GET /repos/KLTsai/next-is-you/issues --paginate` when needed; API issue listings also include pull requests, so exclude those entries.
- Comment: `gh-axi issue comment <number> -R KLTsai/next-is-you --body-file <path>`.
- Apply or remove labels: `gh-axi issue edit <number> -R KLTsai/next-is-you --add-label "..."` or `--remove-label "..."`.
- Close completed work: `gh-axi issue close <number> -R KLTsai/next-is-you --reason completed`. For discontinued work, use `--reason "not planned"`. Post a detailed closing explanation with `issue comment --body-file` first when needed.

- Link blockers and sub-issues with native relationships, not only prose. This is the one exception to `gh-axi`: use `gh issue edit <number> -R KLTsai/next-is-you --add-blocked-by <m>` for a blocker and `gh issue edit <parent> -R KLTsai/next-is-you --add-sub-issue <child>` for a sub-issue.

Record concrete scope, observable acceptance, dependencies, and non-goals before implementation. Preserve adopted decisions and link historical evidence. Do not bulk-create new issues for every retired local ticket.

## Ticking acceptance boxes

Tick boxes with `scripts/tick_acceptance.py`, never by rewriting the body with `issue edit --body-file` by hand. It names the box by `--index N` or exact `--box "text"`, requires `--label` (fixture/mock, local integration, deployed, live provider) and `--evidence` (a test name, a PR, a run link), and appends ` Evidence (<label>): <evidence>` to the criterion. It dry-runs and prints the diff by default; rerun with `--apply` to write. It refuses an empty fetched body, a shorter body, or any change outside the targeted boxes, then re-reads the issue to verify. Tick the boxes before saying a PR is ready to merge.

```sh
python3 scripts/tick_acceptance.py <issue> --index 2 --label 'local integration' --evidence '#<pr>, `test_name`'
```

## Labels

Every open issue carries exactly one state label and at least one `area:*` label.

| State label | Meaning | Next step |
|---|---|---|
| `needs-grilling` | Holds decisions the captain has not made yet. | `/grill-with-docs`. Its output is decisions plus `ready-for-agent` work, not code. |
| `ready-for-agent` | Scope, non-goals and blocking edges are written, and every acceptance criterion is checkable and names its evidence label. | `/to-tickets` if it has no sub-issues and needs more than one session; otherwise `/implement` (one session per ticket), then `/no-mistakes`. |
| `blocked` | Has at least one open native blocker, or is a parent spec whose sub-issues are open. | Nothing until they close. When the last blocker closes, relabel `ready-for-agent`; a parent spec instead closes once its sub-issues are closed and its own criteria are ticked. |
| `ready-for-human` | Code merged; the remaining acceptance criteria need the captain (live provider, handset, Promote). | The captain verifies, ticks them with evidence and closes the issue. |
| `future-direction` | Deliberately parked. | Not worked on before the live pilot. |

`area:*` labels name the part of the product. `autorelease: *` labels belong to Release Please; do not apply them by hand.

## Workflow and definition of done

- Decisions come first: anything unclear goes through `/grill-with-docs` before an issue is marked `ready-for-agent`. Exploration tools (firstmate, free-form notes) may feed a grilling session but never produce `ready-for-agent` issues directly.
- The flow, in order:
  1. An idea goes through `/grill-with-docs`.
  2. Small, decided work gets acceptance criteria and `ready-for-agent`. Work that spans several sessions goes `/to-spec` then `/to-tickets`. A bug starts with `/diagnosing-bugs`.
  3. `/implement` in a worktree, then `/no-mistakes`.
  4. Tick the criteria with `scripts/tick_acceptance.py`, then merge.
  5. If criteria that need the captain remain, relabel `ready-for-human`.
  6. The release PR and Promote follow [CI-CD.md](../CI-CD.md); only the captain merges the release PR and runs Promote.

  All of it is built in this repository's own session (see `research/firstmate-and-matt-skills-workflow.md`, Option A).
- After `/to-tickets` slices a spec, label the parent `blocked` and link each ticket as its sub-issue. This overrides to-tickets' "do not modify the parent". Close the parent when every sub-issue is closed and its own criteria are ticked.
- Slicing is done only when every decision and acceptance criterion on the parent, later updates and comments included, maps to a sub-ticket or to a named ticket it is deferred to. List any leftover on the parent before building.
- `/implement-spec` references the spec and tickets with `Refs #N` in the PR body, never a closing keyword, because an issue closes only once its boxes are ticked with evidence.
- Under `/implement-spec`, each implementer and merger subagent checks what it changed: the test files it affects, `npm run lint` and `npm run typecheck`. The full `npm run check` runs once on the integration branch, after the code review fixes and before the pull request is marked ready; earlier pushes to the draft pull request rely on CI.
- Each acceptance criterion names its evidence label (fixture/mock, local integration, deployed, live provider) and is ticked only with a pointer to the evidence: a test name, a PR, a log excerpt or a screenshot.
- A merged PR does not by itself finish an issue. Close it only when every criterion is ticked with evidence; reopen it if `Closes #N` closed it early.
- When issues are merged into another, comment on each one first with where it went and which decisions moved, list the source issues in the new issue, then close the old ones as not planned.

### What proves a change works

- **Red proof** for every `feat` and `fix` PR: before calling the PR ready to merge, add a `Red proof:` line to its body that names the test, quotes its failure, and says how the red was obtained: run before the change was written, or run with the change removed and then restored. A failure caused only by a missing import or name does not count; disable the call to the new behavior instead. If no test can go red, write `Red proof: none` and why. `chore`, `refactor` and `docs` PRs are exempt.
- **Proof by kind of change:**
  - Reader or parser: a replay test over a real capture ([ADR 0006](../adr/0006-real-hospital-captures-are-test-fixtures.md)).
  - Scheduling: a fixture test with a fake clock.
  - UI: a browser test, plus a Playwright screenshot (static layout) or video (scrolling, focus, typing) taken the way a user would operate it, with synthetic data, attached to the PR (see [Screenshots](#screenshots)).
  - Deployment config: a test that asserts the config.

### Screenshots

`scripts/pr_screenshots.py <scenario.py> --out <dir>` shoots a scenario at 360, 390 and 1280 px over the fake API and writes one sheet per state, so read the sheets rather than each width. The scenario file is throwaway; the script's docstring shows its shape.

`gh` cannot upload images. Attach the sheets through the browser: open the pull request with Claude in Chrome, find the new-comment box's file input, `file_upload` the sheets to it and press Comment. Without a signed-in Chrome, give the captain the sheet paths and say they are not attached.

### Before rerunning a failed browser test

1. Read its trace or screenshot.
2. Run it 20 times locally, with latency injection where relevant.
3. If it reproduces, treat it as a bug and use `diagnosing-bugs`.
4. If it does not, a rerun is allowed only with an issue holding the trace and the 20-run result.

Raise a timeout only when diagnosis shows the wait is legitimately that long, and put the reason in the PR. Raising a timeout alone waits longer on a condition a race may never meet, and can turn a real race green by luck (PR #59 to #62).

## Pull requests as a triage surface

**PRs as a request surface: no.**

## When a skill says "publish to the issue tracker"

Create a GitHub issue using `gh-axi issue create` and a body file, within the authorized task scope.

## When a skill says "fetch the relevant ticket"

Read the referenced GitHub issue with `gh-axi issue view <number> --comments --full`.

## Historical local records

Historical tickets live under `docs/archive/tickets/`. Their statuses are frozen evidence, not an active backlog. GitHub Issues owns active scope, status, and acceptance. Preserve adopted decisions from the archive and carry consequential unfinished work into the relevant active issue. Runtime setup belongs in `README.md` and live gates in `docs/PRE-LIVE-CHECKLIST.md`.
