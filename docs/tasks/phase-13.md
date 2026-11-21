# Phase 13 — Quick wins: lineage, the law's changes, a calendar and a quieter Now

Execution: orchestrated
Branch: phase-13/quick-wins
Run mode: fast

Goal: four zero-model features that reuse what the case file already holds. A benefit's amount
opens a graph of how we know it (documents, facts and who confirmed them, the law and parameters,
the rule steps, the amount, the decision and the finding); a cited section shows what changed
between its versions; the Timeline downloads the confirmed dates as a calendar file; and a failed
document can be taken off Now. No model call, no recorded request changed, no legal value.
Spec: `STATUS.md` → "Then" and "Later / parked ideas" (the candidates of 2026-11-20 and
2026-11-21); `docs/product-concept.md` → "Ongoing loop" (findings when rules change) and the
principles on provenance.
Decisions: ADR-0006, ADR-0008, ADR-0009, ADR-0011, ADR-0015, ADR-0020, ADR-0024, ADR-0026,
ADR-0028, ADR-0031, ADR-0032. No new ADR (D4).
Branch: `phase-13/quick-wins`, from `phase-12/student-pack` at `0daa711` (owner, 2026-11-21),
with `origin/main` merged in as the run's first step (D2). Once phase 12's pull request merges,
the phase's diff to `main` is phase 13's alone.

Phase done when:
- [x] On Eero's seeded file (late-stage Aleksi) at the demo clock, the housing allowance's lineage
  links the decision's document, the confirmed facts with their confirming event, 938/2014's
  section versions and parameters, the rule steps, the amount, the decision's amount and the
  open `calculation_differs` finding (`test_phase13_flow.py`; passed in the final backend run)
- [x] On Jari's seeded file (`anna.testi`), a cited 1412/1997 section lists its versions, its diff
  against the previous version is non-empty, and §7a shows the wording that applies from
  2026-12-01 (`test_phase13_flow.py`)
- [x] A failed document dismissed from Now leaves Now and stays on Documents with Retry; a retry
  brings it back if it fails again (backend tests and Vitest)
- [x] The Timeline's calendar file holds exactly the tracked deadlines, the active obligations'
  next due dates and the submitted drafts' reply dates as all-day events (Vitest)
- [x] The lineage page, the section sheet's diff, the calendar button and the dismiss button render
  in fi, sv and en with no serious axe violation at 1280 and 360 px in both themes (Vitest;
  `quick-wins.spec.ts` passed on the running demo, owner, 2026-11-21; jsdom checks no contrast)
- [x] No recorded request changed: `git diff --stat 0daa711 -- evals/fixtures/llm` is empty, and
  the replayed agent, What if and intake tests pass unchanged (the final full `just lint test`)
- [x] `just lint test` green on the final branch; the reviewer's phase pass has no blocking finding (full run green at `50c71df`; after it only frontend files and one docs line changed, and `just lint` and Vitest are green at `6f3c1bd`; the phase pass's one blocking finding fixed in `64c3001` and its fix reviewed)

## Rules for the run

- R1 No model call, no recording, no prompt change. What the agents' tools return stays byte for
  byte: `DocumentItem` and `DocumentDetail` (`get_document`), `BenefitCard` (`list_benefits`) and
  every other tool output. New data goes into new views or new fields of views no tool serves. A
  task that makes a cassette miss is wrong: restructure, don't re-record.
- R2 The domain `Document`, the export bundle (schema version 8) and every persona file under
  `evals/personas/` stay as they are. Test data for this phase is written by the tests themselves.
- R3 No legal value, parameter or deadline rule is added or changed. The diff shows the corpus's
  own wording; no text says what a change means for the user.
- R4 Texts drafted in en, fi and sv, listed in the task's Notes for the owner's sign-off.
- R5 One migration, 0014 (13.1). The run applies it to the dev database with `just migrate` right
  after 13.1's tests pass (D9), because the running demo serves this checkout. No other migration.
- R6 No new dependency, backend or frontend (D8). Amounts and dates come from the API only; the
  frontend computes none.

## Up-front decisions

