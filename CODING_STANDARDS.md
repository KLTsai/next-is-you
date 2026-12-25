# Coding standards

The review agent reads this file when it checks a diff. Apply each rule to the lines the diff adds or changes. Treat code that the diff leaves untouched as out of scope.

- **Tooling owns the mechanical rules.** Everything `npm run check` enforces (formatting, lint, types, migrations, diff hygiene) needs no report.
- **ADRs win in their area.** Tests that read a hospital page follow [ADR 0006](docs/adr/0006-real-hospital-captures-are-test-fixtures.md). When a rule here conflicts with an ADR, the ADR wins and the rule needs fixing.
- **Evidence rules live in the tracker docs.** What a pull request must show (red proof, proof by kind of change, flaky browser tests) is in [`docs/agents/issue-tracker.md`](docs/agents/issue-tracker.md). Domain names in code and test names follow [`GLOSSARY.md`](GLOSSARY.md).

Each rule below names its scope, its kind, and the history that earned it. A **hard** rule is a violation whenever the diff breaks it. A **judgement** rule is a call the reviewer weighs against the surrounding code and reports as a suggestion.

Keep this file under 150 lines. A new rule enters only with a link to the miss that earned it, and once the file is near the limit, a rule leaves first (deleted, or turned into a check).

## Tests

### 1. Assert through the public interface

A test observes behaviour through what the module under test exposes: its return value, the HTTP response, the message handed to a fake at the system edge. Read state back through the same public interface a caller would use.

- Why: a test that reads a private attribute or queries storage directly passes as long as the internals look right, and breaks on a refactor that keeps behaviour intact.
- Scope: `tests/`, `frontend/test/`.
- Kind: hard.
- Check: `scripts/check_test_hygiene.py` (run by `npm run lint`) fails on a private name taken from another module and on a SQL `SELECT` in a `test_*.py` module; its allowlist holds the violations that predate it.
- History: tests read `gate._hospital_reader`, `repository._store` and `gate._save_ledger`, and patch `delivery_state._read_*` functions.

### 2. Write expected values as literals the reader can check by hand

Spell out the expected time, count or text in the test. Derive nothing from the same formula the code uses.

