# Phase 12 — Student pack: the study grant's income limit

Execution: orchestrated
Branch: phase-12/student-pack
Run mode: fast

Goal: a student sees how much more they can earn this year before Kela recovers study grant,
what Kela would recover if they go on as now, and the fewest months to cancel or return to avoid
it, with the 30 April return date to track. Every amount comes from a new pure engine on Kela's
published rules; the What if result shows a job's effect on the limit. Demoable on a fifth demo
account, `iida.testi`, seeded with Iida's file. No model call, no recorded request changed.
Spec: ADR-0034 (this phase's decision); `docs/product-concept.md` → "One life situation for the
MVP" (the student pack as the second vertical); Kela's pages as snapshots in
`evals/fixtures/reference/kela/opintotuki-*.txt` (read 2026-11-21).
Decisions: ADR-0011, ADR-0018, ADR-0021 (amendment 2026-11-10), ADR-0026, ADR-0027, ADR-0028,
ADR-0031, ADR-0032, and the new ADR-0034.
Branch: `phase-12/student-pack`, from `phase-9/showcase-readiness` at `e1f3836` (owner,
2026-11-21), so the diff to `main` is phase 12's alone once phase 9's pull request merges. If
phase 9 gets more commits before it merges, rebase onto its new tip.

Phase done when:
- [x] The engine reproduces Kela's figures: the 2025–2026 limit table (1 to 12 aid months), the
  recovery table's edges (374,00 → 0 months, 374,01 → 1, 2 237,00 → 1, 2 237,01 → 2, 24 607,01
  → 12) and Kela's two worked examples (12.1's cases): `test_study_aid.py`, the reviewer recomputed them by hand
- [x] On Iida's seeded file at the demo clock (2026-10-05), `GET /v1/study-aid` gives the numbers
  in 12.5's integration test, `GET /v1/now` has one `income_limit_at_risk` finding, the proposed
  deadline is due 2027-04-30, and tracking it works (`test_phase12_flow.py`, passed on the test database)
- [x] The Benefits card, the Now card and the What if block render in fi, sv and en, with no
  serious axe violation at 1280 and 360 px in both themes (Vitest; `student.spec.ts` written,
  run by the owner after the run): `study-aid.test.tsx`, `finding-card.test.tsx`, `result-student.test.tsx`; `student.spec.ts` passed twice against `just demo` (2026-11-21, after the parameter seed and two scroll boxes made focusable)
- [x] No recorded request changed: `git diff --stat e1f3836 -- evals/fixtures/llm` is empty, and
  the replayed agent, What if and intake tests pass unchanged (the final full `just lint test`): the diff is empty, the replays pass
- [x] `just lint test` green on the final branch; the reviewer's phase pass has no blocking
  finding (exit 0 at `8439072`: backend 9178 passed, 4 skipped; Vitest 750; lint, mypy, tsc, Prettier clean)

## Rules for the run

- R1 No model call, no recording, no prompt change. The extraction schema, `BenefitCode`,
  `ScenarioType`, the scenario engine and every agent tool stay as they are (ADR-0034, 1). A
  task that makes a cassette miss is wrong: restructure, don't re-record.
- R2 Iida's persona file (`evals/personas/iida.yaml`) and what `seed_persona` writes for it stay
  byte for byte: the agents' eval seeds her file. The study-aid months are seeded by a separate
  step that only the demo and the integration test call (as `seed_late_stage` does for Eero).
- R3 Legal values only from the up-front decisions and the two Kela snapshots; each goes under
  "Needs owner review" in `STATUS.md` with its quote.
- R4 Texts drafted in en, fi and sv, listed in the task's Notes for the owner's sign-off.
- R5 No migration: nothing new is stored but facts, findings and deadlines, whose tables take new
  keys and kinds as they are (`findings.kind` has no check, migration 0011).

## Up-front decisions

All answered by the owner in the planning sessions of 2026-11-20 and 2026-11-21, D8 to D14 as
recommended; ADR-0034 accepted 2026-11-21. Ready for `/run-phase 12`.

- [x] D1 Scope and split — one phase / the student pack, then the zero-model quick wins as phase
  13 — **phase 12 is the student pack; phase 13 (calendar export, a data-request pack, the
  lineage graph, the law-change diff, the monthly money flow) is planned after it if time allows**
  (owner, 2026-11-21)
- [x] D2 How the run checks — per task / at checkpoints — **`Run mode: fast`**: each task runs its
  own `Checks:`; the full suite and the review run at the two checkpoints and the phase end
  (`.claude/skills/run-phase/SKILL.md`, "Fast mode") (owner, 2026-11-21)
- [x] D3 Models — **Opus high for the engine (12.1), Sonnet high for the rest** (owner,
  2026-11-21)
- [x] D4 Branch — **from `phase-9/showcase-readiness` at `e1f3836`** (owner, 2026-11-21)
- [x] D5 The corpus — opintotukilaki ingested / Kela's pages only — **Kela's pages only**;
  parameters and citations from the snapshots, the act left for later (owner, 2026-11-21)