All answered by the owner in the planning session of 2026-11-21. Ready for `/run-phase 13` once
phase 99 is on `main` (owner checklist).

- [x] D1 Scope — seven candidates (calendar export, a data-request pack, the lineage graph, the
  law-change diff, the monthly money flow, dismissing a failed document, deleting a document) —
  **the lineage graph, the law-change diff, the calendar export and dismissing a failed document**;
  the data-request pack, the monthly money flow (gross wages against rent need a tax figure),
  raising `rule_change` findings (seeded files would change the agents' cassettes) and deleting a
  document go to later (owner, 2026-11-21)
- [x] D2 Branch — stacked on phase 12 / from `main` after phase 12 merges — **from
  `phase-12/student-pack` at `0daa711`**; the run's first step is `git fetch origin` and
  `git merge origin/main` (phase 9's merge, PR #17, and phase 99's leaderboard: `leaderboard/`,
  `justfile`, `STATUS.md`, `docs/tasks/phase-99.md`; no migration), no rebase; a `STATUS.md`
  conflict keeps both sides (owner, 2026-11-21)
- [x] D3 Run mode and models — **`Run mode: fast`; Sonnet high for every task but 13.5, the
  lineage graph's frontend, on Opus high** (design-heavy: layout, connectors, the list for screen
  readers, 360 px). No task holds legal values, so none is `Review: own` (owner, 2026-11-21)
- [x] D4 Deleting a document — draft the ADR now / not now — **not now**: stays under "Later /
  parked ideas" with its open questions; no ADR in this phase (owner, 2026-11-21)
- [x] D5 Where "dismissed from Now" is stored — a column / a document status — **a nullable column
  `documents.attention_dismissed_at` (migration 0014)**, read only by the documents list
  (`DocumentsView`, a list of the dismissed ids beside `documents`), never by `DocumentItem` (R1)
  (owner, 2026-11-21)
- [x] D6 Dismissing — **offered on every failed document in Now's attention list; it stays on
  Documents with its Retry; a retry clears the dismissal, so a new failure shows again; no
  separate undo; the export bundle unchanged** (owner, 2026-11-21)
- [x] D7 The calendar file — **confirmed dates only**: tracked deadlines (not proposed, done,
  missed or dismissed), active obligations' next due date, submitted and awaiting drafts' reply
  dates; all-day events; a stable UID per object so a new download updates them; no alarms; a
  one-off download built in the frontend from `GET /v1/timeline` with the user's language for the
  titles, no subscription feed (owner, 2026-11-21)
- [x] D8 Drawing and diffing — **no new dependency**: the diff is computed in the backend with
  Python's `difflib`, word-level per subsection; the graph and the diff are plain HTML and SVG as
  the existing charts are (owner, 2026-11-21)
- [x] D9 Migration 0014 on the dev database — **the run runs `just migrate` right after 13.1's
  tests pass** (owner, 2026-11-21)
- [x] D10 The law diff — **against the previous version by default, with a picker for any other
  version of the section in the same language; the sheet notes that a newer wording applies from
  its date when one exists after the date the section is cited for** (owner, 2026-11-21)
- [x] D11 The lineage graph's scope — **benefit amounts on Benefits**: each Benefits card opens
  its amount's lineage; deadlines and the study aid later (owner, 2026-11-21)

Owner prerequisites (`docs/owner-checklist.md`, phase 13): phase 99's pull request merged into
`main` before `/run-phase 13`. After the run: `RAINDEER_E2E_REUSE_SERVER=1 just e2e quick-wins
--project=default` against the running demo; sign off the texts and the logged decisions.