- Why: an expected value computed the way the code computes it passes by construction, so a wrong formula stays green. ADR 0006 applies this to parsers; this rule extends it to scheduling, reminders and every other calculation.
- Scope: `tests/`, `frontend/test/`.
- Kind: hard.
- Example: a reminder 30 minutes before a 10:00 visit asserts `09:30`, never `visit_time - timedelta(minutes=30)`.
- History: hand-built NTUH pages "proved nothing" (#202, replaced in #243).

### 3. Fake only at the system edge

Replace D1, the Durable Object storage, LINE, hospital HTTP, the clock and randomness. Run this repository's own modules for real.

- Why: a fake of our own module tests the fake. The real collaborator is cheap to run and catches the bugs that live between modules.
- Scope: `tests/`.
- Kind: hard.
- History: `monkeypatch` replacing internal functions in `test_delivery_state.py` and `test_ntuh_detail_reading.py`.

### 4. One shared fake per edge

Each system edge has one fake, defined in a shared test helper module (such as `tests/local_d1.py` or `tests/conftest.py`) and used everywhere. Extend that fake when a test needs more of it.

- Why: copies drift apart, so two tests of the same behaviour can disagree about what D1 does.
- Scope: `tests/`.
- Kind: judgement.
- Check: `scripts/check_test_hygiene.py` fails when a test imports from a `test_*` module, so a shared helper has to live in a helper module. `tests/test_reader_protocols.py` holds every reader double to its Protocol; a double that implements only part on purpose is listed, with its reason, in `PARTIAL_DOUBLES` in `tests/reader_conformance.py`.
- History: an in-memory D1 stand-in was redefined in about ten test modules until #276 gathered it into `tests/local_d1.py`.

## Modules

### 5. Reach an external system through a Protocol port

Code that talks to a new external system depends on a `typing.Protocol` and receives the implementation from its caller, following `HospitalReader`, `SqlStore` and `LineSender`.

- Why: the port is the seam tests fake (rule 3) and the place a second hospital or provider plugs in (ADR 0002, ADR 0003).
- Scope: `src/`.
- Kind: judgement.

### 6. Keep test doubles out of production modules

Production modules hold production code. A double that the local test runtime must load lives in its own module, named for that purpose, and is selected only by test configuration.

- Why: a double inside a production module ships with every deploy and blurs which path runs live.
- Scope: `src/`.
- Kind: judgement.
- History: `_TestHospitalReader` and `_TestLineTransport` sat inside `src/next_is_you/send_gate.py` until #301 moved them to `src/next_is_you/local_test_runtime.py`.

### 7. Remove a concept everywhere at once

When a diff removes a value, enum member, route or table, the same diff removes its uses in tests, fixtures, frontend text and docs.

- Why: leftovers compile and pass until another branch merges, then fail far from the change that caused them.
- Scope: whole repository.
- Kind: judgement.
- History: 56fd1dc dropped a removed hospital enum that a merged integration branch still used in tests.

### 8. Give new behaviour with its own interface its own module

When new behaviour has an interface of its own, put it in a new module rather than growing a file that already runs past about 1,000 lines.

- Why: a long file costs every later reader, agent or human, the whole file to find one seam.
- Scope: `src/`, `scripts/`, `frontend/src/`.
- Kind: judgement.
- History: `ntuh_reader.py` (about 1,750 lines), `send_gate.py` and `worker.py` each pass 1,200 lines.

## Time

### 9. Take every day from Taipei time

A day in a test, such as the visit day or "tomorrow", comes from `tests/taipei_time.py`. A test never takes a day from the UTC clock (`datetime.now(timezone.utc)...date()`). An instant may be UTC, for a tick time or a timestamp; only the day is Taipei's. A test never reads a day from the machine's local clock (`date.today()`, `datetime.now()` with no zone) and never starts a browser page clock at the real time: `page.clock.install()` takes a `time=`, and a helper that fast-forwards it starts at noon in Taipei. Production code follows the same rule: a day is a Taipei day (`.astimezone(TAIPEI).date()`, `Intl.DateTimeFormat` with `timeZone: "Asia/Taipei"`), never one taken from UTC or the browser's zone. `scripts/cloudflare_usage.py` counts UTC days on purpose, since Cloudflare's quota resets at 00:00 UTC.

- Why: every supported hospital is in Taiwan and the app decides what today is in Taipei time. Between 00:00 and 08:00 in Taipei the UTC date is still yesterday's, so a UTC "tomorrow" is the app's today and the page shows its visit-day wording.
- Scope: `tests/`, `src/`, `frontend/src/`.
- Kind: hard.
- Check: `scripts/check_test_hygiene.py` (run by `npm run lint`) fails on `.date()` taken from `datetime.now(timezone.utc)`, `datetime.now(UTC)` or `datetime.utcnow()`, on `date.today()`, `datetime.today()` and a zoneless `datetime.now()`, and on `page.clock.install()` without `time=`. In `src/` and `frontend/src/` it fails on the same UTC and local-clock days, on `toISOString().slice(0, 10)`, on `toLocaleDateString()`, `Intl.DateTimeFormat` and `getDate()` style calls without a Taipei zone. There it also fails on a UTC or local day written with `.isoformat()[:10]` or `.strftime`, on `datetime.fromtimestamp(t)` without a zone, on a `.date()` of a parameter not reassigned from a conversion, and on a formatter given `timeZone: "UTC"`; a `.astimezone(TAIPEI)` conversion passes. A deliberate exception is a `rule9-allow: utc-day` (or `local-day`) comment, with the reason, on the reported line; it covers that line only.
- History: `visit_day()` in `tests/organizer_page.py` used UTC, so two organizer page tests failed on every CI run from 00:00 to 08:00 Taipei time (#355). A run just after 00:00 Taipei failed `scroll_y == rest` because each repaint fast-forwards the page clock a minute, which moved a page started from the real time into the next day and changed its form text by one line (CI run 48342484498).
