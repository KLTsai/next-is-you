# Next is you

This repository is maintained in English.

Use English for code, comments, documentation, commit messages, issues, pull requests, and repository records.
Two exceptions use Traditional Chinese: everything under `specs/` and `.claude/constitution/`, and, under `tests/bdd/`, the step text and the file and folder names that follow the `.feature` files.
Conversation with the captain may mix Traditional Chinese and English when it happens outside repository artifacts.

## Work order and scope

- Before planning or coding, reconcile the relevant GitHub issue, linked decisions, and `docs/agents/issue-tracker.md`. An issue is a backlog entry; the full specification lives in `specs/` (see [Development workflow](#development-workflow)). Preserve accepted historical decisions under `docs/archive/tickets/`.
- Follow dependency order and accepted scope. Separate requirements from suggestions or unresolved choices. For API or source gaps, record the gap and narrow scope or create a dependent ticket before expanding behavior.
- Keep unrelated repository maintenance or contribution work outside product scope unless an accepted ticket names the dependency. This narrows the global "fix it along the way" rule: fix what your change caused, what the ticket covers, or what blocks your pull request. Open an issue for anything else.

## Development workflow

- Every change to product behavior, whatever its size, goes through these skills in order: `/skill-specify`, `/clarify-over-specs`, `/spec-by-example`, `/technical-research`, `/system-analysis`, `/dsl-refine`, `/skill-tasks`, `/skill-implement`. Work that leaves product behavior alone (CI, tooling, documentation) skips them.
- `specs/truth/` describes the system as it is now, and a change that affects it updates it in the same pull request. `specs/plans/` records each change.
- Before changing a feature that has no `.feature` file under `specs/truth/features/` yet, bring it in first with `/gherkin-reverse`, then `/test-takeover`, in its own pull request.
- `.claude/constitution/` holds the rules every specification, test and program in this repository follows. The skills read it.
- After `/skill-implement` finishes, list the changes and ask the captain once for the commit, the push and the pull request. The pull request body opens with every `Rule` added, changed or removed and every test deleted.
- The skills are not in this repository. They live in the main checkout's `.claude/skills/`, and each worktree links to them (`README.md`, `## Worktrees`). If they are missing, stop and ask the captain.
- Do not use `/grill-with-docs`, `/to-spec`, `/to-tickets`, `/implement`, `/implement-spec` or `/no-mistakes` here. This workflow replaces them.

## While the adoption lasts

These rules are temporary. The work that brings every feature under `specs/` removes them when it ends.

- **Issues.** Until every feature is covered by `.feature` files and the refactoring after that is done, work only on #244, #540, #541, #543, #530, #155, #180, #399 and #22, and on bugs as below. Ask the captain before starting any other issue.
- **Bugs: when.** Record a bug found on the way in the problem list of `specs/legacy-map.md` (until that file exists, in the pull request body). Fix it at once when it blocks the adoption work, or when Staging is live and it affects a trial user. Every other bug known before Staging goes live is fixed before that; one found later stays on the list.
- **Bugs: how.** It depends on the feature's state in `specs/legacy-map.md`:
  - Not brought in yet, and the fix cannot wait: write a failing pytest first, then fix the code.
  - Brought in, and its `Rule` is right: add a failing Example to that `Rule`, have `/gherkin-and-dsl` evaluate it, then fix the code with `/bdd`.
  - Brought in, and its `Rule` is wrong or missing: this changes product behavior, so follow the full workflow above.
- A bug fix carries its code, tests and affected `specs/truth/` files in one pull request and runs every test. When another test then fails, suspect the fix first; never change a test to make it pass.

## Evidence and user outcomes

- Label validation as fixture/mock, local integration, deployed, or live provider. **Deployed** is observed on a deployed environment (its configuration, logs, status endpoint or data); **live provider** depends on how the real hospital or LINE behaves. Use `README.md` for local setup, test modes, and migrations; `docs/PRE-LIVE-CHECKLIST.md` for live gates; and the relevant ticket for behavior and acceptance.
- Lifecycle UI changes define clear success, pending, failure, cancellation/stop, and recovery outcomes.
- Use synthetic local data for people (organizers, recipients, patients). Pages captured from a hospital's public site may be committed as test fixtures ([ADR 0006](docs/adr/0006-real-hospital-captures-are-test-fixtures.md)). Follow `README.md` for secrets; never put credentials or patient data in repository artifacts.

Keep this file to durable, repository-wide guidance. Put active scope and status in the configured issue tracker and task-specific procedures in their owning docs.

## Working on main

- Each session works in its own git worktree, never in the main checkout, and stages files by name. Setup is in `README.md` under `## Worktrees`.
- Documentation-only changes may go straight to `main`. Changes to code, migrations, workflows, or deployment configuration go through a pull request. The captain merges it, or an agent squash-merges a non-release pull request the captain names in the current session once CI is green and its acceptance boxes are ticked with evidence. An agent without the captain's direct instruction always uses a pull request.
- Reserve `feat`, `fix`, and `perf` commit types for changes a user of the product can notice. Use `ci`, `chore`, `test`, `build`, `refactor`, `style`, or `docs` for everything else.
- Only the captain, in person, merges the release PR and runs Promote. Never do either, even when asked.

## Agent skills

### Issue tracker

The backlog is tracked in GitHub Issues for `KLTsai/next-is-you`. See `docs/agents/issue-tracker.md`.

### Domain docs

Use a single-context layout: root `GLOSSARY.md` and `docs/adr/`, created lazily when needed. See `docs/agents/domain.md`.