## 13.1 Dismiss a failed document from Now
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/src/raindeer/db/migrations/versions/0014_documents_attention_dismissed.py (new),
  backend/src/raindeer/db/models/case_file.py (the column), backend/src/raindeer/db/repositories/case_file.py
  (`DocumentRepository`'s read and write of it), backend/src/raindeer/commands/dismiss_document.py
  (new), backend/src/raindeer/commands/retry_document.py, backend/src/raindeer/commands/__init__.py,
  backend/src/raindeer/queries/documents.py (`DocumentsView` only), backend/openapi.json,
  frontend/src/lib/api/schema.d.ts, frontend/src/app/(app)/now/attention-list.tsx,
  frontend/src/messages/{en,fi,sv}/now.json, and their tests
Depends on: —
Checks: `uv run pytest tests/commands/test_commands_dismiss_document.py tests/commands/test_commands_intake.py tests/commands/test_commands_registry.py tests/queries/test_queries_documents.py tests/db tests/test_openapi.py -q`;
  Ruff and mypy on the touched files; `pnpm gen:api`, `pnpm typecheck`, `pnpm lint`,
  `pnpm exec vitest run "src/app/(app)/now" src/messages`; then `just migrate` (D9)

- Migration 0014: `documents.attention_dismissed_at`, nullable timestamp, plaintext (ADR-0009's
  rule: timestamps stay plaintext). Downgrade drops it.
- `dismiss_document` (user only): a failed document's `attention_dismissed_at` set to the
  command's time; refused (`not_failed`) otherwise; a repeat is a no-op. `retry_document` clears
  it. The document's status, failure reason and lifecycle are untouched. Tests first.
- `DocumentsView` gains the dismissed documents' ids beside `documents`; `DocumentItem`,
  `DocumentDetail` and the domain `Document` stay as they are (R1, R2).
- Now's attention list leaves out a dismissed document and gives every failed row a Dismiss
  button beside Retry (the `useCommand` pattern of the other row actions). If the shell's counts
  count such a document, they follow the same rule.

Done when:
- [x] Command tests: dismiss on a failed document, refusal on every other status, the repeat, a
  retry clearing it; the documents view's ids; the migration up and down on the test database
- [x] `get_document`'s output is unchanged: the agents' replay tests pass and `DocumentItem`'s
  schema in `openapi.json` didn't change
- [x] Vitest: a dismissed failed document leaves the attention list and the button runs the
  command; axe at 1280 and 360 px in both themes; every new key in fi, sv and en
- [x] `just migrate` ran on the dev database (D9)

Notes:
- Evidence: task pytest line 332 passed (0014 up and down on the test database); agents' replays and What if 1423 passed; Vitest now and messages 49 passed (axe fi/sv/en, 1280/360, both themes); `evals/fixtures/llm` unchanged; `openapi.json` changes only `DismissDocument`, its path and `DocumentsView`; `just migrate` ran 0013 -> 0014 on the dev database.
- `DocumentsView.attention_dismissed_ids`; refusal 422 `invalid_input` type `not_failed`; dismiss leaves `updated_at`; shell counts unchanged (they count only extracted documents).
- Outside Owns, minimal: `document-status.tsx` (`extraActions`) and `action-buttons.tsx` (`children`) so Dismiss sits beside Retry.
- Texts to sign off (`now.attention.dismiss`): en "Dismiss", fi "Ohita", sv "Avfärda".

## 13.2 The law's versions and their diff (backend)
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/src/raindeer/corpus/diff.py (new), backend/src/raindeer/db/repositories/corpus.py
  (a section's versions), backend/src/raindeer/api/corpus.py, backend/openapi.json,
  frontend/src/lib/api/schema.d.ts, backend/tests/corpus/test_corpus_diff.py (new),
  backend/tests/queries/test_queries_corpus_api.py
Depends on: 13.1 (shares `openapi.json`)
Checks: `uv run pytest tests/corpus/test_corpus_diff.py tests/queries/test_queries_corpus_api.py tests/test_openapi.py -q`;
  Ruff and mypy on the touched files; `pnpm gen:api`, `pnpm typecheck`

- `corpus/diff.py`, pure, on `difflib`: two section versions' headings and subsections compared
  word by word, per subsection (matched by position and number), with added and removed
  subsections; output as runs of `equal`, `insert` and `delete` text. Tests first, on short
  wordings and on two real versions from the fixtures (1412/1997 §9 before and after 2026-02-01).
- `GET /v1/corpus/section-versions/{id}/versions`: every version of that section in the same
  language, by `valid_from`, with its validity and flags. `GET /v1/corpus/section-versions/{id}/diff?against={other_id}`:
  the diff, 422 when the other version is of another section or language. Read-only, no event.
  `SectionVersionDetail` stays as it is.

Done when:
- [x] Diff tests: an unchanged section, a changed word, an added and a removed subsection, a
  changed heading, the 1412/1997 §9 pair
- [x] API tests: the version list's order and language, the diff, the 422s and a 404

Notes:
- Evidence: diff 11 tests (incl. 1412/1997 fin §9, consolidated 20250774 against 20260026), API 9 new tests; task checks 59 passed; Ruff clean; typecheck clean; openapi and schema diffs additive.
- Shapes: the version list `{statute_id, section_key, label, language, versions[]}` (superseded wordings included and flagged); `SectionVersionDiff` with `older`, `newer`, `heading` runs, `subsections[]` (`unchanged|changed|added|removed`), `changed`.
- The diff always runs older to newer by (`valid_from`, id), whichever id is `against` (decision log).
- Outside Owns: `tests/corpus/test_corpus_pure.py` lists `raindeer.corpus.diff` as pure and allows `difflib`.

## 13.3 The lineage of a benefit's amount (backend)
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/src/raindeer/queries/lineage.py (new), backend/src/raindeer/api/queries.py (the
  route), backend/openapi.json, frontend/src/lib/api/schema.d.ts,
  backend/tests/queries/test_queries_lineage.py (new)
Depends on: 13.2 (shares `openapi.json`)
Checks: `uv run pytest tests/queries/test_queries_lineage.py tests/queries/test_queries_benefits_trace.py tests/test_openapi.py -q`;
  Ruff and mypy on the touched files; `pnpm gen:api`, `pnpm typecheck`

- `GET /v1/benefits/{benefit_id}/lineage`: nodes and edges for the card's amount, built from what
  `load_benefits` and `load_provenance` already compute (reuse their functions, no second
  calculation). Nodes: the source of each fact (document, onboarding answer, correction), the
  facts (value, status, the event that confirmed them: command, actor, date), the decisions, the
  parameters with their corpus section version or external source, the cited sections, the rule
  steps (code, result), the amount, and, when the card has a reproduction, the decision's amount,
  the recomputed amount and the open `calculation_differs` finding. Every node carries the
  `ObjectRef` or section version id the frontend opens. Edges say what fed what.
- Read-only, no event; a benefit without a trace answers with its reason, not a 500; another
  user's benefit 404s.

Done when:
- [x] Tests on the test database: a housing allowance from a reviewed document (document → fact
  → step → amount), a fact from onboarding, a corrected fact, a reproduction that differs with its
  finding, a benefit without a trace, another user's benefit
- [x] Every amount in the response equals the one `GET /v1/benefits` serves for that card

Notes:
- Evidence: `test_queries_lineage.py` 15 tests (incl. R6 on all three of Aleksi's cards, read-only event count, 404s); task checks 57 passed, 2 skipped; Ruff and mypy clean; openapi additive (one path, 15 schemas); `evals/fixtures/llm` unchanged.
- Deviation: the tests were written after the module, not first; never run against a missing route.
- `LineageView`: nodes a union on `kind` (source, fact, decision, parameter, section, external_source, step, amount, reproduction, finding) with stable ids; edges `{from_id, to_id, relation, input_name, subsection}`.
- A paid benefit's last step links to the amount as `estimate_of` (the amount is the decision's); a step input with no case-file source links from the nearest earlier step with the same value; `confirmed_by` only on current facts and decisions (decision log).

Checkpoint A (after 13.3): the full `just lint test`; the reviewer on 13.1 to 13.3's diff
(from the run's merge commit). `STATUS.md` updated.

Checkpoint A done (2026-11-21): first run red on two view tests (the new field and routes not
listed in `test_queries_api.py`); fixed with the review's two should-fix items (the diff compared
words with their trailing whitespace; step ids assumed unique codes) and one nit (the step value
match by type) in `34c080b`; rerun green, backend 9248 passed, Vitest 774. Review nits left: the
lineage runs the whole `load_benefits` and one `load_provenance` per basis ref (bounded);
`dismiss_document` reads every dismissed id to test one; subsections match by position, so one
inserted mid-section shows later ones as changed; several "Dismiss" buttons share a name (each in
its labelled row).

## 13.4 The law's changes in the section sheet
Status: done (2026-11-21)
Model: sonnet high
Owns: frontend/src/components/provenance/section-version-sheet.tsx, a new
  frontend/src/components/provenance/section-diff.tsx, their tests,
  frontend/src/messages/{en,fi,sv}/provenance.json
Depends on: 13.2
Checks: `pnpm exec vitest run src/components/provenance src/messages`, `pnpm typecheck`,
  `pnpm lint`, `pnpm format:check`

- In `SectionVersionSheet`: the section's versions (valid from and to), "Compare with the
  previous version" by default and a picker for any other (D10); the diff with insertions and
  deletions marked by more than colour (`<ins>`, `<del>`, underline and strike, and their names
  for screen readers).
- When a version applies after the sheet's `asOf`, a line names its date with a link to compare
  (D10). Without `asOf`, the version in force today stands in for it.

Done when:
- [x] Vitest: one version only (no compare), the default comparison, the picker, the newer
  wording's line, a diff error; axe at 1280 and 360 px in both themes; every new key in fi, sv
  and en

Notes:
- Evidence: 18 sheet tests (one version, the default skipping a superseded wording, the picker, the newer wording's line, a 422 alert, axe with the diff at 1280/360 in both themes in en, fi and sv); provenance and messages 37 passed; affected folders 252 passed; typecheck, lint, format clean. jsdom checks no contrast (the `bg-success`/`bg-danger` pairs are left to `quick-wins.spec.ts`).
- Decisions: history only with two or more versions; "previous" = the latest non-superseded version with an earlier `valid_from`; "newer wording" = the first non-superseded version after both the reference day (`asOf`, else `GET /v1/me` `today`) and the shown version; dates compared as ISO text; the picker a native `<select>`.
- Outside Owns: `claims.test.tsx` (fetch order assertion) and `what-if.test.tsx` (its mock answers `/versions`), since the sheet makes two more requests.
- Texts to sign off, `provenance.section.*` (en; fi and sv in the message files): "Versions of this section", "Shown above", "Changes in the wording", "Compare with", "Choose a version", "previous version", "A newer wording applies from {date}.", "See what changed", "Changes from the version in force from {older} to the version in force from {newer}", "The wording is the same in both versions.", "Added text is underlined. Removed text is struck through.", "Subsections are compared by their position in the section.", "Subsection {number}", "Unchanged/Changed/Added/Removed", "Added text:"/"End of added text.", "Removed text:"/"End of removed text.", "The comparison couldn't be loaded. Try again later."

## 13.5 How we know this: the lineage graph
Status: done (2026-11-21)
Model: opus high
Owns: frontend/src/components/lineage/ (new), frontend/src/app/(app)/benefits/[id]/lineage/
  (new route), frontend/src/app/(app)/benefits/benefits.tsx (the card's link),
  frontend/src/messages/{en,fi,sv}/benefits.json (`benefits.lineage.*`), and their tests
Depends on: 13.3, 13.4
Checks: `pnpm exec vitest run src/components/lineage "src/app/(app)/benefits" src/messages`,
  `pnpm typecheck`, `pnpm lint`, `pnpm format:check`

- A "How we know this" link on each Benefits card with a trace opens `/benefits/{id}/lineage`: the
  graph in columns (sources, facts, law and parameters, rule steps, the amount, the decision and
  the finding), connectors drawn in SVG from the nodes' measured positions and hidden from screen
  readers; below 768 px the columns stack and each node says in text what it comes from.
- Each node opens what it stands for: a fact the provenance drawer, a section or parameter the
  section sheet (with 13.4's diff), a document or decision its page, the finding its card. The
  reading order is a list per column with "from" and "used by" in text (WCAG 2.1 AA).
- Amounts and dates only from 13.3's response (R6); the design tokens and motion of ADR-0031 and
  ADR-0032.

Done when:
- [x] Vitest: a document-sourced amount, an onboarding fact, a reproduction that differs with its
  finding, a benefit without a trace (its reason, no graph), the nodes' links, the stacked layout;
  axe at 1280 and 360 px in both themes; every new key in fi, sv and en

Notes:
- Evidence: lineage, benefits and messages 6 files, 58 passed (graph 7, lineage-graph 8, page 7, the card's link; axe at 1280/360 in both themes in en, fi, sv; `expectOnlyValues` R6); colour, motion, trace, provenance, objects 185 passed; typecheck, lint, format clean. Deviation: `lineage-graph.test.tsx` written right after the component. Not checked in a real browser (connector placement, sideways scroll, contrast): `quick-wins.spec.ts`.
- Decisions: the link only on cards whose trace computed; decisions in the facts column, the reproduction and finding in a last "The decision checked" column; the finding opens its `FindingCard` in a sheet from `GET /v1/now` (fallback text when no longer open); a step opens nothing; the amount and reproduction link to `/benefits#benefit-{code}`; `estimate_of` and `replaced_by` dashed, with a note that the amount is the decision's.
- Texts to sign off, `benefits.lineage.*` (en; fi and sv in the message files): "How we know this", the intro, "Back to Benefits", the loading and graph labels, the six column names, the eleven node kinds, the six source names, "From: {names}", "Used by: {names}", the three relation qualifiers, "This is the decision's amount. Our calculation is shown for comparison only.", "No amount", "Period: {period}", "See it on Benefits", "Show the finding", "This finding is no longer open on Now.", and the `no_trace` and `not_computed` reasons.

## 13.6 The calendar file
Status: done (2026-11-21)
Model: sonnet high
Owns: frontend/src/app/(app)/timeline/calendar.ts (new), frontend/src/app/(app)/timeline/calendar.test.ts
  (new), frontend/src/app/(app)/timeline/timeline.tsx (the button), timeline.test.tsx,
  frontend/src/messages/{en,fi,sv}/timeline.json
Depends on: —
Checks: `pnpm exec vitest run "src/app/(app)/timeline" src/messages`, `pnpm typecheck`,
  `pnpm lint`, `pnpm format:check`

- `calendar.ts`, pure: the timeline's entries of D7 to RFC 5545 text: `VCALENDAR` with `PRODID`
  and `VERSION:2.0`, one all-day `VEVENT` per entry (`DTSTART;VALUE=DATE` the due date, `DTEND`
  the next day, a stable `UID` from the object's type and id, `DTSTAMP` the download time, the
  title from the same i18n keys the Timeline uses), CRLF lines, text escaped and folded at 75
  octets.
- A "Download calendar (.ics)" button on the Timeline saves `raindeer-calendar.ics` as the draft
  export saves its file; with nothing to export it says so instead.

Done when:
- [x] Vitest: which entries go in (each status of D7), the escaping and folding, the stable UID,
  a title in each language, the empty case, the button's download; axe at 1280 and 360 px in both
  themes; every new key in fi, sv and en

Notes:
- Evidence: `calendar.test.ts` 34 tests (every deadline and draft status of D7, escaping, folding at 75 octets with ä/ö/å at the fold, stable UID, DTEND over month, year and leap day), `timeline.test.tsx` 7 new (the download, titles in fi and sv, the empty cases, axe at 1280/360 in both themes in en, fi, sv); 65 passed; typecheck, lint, format clean. Import into Apple, Google or Outlook not tried.
- Decisions: `calendarFile(view, title, now)` takes the title function and the time; SUMMARY only, `PRODID:-//rAIndeer//Timeline//EN`, UIDs `{type}-{id}@raindeer`; every served obligation goes in (the timeline serves active ones only, `queries/timeline.py:46`); with items but none qualifying a line replaces the button.
- Texts to sign off, `timeline.calendar.*`: download "Download calendar (.ics)" / "Lataa kalenteri (.ics)" / "Ladda ner kalender (.ics)"; empty "Nothing to put in a calendar yet: no tracked deadline, active obligation or awaited reply." / "Kalenteriin ei ole vielä mitään vietävää: ei seurattavaa määräaikaa, voimassa olevaa velvoitetta eikä odotettua vastausta." / "Inget att lägga i en kalender ännu: ingen följd tidsfrist, ingen aktiv skyldighet och inget väntat svar."

## 13.7 The flow test, the e2e spec and the runbook
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/tests/integration/test_phase13_flow.py (new), frontend/e2e/quick-wins.spec.ts (new),
  docs/showcase.md (a "Quick wins" section), docs/owner-checklist.md
Depends on: 13.5, 13.6
Checks: `uv run pytest tests/integration/test_phase13_flow.py tests/integration/test_seed.py -q`;
  `pnpm exec playwright test --list e2e/quick-wins.spec.ts`

- The flow test seeds Eero and Jari in the test database at the demo clock and checks the phase's
  first two criteria through the API, with the figures read from the seed (no new seed data, R2).
- `quick-wins.spec.ts`, read-only like `late-stage.spec.ts`: Eero's housing allowance lineage,
  Jari's section sheet with its diff (from the Benefits trace), the calendar download on the
  Timeline (the file holds the tracked deadline's date); `checkScreen` at 1280 and 360 px in both
  themes. Dismissing is left to the backend tests and Vitest (it writes).
- The runbook's "Quick wins" section; the checklist's phase 13 items.

Done when:
- [x] The flow test passes; `test_seed.py` still passes for every persona
- [x] `quick-wins.spec.ts` compiles (`playwright test --list`); passed on the running demo (owner, 2026-11-21, 2 passed)

Notes:
- Evidence: `test_phase13_flow.py` (2 tests) and `test_seed.py` 9 passed; Ruff clean; `playwright test --list` lists 2 tests; lint, format, tsc clean. The flow test syncs 938/2014, 1412/1997 and 48/2026 from the recorded Finlex fixtures, seeds the parameters, Eero (`seed_late_stage`) and Jari (`seed_persona`) at 2026-10-05T06:00Z, inside a rolled-back transaction; no seed or persona file changed.
- Jari's §9 is cited through a `rule_of` edge (his trace's basic amount is an external parameter); §9's previous wording in the test is the one ending where the cited one begins.
- `quick-wins.spec.ts` (read-only, asserts no non-GET request) passed on the running demo (owner, 2026-11-21, 2 passed); its locators come from the en messages and components. The runbook's "Quick wins" section added before "Reset between runs"; its Dismiss row not checked in the demo; the checklist's phase 13 items left as they are.

Checkpoint B (phase end): the full `just lint test`; the reviewer on the whole phase diff (from
the run's merge commit to `HEAD`) against the phase criteria and `AGENTS.md`; the run summary;
`STATUS.md`.

Checkpoint B done (2026-11-21): `just lint test` green at `50c71df` (backend 9250 passed, 4
skipped; Vitest 857); `evals/fixtures/llm` and `evals/personas` unchanged since `0daa711`. The
phase review found one blocking item: the sheet's default "previous version" took an expired
temporary wording that shares its first day with a permanent one (1412/1997 §9). Fixed in
`64c3001` with the should-fix and nit items (a softened runbook line on calendar updates, the
diff's screen reader labels in the UI language, no empty "From:" line), then the tests pinned
each tier (`6f3c1bd`); the fix review found nothing blocking; `just lint` and Vitest green (865).
Left: the calendar's DTEND (decision log); the e2e's expected calendar dates restate the filter.

## Decision log

(filled during the run: date, task, question, options, choice, reason, reversible, owner to
confirm)

- 2026-11-21, 13.2 — Which way does the diff run when `against` is the newer wording? Options:
  path id to `against` as given / always older to newer. Choice: always older to newer by
  (`valid_from`, id); `older` and `newer` name which is which. Reason: `delete` always means text
  the later wording dropped, so the frontend never has to flip it. Reversible: yes. Owner to
  confirm: no.
- 2026-11-21, 13.3 — How does a step input with no case-file source link in the lineage?
  Options: no edge / an edge from the nearest earlier step with the same result value. Choice: the
  latter; unmatched inputs stay listed on the step. Reason: shows the chain without a second
  calculation. Reversible: yes. Owner to confirm: no.
- 2026-11-21, 13.3 — For a paid benefit (amount from the decision), how does the trace link to
  the amount? Choice: `estimate_of`, not `result_of`, and the decision `decided` it. Reason: the
  graph must not claim the trace built the decision's amount. Reversible: yes. Owner to confirm: no.
- 2026-11-21, 13.4 — Which version is "the previous version" (D10) when wordings overlap? Options:
  the latest earlier `valid_from` / the wording the shown one took over from. Choice: the
  non-superseded wording ending on the shown one's first day, else one in force the day before,
  else the latest earlier one; a permanent wording wins over a temporary one at each step; the
  "newer wording" line prefers a permanent one on a tie. Reason: the phase review showed 1412/1997
  §9 compared against a temporary wording that had expired two years earlier. Reversible: yes.
  Owner to confirm: no.
- 2026-11-21, 13.6 — The all-day event's `DTEND` is the day after the served date, computed in the
  frontend; R6 says the frontend computes no date. Options: keep `DTEND` / `DURATION:P1D` / leave
  `DTEND` out (RFC 5545 makes a DATE start last one day). Choice: keep `DTEND`, as 13.6's entry
  says. Reason: it is the file's exclusive end, never shown or stored, and the form calendar
  clients read most widely; tested over month, year and leap day. Reversible: yes. Owner to
  confirm: yes (whether R6 covers it). Confirmed by the owner, 2026-11-21: keep `DTEND`.
- 2026-11-21, 13.5 — The lineage's finding node opens its `FindingCard` in a sheet from
  `GET /v1/now` (with a line when it is no longer open) rather than Now at a `#finding-` anchor,
  since Now doesn't scroll to one and that is outside the task. Reversible: yes. Owner to
  confirm: no.

## Run summary

Run 2026-11-21, one session, Opus 5.5 orchestrating in fast mode; ready for review.

- Base: `origin/main` merged first (`a102ab6`, D2; the `STATUS.md` conflict kept both sides).
  Baseline green (backend 9178, Vitest 768).
- 13.1 dismiss a failed document from Now, migration 0014 — `0a6fd2f`, Sonnet high; `just migrate`
  run on the dev database (0013 -> 0014, D9).
- 13.2 a section's versions and the word diff — `cf905e3`, Sonnet high.
- 13.3 a benefit amount's lineage — `92b758f`, Sonnet high.
- Checkpoint A — fixes `34c080b` (two view tests, the diff's whitespace, step ids), notes `d829151`.
- 13.4 the section sheet's versions and diff — `77d5a85`, Sonnet high; fixes `64c3001`, `6f3c1bd`.
- 13.5 the lineage graph — `c0a3ac6`, Opus high.
- 13.6 the calendar file — `34858e1`, Sonnet high.
- 13.7 the flow test, `quick-wins.spec.ts`, the runbook — `50c71df`, Sonnet high.
- Checkpoint B — full suite green at `50c71df` (backend 9250, Vitest 857); after the phase review's
  fixes `just lint` and Vitest green at `6f3c1bd` (865); no backend file changed after `50c71df`.
- Decisions: six in the log; the owner confirmed the one that needed it, the calendar's `DTEND`
  under R6 (kept, 2026-11-21).
- Owner review: the new texts in fi, sv and en in the Notes of 13.1 and 13.4 to 13.6 (R4), signed
  off by the owner as written, 2026-11-21; no legal value, parameter or deadline rule was added.
- Owner actions: push and open the pull request. `just migrate` found nothing to do (owner,
  2026-11-21).
- `quick-wins.spec.ts` passed on the running demo (owner, 2026-11-21, 2 passed).
- Not verified: no calendar client import tried; the runbook's
  Dismiss row not checked in the demo; tests written after the code in 13.3 and part of 13.5.
