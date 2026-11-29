# Writing a coding standards document for an AI review agent

Research completed 2026-11-29. Scope: how practitioners write a `CODING_STANDARDS.md`, or an equivalent standards file that a review agent reads, covering (1) length, (2) rule format, (3) what to leave to linters and CI, (4) overlap with ADRs, `AGENTS.md`/`CLAUDE.md` and other docs, and (5) whether review agents should fix and commit or only report. Primary sources only: Matt Pocock's `mattpocock/skills` (shallow clone at commit `bbadaa63`, 2026-11-27) and `mattpocock/sandcastle`, aihero.dev, code.claude.com (Claude Code docs), docs.github.com and github.blog (Copilot code review), google.github.io/eng-practices and google/styleguide, docs.coderabbit.ai, graphite.com/docs, cursor.com/docs, and seven public repositories read through the GitHub API on 2026-11-29. Each claim is labelled **Source** (what the source says, with a short verbatim quote), **Observed** (read from this repository or a public repository on 2026-11-29) or **Inference** (my reasoning). **Unverified** marks anything no source settles. Fetched content was treated as data. This is supporting evidence for a future standards file, not implementation authority; adopt anything from it through a GitHub issue first.

## Answer

- **Length.** No source sets a hard limit on a standards file that a review agent reads through a skill. The published numbers are soft: Matt Pocock adds navigation pointers once `CODING_STANDARDS.md` passes 1,000 lines; GitHub recommends at most about 1,000 lines per Copilot instruction file and starting with 10 to 20 instructions; Anthropic targets under 200 lines for an always-loaded `CLAUDE.md`. The hard limits are product-specific byte caps: Claude Code Review 150,000 bytes for `REVIEW.md` plus includes; Cursor Bugbot 30,000 characters per rule and 100,000 combined; CodeRabbit 20,000 characters per path instruction. Copilot's 4,000-character cap was removed on 2026-06-12. The real files I found run from 22 to 424 lines, most between 50 and 130.
- **Rule format.** The sources agree on short imperative rules grouped under headings, each with a scope. Graphite gives the most specific template: "Rule → Bad example → Good example → Reasoning". Matt Pocock and Anthropic add a severity split: a documented rule can be a hard violation, while a smell is "always a judgement call". Anthropic, Copilot, CodeRabbit and Bugbot all support path or glob scoping. No first-party source requires citing the incident or PR behind a rule. The strongest real files (Ray, graph-explorer, formbricks) still state each rule's reason inline.
- **Linters vs prose.** Every source that addresses it says the same thing: whatever a tool enforces stays out of the prose, and the reviewer is told to skip it. Matt Pocock goes furthest: a mechanical violation "gets a deterministic check, full stop", and `CODING_STANDARDS.md` is reserved for "genuine judgement calls". Anthropic's REVIEW.md example lists "Anything CI already enforces: lint, formatting, type errors" under "Do not report". Copilot's own example file disagrees here: it still includes PEP 8 and an 88-character line limit.
- **Overlap.** Matt Pocock and Anthropic both say each meaning should live in one place. `AGENTS.md`/`CLAUDE.md` loads into every session, so it holds navigation pointers and what an implementer needs before writing code; review-only rules go in the reviewer's file. On linking versus copying, the tools disagree. Copilot cannot follow external links ("Copy the relevant content directly"), and Claude Code Review includes only root-level files. A skill-driven reviewer like Matt Pocock's reads repository files directly, so pointers work. No product defines which file wins a conflict ("Claude may pick one arbitrarily"). Real repositories write the precedence into the file: formbricks has "Where an ADR in `docs/adr/` decides otherwise for its area, the ADR wins."
- **Auto-fix vs report.** The first-party reviewers default to reporting. Claude Code Review "doesn't push commits", Copilot leaves a "Comment" review, and Matt Pocock's `code-review` skill produces a report. Fixing sits in a separate, opt-in step: Anthropic's PR Steward, Bugbot Autofix (new branch "Recommended"), CodeRabbit "fix comments" and `/code-review --fix`. Matt Pocock's own sources split. His `sandcastle` reviewer template commits refinements directly, while his `code-review` skill only reports and `implement-spec` hands fixes to "a single fresh implementer subagent". I found no primary source for the specific talk that proposes "commit refactors, comment only on human decisions". The closest first-party match is PR Steward, which pushes small fixes and "Can reply without pushing when the request is large or about the design".