- [x] D6 The What if assistant — **unchanged**; teaching it the limit means prompts, an eval and
  recordings (later) (owner, 2026-11-21)
- [x] D7 Reference copies — **fetched in the planning session**: `opintotuki-tulot-korkeakoulu.txt`
  and `opintotuki-palautus-korkeakoulu.txt` (owner, 2026-11-21)
- [x] D8 The legal values (ADR-0034, 1 and 6): 1 118 EUR a month with aid, 3 355 EUR a month
  without, the 374 EUR tolerance, one month recovered per started 2 237 EUR of excess from the
  last aid month backwards, a 7,5 % surcharge rounded to the cent (half up), valid
  2025-01-01 to 2027-01-01; the 348 EUR on the same page is the 2023–2024 figure (Kela checks the
  year before last) — **as listed** (owner, 2026-11-21)
- [x] D9 The aid (ADR-0034, 2) — the student's entry / extracted — **the student's entry**: a
  periodic fact `benefits.study_aid_monthly` (study grant and housing supplement together, EUR a
  month) written by a new user command `record_study_aid` for one year's months; a month up to
  the current one is paid, a later one planned; no onboarding question (the card shows when
  `situation.main` is `student`) (owner, 2026-11-21)
- [x] D10 Income counted (ADR-0034, 3) — **per payment month: confirmed earned income plus
  `income.other_monthly` less that month's recorded aid, not below zero**; a past month without an
  earned-income fact counts as zero; the current and later months without one are estimated at
  the latest confirmed month's earned income, labelled, changeable in the preview (owner, 2026-11-21)
- [x] D11 Months to give up — **the fewest months that bring the excess to the tolerance or
  below; the smallest months first, and among equal ones planned months first (cancel), then the
  latest paid (return)**, after Kela's palautus page ("ensin niiltä kuukausilta, joilta olet
  saanut tukea vähiten") (owner, 2026-11-21)
- [x] D12 The finding and the deadline (ADR-0034, 4 and 5) — **one `income_limit_at_risk`
  finding per year while the projected excess is above the tolerance, settled by
  `recompute_benefits`; it proposes the deadline `study_aid.voluntary_return` (kind `other`, due
  30 April of the following year, not rolled; `LegalSource` on Kela's page) and carries its Track
  and Dismiss actions, as `deadline_found` does**; the deadline table's version becomes
  `2026-11-21` (owner, 2026-11-21)
- [x] D13 The demo account — **`iida.testi@example.com`, Iida's file in English** (as
  `anna.testi`), with aid 575,38 EUR in January–April and September–December 2026 (the extract's
  279,38 + 296,00), seeded by `just demo` and `just demo-reset` (owner, 2026-11-21)
- [x] D14 ADR-0034 — **accepted as written** (owner, 2026-11-21)

Owner prerequisites (`docs/owner-checklist.md`, phase 12): D8–D14 answered and ADR-0034 accepted
before `/run-phase 12`; `iida.testi` added to the running realm before the run's end (12.5's
e2e needs it, the run itself doesn't). After the run: `just demo`, then `RAINDEER_E2E_REUSE_SERVER=1 just e2e student --project=default`; sign
off the texts, the legal values and the logged decisions.

## 12.1 The study aid engine and its parameters
Status: done (2026-11-21)
Model: opus high
Review: own
Owns: backend/src/raindeer/engines/rules/study_aid.py, backend/src/raindeer/domain/fact_keys.py
  (the new key), backend/src/raindeer/corpus/parameters.yaml (four rows),
  backend/tests/engines/rules/test_study_aid.py, backend/tests/engines/rules/cases/study_aid.yaml,
  backend/tests/corpus/test_corpus_parameters.py (the count, D12 table and SNAPSHOTS)
Depends on: —
Checks: `uv run pytest tests/engines/rules/test_study_aid.py tests/corpus/test_corpus_parameters.py tests/domain -q`;
  `uv run ruff check` and `uv run ruff format --check` on the touched files; `uv run mypy src`

- Fact key `benefits.study_aid_monthly`: money, EUR a month, periodic (D9).
- Parameters, external, from `kela/opintotuki-tulot-korkeakoulu.txt`, valid 2025-01-01 to
  2027-01-01: `study_aid.aid_month_limit` 1118 and `study_aid.other_month_limit` 3355 (the
  formula line), `study_aid.limit_tolerance` 374 (the "enintään 374 eurolla" line),
  `study_aid.recovery_surcharge` 7.5 percent (the "7,5 %:n korotus" line); reviewed_by `owner`
  once D8 is answered.
- `engines/rules/study_aid.py`, pure: from the year, the clock's month, the year's facts and the
  served parameters, the per-month table (counted income, its provenance, aid, paid or planned),
  the limit, income so far, the projection (D10), the headroom (limit + tolerance − counted so
  far), the excess, the months Kela would recover and their amount with the surcharge, the
  months to give up (D11) with the limit after, and `TraceStep`s citing the two snapshots as
  external sources. An optional override: expected earned income for the estimated months, and
  months given up, for the preview. A missing parameter or no aid month gives a reason, not an
  exception.