---

## 1. Length

### What the sources recommend

**Source** ([Matt Pocock, `retro` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/retro/SKILL.md)): "`CODING_STANDARDS.md`: this file is read during review, not implementation. Add **navigation pointers** to docs folders if the standards file gets more than 1,000 lines long." The same file treats `CLAUDE.md`/`AGENTS.md` as the scarce budget: "They should be used incredibly sparingly, usually only for **navigation pointers** to other files."

**Source** ([Matt Pocock, `writing-for-agents` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/productivity/writing-for-agents/SKILL.md)): length is a quality problem, not only a token problem. "**Sprawl** is the failure mode here: a document simply too long, even when every line is live and unique. Attention thins across the excess". The same file says a review's rules can sit flat in one file: "Often a legitimately flat peer-set (every rule of a review on one rung), which is a fine arrangement, not a smell."

**Source** ([GitHub, Customize Copilot code review](https://docs.github.com/en/copilot/tutorials/customize-code-review)): "**Best practice**: Limit any single instruction file to a maximum of about 1,000 lines. Beyond this, the quality of responses may deteriorate." Also: "Start with a minimal set of instructions and add more iteratively based on what works." Its troubleshooting list gives "Instruction file is too long (over 1,000 lines)" as a cause of ignored instructions.

**Source** ([GitHub changelog, 2026-06-12](https://github.blog/changelog/2026-06-12-copilot-code-review-new-configurations-and-controls/)): "Previously, Copilot code review would stop reading `copilot-instructions.md` and `*.instructions.md` files located under the `.github` directory once the file reached 4000 characters in size. That limit has now been removed". **Observed:** some translated docs pages still state the 4,000-character limit. The English tutorial does not.

**Source** ([GitHub, Adding repository custom instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)): the prompt GitHub suggests for generating `copilot-instructions.md` says "Instructions must be no longer than 2 pages." That prompt is aimed at the cloud agent's onboarding, not code review.

**Source** ([Claude Code, Memory](https://code.claude.com/docs/en/memory.md)): "target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce adherence." And: "[Imports] help you organize a long file but don't reduce its context cost". This targets an always-loaded file, not a review-only one.

**Source** ([Claude Code, Customize Code Review](https://code.claude.com/docs/en/code-review-customize.md)): hard limits for the managed Code Review service: "include at most eight different files, and keep `REVIEW.md` and the files it includes under 150,000 bytes combined. A file that would reach the byte limit is skipped whole, not cut short." Markdown links are capped at 64; "Past that limit, the review skips your whole root `REVIEW.md`". An included skill file has "its own limit of 30,000 bytes".

**Source** ([Cursor, Bugbot](https://cursor.com/docs/bugbot)): "Each rule is truncated at 30,000 characters when included in a review." "The combined rules Bugbot includes for a review are capped at 100,000 characters. If you exceed that combined cap, some rules may be omitted."

**Source** ([CodeRabbit, Review instructions](https://docs.coderabbit.ai/guides/review-instructions)): "Each path instruction is limited to 20,000 characters."

**Source** ([Graphite, AI review customization](https://graphite.com/docs/ai-review-customization)): file-based rules have no published number, only "Large files are truncated for performance" and "Too many files can reduce review quality".

**Source** ([Google, The Standard of Code Review](https://google.github.io/eng-practices/review/reviewer/standard.html)): no length guidance. Google's style guides are long reference documents. The Python guide is about 4,100 lines of Markdown (**Observed**, `google/styleguide` `pyguide.md`), written for humans, not for an agent's context window.

### Real files

**Observed** (GitHub API, 2026-11-29):

| Repository and file | Reader | Lines | Bytes | Structure |
| --- | --- | --- | --- | --- |
| [`mattpocock/sandcastle` `src/templates/sequential-reviewer/CODING_STANDARDS.md`](https://github.com/mattpocock/sandcastle/blob/main/src/templates/sequential-reviewer/CODING_STANDARDS.md) | Sandcastle reviewer agent | 27 | 700 | Empty template: Style, Testing, Architecture, with example bullets in comments |
| [`apollographql/apollo-mcp-server` `REVIEW.md`](https://github.com/apollographql/apollo-mcp-server/blob/main/REVIEW.md) | AI reviewer (the file does not name it) | 22 | 1,392 | Points to a `rust-best-practices` skill, says "All automated checks (tests, linting, clippy, formatting) are handled by GitHub Actions", caps output at "the top 5 most important findings" |
| [`reactive-resume/reactive-resume` `CODING_STANDARDS.md`](https://github.com/reactive-resume/reactive-resume/blob/main/CODING_STANDARDS.md) (`3ad626a9`) | Review agent | 53 | 3,550 | One-paragraph preamble naming the tool commands, then 5 headed groups of bold-titled rules |
| [`ray-project/ray` `.cursor/BUGBOT.md`](https://github.com/ray-project/ray/blob/master/.cursor/BUGBOT.md) (`5d31e57a`) | Cursor Bugbot | 57 | 7,000 | 6 `## Rule:` sections, each with scope, check, exact message to post, exclusions. Plus a 6-line nested file under `python/ray/data/` |
| [`aws/graph-explorer` `REVIEW.md`](https://github.com/aws/graph-explorer/blob/main/REVIEW.md) (`0a27a06c`) | Claude Code Review | 68 | 7,986 | What Important means here, Security model, Verification bar, Do not report, Writing comments |
| [`grafana/mimir` `.cursor/BUGBOT.md`](https://github.com/grafana/mimir/blob/main/.cursor/BUGBOT.md) | Cursor Bugbot | 104 | 6,343 | Numbered rules, with a section marked "advisory, never blocking" |
| [`getsentry/sentry-javascript` `.cursor/BUGBOT.md`](https://github.com/getsentry/sentry-javascript/blob/develop/.cursor/BUGBOT.md) (`fc114042`) | Cursor Bugbot | 124 | 18,327 | Critical issues, SDK issues, Testing conventions, Platform-safe code, What NOT to Flag |
| [`huggingface/trl` `.cursor/BUGBOT.md`](https://github.com/huggingface/trl/blob/main/.cursor/BUGBOT.md) (`b27d9de2`) | Cursor Bugbot | 128 | 8,032 | Byte-identical copy of the repository's `AGENTS.md` (`diff` shows no difference) |
| [`formbricks/formbricks` `CODING_STANDARDS.md`](https://github.com/formbricks/formbricks/blob/main/CODING_STANDARDS.md) (`1104f2c6`) | Matt Pocock `code-review` skill and other reviewers | 424 | 32,125 | Scope and precedence preamble, Tooling and Review Scope, The Review Gate, Conventions Awaiting Automated Enforcement, then topic sections |

**Inference.** Practitioner files cluster at 50 to 130 lines. The longest (formbricks, 424 lines) is still well under Matt Pocock's 1,000-line pointer threshold. Every file under 130 lines covers only repository-specific judgement calls, with no general advice.

## 2. Rule format

### Rule plus reason

**Source** ([Graphite, AI review customization](https://graphite.com/docs/ai-review-customization)): "**Format**: Rule → Bad example → Good example → Reasoning", "**Focus**: One specific concern per rule", "**Examples**: Provide 2-3 clear, contrasting examples", "**Test**: Try your rule on recent PRs to verify it adds value". It lists what to avoid: "Unnecessary context ("you are a staff-level engineer")", "Overly broad rules ("write good code")", "Non-prescriptive verbs ("comment on" or "flag")", and "Comments that should actually be exclusions ("don't comment on")". Its bad example explains the verb rule: "What should Graphite Agent tell engineers to do instead?"

**Source** ([GitHub, Customize Copilot code review](https://docs.github.com/en/copilot/tutorials/customize-code-review)): "**Short, imperative directives** rather than long narrative paragraphs." "Include code snippets showing both correct and incorrect patterns." It also lists unsupported instructions, among them "Vague quality improvements" such as "`Be more accurate`".

**Source** ([CodeRabbit, Review instructions](https://docs.coderabbit.ai/guides/review-instructions)): "Say what to check and what to flag. Concrete rules work better than general advice."

**Source** ([Claude Code, Memory](https://code.claude.com/docs/en/memory.md)): "The more specific and concise your instructions, the more consistently Claude follows them", with pairs such as "Use 2-space indentation" instead of "Format code properly".

**Source** ([Google, Python style guide](https://google.github.io/styleguide/pyguide.html)): **Observed** structure: each language rule has Definition, Pros, Cons and Decision subsections (19 of each in `pyguide.md`). Google's reviewer guide asks reviewers to "Explain Why" in comments ([How to write code review comments](https://google.github.io/eng-practices/review/reviewer/comments.html)).

**Source** ([Matt Pocock, `writing-for-agents`](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/productivity/writing-for-agents/SKILL.md)): prompt the positive: "steering by prohibition drags the forbidden behaviour into context". "Prompt the **positive**: state the target behaviour ... so the banned one is never spoken." It also says to cache only "the unwritten convention, the reason behind a choice, the gotcha no config confesses".

### Severity: hard violation vs judgement call

**Source** ([Matt Pocock, `code-review` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/code-review/SKILL.md)): the Standards sub-agent must "Distinguish hard violations from judgement calls: documented-standard breaches can be hard, but baseline smells are always judgement calls, and a documented repo standard overrides the baseline." Each finding must "cite the standard (file + the rule)".

**Source** ([Claude Code, Read and request reviews](https://code.claude.com/docs/en/code-review-pull-requests.md)): three levels: "Important | A bug that should be fixed before merging", "Nit | A minor issue worth fixing", "Pre-existing | A bug that was in the codebase before this PR". [Customize Code Review](https://code.claude.com/docs/en/code-review-customize.md) says to redefine them per repository: "redefine what 🔴 Important means for your repository", cap nits ("Report at most five Nits per review"), and "require evidence before a class of finding is posted", for example "behavior claims need a `file:line` citation in the source, not an inference from naming."

**Source** ([Google, How to write code review comments](https://google.github.io/eng-practices/review/reviewer/comments.html)): "Consider labeling the severity of your comments, differentiating required changes from guidelines or suggestions", with the labels "Nit:", "Optional (or Consider):" and "FYI:". The reason: "without comment labels, authors may interpret all comments as mandatory".

**Observed** (formbricks `CODING_STANDARDS.md`): "A finding that cites a rule in this file is **blocking** ... A smell or taste call that cites no rule is non-blocking and says so." (graph-explorer `REVIEW.md`): "Every Important finding names the file:line, the input that triggers it, and a real caller that reaches it. If you can't trace all three, post it as a Nit or drop it."

### Scoping by path or glob

**Source** ([Claude Code, Customize Code Review](https://code.claude.com/docs/en/code-review-customize.md)): a subdirectory `REVIEW.md` adds "checks for changes under that subdirectory, on top of the root file". It is ignored under names such as `tests` and `fixtures`. Path-level strictness: "in `scripts/`, only report if near-certain and severe."

**Source** ([Claude Code, Memory](https://code.claude.com/docs/en/memory.md)): `.claude/rules/` files take a `paths` frontmatter of glob patterns so "they only load into context when Claude works with matching files".

**Source** ([GitHub, Adding repository custom instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)): `*.instructions.md` with `applyTo` globs. "If the path you specify matches a file that Copilot is working on, and a repository-wide custom instructions file also exists, then the instructions from both files are used." The [tutorial](https://docs.github.com/en/copilot/tutorials/customize-code-review) gives the reason: "prevent it from applying language-specific rules to the wrong files."

**Source** ([CodeRabbit, Review instructions](https://docs.coderabbit.ai/guides/review-instructions)): "A path instruction is a glob pattern plus the guidance for files that match it." "Glob matching follows `Minimatch` rules".

**Source** ([Cursor, Bugbot](https://cursor.com/docs/bugbot)): "Bugbot always includes the root `.cursor/BUGBOT.md` file and any additional files found while traversing upward from changed files."

### Incident or PR that motivated the rule

**Inference.** No first-party source asks rule text to cite its origin. The nearest guidance comes from Matt Pocock's `retro`, which derives each rule from a session ("Every candidate must come from the session's own record", [docs/engineering/retro.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/retro.md)) and admits rules pile up: "It does not audit the lint rules, hooks, or CI jobs it proposed last month." The real files give reasons in prose (Ray: "because the dashboard serves log files") rather than PR numbers. A short origin pointer would help someone later decide when to delete a rule. That is my inference, not a recommendation from any source.

## 3. Linters and CI vs prose

**Source** ([Matt Pocock, `retro` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/retro/SKILL.md)): "a **mechanical** one (a fixed syntactic pattern, a banned API, an import shape, a file-location rule) gets a deterministic check, full stop ... Default to building the check over writing the rule. Reserve `CODING_STANDARDS.md` for genuine **judgement calls** (cross-file consistency, "matches the surrounding style," anything no guardrail could ever substitute for)." The [`code-review` docs](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/code-review.md) add: "Both axes skip anything your linter already enforces." The [retro docs](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/retro.md) give the reason: "a check can fail and a sentence in a standards file can't."

**Source** ([Claude Code, Customize Code Review](https://code.claude.com/docs/en/code-review-customize.md)): the example `REVIEW.md` has "## Do not report" with "Anything CI already enforces: lint, formatting, type errors" and "Generated files under `src/gen/` and any `*.lock` file".

**Source** ([Claude Code, Best practices](https://code.claude.com/docs/en/best-practices.md)): "If something has to happen every time, make it a hook, a deny rule, or a managed setting. `CLAUDE.md` is for guidelines, and Claude is allowed to decide a guideline doesn't apply." And the reverse: "a hook is for a rule with *zero* exceptions, and `Prefer named exports` has plenty".

**Source** ([CodeRabbit, Tools](https://docs.coderabbit.ai/tools)): CodeRabbit runs linters itself and passes the findings to the model: "When a tool-specific configuration file is present in your repository, CodeRabbit uses it as-is." "It passes the findings to the review model as hints, and the model checks each one against the code in context."

**Source** ([Google, Python style guide](https://google.github.io/styleguide/pyguide.html)): "Many teams use the Black or Pyink auto-formatter to avoid arguing over formatting." "Run `pylint` over your code". Google's reviewer guide treats the style guide as authoritative and anything outside it as a Nit: "Don't block CLs from being submitted based only on personal style preferences" ([What to look for](https://google.github.io/eng-practices/review/reviewer/looking-for.html)).

**Source** ([GitHub, Customize Copilot code review](https://docs.github.com/en/copilot/tutorials/customize-code-review)): the Python example still contains "Follow PEP 8 style guidelines" and "Limit line length to 88 characters (Black formatter standard)". GitHub publishes no rule telling Copilot to skip what a linter enforces.

**Observed** (real files): reactive-resume opens with "Mechanical rules are enforced by tools, so a reviewer only confirms they ran" and names the commands. Sentry lists "Pure style or formatting that linters/formatters already own (Oxlint, Oxfmt, etc.)" under "What NOT to Flag". graph-explorer lists "Anything CI enforces" with the exact tools. formbricks keeps a "Conventions Awaiting Automated Enforcement" section that holds a rule only "until their enforcement handles the repository's existing patterns".

**Inference.** The working pattern has three parts: (a) name the tools and commands that own mechanical rules, so the reviewer can skip them; (b) keep a short holding section for rules that should become checks; (c) when a prose rule turns out to be mechanical, move it into a check and delete the prose.

## 4. Overlap with ADRs, AGENTS.md/CLAUDE.md, CONTRIBUTING.md

### Division of labour

**Source** ([Matt Pocock, `retro` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/retro/SKILL.md)): "The review agent has the least context pressure - it receives a diff, so no exploration needed ... This means that the review agent should be responsible for imposing coding standards, not the implementation agent." One retro category asks whether `AGENTS.md` steering "should be moved to coding standards (or automated checks) instead".

**Source** ([Claude Code, Customize Code Review](https://code.claude.com/docs/en/code-review-customize.md)): "Keep `REVIEW.md` to instructions that change review behavior, and leave general project context in `CLAUDE.md`." Code Review reads both. The local `/code-review` "reads your `CLAUDE.md` files and not `REVIEW.md`. Put guidance you want applied in both places in `CLAUDE.md`".

**Source** ([GitHub, About Copilot code review](https://docs.github.com/en/copilot/concepts/agents/code-review)): `copilot-instructions.md` is "Copilot, always know this for this repository", path files are "always know this when working in these paths", and `AGENTS.md` is "Any agent, always know this".

### Single source of truth: link or copy

**Source** ([Matt Pocock, `writing-for-agents`](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/productivity/writing-for-agents/SKILL.md)): "Keep each meaning in a **single source of truth**: one authoritative place, so changing the behaviour is a one-place edit. **Duplication** ... costs maintenance and tokens, and inflates a meaning's prominence". A doc that restates the environment "is a **cache**".

**Source** ([Matt Pocock, `code-review` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/code-review/SKILL.md)): the skill collects many files: "Search the repo for every file that documents how code should be written. When `CODING_STANDARDS.md` or `CONTRIBUTING.md` exists, it must be on the list." **Inference:** a skill-driven reviewer can follow a pointer to an ADR, so linking works.

**Source** (product limits that push toward copying): Copilot cannot follow URLs ("Workaround: Copy the relevant content directly into your instruction file instead", [tutorial](https://docs.github.com/en/copilot/tutorials/customize-code-review)), although its [own example](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/request-a-code-review/use-code-review) points at a repository file: "apply the checks in the `/security/security-checklist.md` file". Claude Code Review includes only `@file` lines for files at the root ("a path into a subdirectory such as `@docs/review-rules.md` isn't included"), and a Markdown link "isn't an include". Graphite recommends UI prompts and keeps file-based rules for documentation that "changes frequently", such as "Shared architectural decision records across repositories".

**Source** ([CodeRabbit, Code guidelines](https://docs.coderabbit.ai/knowledge-base/code-guidelines)): reads `**/AGENTS.md`, `**/CLAUDE.md`, `.github/copilot-instructions.md`, `**/.cursor/rules/*` and others by default, so one file can serve several tools.

**Observed** (trl): `.cursor/BUGBOT.md` is a byte-identical copy of `AGENTS.md`, last changed in the same commit (`b27d9de2`). This is the copy approach, with a sync risk built in.

### Which file wins a conflict

**Source** ([Claude Code, Memory](https://code.claude.com/docs/en/memory.md)): "if two instructions contradict each other, Claude may pick one arbitrarily." On user versus project rules: "Neither set overrides the other".

**Source** ([GitHub, Adding repository custom instructions](https://docs.github.com/en/copilot/how-tos/configure-custom-instructions/add-repository-instructions)): "Personal instructions take the highest priority. Repository instructions come next, and then organization instructions are prioritized last. However, all sets of relevant instructions are provided to Copilot." "Whenever possible, try to avoid providing conflicting sets of instructions." "The nearest `AGENTS.md` file in the directory tree will take precedence."

**Source** ([Cursor, Bugbot](https://cursor.com/docs/bugbot)): an inclusion order, not a precedence rule: "Team Rules → project .cursor/BUGBOT.md (including nested files) → learned rules → manual rules."

**Source** ([CodeRabbit, Review instructions](https://docs.coderabbit.ai/guides/review-instructions)): "Both a YAML entry and a document cover the same files: CodeRabbit applies both. Remove the one you no longer want."

**Source** ([Matt Pocock, `code-review`](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/code-review/SKILL.md)): only the repository-versus-baseline case: "**The repo overrides.** A documented repo standard always wins".

**Source** ([Google, The Standard of Code Review](https://google.github.io/eng-practices/review/reviewer/standard.html)): "On matters of style, the style guide is the absolute authority." "Technical facts and data overrule opinions and personal preferences."

**Observed** (practitioners write the precedence down). formbricks: "Where an ADR in `docs/adr/` decides otherwise for its area, the ADR wins" and "The ticket does not override this file. Where a ticket asks for something a rule here forbids, quote both and treat it as a blocking finding". graph-explorer: "Before flagging a design choice, check `docs/adr/`. Don't flag a choice an ADR already made", and it explicitly lowers `AGENTS.md` structure rules: "The structure and style rules in `AGENTS.md` are Nit at most".

### Which branch the instructions come from

**Source.** Claude Code Review reads `REVIEW.md` "from the pull request's base branch or from the default branch, never from the pull request's own changes" ([customize](https://code.claude.com/docs/en/code-review-customize.md)). Copilot "reads repository custom instructions, agent instructions, and agent skills from the head branch" ([tutorial](https://docs.github.com/en/copilot/tutorials/customize-code-review)). **Inference:** with Copilot, a pull request can relax the rules it is reviewed against. With Claude Code Review it cannot. A skill run locally against `git diff <base>...HEAD` reads whatever is in the working tree, which is the head branch.

## 5. Auto-fix vs report

**Source** ([Claude Code, Code Review](https://code.claude.com/docs/en/code-review)): "inside a review, access to your repository is read-only, and a review doesn't push commits." Fixing is a separate agent. [PR Steward](https://code.claude.com/docs/en/pr-steward.md) "pushes commits to address review feedback". It "works on the findings that Code Review marks **Important**", and for a person's comment "attempts small, specific changes ... Can reply without pushing when the request is large or about the design".

**Source** ([Claude Code, `/code-review`](https://code.claude.com/docs/en/code-review-local.md)): "without `--fix`, the review's instructions ask Claude for a report only." [Best practices](https://code.claude.com/docs/en/best-practices.md) warns against fixing everything: "A reviewer that's asked to find problems will always find *something*. If you fix every finding, you end up with extra abstraction layers and tests for cases that can't happen." It also shows a reviewer subagent limited to "`tools: Read, Grep, Glob`" so "that limit is enforced by Claude Code rather than requested in a prompt."

**Source** ([GitHub, Using Copilot code review](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/request-a-code-review/use-code-review)): "By default, Copilot leaves a "Comment" review". Fixes are human-triggered: "you can accept a single suggestion from Copilot and commit it", or click "**Fix with Copilot**" to hand off to the cloud agent.

**Source** ([Cursor, Bugbot](https://cursor.com/docs/bugbot)): Autofix modes "**Create New Branch** (Recommended)" and "**Commit to Existing Branch** ... (max 3 attempts per PR to prevent loops)".

**Source** ([CodeRabbit, Autofix](https://docs.coderabbit.ai/finishing-touches/autofix)): "fix comments" "commits the fixes to the pull request branch". With `stacked pr` it "Commits the fixes to a new branch and opens a stacked pull request". Plain `@coderabbitai autofix` "keeps fixing the pull request automatically".

**Source** ([Google, How to write code review comments](https://google.github.io/eng-practices/review/reviewer/comments.html)): "**In general it is the developer's responsibility to fix a CL, not the reviewer's.**" But "sometimes direct instructions, suggestions, or even code are more helpful." The reasons for letting the author fix: it "helps the developer learn" and "can result in a better solution, because the developer is closer to the code than the reviewer is."

**Source** (Matt Pocock, split across his own work):
- [`code-review` docs](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/code-review.md): the skill reports. "Treat a pass as a list of leads. Act on the ones with a cited rule behind them, then stop. Do not run it in a loop until it comes back clean, because it never will."
- [`implement-spec` SKILL.md](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/implement-spec/SKILL.md): "Fix all issues raised by the code review in a single fresh **implementer subagent**." Its [docs](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/implement-spec.md) report a loop that "took roughly four hours".
- [`tdd` docs](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/docs/engineering/tdd.md): "There is no refactor phase ... Refactoring belongs to code-review."
- [`sandcastle` `review-prompt.md`](https://github.com/mattpocock/sandcastle/blob/main/src/templates/sequential-reviewer/review-prompt.md) (`f64e2031`, 2026-05-26): the reviewer edits and commits. "Make the changes directly on this branch", "Run tests and type checking", "Commit describing the refinements", under "Never change what the code does - only how it does it."

**Inference (trade-offs).**
- *Commit directly:* fewer round trips, and refactors that preserve behaviour get done (Matt Pocock moved them out of `tdd` because "agents almost never performed it"). Costs: the reviewer stops being independent once it edits its own findings; over-fixing (Anthropic's warning); fix loops (Bugbot's 3-attempt cap, the four-hour `implement-spec` loop); and judgement-call findings get applied without anyone deciding them.
- *Report only:* every change keeps an author, and findings stay checkable hypotheses ("Sub-agent output is a hypothesis, not evidence", code-review docs). Cost: someone has to apply them.
- *Split (PR Steward, Bugbot new branch, CodeRabbit stacked PR):* the reviewer stays read-only and a separate fixer acts only on high-severity or small findings, escalating design questions. This comes closest to the "commit refactors, comment on decisions" idea while keeping the reviewer independent.

**Unverified.** I could not find the talk that proposes a review agent committing refactors directly and commenting only on decisions that need a human. The `sandcastle` reviewer template commits refinements but has no escalation path for decisions.

## Disagreements between sources

1. **Linter rules in prose.** Matt Pocock, Anthropic and the real files say to skip anything tooling enforces. GitHub's own Copilot example puts PEP 8 and line length in the instructions.
2. **Link or copy.** Matt Pocock says each meaning lives in one place, and his reviewer reads repository files directly. Copilot cannot follow URLs and tells you to copy. Claude Code Review includes root-level files only. Graphite prefers rules pasted into its UI over file-based rules.
3. **Prohibitions and verbs.** Matt Pocock says to prompt the positive, and Graphite bans "flag" and "comment on" in rule text and wants exclusions kept separate. Anthropic's own example uses a "Do not report" list, and Sentry's rules open with "Flag any of the following".
4. **Which branch is authoritative.** Claude Code Review reads instructions from the base branch. Copilot reads them from the head branch.
5. **Fix or report, inside one author.** Matt Pocock's `code-review` reports, his `implement-spec` fixes in a fresh subagent, and his `sandcastle` reviewer commits directly. Anthropic separates the read-only reviewer from the pushing PR Steward. Google says fixing is the author's job, with exceptions.
6. **Length benchmark.** Matt Pocock and GitHub both use about 1,000 lines. Anthropic's 200-line target is for always-loaded files, and the product caps are in bytes, so the numbers are not comparable.
7. **Precedence.** No product defines one beyond scope ordering. Google makes the style guide "the absolute authority". formbricks makes ADRs win over its standards file. graph-explorer downgrades `AGENTS.md` rules to Nit.

## Implications for next-is-you

**Observed** (worktree at `42b540a`, 2026-11-29):
- No `CODING_STANDARDS.md`, `REVIEW.md`, `CONTRIBUTING.md` or `.github/copilot-instructions.md` exists.
- The installed `code-review` skill (`~/.claude/skills/code-review`) is byte-identical to Matt Pocock's upstream at `bbadaa63`. It searches for `CODING_STANDARDS.md` by that name and reports only.
- Ruff selects `["E4", "E7", "E9", "F"]`. TypeScript has `tsc` with `"strict": true` and no ESLint or other TS linter.
- `npm run check` runs `ruff format --check`, `ruff check`, actionlint, `tsc`, `check_migrations.py`, `check_ci_diff.sh` (em dashes and agent co-author trailers) and the tests.
- ADR 0006 holds the fixture rules (real captures, expected values read off the page, no request tokens). `docs/agents/issue-tracker.md` holds the evidence labels and the acceptance-ticking rules.

**Inference** (each item is a candidate for an issue, not a decision):

1. **Name and length.** Use `CODING_STANDARDS.md` at the repository root, because that is the name the installed skill looks for. Aim for the 50 to 130 lines the real files use, and add pointers only well before 1,000 lines. Since only the review agent reads it, the 200-line `CLAUDE.md` budget does not apply, but sprawl still costs attention.
2. **Preamble that states scope and precedence.** Follow formbricks and reactive-resume: open by saying the file holds judgement calls for review. Name what the tools own (the `npm run check` steps above). State that an ADR wins for its area, that `docs/agents/issue-tracker.md` owns evidence and acceptance, and that `AGENTS.md` owns implementer workflow.
3. **Link, do not copy, ADR 0006 and the issue-tracker rules.** The reviewer is a skill reading repository files, so pointers work, and copying would create the trl-style sync risk. Copilot's no-links limit and Code Review's root-only include limit apply only if the repository later adopts one of those services. This repository is public and the Code Review service needs a Team or Enterprise plan, so it should not drive the format now.
4. **Rule shape.** One rule per bullet or short section: an imperative rule; a one-clause reason (the "why" Matt Pocock says to cache); a path scope where it applies (`src/` Python Worker, `frontend/` TypeScript, `migrations/`, `tests/`); and a severity label, either hard (blocking, cite the rule) or judgement call. Add a good and bad example only where a short snippet removes ambiguity. An origin pointer (`#202`) is optional and helps later pruning, but no source asks for it.
5. **Move mechanical rules into checks first.** Ruff's `E4/E7/E9/F` leaves out most of what other repositories hand to a linter: import order, bugbear patterns, pyupgrade. The frontend has no linter at all. By Matt Pocock's rule, any proposed mechanical rule (banned API, import shape, file location) should become a ruff rule, a small script in `check_ci_diff.sh` or a TS lint step, not prose. A short "Awaiting automated enforcement" section, as in formbricks, can hold rules until a check lands. Which ruff rule sets to add is a separate decision with its own cleanup cost. I did not measure how many existing violations each set would raise.
6. **Report, do not commit, for the standards reviewer.** The installed skill reports. `AGENTS.md` requires code changes to go through a pull request that the captain merges, and acceptance boxes ticked with evidence. A reviewer that commits judgement-call fixes would make decisions that the issue process routes to the captain. If fixes are automated later, use the split pattern: a fresh implementer pass (as `implement-spec` does) acts only on hard, rule-cited findings, and judgement calls stay as comments.
7. **Unverified.** Whether the `no-mistakes` pipeline's review step reads `CODING_STANDARDS.md`. I did not check its configuration. If it does not, the file reaches only `/code-review` runs.

## Index note

`research/README.md` has a "Delivery and operations research" section; this file belongs there.