Done when:
- [x] The twelve limits of the 2025–2026 table come out of the two parameters (table-driven): `test_study_aid.py`, 12 parametrised cases and one against the snapshot's table
- [x] The recovery edges of the phase criteria, and a cap at the number of aid months: 8 edge cases and one against the snapshot; the cap at 3 aid months
- [x] Kela's worked example: aid 279 EUR in January–May and September–December 2025 and housing
  supplement 248 EUR in September–December, income 23 500 EUR, the clock in February 2026 → limit
  20 127, excess 3 373, two months recovered (December, November) = 1 054,00 + 7,5 % = 1 133,05;
  giving up two months costs 558,00 and lifts the limit to 24 601 (case `kela-aleksi`; reviewer recomputed)
- [x] Kela's second example: the same aid, income 23 000 → two months to give up, the limit
  24 601 ("Leevi", palautus page) (case `kela-leevi`; Kela names January and February, D11's tie-break gives May and April, same amount)
- [x] Iida's case (the inputs of D13, her confirmed incomes, the clock 2026-10-05): counted so far
  18 400,00, estimated October–December 3 × 3 000,00, total 27 400,00, limit 22 364, headroom
  4 338,00, excess 5 036,00, three months recovered = 1 726,14 + 129,46 = 1 855,60, give up
  December and November (cancel) and October (return), limit after 29 075. The reviewer
  recomputes these by hand (case `iida`; the reviewer recomputed every figure)
- [x] Every trace step cites one of the two snapshots; every parameter quote passes
  `test_every_external_quote_is_in_its_snapshot` (passes; quotes verbatim, `grep -F`)

Notes:
- Checks: the task's pytest set 695 passed (700 with the onboarding catalog), Ruff and mypy clean; own review: nothing blocking, every figure recomputed by hand. `openapi.json` regenerated (`AnswerOnboarding.answers` maxItems 16 → 17, `len(FACT_KEYS)`); `schema.d.ts` unchanged.
- Outside Owns: `tests/commands/test_commands_onboarding_catalog.py` (`NOT_ASKED` gains the key, D9), `tests/corpus/test_corpus_parameters_seed.py` (42 → 46, DB test, not run), `tests/domain/test_domain_fact_keys.py`, `backend/openapi.json`.
- The engine has its own result types (`Trace` needs a `BenefitCode`, R1) and `VERSION` 2026-11-21; `RULES_VERSION` unchanged. A preview giving up a month without aid raises `StudyAidOverrideError` (12.2: 422).
- Known limits for the owner: the aid entered (grant plus housing supplement) all comes off `income.other_monthly` though Kela deducts only the opintoraha (tulot page); an `expected_earned` override is ignored when no month is estimated (12.2's preview should reject it). Decisions in the log.

## 12.2 The command, the views, the finding and the deadline
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/src/raindeer/commands/record_study_aid.py, backend/src/raindeer/commands/__init__.py,
  backend/src/raindeer/commands/recompute_benefits.py, backend/src/raindeer/commands/_benefits.py,
  backend/src/raindeer/commands/_deadlines.py, backend/src/raindeer/domain/findings.py,
  backend/src/raindeer/engines/deadlines/rules.py, backend/src/raindeer/engines/deadlines/sources.py,
  backend/src/raindeer/queries/study_aid.py, backend/src/raindeer/api/queries.py,
  backend/openapi.json, frontend/src/lib/api/schema.d.ts, and their tests under
  backend/tests/commands/, backend/tests/queries/, backend/tests/engines/deadlines/
Depends on: 12.1
Checks: the new and touched test files (`uv run pytest <files> -q`), `tests/test_openapi.py`,
  `tests/engines/deadlines`; Ruff and mypy as in 12.1; `pnpm gen:api` and `pnpm typecheck` in
  `frontend/`

- `record_study_aid` (user): a year and up to twelve months with an amount (zero removes a month);
  writes confirmed `user`-provenance facts, superseding a month's earlier one; then recomputes as
  the other fact commands do. Tests first.
- `GET /v1/study-aid` (`applies: false` unless `situation.main` is `student`) and
  `POST /v1/study-aid/preview` (expected pay for the estimated months, months given up), both
  without a write or an event, both serving the engine's result and its trace.
- `income_limit_at_risk`: payload year, counted total, limit, excess, months recovered,
  recovery total, months to give up, the return date and the deadline; settled in
  `recompute_benefits` (D12) with the proposed deadline; resolved when the excess falls to the
  tolerance.
- The deadline table: the `study_aid.voluntary_return` rule with its Kela source; `TABLE_VERSION`
  `2026-11-21`; the provenance sheet shows its source.

Done when:
- [x] Each command refusal (a month outside the year, a negative amount, more than twelve months)
  has a test; the facts supersede per month (`test_commands_record_study_aid.py`)
- [x] On a file at risk, one finding and one proposed deadline due on 30 April of the following
  year; recompute twice gives no duplicate; tracking the deadline goes through `track_deadline` (`test_commands_study_aid_finding.py`, 12 tests, on the test database)
- [x] A non-student and a student without aid months get no finding; the views say why (`test_queries_study_aid.py`, `test_queries_study_aid_view.py`; 125 passed with the touched query and command tests on the test database)
- [x] `backend/openapi.json` and `schema.d.ts` regenerated; no cassette file changed (`git status -- evals/fixtures/llm` clean)

Notes:
- Checks: Ruff, mypy clean; the engines, domain and openapi tests 1861 passed; the new command, finding and query tests 125 passed on the test database. `pnpm typecheck` red on 3 errors until 12.4: the exhaustive `Record<FindingKind>` in `finding-card.tsx` and `fixtures.ts` (12.4's files), so 12.4 runs before Checkpoint A (log).
- Outside Owns: `queries/now.py` (the card's payload, Track and Dismiss), `queries/provenance.py` (`FIXED_DATE_RULES`), and existing tests (findings, deadline sources, registry, matrix, command support, now, api).
- API: `GET /v1/study-aid?year=` → {today, year, applies, reason, result}; `POST /v1/study-aid/preview` 422 `not_an_aid_month` / `no_estimated_month` (closes 12.1's ignored-override gap). Kela's `LegalSource` has `statute_id` "kela.fi", no anchor.
- Needs owner review: `study_aid.voluntary_return`, 30 April of the following year, not rolled, from the palautus page: "Edelliseltä vuodelta saatu opintotuki täytyy palauttaa viimeistään huhtikuun 30. päivä." Product choices in the log.

Checkpoint A (after 12.2): the full `just lint test`; the reviewer on 12.1 and 12.2's diff.
`STATUS.md` updated.
Done 2026-11-21, after 12.4 (log): `just lint test` exit 0 (backend 9152 passed, 4 skipped; frontend 721; lint, mypy, tsc clean), `evals/fixtures/llm` unchanged since `e1f3836`; the reviewer on 12.1, 12.2 and 12.4: nothing blocking, four should-fix items applied (a withdrawn year raised again, last year's finding for a former student, the finding's `provenance` so the estimate badge and sentence show only for an estimate, the What if block's single pay only when the job covers every estimated month) with tests, plus boundary tests (374,00; 30 April / 1 May) and the deadline source's section "Sivu päivitetty 29.9.2026"; the touched sets re-run (backend 1157, Vitest 160). New key `objects.json` `finding.income_limit_at_risk.estimate`; `body` shortened. Left: `queries/study_aid.py` imports `_step_view` from `queries.benefits`; a 422 `no_estimated_month` hides the What if block without saying why.

## 12.3 The Benefits card
Status: done (2026-11-21)
Model: sonnet high
Owns: frontend/src/app/(app)/benefits/study-aid/ (new), frontend/src/app/(app)/benefits/benefits.tsx
  (mounts the card), frontend/src/components/ui/slider.tsx (new, on the `radix-ui` package
  already in `package.json`), frontend/src/messages/{en,fi,sv}/benefits.json and file.json (the
  fact's label)
Depends on: 12.2
Checks: `pnpm exec vitest run src/app/(app)/benefits src/messages`, `pnpm typecheck`, `pnpm lint`

- A card for students on Benefits: income so far against the limit (a bar, not colour alone),
  the headroom, the per-month table with each value's provenance (the existing badges), the
  estimate's label, and `TraceDisclosure` over the engine's steps.
- The aid months: a twelve-month editor (a checkbox and an amount per month, one amount to copy
  to all) that runs `record_study_aid`.
- What-if controls over `POST /v1/study-aid/preview`, debounced as the What if form's preview is:
  expected monthly pay for the estimated months (a slider) and months to give up; the result
  says what Kela would recover, or that nothing is recovered, and which months to cancel or
  return by the return date.

Done when:
- [x] Vitest: the card's states (no aid months, within the limit, at risk, the preview's answer),
  the editor's command call, the slider's keyboard use; every new key in fi, sv and en (`study-aid.test.tsx`, 19 tests, axe at 1280/360 px in both themes in en, fi, sv; `messages.test.ts`; 33 passed)
- [x] Amounts and dates only from the API; no amount computed in the frontend (the frontend computes only bar ratios and the slider's own value in cents; the return date from the API's new `return_by`)

Notes:
- Checks: the task's Vitest set 33 passed (trace, objects, what-if, ui 206), `pnpm typecheck` and `pnpm lint` clean; backend view and openapi tests 34 passed, Ruff and mypy clean. Not seen in a browser (axe in jsdom has no colour contrast).
- Outside Owns: `StudyAidView.return_by` from the deadline rule (`queries/study_aid.py`, a test, `openapi.json`, `schema.d.ts`); `components/trace/trace.tsx` (`TraceLike`, so the trace components take the study aid trace) and `labels.ts` (month inputs); `result-student.test.tsx`'s helper.
- Texts for sign-off (R4), 100 keys per locale: `benefits.json` `benefits.studyAid.*` (65) and `benefits.trace.*` (34, the engine's steps, inputs, parameters, assumptions, `no_aid_months`), `file.json` `factKey.benefits.study_aid_monthly`; includes the cancel/return wording and the line on what isn't modelled (ADR-0034).
- Current year only; the editor sends all twelve months (zero for an unchecked one); the slider 0–6 000 € in 50 € steps from the estimate; a preview 422 shows a general "can't be calculated" line. `useDebounced` copied from the What if form (not exported there).

## 12.4 The Now card and the What if block
Status: done (2026-11-21)
Model: sonnet high
Owns: frontend/src/components/objects/finding-card.tsx, frontend/src/components/objects/fixtures.ts,
  frontend/src/app/(app)/what-if/result.tsx (a student block), frontend/src/messages/{en,fi,sv}/objects.json
  and whatIf.json, and their tests
Depends on: 12.2
Checks: `pnpm exec vitest run src/components/objects src/app/(app)/what-if src/messages`,
  `pnpm typecheck`, `pnpm lint`

- `income_limit_at_risk` on Now: icon, title and body from the payload (the excess, what Kela
  would recover, the months to give up, the return date), its Track and Dismiss actions, a link to
  the Benefits card.
- In a What if result for a student, a block: the scenario's wages put into
  `POST /v1/study-aid/preview` as the months' expected pay, and what that does to the limit. The
  scenario engine and its result stay as they are (R1).

Done when:
- [x] Vitest for the finding card and the What if block (at risk / not / not a student): `finding-card.test.tsx`, `result-student.test.tsx` (11 tests, axe at 1280/360 px in both themes); 156 passed
- [x] Every new key in fi, sv and en (`messages.test.ts`)

Notes:
- Checks: the task's Vitest set 156 passed, `pnpm typecheck` clean (12.2's 3 errors gone), `pnpm lint` clean. Not seen in a browser.
- Texts for sign-off (R4), 20 keys per locale: `objects.json` `finding.income_limit_at_risk.{title,body,month,giveUp,returnBy,link}`, `whatIf.json` `result.student.{title,intro,caption,counted,limit,excess,recovery,nothing,recover,safe,giveUp,month,varies,link}`; sv says "FPA" as the sv messages do.
- The card links to `/benefits#study-aid` (12.3 gives its card that id); "estimated" badge fixed (the payload has no provenance). The What if block passes the scenario's `scenario_wages` that differ from the baseline as `expected_earned` when there is one amount; several amounts → a note and a link, no preview; only when the view `applies`, has no reason and is for the result's month. Query keys `["study-aid"]`, `["study-aid-preview", cents]`.
- `StudyAidView` carries no return date, so the What if block shows none; the Now card shows it from its payload.

Parallel: 12.3 and 12.4 own disjoint files; run them one after the other in this checkout (a
worktree's setup costs more than these tasks save).

## 12.5 Iida on the demo, the flow test, the e2e spec and the runbook
Status: done (2026-11-21)
Model: sonnet high
Owns: backend/src/raindeer/evals/seed.py (a `seed_study_aid` step), backend/src/raindeer/evals/demo.py
  (`SEEDED_USERS`), evals/personas/study_aid/iida.yaml (new: the months of D13),
  infra/keycloak/realm-raindeer.json (the user, for a fresh import),
  backend/tests/integration/test_phase12_flow.py, frontend/e2e/student.spec.ts,
  docs/showcase.md (a student section), docs/owner-checklist.md
Depends on: 12.3, 12.4
Checks: `uv run pytest tests/integration/test_phase12_flow.py tests/integration/test_seed.py -q`;
  `pnpm exec playwright test --list e2e/student.spec.ts` (it compiles; it runs after the run)

- `SEEDED_USERS` gains Iida as `iida.testi@example.com`, locale English; her file is
  `seed_persona`'s, then the study-aid months through `record_study_aid`, then the benefits
  recomputed (R2).
- The flow test seeds her in the test database at the demo clock and checks 12.1's Iida numbers
  through `GET /v1/study-aid`, the finding on `GET /v1/now`, the deadline 2027-04-30 and its
  tracking, a preview with lower autumn pay, and that a non-student's file is untouched.
- `student.spec.ts`, read-only like `late-stage.spec.ts`: the Now card, the Benefits card, the
  preview, the What if block; `checkScreen` at 1280 and 360 px in both themes.
- The runbook's student section; the owner checklist's phase 12 items.

Done when:
- [x] The flow test passes; `test_seed.py` still passes for every persona (`test_phase12_flow.py` 2 passed, `test_seed.py` 7; with the seed and demo tests 84 passed)
- [x] `student.spec.ts` compiles (`playwright test --list`: 2 tests); passed twice against `just demo` after the run (see the Run summary)

Notes:
- Checks: the flow and seed tests above on the test database; Ruff, mypy, `pnpm typecheck`, `pnpm lint` clean; `evals/personas/iida.yaml` and `evals/fixtures/llm` unchanged (R2, R1).
- `seed_study_aid` (`evals/personas/study_aid/iida.yaml`: `recorded_on` 2026-10-05, one amount, the months) runs `record_study_aid` and recomputes; `SEEDED_USERS` has `iida.testi` with it, so `just demo` and `just demo-reset` seed her months; `just seed --study-aid` added. Outside Owns: `tests/evals/test_demo.py`, the `justfile` comments.
- `student.spec.ts` (read-only but the preview POSTs): likely weak points when first run: the What if block for "replaces current job" showing one pay (else the "varies" note), the Now card's list punctuation, the slider thumb's name.
- No new i18n text; the runbook's "The student pack" section and the checklist's phase 12 items are for the owner to read.

## 12.6 The room left on Now and "Jobs near you"
Status: done (2026-11-21)
Model: sonnet high
Owns: frontend/src/app/(app)/now/ (a study-aid card, `now.tsx` mounts it, `now.test.tsx`),
  frontend/src/messages/{en,fi,sv}/now.json, frontend/e2e/student.spec.ts; read-only use of
  `frontend/src/app/(app)/onboarding/municipalities.json`
Depends on: 12.3, 12.4
Checks: `pnpm exec vitest run "src/app/(app)/now" src/messages`, `pnpm typecheck`, `pnpm lint`,
  `pnpm format:check`; `RAINDEER_E2E_REUSE_SERVER=1 just e2e student --project=default` against
  the running demo

Added by the owner 2026-11-21, after the run (log). For a student with aid months, a card on Now
with the room left to earn this year before Kela recovers study grant, and two links to search for
jobs near her municipality herself. rAIndeer fetches nothing from either site and acts for no one.

- The headline is the engine's `headroom` from `GET /v1/study-aid` (the limit with Kela's
  tolerance, less income counted so far; negative when over, then worded as over the limit), with
  the projection on one line beneath it (within the limit, or over it by the engine's `excess`) and
  a link to the Benefits card (`/benefits#study-aid`). Reuses the `["study-aid"]` query. No amount
  computed in the frontend. Shown only when the view `applies` and has no `reason`.
- "Jobs near you": two external links, opened in a new tab (`rel="noopener noreferrer"`), each
  saying which site it opens; the card says rAIndeer only opens the search and she applies there
  herself.
  - Työmarkkinatori, in the user's language, part-time work in her municipality by its code
    (verified 2026-11-21 in the browser): fi `https://tyomarkkinatori.fi/henkiloasiakkaat/avoimet-tyopaikat?m=<code>&wt=02`,
    en `https://tyomarkkinatori.fi/en/personal-customers/vacancies?m=<code>&wt=02`,
    sv `https://tyomarkkinatori.fi/sv/personkunder/lediga-arbetsplatser?m=<code>&wt=02`
    (`m` the municipality code, `wt=02` part-time).
  - LinkedIn's public job search by location: `https://www.linkedin.com/jobs/search/?location=<name>%2C%20Finland`
    with the municipality's Finnish name from `municipalities.json` (verified: "Helsinki, Finland"
    gives LinkedIn's Helsinki jobs). No part-time filter: LinkedIn's guest page shows none, so
    `f_JT=P` is unverified and left out. No scraping, no API: a link only.
  - The municipality code from the file's confirmed `housing.municipality` through an existing
    view if one serves it; otherwise `StudyAidView` gains `municipality` (the code) in
    `queries/study_aid.py`, regenerated `openapi.json` and `schema.d.ts` (outside Owns, minimal).
    Without a municipality: Työmarkkinatori without `m`, LinkedIn with `location=Finland`.
- Texts in en, fi and sv (R4); WCAG 2.1 AA; `student.spec.ts` gains the card (headline, the
  projection line, both links' `href`s) and `checkScreen` on Now still passes.

Done when:
- [x] Vitest: the card for a student within the limit, over the limit (negative headroom), a
  non-student and a student without aid months (no card), the links' `href`s per locale with and
  without a municipality; axe at 1280 and 360 px in both themes; every new key in fi, sv and en (`now.test.tsx`, 18 new cases; 43 passed; the full Vitest 768)
- [x] Iida on the demo: €4,338.00 left, the projection over by €5,036.00, the Työmarkkinatori link
  `?m=091&wt=02` and the LinkedIn link for Helsinki (`student.spec.ts` against `just demo`: 2 passed, three runs)

Notes:
- `study-aid-card.tsx` on Now after the tiles; the municipality from `GET /v1/file` (the confirmed `housing.municipality`), no backend change; a code not in `municipalities.json`, an unconfirmed one or a file error gives the national search. Headline the engine's `headroom` (labelled "Room left" when negative), the line from `excess` and `recovery.months`; nothing computed. Links in a new tab with `rel="noopener noreferrer"` and "(opens in a new tab)" in their names. Reviewed: nothing blocking; the negative label, the fi grammar and the sv title fixed; the heading on ADR-0032's scale (`type-item`).
- Texts for sign-off (R4), `now.json` `studyAid.*`:
  - `title`: en "Room left for your study grant in {year}" / fi "Opintotuen tulorajaa jäljellä vuonna {year}" / sv "Inkomstutrymme kvar för ditt studiestöd {year}"
  - `label`: en "You can still earn, tolerance included" / fi "Voit vielä ansaita, sallittu pieni ylitys mukaan lukien" / sv "Du kan ännu tjäna, toleransen inräknad"
  - `labelOver`: en "Room left, tolerance included" / fi "Tulorajaa jäljellä, sallittu pieni ylitys mukaan lukien" / sv "Utrymme kvar, toleransen inräknad"
  - `over`: en "The income counted so far is over the limit, even with Kela's tolerance." / fi "Tähän mennessä huomioon otetut tulot ylittävät tulorajan myös Kelan sallima pieni ylitys huomioiden." / sv "Den inkomst som hittills räknas ligger över gränsen, även med FPA:s tolerans."
  - `projected`: en "On your expected income you would end {year} {amount} over the limit." / fi "Odotetuilla tuloillasi vuoden {year} tulorajan ylitys olisi {amount}." / sv "Med din förväntade inkomst skulle du hamna {amount} över gränsen {year}."
  - `projectedTolerated`: en "On your expected income you would end {year} {amount} over the limit, within Kela's tolerance, so nothing would be recovered." / fi "Odotetuilla tuloillasi vuoden {year} tulorajan ylitys olisi {amount}, mutta se on Kelan sallimissa rajoissa, joten mitään ei perittäisi takaisin." / sv "Med din förväntade inkomst skulle du hamna {amount} över gränsen {year}, men inom FPA:s tolerans, så inget skulle återkrävas."
  - `projectedWithin`: en "On your expected income you would stay within the limit in {year}." / fi "Odotetuilla tuloillasi pysyisit tulorajan sisällä vuonna {year}." / sv "Med din förväntade inkomst skulle du hålla dig inom gränsen {year}."
  - `link`: en "See the calculation on Benefits" / fi "Katso laskenta Etuudet-sivulta" / sv "Se beräkningen under Förmåner"
  - `jobs.title`: en "Jobs near you" / fi "Töitä lähelläsi" / sv "Jobb nära dig"
  - `jobs.intro`: en "These open each site's own job search (on Työmarkkinatori, part-time work). rAIndeer only opens the search: you apply there yourself, and rAIndeer applies for nothing and sends nothing." / fi "Linkit avaavat kunkin palvelun oman työpaikkahaun (Työmarkkinatorilla osa-aikatyöt). rAIndeer vain avaa haun: haet työtä itse siellä, eikä rAIndeer hae työpaikkoja eikä lähetä mitään puolestasi." / sv "Länkarna öppnar varje webbplats egen jobbsökning (på Työmarkkinatori deltidsjobb). rAIndeer öppnar bara sökningen: du söker själv där, och rAIndeer söker inget och skickar inget åt dig."
  - `jobs.tyomarkkinatori`: en "Työmarkkinatori: part-time jobs in {place}" / fi "Työmarkkinatori: osa-aikatyöt, {place}" / sv "Työmarkkinatori: deltidsjobb i {place}"
  - `jobs.tyomarkkinatoriAnywhere`: en "Työmarkkinatori: part-time jobs" / fi "Työmarkkinatori: osa-aikatyöt" / sv "Työmarkkinatori: deltidsjobb"
  - `jobs.linkedin`: en "LinkedIn: jobs in {place}" / fi "LinkedIn: työpaikat, {place}" / sv "LinkedIn: jobb i {place}"
  - `jobs.linkedinAnywhere`: en "LinkedIn: jobs in Finland" / fi "LinkedIn: työpaikat Suomessa" / sv "LinkedIn: jobb i Finland"
  - `jobs.newTab`: en "opens in a new tab" / fi "avautuu uuteen välilehteen" / sv "öppnas i en ny flik"

Checkpoint B (phase end): the full `just lint test`; the reviewer on the whole phase diff
(`e1f3836...HEAD`) against the phase criteria and `AGENTS.md`; the run summary; `STATUS.md`.
Done 2026-11-21: the first full run failed one test (`test_an_empty_case_file[/v1/study-aid]`, 12.3's `return_by`); the reviewer's phase pass: nothing blocking, three should-fix items applied in `8439072` (the aid editor's focus and a Cancel button, the finding's link carries its year and the card fetches it, the Now card's axe at 1280/360 px in both themes) with the two comment nits; the targeted tests and the full Vitest (750) green; the final full run below (Run summary). New key `benefits.studyAid.editor.cancel` (en "Cancel", fi "Peruuta", sv "Avbryt").

## Decision log

(filled during the run: date, task, question, options, choice, reason, reversible, owner to
confirm)

- 2026-11-21, 12.1 — D10's "earned plus other less aid, not below zero": earned + max(0, other − aid) / (earned + other − aid) ≥ 0 — **the first**: the aid comes off only the Kela rows that include it (ADR-0034 §3), never wages; only it gives the criterion's 27 400,00 (the other 25 673,86). Reversible: yes. Owner to confirm: yes.
- 2026-11-21, 12.1 — Equal months to give up: earliest / latest first — **latest first** among planned, then among paid (D11's "latest paid"). Kela's Leevi returns January and February; the engine gives May and April, same 558,00 and limit. Reversible: yes. Owner to confirm: yes.
- 2026-11-21, 12.1 — Parameters for a year after 2026 (valid to 2027-01-01): none / carried forward — **carried forward, marked estimated** in the trace. Reversible: yes. Owner to confirm: yes.
- 2026-11-21, 12.1 — The estimate for current and later months: the latest confirmed earned income up to the clock's month, 0 if none; giving up a month doesn't change counted income; if every aid month isn't enough, all are given up. Reversible: yes. Owner to confirm: no.
- 2026-11-21, 12.2 — The finding: severity ATTENTION (as `deadline_found`); keyed by year, payload updated in place; a year the user answered (any user event on its finding) isn't raised again, a year the system withdrew is raised again when the excess rises (Checkpoint A); a still-proposed deadline is dismissed with the finding, a tracked one stays; recompute looks at this year and, until 30 April, last year; last year needs only its recorded aid months, not today's student status (Checkpoint A). Reversible: yes. Owner to confirm: yes.
- 2026-11-21, 12.2 — "Student": confirmed `situation.main` = student today; the views answer `applies: false`, `not_a_student` otherwise. Reversible: yes. Owner to confirm: no.
- 2026-11-21, 12.2 — An `expected_earned` preview with no estimated month: ignore / reject — **reject, 422 `no_estimated_month`**. Reversible: yes. Owner to confirm: no.
- 2026-11-21, run — The new finding kind turns the frontend typecheck red until 12.4 (exhaustive records in 12.4's files): stub them in 12.2 / run 12.4 before Checkpoint A — **12.4 before Checkpoint A**, so the checkpoint covers 12.1, 12.2 and 12.4, and 12.3 follows it; no stub, no change to the split. Reversible: yes. Owner to confirm: no.
- 2026-11-21, Checkpoint A — Previous-year finding for a former student: check student status in that year / recorded aid months suffice — **aid months suffice** (aid implies a student that year); the views still ask for today's status. `provenance` on the payload defaults to `estimated` for a finding stored before it. Reversible: yes. Owner to confirm: yes.
- 2026-11-21, after the run — Task 12.6 added by the owner before the pull request leaves draft: the room left on Now and "Jobs near you" as links to Työmarkkinatori and LinkedIn's own job searches (no crawling: LinkedIn's terms forbid scraping, its job API is partner-only, from my knowledge, not re-checked); the headline the engine's `headroom` with the projection beneath it (owner agreed). Reversible: yes. Owner to confirm: no.

## Run summary

Run 2026-11-21, one session, fast mode, Opus 5.5 orchestrating. Baseline green (backend 8988, Vitest 705).

- Tasks and commits: 12.1 `d0c5823` (Opus high, own review); 12.2 `364238a`; 12.4 `098068e`; Checkpoint A's fixes `c6b4def`; 12.3 `10e27c1`; 12.5 `d1dbe1c`; Checkpoint B's fixes `8439072`; 12.2 to 12.5 and both fix rounds on Sonnet high. Order changed by a logged run decision: 12.4 before Checkpoint A and 12.3, because the new finding kind needs its Now card for the typecheck. Not pushed.
- Checks: Checkpoint A green (backend 9152, Vitest 721); Checkpoint B's first run failed one test (12.3's `return_by` missing from an empty view's expectation), fixed; the final `just lint test` exit 0 (backend 9178 passed, 4 skipped; Vitest 750). `evals/fixtures/llm` and `evals/personas/iida.yaml` unchanged since `e1f3836`; no model call, no migration.
- Reviews: 12.1's own review and both checkpoint reviews found nothing blocking; seven should-fix items applied with tests; left: `queries/study_aid.py` imports the private `_step_view`, a 422 `no_estimated_month` hides the What if block silently, `useDebounced` copied into the card's folder, a former student's year link shows no card (the views use today's status).
- Decisions to confirm (Decision log): D10's reading (aid off the Kela rows only), the tie-break against Kela's Leevi (May and April for January and February), parameters carried into 2027 as estimates, the finding's lifecycle (a user-answered year stays answered, a withdrawn one returns; last year until 30 April on its aid months alone), severity ATTENTION.
- Owner review: the four Kela values and the 30 April rule with their quotes (`STATUS.md`, "Needs owner review"); the texts listed in 12.3's and 12.4's Notes and the Cancel key (about 121 keys per locale); the runbook's student section.
- Owner actions: add `iida.testi` to the running realm (`docs/owner-checklist.md`); `just demo` from the main checkout, then `RAINDEER_E2E_REUSE_SERVER=1 just e2e student --project=default`; push and the pull request.
- After the run (2026-11-21, with the owner's go-ahead): `student.spec.ts`'s first run failed: the dev database had only phase 6's 42 parameters, so the engine answered `missing_parameter` (no finding, card or block); `just corpus-sync --parameters` added the four `study_aid.*` rows (42 unchanged) and `just demo-reset` raised Iida's finding and the deadline due 2027-04-30. The spec's Now link was stale since Checkpoint B (`38ce66b`). Then axe found `scrollable-region-focusable` at 360 px on the Benefits preview's table and the What if block's table: both scroll boxes made focusable groups named by their caption, as the What if result's table already was. `student.spec.ts` then passed twice; the checklist and runbook name the parameter seed before `just demo`.
- Not verified: colour contrast beyond axe's run in Playwright at 1280/360 px in both themes; the other demo specs weren't rerun after the reset.
