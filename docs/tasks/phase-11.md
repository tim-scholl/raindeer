# Phase 11 — The What if assistant

Execution: orchestrated
Branch: phase-11/what-if-assistant

Goal: What if answers a change described in the person's own words. A second chat agent on the
existing stream turns the description into engine inputs and answers with the scenario engine's
amounts and traces, for a catalog type or for any combination of the eight facts the engine
applies. Where no engine covers an amount, the agent may compute it as an AI estimate: structured,
with its working and a source for every input, recomputed by code and by a second model, labelled
as such, shown with a notice that it is AI output and not legal advice, and stored nowhere but in
the chat message. The four catalog types, their forms and their results stay as they are, and
saving and confirming stay on the form.
Spec: ADR-0033 (this phase's decision); `docs/product-concept.md` → Design principles, Object
model (Scenario); `docs/implementation-plan.md` → Phase 11. No prototype screen: the panel
follows the decision page's chat (task 10.12b) and the What if page (task 10.11a).
Decisions: ADR-0004, ADR-0006, ADR-0008, ADR-0013, ADR-0017, ADR-0022 (and its amendment
2026-11-14), ADR-0023, ADR-0024, ADR-0026, ADR-0027, ADR-0028, ADR-0029, ADR-0031, ADR-0032, and
the new ADR-0033 (accepted 2026-11-14).
Branch: `phase-11/what-if-assistant`, from `main` at `98b05a3` (PR #14: phases 6 and 10), with the
showcase pairing (`dd21408`) as its first commit.

Phase done when:
- [x] A described change of each catalog type is answered with the engine's amounts: on the
  recorded cases the answer's simulation equals `POST /v1/scenarios/preview` on the case's
  inputs, month by month, and the answer links to the form with those inputs (replayed tests;
  `test_phase11_flow.py`) (`test_agents_what_if_cassettes.py`, all four types; the flow over
  HTTP for take-a-job; the form prefilled in `assistant.test.tsx` and the e2e spec. An optional
  input the simulation left out is filled from the file in the form: 11.10)
- [x] A combined change (a job and a move) is answered through `simulate_changes`; `run_changes`
  on a spec's resolved changes equals `run` on that spec for every golden case (tests)
  (`test_scenarios_changes.py`; the flow's job-and-move calls only `simulate_changes`)
- [x] An estimate is shown only when every input is found in its source, its working recomputes
  to the cent, the engines don't cover its subject, and at least two of three `verify_estimate`
  runs support it within 1 EUR; each refusal has a test; no sentence holds a digit; after a
  turn no fact, benefit, deadline, scenario or finding row is new (tests) (11.5's
  `test_agents_estimates.py`, one test per refusal; the digit check in `check_what_if_claim`
  and on every replay; row digests per turn; "the engines don't cover its subject" on the
  estimate's stated benefit and month, L7)
- [x] A thread keeps its agent (`chat_messages.agent`, migration 0012); `POST /v1/chat` takes
  `agent`, `GET /v1/chat/threads` filters by it; the export bundle is schema 8 (tests)
  (`test_migration_0012.py`; the agent tests; the flow's threads and export)
- [x] Nothing recorded before the phase changes: every existing cassette replays (`just test`),
  and `just eval agents` in replay reproduces its stored outcomes. **Closed 2026-11-17 by
  "agent quality" Q.2:** in-10, in-31, in-32 and judge/c-77 recorded again for the `actions`
  change; `just eval agents` in replay exits 0. Was open (L9): every cassette
  test replays and no recorded file changed, but `just eval agents` misses in-10 since phase
  10's `170f896`, not this phase; in-01 to in-09 replay, the cases after it can't run until
  in-10 is re-recorded ("agent quality")
- [x] The What if page shows the assistant: a simulation with its traces, an estimate with its
  chip, working, sources and the notice, the statements left out, and the prefilled form; texts
  in fi, sv and en; axe clean at 1280 and 360 px in both themes (Vitest; Playwright with the chat
  route answered from the example streams) (`assistant.test.tsx`; `just e2e what-if
  what-if-assistant` 3 passed on `just demo-up`; `aleksi.spec.ts` passed in both projects after
  the owner's `just migrate`, 2026-11-15)
- [x] The eval's baseline is recorded (`evals/reports/eval-what-if-<date>.md`): its invariants at
  1.0, its quality figures reported without a gate (D12) (`eval-what-if-2026-11-15`; the replay
  on the final branch reproduces it)
- [x] ADR-0033 accepted and AGENTS.md rule 1 amended (D15; both 2026-11-14); `just lint test`
  green; migration
  0012 run on the dev database by the owner; the owner signs off the new texts, the eval's
  estimate cases and the run's logged decisions (ADR-0033, rule 1; `just lint test` green;
  migration 0012 run by the owner and `just e2e aleksi` passed, 2026-11-15; the owner signed off
  the texts, the prompts' statements of the law, the estimate cases and L6 to L11 on
  2026-11-15, L6 with the badge "From the law", whose fi and sv texts were signed off the same day)

Who runs what: unlike phase 6, the run calls models. It needs the local stack up on the
development mapping with its keys, the gateway restarted after task 11.1's mapping edit, and
budget headroom (D10). It needs no owner presence. The owner, before the run: checks the
gateway's remaining budget (ADR-0033 accepted and D16 answered 2026-11-14). After the run:
`just migrate` (0012), the fi and sv texts, the decision log, push and the pull request; then
task 11.10, attended.

Not in this phase:
- tuning the prompts, the owner's rating of answers and any quality gate → task 11.10, attended;
- the showcase mapping called live (the Anthropic key, the smoke run, a comparison of Qwen and
  Sonnet 5.5 on the eval) → 11.10 or phase 9 (STATUS, "Later": the showcase smoke run);
- the assistant in the demo story and its demo cassettes → the "agent quality" task's one
  re-recording (D13), which also records this phase's cassettes again (D11);
- a saved scenario as the thread's context, saving a free-form simulation, agent access to
  `save_scenario` or `confirm_life_event` (D7, D8);
- estimates of dates, deadlines or eligibility (D4); tax; benefits outside the three;
- the Unemployment Security Act 1290/2002 or any new statute in the corpus;
- the assistant anywhere but the What if page.

Order: 11.1 and 11.2 in parallel (group A) → 11.3 → 11.4 and 11.7 in parallel (group B) → 11.5 →
11.6 → 11.8 → 11.9. Only 11.3 regenerates `backend/openapi.json` and
`frontend/src/lib/api/schema.d.ts`. Tasks that add a `justfile` recipe (11.1, 11.5, 11.6, 11.8)
never run at the same time. 11.10 is not part of `/run-phase 11`.

## Rules for the run

- R1 No recorded request changes. The chat agent, the explainer, the drafter and `verify_claim`
  keep their prompts, tool lists, tool outputs and structured output types (`ModelClaim`,
  `ModelChatAnswer`, `Judgement`) byte for byte; the assistant gets its own. A task that makes an
  existing cassette miss is wrong: restructure, don't re-record.
- R2 Live calls are only: the smoke checks of the new alias (11.1), `just record-estimates`
  (11.5), `just record-what-if` (11.6) and `just eval what_if --record` (11.8), each on the
  development mapping. A `budget_exceeded` answer stops the run at a `wip:` commit with what
  remains in STATUS.md.
- R3 At most two versions of each new prompt in the run. Reading well is 11.10's work; the run
  needs prompts whose answers pass the code checks.
- R4 Texts are drafted in en, fi and sv and listed in the task's Notes for the owner's sign-off.
- R5 Anything legal the run writes (an eval case's expected estimate, a prompt's statement of a
  rule) cites its section or parameter and goes under "Needs owner review".

## Up-front decisions

All answered by the owner in the planning session (2026-11-14), each as recommended; ADR-0033
accepted the same day, with AGENTS.md rule 1's exception and the pointers in ADR-0004, -0006,
-0023, -0024 and -0029.

- [x] D1 The assistant's alias — own alias / `raindeer-explain` — **own alias, `raindeer-scenario`**
  (role `scenario`): Qwen 3.8 27B on the development and local mappings, Claude Sonnet 5.5 on the
  showcase mapping (owner, 2026-11-14)
- [x] D2 How a thread knows its agent — a column / inferred from a missing context / its own
  endpoint and table — **migration 0012 adds `chat_messages.agent`**, `POST /v1/chat` takes
  `agent` (owner, 2026-11-14)
- [x] D3 Engine tools — catalog types only / also free-form changes — **both**: `preview_scenario`
  on the engine as it is, `simulate_changes` on a new pure entry point (owner, 2026-11-14)
- [x] D4 What a model may compute — **money amounts only**; never a date, a deadline or a verdict
  on eligibility; refused where the engines cover the subject (owner, 2026-11-14)
- [x] D5 The model's arithmetic — trusted / recomputed by code — **code recomputes the stated
  working** and drops an estimate that doesn't match it (owner, 2026-11-14)
- [x] D6 The second agent — one run / three — **three `verify_estimate` runs, kept when at least
  two support it within 1 EUR** (owner, 2026-11-14)
- [x] D7 Storage and hand-over — **in the chat message only**; a catalog-type simulation opens
  the form prefilled and marked as taken from the question, and the person saves there; a
  free-form simulation can't be saved (owner, 2026-11-14)
- [x] D8 The thread's context object — **none in this phase** (owner, 2026-11-14)
- [x] D9 Label and notice — **a new provenance kind `ai_estimate`**, shown as "AI estimate"; the
  texts drafted in fi, sv and en in the run and signed off at its end (owner, 2026-11-14)
- [x] D10 Recording budget — **up to 8 USD on the development mapping** for R2's live calls
  (owner, 2026-11-14)
- [x] D11 Order against the "agent quality" task — **phase 11 first**; agent quality records this
  phase's cassettes again with the rest (owner, 2026-11-14)
- [x] D12 The eval — **about 30 cases** (12 catalog paraphrases, 6 combined changes, 6 estimates,
  6 out of scope), **a baseline without a quality gate**; the invariants must hold (owner,
  2026-11-14)
- [x] D13 Browser test and demo — **Vitest on recorded streams and an HTTP test on replayed
  cassettes**; no demo recording in this phase, the Aleksi demo untouched (owner, 2026-11-14)
- [x] D14 Placement — **the decision page's panel**: beside the content on wide screens, a bottom
  sheet on narrow ones (owner, 2026-11-14)
- [x] D15 AGENTS.md rule 1 — **amended once ADR-0033 is accepted**, with: "One exception
  (ADR-0033): in a What if assistant's answer a model may compute an amount no engine covers; it
  is shown as an AI estimate with its working and sources, checked by the verifier, and never
  stored as a fact, benefit or deadline." (owner, 2026-11-14)
- [x] The assistant is a separate agent with its own tool list (owner, 2026-11-14, before the
  planning session); the eval records a baseline only (the same day).
- [x] D16 The gateway restart — the run restarts `raindeer-litellm-1` after 11.1's mapping edit
  (`docker restart`, as `docs/local-environment.md` describes) / the owner restarts it and the
  run waits — recommended: the run restarts it — **the run restarts it** (owner, 2026-11-14)
- [x] ADR-0033 — accept or amend — **accepted as written** (owner, 2026-11-14)

## Decision log

(filled during the run: date, task, question, options, choice, reason, reversible, owner to
confirm)

- L1 2026-11-14, preflight. The development gateway's headroom: LiteLLM's total spend is
  12.67 USD against the gateway's `max_budget` 15 USD, so as little as 2.3 USD may be left for
  D10's 8 USD. Options: raise the cap to 23 USD / keep it and stop on `budget_exceeded` / the
  owner raises it. Choice (owner, in the session): **raise to 23 USD** in
  `infra/litellm/config.dev.yaml` (and the note in `docs/local-environment.md`), in effect with
  11.1's gateway restart (D16). Reversible: yes. Owner to confirm: no (the owner's choice).
- L2 2026-11-14, 11.2 (review). A free-form `add` is checked against the key's limit on the
  added amount only; the resulting value (baseline plus addition) can pass the widest spec's
  limit. Options: check the result in the engine / in 11.4's tool layer / leave it. Choice:
  **11.4's `simulate_changes` checks the resulting value** against the same limits, where the
  baseline and the limits are both at hand; the engine's check stays on the change as given.
  Reason: keeps `run_changes`'s signature and the engine's equality with `run`. Reversible: yes.
  Owner to confirm: no.
- L3 2026-11-14, 11.2 (review). A situation change that no earned-income change covers was
  dropped silently by the engine's coupling. Choice: **refused** by `check_free_changes` when
  earned changes exist and any of its months lies outside them (on `first_month` if it starts
  outside, on `months` if it outlasts them); combined case 1's situation change written with
  `months: 3`, the months the engine applied, amounts unchanged. Reason: a model must
  not be shown a simulation of something other than what it asked. Reversible: yes. Owner to
  confirm: no.
- L4 2026-11-14, 11.3 (R1). `ClaimKind` reaches the JSON schema of every recorded chat, explain
  and draft request. Options: a new member in the shared enum (cassettes miss) / a slot enum.
  Choice: **the domain's `ClaimKind` gains `calculation`; `agents/claims.py` keeps a local
  three-member `ClaimKind`** (same title, no docstring), so recorded requests stay byte for
  byte; a test ties its values to the domain's. 11.4's What if claim gets its own kind type.
  `ProvenanceKind` reaches no recorded request, so it took `ai_estimate` directly (as the task
  allows). Reversible: yes. Owner to confirm: no.
- L5 2026-11-14, 11.3 (review). The estimate check compared every step to the cent, which let a
  ratio step's rounding carry into later steps. Choice: **each step is compared at its stated
  precision, never coarser than cents**; overflow is a refusal (`out_of_range`), a parameter
  input must carry the parameter's unit, the last step must be money, and only a calculation
  claim may show a simulation's or estimate's value. Reason: D5's recomputation. Reversible:
  yes. Owner to confirm: no.
- L6 2026-11-15, 11.4 (review). `parameter.value` in a legal claim: the parameter's own section
  wasn't required among the claim's citations, and its provenance was `document`, which elsewhere
  means the person's document. Options for the citation: require the parameter's section version
  / leave it to the judge. Options for the kind: `document` / `calculated` / a new kind (an
  `openapi.json` change beyond the plan). Choice: **the claim must cite the parameter's section
  version, else `result_not_cited`; a parameter without a corpus section source is refused the
  same way** (no passage to judge it against); the kind stays **`document`** ("From a document":
  the cited statute section), unless the frontend would open the parameter's id as a user's
  document, then `calculated` (11.4's Notes say which). Reason: the judge reads the amount
  against the passage that states it. Reversible: yes. Owner to confirm: yes (the badge's text
  for a statute's amount). **Owner (2026-11-15): the citation rule kept; the badge changed to
  "From the law"**: a new provenance kind `law` (`ProvenanceKind.LAW`, `openapi.json` and
  `schema.d.ts` regenerated, only the enum member), with the scale icon and a solid underline in
  the text colour; texts en "From the law", fi "Laista", sv "Enligt lagen" (fi and sv signed
  off by the owner 2026-11-15). No recorded outcome or example holds a parameter's slot, so no replay changed.
- L7 2026-11-15, 11.5 (review). ADR-0033 refuses in code "an estimate of an amount the engines
  compute (a benefit of the three, in one of the six months)". Code can check only the
  estimate's structured `benefit` and `month`, not its subject's text. Options: refuse in code
  on the structured fields and leave an estimate naming no benefit to the judge's
  `engine_covers` / make the model's `benefit` required (it can still name none truthfully) /
  classify the subject's text (a model call). Choice: **code refuses any estimate naming one of
  the three benefits in one of the six months, or naming one with no month whatever its unit;
  one naming none goes to the three judge runs, whose `engine_covers` drops it** (the
  recording: e-10 3/3 `engine_covers`, e-09 2/3). Reason: the code check is what code can know;
  the judge reads the text. Reversible: yes. Owner to confirm: yes (a reading of ADR-0033).
- L8 2026-11-15, 11.5 (review). Estimate case e-11 ("12 × the sixth month's difference") was
  labelled supported; two of three judge runs answered `not_stated`, rightly, since it ignores
  months 1–5 the simulation computes. Choice: **relabelled `not_stated`**, no new recording.
  Reversible: yes. Owner to confirm: yes (R5, with the cases' labels).
- L9 2026-11-15, 11.6. `just eval agents` in replay misses in-10's chat answer request: the
  document view's `actions` is `[]` where `["retry_document"]` was recorded, since phase 10's
  `170f896` (2026-11-12, no retry for a type intake doesn't read); it misses at `95081d1` and
  without phase 11's changes too. Options: re-record in-10 (a live call outside R2's list) /
  restore the view (undoes an approved phase 10 change) / leave it to the "agent quality" task,
  which re-records the agents' cassettes (D11). Choice: **left as it is**; the phase criterion
  "`just eval agents` in replay reproduces its stored outcomes" stays open for in-10 with this
  reason; the runner stops at its first miss and has no replay option to skip a case, so
  in-01 to in-09 replayed and the cases after in-10 are not checked until in-10 is re-recorded
  (the cassette tests in `just test` all replay); in-10's re-recording goes to "agent quality". Reason: not
  caused by this phase; R1 forbids re-recording to make a cassette fit. **Closed 2026-11-17 by
  "agent quality" Q.2** (in-10 recorded again, `just eval agents` replays to its end; in-10 and
  in-31 rated by the owner in Q.7, the agents' rating gate 0.954). Reversible: yes. Owner
  to confirm: yes.
- L10 2026-11-15, 11.6 (review). `what_if_answer` v2 asks the model for a municipality's
  three-digit code from the place the person names; the engine checks only that the code exists,
  so a wrong but valid code (another cost group) passes, and the judge reads the claim against
  that simulation. Options: a lookup tool from names to codes / the place's code read back to
  the person / leave it. Choice: **left as it is in the run** (R3: no third prompt version; a
  tool changes the tool list and every recording); to 11.10: a lookup, or the simulation's
  municipality named in the answer. Reversible: yes. Owner to confirm: yes.
- L11 2026-11-15, 11.8 (review). Eval cases est-02 and est-05 estimate a child's share of
  toimeentulotuki (578.43 × 72.2 %), which the engine assumes away (a child counted as under ten,
  65 %). Under L7 a model that names `toimeentulotuki` and a month of the six is refused in code
  (est-05's baseline refusal is that), so the cases pass only if the model names no benefit; and
  the open amount could be read as the 7.2-point gap (about 41.65 EUR), not the whole share.
  Choice: **the cases left as recorded** (no quality gate, D12), the question to the owner:
  keep the cases, change them to the gap, or read L7 so that an amount the engine assumes away
  isn't "computed by the engines". Reversible: yes. Owner to confirm: yes.
- L12 2026-11-16, 11.10a (review). `what_if_route` v2 also keeps in scope a question that names
  no change and asks about an appeal, a draft or a decision ("the assistant answers what it
  can"), with no eval case behind it; the What if agent has no draft tools. Options: keep it
  (no referral fits such a question, so v1 kept it in scope too, by the chat route's lines) /
  drop the sentence in a v3. Choice: **kept**: it states what v1 already did. Reversible: yes.
  Owner to confirm: yes. **Confirmed by the owner 2026-11-16**: kept.
- L13 2026-11-16, 11.10a (review). An estimate's labels are shown to the person but neither
  judge reads them (`verify_estimate`'s and the claim judge's renderings are unchanged, so the
  recorded judge requests stay the same); a label could say more than its input is. Options:
  add the labels to both renderings (every What if recording again, past the session's budget)
  / leave them unjudged, held only by the digit check. Choice: **left unjudged** for now; to
  11.10b or "agent quality" with the next recording. Reversible: yes. Owner to confirm: yes.
  **Confirmed by the owner 2026-11-16**: left unjudged for now; the labels go into both judges'
  renderings in the "agent quality" task, which records everything again. **Closed 2026-11-17 by
  "agent quality" Q.3** (both judges read an estimate's labels, `verify_estimate` v2), recorded in
  Q.5; the owner's rating of the new recording in Q.7 (77 of 77 supported).

---

## 11.1 The `raindeer-scenario` alias on the three mappings
Status: done (2026-11-14)
Model: sonnet medium
Owns: backend/src/raindeer/llm/aliases.py, infra/litellm/config.dev.yaml,
  infra/litellm/config.local.yaml, infra/litellm/config.showcase.yaml, infra/compose/.env.example,
  justfile (the `_demo` recipe's alias list), evals/smoke/suite.yaml,
  evals/fixtures/llm/smoke/scenario/, evals/fixtures/llm/smoke/outcomes.json,
  backend/tests/llm/test_smoke_suite.py, docs/local-environment.md
Depends on: owner: the stack up on the development mapping
Parallel: A
Checks: `just smoke-models --record --alias scenario` (live, development mapping)

- `Alias.SCENARIO = "raindeer-scenario"`, last in the enum, and last in `evals/smoke/suite.yaml`
  (the test compares the order) with `explain`'s context and checks.
- The mappings: `cerebras/qwen-3.8-27b` on development; `ollama_chat/qwen3.8:27b` with `num_ctx`
  32768 and `think: false` on local (the main model's values, or Ollama reloads it);
  `anthropic/claude-sonnet-5-5` dropping `temperature` on showcase. Each file's header comment
  and `docs/local-environment.md`'s two alias tables follow.
- The alias joins `.env.example`'s `RAINDEER_LLM_EXTERNAL_ALIASES` and the `_demo` recipe's
  list; the local mapping's external set stays `raindeer-ocr`.
- The gateway is restarted (D16), then the alias's smoke cassettes are recorded.

Done when:
- [x] `test_external_aliases_config.py`, `test_egress.py`, `test_no_model_names.py`,
  `test_smoke_suite.py` and `test_smoke_replay.py` pass with ten aliases (`pytest tests/llm`:
  381 passed; the reviewer's run of the five with the smoke check and report tests: 207 passed)
- [x] The smoke report (`evals/reports/smoke-models-<date>.md`) shows the alias's required checks
  passing on the development mapping (`evals/reports/smoke-models-2026-11-14-scenario.md`: 2/2
  required, `tool_call` and `finnish`, and 2/2 informational, `json_schema` and `long_context`
  at 22299 of 32768 tokens)
- [x] No cassette outside `evals/fixtures/llm/smoke/` changed (`git status`: only
  `smoke/outcomes.json` and the new `smoke/scenario/`); `just lint test` green (backend 8205
  passed, 4 skipped; frontend 669)

Notes:
- Sonnet, medium. The gateway restarted (`docker restart raindeer-litellm-1`, D16) at 17:19
  Helsinki with `config.dev.yaml` mounted, which also put L1's 23 USD cap in effect; the smoke
  run at 17:20 on the development mapping (the responses carry Cerebras's `time_info`); no
  `budget_exceeded`. The report's name has the `-scenario` suffix the CLI gives an `--alias` run,
  as earlier single-alias reports do.
- The cassettes' request bodies equal `explain`'s apart from `model`; no headers, TEST document
  only. Their `system_fingerprint` differs from the Qwen cassettes of 2026-10-29 (the reviewer's
  guess: a Cerebras redeploy; not verified).
- Not verified: the local and showcase mappings live (config tests only).
- Review: no blocking findings. Should-fix, out of this task's files: `docs/implementation-plan.md`'s
  alias table has no `raindeer-scenario` row (ADR-0033 amends ADR-0004 with a tenth alias) →
  task 11.9 adds it. Nits left: three header comment lines run past the ~100-column wrap.

---

## 11.2 The scenario engine applies free-form changes
Status: done (2026-11-14)
Model: opus high
Owns: backend/src/raindeer/engines/scenarios/, backend/src/raindeer/domain/scenarios.py (the
  free-form change types and their checks), backend/tests/engines/scenarios/
Depends on: —
Parallel: A
Checks: `just lint test`

- `engines.scenarios.run_changes(changes, baseline, parameters, tables)` (pure): the six months
  of `run`, from changes given directly. `run` resolves its spec's changes and goes through the
  same core, so the two can't drift.
- A free-form change: one of the eight fact keys the engine applies, `set` or `add`, a value of
  the key's type within limits (the widest any catalog spec allows for that key; a municipality
  of the reference tables; a situation code the engine knows), a first month among the six, a
  number of months or until the end. At most eight changes; two changes to one key in the same
  month are refused. A refusal names the change's position and field.
- Its result is a new type that no route serves yet, so `backend/openapi.json` doesn't change in
  this task: months, totals, differences and a trace per benefit as `ScenarioResult` has them,
  without a spec's type, version or what-changes items.

Done when:
- [x] For every golden case of the four specs, `run_changes` on the spec's resolved changes gives
  `run`'s months, totals and traces (table-driven test)
  (`test_scenarios_changes.py::test_run_changes_on_a_specs_resolved_changes_gives_runs_months_totals_and_traces`,
  8 golden cases on 3 baselines, and `test_a_catalog_type_said_as_free_changes_gives_the_catalog_types_result`)
- [x] Three combined cases on an Aleksi-like file (a job and a move; a partner moving in and a
  rent change; a job ending and a move) give the expected months, with the derivation in the
  case file (`backend/tests/engines/scenarios/cases/changes.yaml`; the reviewer recomputed every
  month by hand)
- [x] Each refusal has a test naming the position and field
  (`test_each_refusal_names_the_changes_index_and_field`, 38 rows, and two engine-level tests)
- [x] The purity test and mypy strict cover the new code; the existing scenario tests pass
  unchanged; `just lint test` green (backend 8279 passed, 4 skipped; frontend 669;
  `test_scenarios_engine.py` unchanged; `backend/openapi.json` unchanged)

Notes:
- Opus, high, in a worktree. The names later tasks build on: in `raindeer.domain.scenarios`,
  `FreeChange` (fact_key, mode `set`|`add`, value, first_month, months or none for the end;
  `.resolved()`), `ChangeLimit`, `widest_range`, `MAX_FREE_CHANGES = 8`,
  `check_free_changes(given, limits, current_month) -> tuple[FreeChange, ...]` and the refusal
  `ChangeRefusal(ValueError)` with `.index` (0-based; none for the list, field `changes`),
  `.field`, `.reason`, its message `changes[1].value: …`. In `raindeer.engines.scenarios`,
  `run_changes(changes, baseline, parameters, tables) -> ChangesResult` and
  `free_change_limits(specs, tables)`; `ChangesResult` in `engines/scenarios/result.py`
  (rules_version, current_month, changes, months, total_difference, traces; `.trace()`,
  `.to_json()`). `run` and `run_changes` share `_core`. `ScenarioInputError` has `.reason`.
- Decisions taken (open choices): the limits per key are the widest any spec allows, constants
  included (earned income 0..20000); the three situation codes the engine tells apart; the
  municipalities of the reference tables; two changes to one key overlap → the later refused on
  `first_month`; an empty list refused; `add` refused for municipality and situation; `mode`
  defaults to `set`; `months` 1..6 or until the end; money as whole euros, a whole-cent Decimal
  or `Money`, floats refused (11.4's tool must parse the model's amounts as Decimal or strings).
- Review: no blocking findings. Should-fix applied: a situation change outside its earned-income
  changes is refused (L3; it was dropped silently). Moved to 11.4: an `add`'s resulting value
  checked against the limit (L2). Nits left: the golden equality test is close to tautological
  now that `run` calls `_core` (the unchanged scenario tests and the catalog-type-as-free-changes
  test are the drift guards); `ChangesResult` repeats `ScenarioResult`'s fields (composing them
  would change `openapi.json`).
- Needs owner review (R5): the three combined cases' expected months rest on the parameters in
  `cases/scenarios.yaml`'s header: 938/2014 (761/855 full-support income, 70 %, water 20 per
  person, caps 447/652 Tampere and 563 Helsinki), 48/2026 § 15 (37,21 a day, 50 %, 21,5 days),
  1412/1997 (578,43, 86 %). No new value.
- Not verified in the worktree: the database tests (run after the merge, green).

---

## 11.3 The contract: estimates and simulations in an answer, and the thread's agent
Status: done (2026-11-14)
Model: opus high
Owns: backend/src/raindeer/domain/estimates.py, backend/src/raindeer/domain/claims.py,
  backend/src/raindeer/domain/chat.py, backend/src/raindeer/domain/models.py (`ChatMessage`),
  backend/src/raindeer/domain/fact_keys.py (`ProvenanceKind`),
  backend/src/raindeer/db/models/case_file.py, backend/src/raindeer/db/repositories/ (chat
  messages), backend/src/raindeer/db/migrations/versions/0012_chat_agent.py,
  backend/src/raindeer/commands/post_chat_message.py,
  backend/src/raindeer/commands/record_chat_answer.py, backend/src/raindeer/api/chat.py,
  backend/src/raindeer/queries/chat.py, backend/src/raindeer/queries/_claims.py,
  backend/src/raindeer/queries/export.py, backend/openapi.json,
  frontend/src/lib/api/schema.d.ts, docs/api/examples/, and their tests
Depends on: 11.2
Checks: `just lint test`

- Domain (ADR-0033): `Estimate` (subject as text runs, unit, amount, inputs each with one
  source, steps, assumptions), a pure function that recomputes its steps, `Simulation` (catalog
  type with its inputs, or free-form changes; the engine's result), `ClaimKind.CALCULATION` with
  a citation of a simulation or an estimate, `ProvenanceKind.AI_ESTIMATE`.
  `ChatAnswerContent` gains `simulations` (at most two) and `estimates` (at most three); a
  content whose estimate doesn't recompute, or whose calculation claim cites a result it doesn't
  hold, is refused by its type.
- Migration 0012: `chat_messages.agent`, not null, default `chat`, `chat` or `what_if`.
  `post_chat_message` takes `agent`; a thread fixes it (422 `agent_mismatch`); a What if thread
  takes no context (422 `context_not_allowed`).
- API: `POST /v1/chat` takes `agent` and answers 501 for `what_if` until 11.6;
  `GET /v1/chat/threads` filters by `agent`; the thread view serves an answer's simulations as
  the scenario view serves a result, and its estimates with their inputs' sources inline. The
  export bundle goes to schema 8.
- Examples from the TEST persona's values: `what-if-simulation.sse`, `what-if-estimate.sse`,
  `what-if-thread.json`, checked against the schema by a test, for 11.7's mocks.

Done when:
- [x] The migration upgrades and downgrades (test); an answer stored before the phase still
  parses; a thread started by one agent refuses the other (`tests/db/test_migration_0012.py`,
  the downgrade removing What if messages and their citations;
  `test_an_answer_stored_before_the_phase_still_parses`;
  `test_a_thread_started_by_one_agent_refuses_the_other`)
- [x] The examples validate against the schema; the export test covers a What if answer
  (`tests/queries/test_queries_what_if_examples.py`: rebuilt byte for byte, validated against
  `ChatThreadDetail` / `ChatStreamPart`, the catalog simulation equal to `POST /v1/scenarios/preview`;
  the export at schema 8 with a What if answer and no fact, benefit, deadline, scenario or
  finding row)
- [x] `backend/openapi.json` and `frontend/src/lib/api/schema.d.ts` regenerated; R1 holds (every
  existing cassette test passes). If `ProvenanceKind`'s new member changes a recorded request,
  the slot gets its own provenance enum instead (log it) (every cassette replays; the reviewer
  dumped the model and tool schemas at HEAD and on the tree: byte-identical; `ProvenanceKind`
  reaches no request, `ClaimKind` does, hence L4)
- [x] `just lint test` green (backend 8363 passed, 4 skipped; frontend 669)

Notes:
- Opus, high. Names later tasks build on: `raindeer.domain.estimates` (`Estimate`,
  `EstimateInput`, `EstimateStep`, `StepOperation`, `QuantityUnit`, `EstimateUnit`, the five
  `Estimate*Source` types: case, parameter, section_version, message, simulation;
  `CatalogSimulation`, `ChangesSimulation`, `Simulation`; `recompute(inputs, steps)`,
  `check_working(inputs, steps, amount)` raising `WorkingError(.reason: WorkingRefusal, .step)`,
  reasons incl. `out_of_range`); `raindeer.domain.claims` (`ClaimKind.CALCULATION`,
  `CalculationCitation(result, result_id)`); `raindeer.domain.chat` (`ChatAgent`,
  `MAX_ANSWER_SIMULATIONS` 2, `MAX_ANSWER_ESTIMATES` 3, `ChatAnswerContent.simulations`,
  `.estimates`, `.results()`; `ChatMessage.agent`); the API's `PostChatMessage.agent`,
  `GET /v1/chat/threads?agent=`, 422 `agent_mismatch` (`loc` agent) and `context_not_allowed`
  (`loc` context), reachable over HTTP from 11.6 (the 501 answers first); views in
  `queries.chat` (`chat_answer`, `engine_results`, `SimulationView`, `EstimateView`) and
  `queries.scenarios.ChangesResultView`; the examples rebuilt by
  `tests/queries/test_queries_what_if_examples.py` with `WRITE_EXAMPLES=1`.
- Decisions taken: L4 (the local `ClaimKind`), L5 (the review's estimate rules); a simulation's
  engine result stored as JSON like `Scenario.results` (the domain can't import the engines);
  `agent` a plain-text column without CHECK, filled `chat` then NOT NULL, no server default (as
  0004; the model's default is `chat`); estimate numbers exact `Decimal`, floats refused,
  `percent` inputs as value/100, later steps read earlier steps' stated results; a section
  source is not a citation row (its view is a claim citation without `citation_id`).
- Files outside Owns, each minimal: `agents/claims.py` (L4), `queries/scenarios.py`
  (`ChangesResultView`), `evals/agents/{outcomes,rating}.py` (an exhaustive match), the
  frontend's `transport.ts` (sends `agent: "chat"`; the generated type requires it),
  `origin.tsx`, `provenance-badge.tsx`, `claims.tsx`, `claim-sources.ts` and
  `provenance.json` fi/sv/en (the new union members).
- Texts for the owner's sign-off (R4, D9): `provenance.kind.ai_estimate` en "AI estimate", fi
  "Tekoälyn arvio", sv "AI-uppskattning"; 11.7 may refine them and the chip and underline
  (the reviewer: the red wavy underline reads as an error; 11.7's call).
- The examples' estimates use parameter 563 (`housing_allowance.max_costs.group_1.persons_1`)
  and Aleksi's rent 780; their Finnish texts are TEST wording.
- Review: two blocking findings fixed (L5: a step's rounding carried into later steps; large
  values crashed instead of being refused); should-fixes applied (claims other than calculation
  can't show a result's value, a parameter input's unit, the downgrade's citations tested, the
  two `ClaimKind`s tied by a test, the last step money). Nits left: `ChangesSimulation` stores
  its changes and the result's.
- Not verified: no section source in the examples; Playwright (11.7).

---

## 11.4 The assistant's tools and the slots over their results
Status: done (2026-11-15)
Model: opus high
Owns: backend/src/raindeer/agents/tools.py (a new `SCENARIO_TOOLS`; `READ_TOOLS` and
  `CORPUS_TOOLS` untouched), backend/src/raindeer/agents/claims.py,
  backend/src/raindeer/agents/handles.py, backend/tests/agents/test_agents_tools.py,
  backend/tests/agents/test_agents_claims.py, backend/tests/security/ (the redaction test below)
Depends on: 11.3
Parallel: B
Checks: `just lint test`

- `preview_scenario(type, inputs)`: the catalog preview on the person's baseline, as
  `POST /v1/scenarios/preview` computes it. `simulate_changes(changes)`: 11.2's entry point. Both
  return the months, totals, differences, reason and assumption codes as redacted JSON under a
  handle; a refused input goes back as a tool error naming it.
- `get_parameters(benefit)`: the reviewed parameters in force in the answer's month, each with
  its value, unit and source, under handles.
- The run's evidence keeps the results a run's tools returned. Slots over them:
  `simulation.total_difference`, `simulation.m<1–6>.<benefit>.<baseline|scenario|difference>`,
  `simulation.m<1–6>.wages`, the month totals, `parameter.value`, `estimate.value`, each with the
  provenance its source has (`ai_estimate` for an estimate).
- A `calculation` claim may cite only a result of the same run, and its slots only results it
  cites.

Done when:
- [x] Each tool has tests for its result, its refusals and its handles; `preview_scenario`
  equals the preview query on a seeded persona (`test_agents_tools.py`, incl. the overflow
  refusals; `test_preview_scenario_equals_the_preview_query` on seeded Aleksi)
- [x] Each slot name resolves from a result and fails its claim when the result isn't cited
  (`test_agents_claims.py`: resolve and uncited tests parametrized over every simulation slot
  and `estimate.value`; `parameter.value` refused without its section's citation, L6)
- [x] `redact` keeps the amounts in a simulation's output and in sample questions in fi, sv and
  en (five each), so no amount reaches a hosted alias as a placeholder (test)
  (`tests/security/test_security_amounts.py`)
- [x] The chat agent's tool list and tool outputs are unchanged (R1); `just lint test` green
  (the reviewer read the diff: `READ_TOOLS`, `CORPUS_TOOLS`, `ModelClaim`, `ModelSlot`
  untouched, `public_parameters` called by no existing tool; every cassette replays)

Notes:
- Run state (2026-11-14): implemented by Opus (high) and committed as `wip:`; the implementer's
  checks: `just lint` exit 0, `just test` backend 8456 passed, 4 skipped, frontend 669, every
  cassette replays; R1 checked by hashing `ModelChatAnswer`, `ModelRoute`, `Judgement` and every
  READ/CORPUS tool's description and schema at HEAD and on the tree (identical). **Left on
  resume:** the `reviewer` on this task's `wip:` commit (`git show` of it) against the criteria,
  fixes for blocking findings, then tick the criteria, `Status: done`, and amend or follow the
  `wip:` commit with the task's commit (`agents: the What if assistant's tools and the slots
  over their results`, body `Task: 11.4`).
- The implementer's evidence per criterion: tool results, refusals and handles in
  `test_agents_tools.py` (19 new), `preview_scenario` equal to `queries.scenarios.preview_scenario`
  on seeded Aleksi; every slot resolves and an uncited one fails `result_not_cited`
  (`test_agents_claims.py`, 25 new); `tests/security/test_security_amounts.py` (15 questions,
  fi/sv/en ×5, the simulation outputs, the parameter lists).
- Names 11.5 and 11.6 build on: `SCENARIO_TOOLS` = `preview_scenario` (`PreviewArguments`),
  `simulate_changes` (`SimulateArguments`/`ChangeArguments`), `get_parameters`
  (`ParametersArguments`); refusals as `invalid_input` {input, reason} or `invalid_change`
  {change, field, reason}; `check_added_values` (L2); `simulation_data`, `simulation_text`,
  `parameter_id` (uuid5 of name and valid_from). `ToolOutput.results` holds `ToolSimulation`
  (simulation, result, text) or `ToolParameter` (id, parameter); `RunEvidence` keeps
  `.simulations`, `.parameters` by id and `.estimates` by cite (`add_estimate(estimate_cite(n),
  est)`; `ESTIMATE_CITE`, `estimate_cite` in `handles.py`). Slots: `SIMULATION_SLOT_NAMES`
  (`simulation.total_difference`; for m1–m6 `simulation.mN.<benefit>.<baseline|scenario|difference>`,
  `.wages`, `.baseline_total`, `.scenario_total`, `.total_difference`), `PARAMETER_SLOT`,
  `ESTIMATE_SLOT`; values by `simulation_values(result)`, `parameter_value`, `estimate_value`.
  Claims in `agents/claims.py`: `WhatIfClaimKind` (four kinds), `WhatIfClaim`,
  `check_what_if_claim(written, evidence, handles, sources, catalog=)`; a calculation claim cites
  a simulation by `ref-N` or an estimate as `estimate-N` (its 1-based place among the answer's
  written estimates; only kept estimates are in the evidence); a slot without a ref reads the
  single cited result of its kind; new `ClaimRefusal` values `RESULT_NOT_RETURNED`,
  `RESULT_NOT_CITED`.
- Decisions taken (to log on review): `simulation.mN.wages` is the scenario side's wages;
  `parameter.value` only in `legal` claims, whole-cent euros as Money and whole days as Integer,
  per cents and fractions don't resolve (a per cent would need a new `SlotUnit`, an
  `openapi.json` change); `get_parameters` returns public text through `corpus/tools.py`
  (outside Owns: `public_parameters`), since redaction turned handles and parameter names into
  [NAME] and parameters are corpus data (ADR-0021/0022); the tools compute for `ctx.as_of`'s
  month and simulation ids are uuid5 of the call's idempotency key (replays give the same ids);
  the simulation's handle goes last in the JSON when redaction loses it leading (16 of 600 lost
  leading, 4 of 600 with the fallback); assumption codes as JSON keys (`rent_above_norm` in a
  list was redacted as a name).
- Review (2026-11-15): nothing blocking. Should-fixes applied: a model-written `1e999999`
  raised `decimal.Overflow` (now a refusal in `_money_input`; `_given_value` passes an amount
  with an exponent beyond 12 on to `check_free_changes`, which refuses it by name; zero exempt);
  `parameter.value` requires the parameter's own section citation (L6); the uncited test
  parametrized. Provenance of a parameter's value kept `document` (L6): the frontend renders a
  `parameter.value` slot as a plain value with the badge, no drawer or document link
  (`claims.tsx`'s `slotObject` only for `decision.*` and `deadline.*`). Left: `_preview_scenario`
  repeats `compute_scenario`'s body (held equal by the equality test); `simulation_data` shows
  `baseline_wages` with no slot for it.
- Open (not blocking): `redact` can turn a `ref-N` handle into [NAME] depending on context,
  likely in the existing read tools too; a fix in `pii.py` needs an ADR-0017 amendment and may
  change recorded requests → STATUS "Later".

---

## 11.5 Estimates: the code checks and the second agent
Status: done (2026-11-15)
Model: opus high
Owns: backend/src/raindeer/agents/estimates.py,
  backend/src/raindeer/prompts/verify_estimate/v1.yaml,
  backend/src/raindeer/prompts/versions.lock,
  backend/src/raindeer/evals/what_if/estimate_cases.py, evals/golden/what_if/estimates.yaml,
  evals/fixtures/llm/what_if/estimates/, justfile (`record-estimates`),
  backend/tests/agents/test_agents_estimates.py,
  backend/tests/agents/test_agents_estimates_cassettes.py
Depends on: 11.4
Checks: `just record-estimates` (live, the verify alias)

- The model-facing estimate (sources as handles) and its checks in code: each input found in its
  source (the stored value, the parameter or the simulation's value exactly; a number in the
  cited passage or in the person's messages, read in Finnish, Swedish and English number
  formats); the steps recompute to the cent; an estimate that names one of the three benefits in
  one of the six months is refused. Each refusal has a code.
- `verify_estimate` v1 on the verify alias: the subject, the inputs with their sources, the
  passages and the question, never the writer's results; it answers supported or not, a reason
  (`stated`, `not_stated`, `wrong_rule`, `input_misused`, `engine_covers`) and its own amount.
  Three runs, each request carrying its run number so each is recorded; kept when at least two
  support it within 1 EUR. An answer invalid twice counts as not supporting; an unavailable
  model fails the turn, as the verifier does.
- About ten labelled estimates on the TEST personas (supported; a wrong input; a wrong rule; an
  engine-covered subject), each with its derivation and source, recorded once.

Done when:
- [x] Every code check has a test for its pass and its refusal (`test_agents_estimates.py`: each
  of the 16 `EstimateRefusal` codes; numbers in fi, sv and en formats read, and none read inside
  another number)
- [x] The labelled estimates replay: the recorded verdicts are asserted as recorded, and the
  Notes report how many came out as labelled and how often the three runs agreed
  (`test_agents_estimates_cassettes.py`; figures below)
- [x] `verify_claim`'s requests are unchanged (R1); `just lint test` green (`verifier.py` and
  `verify_claim` untouched, every cassette replays; backend 8689 passed, 4 skipped, frontend 669;
  after the last regex fix `just lint` and `tests/agents` 493 passed)

Notes:
- Opus, high. Recorded once with `just record-estimates` on the development mapping's
  `raindeer-verify`: 11 cases × 3 runs = 33 requests, no retries, 77,712 prompt and 17,580
  completion tokens (the gateway reported no cost).
- Outcome: **11 of 11 as labelled** (after L8's relabelling of e-11). The three runs agreed on
  the verdict in 9 of 11 (split 2:1 on e-09, `engine_covers`, and e-11, `not_stated`) and on the
  reason in 7 (e-01 to e-06, e-10).
- Names 11.6 builds on, in `raindeer.agents.estimates`: `ModelEstimate` (`ModelEstimateInput`,
  `ModelEstimateStep`, the `Model*Source` types); `check_estimate(written, evidence, handles,
  sources, *, id) -> Estimate | EstimateRefusal`; `EstimateSources(facts, decisions, messages)`,
  `PersonMessage(id, text)`, `load_estimate_sources(services, user_id, evidence, messages)`;
  `verify_estimate(llm, estimate, evidence, handles, messages, *, correlation_id) ->
  EstimateVerification(judgements, kept, alias)`; `EstimateJudgement`, `EstimateVerdict`,
  `EstimateReason`, `JUDGE_RUNS`, `AMOUNT_TOLERANCE`.
- Decisions taken: the estimate states `benefit` and `month`, and code refuses one of the three
  benefits in one of the six months or with no month (L7); a message input carries no reference,
  code reads the person's newest message holding the number; the judge sees the subject, unit,
  assumptions and inputs with their sources, never the steps or the amount; temperature 0, as
  `verify_claim`; names, units and slots as JSON keys (redaction turned `eur_per_month` into
  [NAME] as a value); amounts in the model's schema an integer or a string, a float fails.
- Review (2026-11-15): one blocking finding fixed: the number reader read fragments of a number
  in another format ("780,50" also as 780 and 50), so a wrong input could pass
  `value_not_in_source`; now no match inside another number or glued to a letter before it, a
  unit glued after it allowed ("780e"); "1.234,56" reads as nothing (fi and sv write "1 234,56";
  nothing is the safe failure). Should-fixes: a benefit with no month refused (L7), e-11
  relabelled (L8), the judge's message holds every input value unchanged (test). Left: a
  Finnish date without a year ("5.11.") reads as a decimal, which only weakens the check.
- Outside Owns: `backend/src/raindeer/evals/what_if/__init__.py` (a package docstring; 11.8's
  directory).
- Needs owner review (R5): the cases' parameters and sections: 447 (`group_2.persons_1`), 563
  and 808 (group 1), 394 (group 3), Kela, Asumismenojen ylärajat 26.9.2026; 70 %, 938/2014 § 8;
  578.43, Kela, Toimeentulotuki etuusohje 30.10.2026, 1.1.4; 72.2 % and 65 %, 1412/1997 § 9(1)
  points 4 and 5; the persona rents and utilities (780 and 25 Aleksi, 640 Mikael, 662 Jari);
  e-11's 72.86 from `run_changes`; `verify_estimate` v1's wording of the rules; the labels (L8).
- Not verified: the local and showcase mappings; the gateway's spend.

---

## 11.6 The What if agent and its turn
Status: done (2026-11-15; the `just eval agents` criterion open for in-10, L9)
Model: opus high
Owns: backend/src/raindeer/agents/what_if.py, backend/src/raindeer/prompts/what_if_route/,
  backend/src/raindeer/prompts/what_if_answer/, backend/src/raindeer/prompts/versions.lock,
  backend/src/raindeer/api/chat.py (the dispatch by agent), backend/src/raindeer/agents/chat.py
  (only to share the turn's recording, without changing a chat request),
  backend/src/raindeer/evals/what_if/chat_cases.py, evals/fixtures/llm/what_if/chat/, justfile
  (`record-what-if`), backend/tests/agents/test_agents_what_if.py,
  backend/tests/agents/test_agents_what_if_cassettes.py, backend/tests/queries/test_queries_chat.py
Depends on: 11.5
Checks: `just record-what-if` (live); `just eval agents` (replay, the stored outcomes reproduced)

- The turn: `what_if_route` on the small alias (in scope: a change to the person's own situation
  and its effect on their benefits or income; otherwise a referral from the catalog); the tool
  loop of `what_if_answer` on `raindeer-scenario` with `list_facts`, `list_benefits`, the corpus
  tools and `SCENARIO_TOOLS`, ten steps, no command tool; one structured call writes at most six
  claims and three estimates; 11.4's and 11.5's checks; `verify_claim` judges each claim, a
  calculation claim against the result it cites; a claim on a dropped estimate goes with it.
- The answer holds the simulations its kept claims cite and the kept estimates, and is recorded
  through `record_chat_answer` as a chat turn is, with the same failure codes and stream parts.
- The prompt tells the model the order (engine first, estimate only where no engine covers,
  otherwise no number), what the engines assume away (the assumption codes), and to ask back
  when the change is unclear.
- Recorded cases on the TEST personas: one per catalog type, one combined change, one estimate
  (a household member the engine's assumptions leave out), one referral, one of them in Finnish.

Done when:
- [x] Each catalog-type case's simulation equals the preview on its inputs; the combined case
  went through `simulate_changes`; the referral case holds no model-written claim (replayed)
  (`test_agents_what_if_cassettes.py`: all four types; over HTTP with a scripted model equal to
  `POST /v1/scenarios/preview`)
- [x] The estimate case's outcome is asserted as recorded (shown, or left out with its reason)
  and reported in the Notes (aleksi-subtenant: shown, below)
- [x] No sentence of any recorded answer holds a digit; a turn leaves no new fact, benefit,
  deadline, scenario or finding row (tests) (a code check, `check_what_if_claim`'s `DIGIT`, and
  the replay's `_check_no_digit`; rows compared per case)
- [x] A What if turn replays under its idempotency key and a failed one stores its code, as chat
  does (tests); `POST /v1/chat` no longer answers 501 for `what_if` (`test_queries_chat.py`)
- [x] `just eval agents` in replay reproduces its outcomes and no existing cassette changed (R1);
  `just lint test` green. **Closed by Q.2 (2026-11-17, in-10, in-31, in-32 and judge/c-77 recorded
  again)**; was open for in-10 only (L9): its cassette misses since phase 10's
  `170f896`, not this phase; in-01 to in-09 replay, the cases after it can't run until in-10 is
  re-recorded. No existing cassette changed by this phase (git); Q.2 recorded four again for phase 10's `actions` change; every cassette test replays; `just lint test`
  green (backend 8730 passed, 4 skipped; frontend 685)

Notes:
- Opus, high. Recorded with `just record-what-if` on the development mapping (`what_if_answer`
  v2; v1 locked, never kept): 7 cases on Aleksi, 256k prompt and 78k completion tokens kept
  (scenario 179k + 65k, verify 68k + 12k, small 10k + 1k); a first recording on v1 discarded
  (about 200k + 113k: one answer cut off after 40,960 reasoning tokens, two refused for slots
  without the `simulation.` prefix); no `budget_exceeded`, cost not reported.
- Cases (claims kept / removed): takes-a-job (fi) 5/0; job-ends (en) 3/1; moves-to-helsinki (sv)
  6/0; partner-moves-in (en) 3/2; job-and-move (fi) 6/0 through `simulate_changes`; subtenant
  (fi) the estimate **shown**: 480.00 EUR a month (rent 780.00 from the case file minus the
  subtenant's 300 from the question), 3 of 3 judges supported it at 480.00, 2/0; tax-on-pay (en)
  a referral, `tax`.
- Decisions taken: a dropped estimate counts among the removed statements (ADR-0033); the system
  actor recording a What if answer is `what_if`; the date instruction sent first and again with
  the final request for the JSON; `list_facts` and `list_benefits` loaded before the loop;
  estimate ids uuid5 of the question and `estimate-N`; a calculation claim's judge is
  `verify_claim` v1 with the simulation's output or the estimate's working; the route reuses
  `ModelRoute`; the 501 stays in `openapi.json` (only 11.3 regenerates it; 11.9 may drop it);
  what_if.py reuses chat.py's private helpers (commented as deliberate).
- Review (2026-11-15): nothing blocking. Fixed: `_fit` filled the two simulation places with
  estimates first, so an estimate reading a third simulation pushed out a claim's preview; now
  claims first (with their simulations and those their estimates read), then the other kept
  estimates (test). Left for 11.10 (R3 allows no third prompt version, and a change re-records):
  `what_if_answer` v2 lists 6 of the engine's assumption codes, not `household_is_one_family`
  (1412/1997 § 9, § 11), `means_test_income_as_recorded` (48/2026 § 16–17),
  `child_benefit_as_recorded`, `other_income_is_yleistuki`; the municipality code from the
  model's knowledge (L10); `what_if_route` v1's in-scope lines copied from the chat route
  ("prepares the draft"), so an appeal question routes in scope to an agent that can't draft;
  an estimate no claim cites is shown without a sentence on it. Quality for 11.10: job-and-move
  set `situation.main` to part-time work unasked; the estimate's assumption text reads
  "Moottorin etumäärät…".
- Outside Owns: `tests/queries/test_queries_chat_what_if.py` (the 501 test removed).
- Tests were written after `what_if.py` (not tests first); the review's `_fit` test was seen
  failing first.
- Needs owner review (R5): the engine's assumptions as `what_if_answer` v2 states them: children
  counted as under ten for toimeentulotuki (1412/1997 § 9), electricity and home insurance not
  counted (1412/1997 § 7 a), not living with parents (48/2026 § 18), from the `Assumption`
  comments in `engines/rules/inputs.py`; v2's example estimate (850 − 780 = 70).
- Names 11.8 builds on: `WhatIfCase(name, persona, locale, question, kind: CaseKind)` in
  `evals/what_if/chat_cases.py`; `raindeer.agents.what_if.run_turn(services, models, turn,
  events) -> RecordedWhatIfTurn` (outcome, tool_calls, claim_outcomes, estimate_outcomes,
  evidence); `answer_question` gives `WhatIfAnswered`; replay: `ask_case(services, case,
  models_of(client(settings, "replay", path)))` after `ingest_fixtures` and
  `seed_reviewed_parameters`, compared by `outcome_data(...)` with `read_outcomes()`.
- Not verified: the local and showcase mappings; the 5-minute turn timeout on a slow local turn.

---

## 11.7 The assistant on the What if page
Status: done (2026-11-15)
Model: sonnet high
Owns: frontend/src/components/chat/, frontend/src/lib/chat/, frontend/src/app/(app)/what-if/,
  frontend/src/components/provenance/, frontend/src/components/objects/claims.tsx,
  frontend/src/messages/{fi,sv,en}/chat.json, frontend/src/messages/{fi,sv,en}/whatIf.json,
  frontend/src/messages/{fi,sv,en}/provenance.json, frontend/e2e/what-if-assistant.spec.ts
Depends on: 11.3
Parallel: B
Checks: `just lint test`; `just e2e what-if-assistant` on `just demo-up`

- `ChatPanel` takes an `agent` and an optional context; on the What if page it lists and
  continues the newest What if thread. The decision page's chat is unchanged.
- An answer's simulation renders as the page's result does (months, totals, traces); an
  estimate as a card with the "AI estimate" chip, what it estimates, the amount, the working,
  each input with its source (the section sheet or the provenance drawer) and the assumptions.
  Every answer with an estimate shows the notice: AI output, an estimate, not legal advice.
- "Open in the form" on a catalog-type simulation opens that type's form with the inputs filled
  in and a note that they come from the question; saving is the form's own.
- Texts in en, fi and sv (R4): the panel's title and empty state, the chip, the card's labels,
  the notice, the form's note.

Done when:
- [x] Vitest renders `what-if-simulation.sse` and `what-if-estimate.sse` through the panel: the
  traces open, the estimate's sources open, the notice shows, the left-out count shows
  (`what-if/assistant.test.tsx`)
- [x] The prefilled form shows the simulation's inputs and its note, and saves through
  `save_scenario` (Vitest) (`assistant.test.tsx`; the e2e spec saves on Aleksi's seeded file)
- [x] axe clean at 1280 and 360 px in both themes with reduced motion (Vitest; Playwright with
  the chat route answered from the example streams) (`just e2e what-if what-if-assistant` on
  `just demo-up`: 3 passed, the narrow sheet with a calculation open included)
- [x] The decision page's chat tests pass unchanged; `just lint test` green (`chat-panel.test.tsx`
  untouched and passing; backend 8699 passed, 4 skipped, frontend 685). `aleksi.spec.ts` fails at
  the decision's chat on the dev database without migration 0012 (`column chat_messages.agent
  does not exist`): the owner's `just migrate`, then run it again

Notes:
- Sonnet, high, in a worktree (`2d7b7f8`, review fixes `f5f15cb`), squash-merged.
- Decisions taken: the panel beside the content from `xl` (grid `1fr | 380px`), a bottom sheet
  below (D14); the scenario form one column at `xl` and two at `2xl` (changes the What if layout
  at 1280, classes only); a simulation behind "Show the calculation" with the result view
  embedded (headings from level 3); "Open in the form" on a narrow screen closes the sheet and
  focuses the form's heading (the sheet stays open when the type has no form); pressing the open
  type again keeps the prefilled answers; the decision page's threads query unchanged, What if
  asks `?agent=what_if`; the `ai_estimate` mark a wavy underline in the primary colour with a
  sparkle icon (was the destructive red, 11.3's review); a taken value the form rejects shows its
  error. Outside Owns: `components/trace/trace.tsx` (`ExternalSource` exported),
  `components/objects/claim-sources.ts` (`ai_estimate` in the legend's origins).
- Review (2026-11-15): nothing blocking; should-fixes applied (a rejected taken value, the
  embedded heading level, the sheet's focus, the narrow path in Playwright). Left: an estimate's
  input and step names are the model's identifiers, shown as written in every language (a label
  from the backend or the prompt: 11.10, "Needs owner review"); the form-level note stays after
  every field is edited; an optional input the simulation left out falls back to the file's
  value in the form (not checked against `preview_scenario`).
- Playwright: `expectNoOverflow` in the assistant's spec skips elements inside a box that
  scrolls sideways (the month tables, WCAG 1.4.10), as `what-if.spec.ts` does; `support.ts`
  unchanged. Outside Owns also: `backend/tests/agents/test_agents_chat_texts.py`, whose
  `chat.tool` branches now match the chat agent's tools and `SCENARIO_TOOLS`.
- Not verified: `aleksi.spec.ts` (needs migration 0012 on the dev database); the
  `reduced-motion` Playwright project for the assistant's spec (the spec runs in `default`).
- Texts for the owner's sign-off (R4), en / fi / sv:
  - `chat.whatIf.title`: Ask what if / Kysy, entä jos / Fråga: tänk om
  - `chat.whatIf.intro`: Describe a change in your own words, for example taking a job or
    moving. The answer shows what it would do to your benefits, month by month, worked out from
    your file. Trying a change doesn't alter your file. / Kerro omin sanoin, mikä on
    muuttumassa, esimerkiksi työn aloittaminen tai muutto. Vastaus näyttää kuukausi
    kuukaudelta, miten muutos vaikuttaisi etuuksiisi. Laskelma perustuu tietoihisi. Muutoksen
    kokeileminen ei muuta tietojasi. / Beskriv med egna ord vad som håller på att förändras,
    till exempel att du tar ett jobb eller flyttar. Svaret visar månad för månad hur det skulle
    påverka dina förmåner, uträknat utifrån dina uppgifter. Att prova en förändring ändrar inte
    dina uppgifter.
  - `chat.whatIf.notice`: This is AI output. An AI estimate is a rough figure, not a calculation
    by the benefit rules, and it is not legal advice. Check its working and sources before you
    rely on it. / Tämä on tekoälyn tuottamaa. Tekoälyn arvio on summittainen luku, ei
    etuussääntöjen mukainen laskelma, eikä se ole oikeudellista neuvontaa. Tarkista sen
    laskutapa ja lähteet, ennen kuin luotat siihen. / Det här är AI-genererat. En
    AI-uppskattning är en grov siffra, inte en beräkning enligt förmånsreglerna, och den är inte
    juridisk rådgivning. Kontrollera uträkningen och källorna innan du litar på den.
  - `chat.whatIf.simulation.*`: freeForm "Your changes, month by month" / "Muutoksesi kuukausi
    kuukaudelta" / "Dina förändringar, månad för månad"; understood "Taken from your question" /
    "Kysymyksestäsi otettu" / "Hämtat från din fråga"; changed "What was changed" / "Mitä
    muutettiin" / "Vad som ändrades"; show "Show the calculation" / "Näytä laskelma" / "Visa
    beräkningen"; openForm "Open in the form" / "Avaa lomakkeella" / "Öppna i formuläret";
    openFormHint "The form opens with these answers. You save it there." / "Lomake aukeaa
    näillä vastauksilla. Tallennat sen siellä." / "Formuläret öppnas med de här svaren. Du
    sparar det där."; notSaved "This calculation can't be saved. It stays in this
    conversation." / "Tätä laskelmaa ei voi tallentaa. Se säilyy vain tässä keskustelussa." /
    "Den här beräkningen kan inte sparas. Den finns kvar bara i den här konversationen."
  - `chat.whatIf.estimate.*`: show "Show the working and sources" / "Näytä laskutapa ja lähteet"
    / "Visa uträkningen och källorna"; inputs "What it is based on" / "Mihin se perustuu" / "Vad
    den bygger på"; working "Working" / "Laskutapa" / "Uträkning"; assumptions "Assumptions" /
    "Oletukset" / "Antaganden"; stepLine "{name}: {expression} = {result}"; minimum "the smaller
    of {operands}" / "pienempi luvuista {operands}" / "det mindre av {operands}"; maximum "the
    larger of {operands}" / "suurempi luvuista {operands}" / "det större av {operands}"; round
    "{operands} rounded to {places} decimal place(s)" / "{operands} pyöristettynä {places}
    desimaaliin" / "{operands} avrundat till {places} decimal(er)"; source.case "From your file:
    {type}" / "Tiedoistasi: {type}" / "Från dina uppgifter: {type}"; source.message "From your
    question" / "Kysymyksestäsi" / "Från din fråga"; source.simulation "From the calculation
    above" / "Yllä olevasta laskelmasta" / "Från beräkningen ovan" (source.simulationMonth
    appends ", {month}"); source.parameter "Rule value in force from {date}" / "Sääntöarvo
    voimassa {date} alkaen" / "Regelvärde som gäller från {date}"; unit.eur_per_day "{amount} a
    day" / "{amount} päivässä" / "{amount} per dag"; unit.days, months, persons as plurals;
    unit.percent "{value} %"
  - `chat.tool.*`: preview_scenario "Calculated the change" / "Laskettiin muutos" / "Räknade ut
    förändringen"; simulate_changes "Calculated the changes together" / "Laskettiin muutokset
    yhdessä" / "Räknade ut förändringarna tillsammans"; get_parameters "Read the benefit's rule
    values" / "Luettiin etuuden sääntöarvot" / "Läste förmånens regelvärden"
  - `whatIf.form.fromQuestion`: Taken from your question. / Otettu kysymyksestäsi. / Hämtat från
    din fråga. `whatIf.form.fromQuestionNote`: These answers come from your question to the
    assistant. Check them before you save. Saving is done here, with the button below. / Nämä
    vastaukset ovat peräisin kysymyksestäsi avustajalle. Tarkista ne ennen tallennusta.
    Tallennus tehdään tässä, alla olevalla painikkeella. / De här svaren kommer från din fråga
    till assistenten. Kontrollera dem innan du sparar. Du sparar här, med knappen nedan.
  - `provenance.kind.ai_estimate` unchanged from 11.3.

---

## 11.8 The What if eval: cases, runner and the recorded baseline
Status: done (2026-11-15)
Model: opus high
Owns: evals/golden/what_if/questions.yaml, evals/golden/what_if/README.md,
  evals/what_if/suite.yaml, backend/src/raindeer/evals/what_if/ (the runner, metrics, report and
  CLI), backend/src/raindeer/evals/__main__.py, justfile (the `eval` recipe's comment),
  evals/fixtures/llm/what_if/eval/, evals/reports/, backend/tests/evals/ (what if)
Depends on: 11.6
Checks: `just eval what_if --record` (live), then `just eval what_if` (replay reproduces it)

- About 30 cases on the TEST personas (D12): 12 paraphrases of the specs' golden cases (three per
  type, across fi, sv and en) with the expected preview; 6 combined changes with the expected
  months from `run_changes`; 6 estimates the engines' assumptions leave open, each with the
  expected amount derived from its parameters and sections (R5); 6 out of scope with the expected
  referral.
- Invariants, which fail the run: no digit in a sentence; every amount shown is a slot from a
  simulation, a parameter or an estimate that passed its checks; no estimate of an
  engine-covered amount shown.
- Reported without a gate: the share of engine cases whose simulation equals the expected one;
  estimates shown, within 1 EUR of the expected amount, and dropped by which check; referrals
  right; statements left out; the judge runs' agreement; steps, tokens and cost per turn; each by
  language.

Done when:
- [x] The case file is checked by a test (every engine case's expected result recomputes from
  the engine; every estimate case names its sources) (`test_eval_what_if_questions.py`: the 18
  engine cases recomputed on the seeded database; each estimate input found in its fact,
  parameter or question, its working recomputed by `check_working`)
- [x] `evals/reports/eval-what-if-<date>.{md,json}` is committed from the recorded run, the
  invariants at 1.0, and a replay reproduces its outcomes (`eval-what-if-2026-11-15`, recorded,
  then rewritten by replay with the review's new figures; `just eval what_if` replays with no
  outcome differing)
- [x] The estimate cases and their derivations are listed under "Needs owner review";
  `just lint test` green (STATUS.md; backend 8851 passed, 4 skipped, frontend 685)

Notes:
- Opus, high. 30 cases (D12): 12 catalog paraphrases (three per type, each type in fi, sv and
  en), 6 combined, 6 estimates, 6 out of scope, 2/2/2 by language within each kind; TEST
  personas (asserted). Recorded once with `just eval what_if --record` on the development
  mapping: scenario 71 calls, 597,512 prompt + 330,660 completion tokens; verify 93 calls,
  210,350 + 32,872; small 31 calls, 43,781 + 20,934; about 1.26 USD at the prices in
  `docs/local-environment.md` (the gateway reports no cost); no retries, no `budget_exceeded`.
- Baseline: invariants 1.0 (no digit in a sentence; every amount from a source; every estimate
  shown kept and none of an amount the engines compute; nothing stored). Engine cases 16/18
  (catalog 10/12, combined 6/6, all through `simulate_changes`), engine inputs equal 16/18;
  estimate cases shown 2/6, within 1 EUR 2/6 (the judges ran on 2, kept both, 3/3 each);
  referrals 6/6; 76 statements shown, 15 left out. By language: en engine 6/6, estimates 1/2;
  fi 5/6, 1/2; sv 5/6, 0/2. Four turns failed `agent_failed`, the answer cut off in reasoning
  (cat-08, cat-12, est-02, est-04), not re-recorded (R2). est-05 refused in code
  `engine_covers` (the model named toimeentulotuki without a month; L11); est-03 referred in
  scope as `debt_advice`. For 11.10.
- Decisions taken: the engine cases' expected months from the seeded case file in the database
  (it differs from the in-memory `PersonaCaseFile` for Jari); a simulation matches on its months
  (and type for a catalog case), the inputs reported beside it; the amounts invariant allows
  stored decision and deadline slots, resolved again from storage; the engine-covered check
  re-run on the model's written `benefit` and `month`, kept in the outcomes by a transport
  wrapper (`evals/what_if/written.py`); "nothing stored" added as a fourth invariant (ADR-0033),
  by row count and a digest of the rows per kind; steps as tool and model calls per turn;
  Mikael's engine cases dropped (his seeding month, June, gives no amounts); a replay-only
  `--rewrite-outcomes` rewrites the outcomes and the report after the recorded outcomes are
  reproduced.
- Review (2026-11-15): blocking: the owner-review list (now in STATUS.md). Should-fixes
  applied: the engine-covered invariant independent of the pipeline; an "engine inputs" figure;
  "nothing stored" by digest; injected-violation tests for every invariant branch; est-01 cites
  938/2014 § 9 subsection 3; Mikael's group asserted; the expected result computed before the
  turn. Left to the owner: est-02 and est-05 against L7 (L11).
- Outside Owns: `evals/what_if/chat_cases.py` (11.6's; `case_rows` returns digests, `ask_case`
  takes a `before_turn` hook; its cassette test still replays).
- Tests: the case-file and metrics tests first; the runner and CLI tests after their modules.
- Not verified: the local and showcase mappings; the gateway's spend; Langfuse was unreachable
  during the recording (no spans exported, warnings only).

---

## 11.9 Phase integration test, docs and wrap-up
Status: done (2026-11-15)
Model: opus high
Owns: backend/tests/integration/test_phase11_flow.py, docs/implementation-plan.md (Phase 11's
  outcome), docs/tasks/phase-11.md, STATUS.md
Depends on: 11.7, 11.8
Checks: `just lint test`; `just eval what_if`; `just eval agents`

- Over HTTP on replay, on Aleksi's seeded file: a take-a-job question answered with the engine's
  simulation equal to the preview; the thread listed by its agent and read back; a combined
  question; the estimate case; a referral; the same file's decision chat still answering; the
  export at schema 8 with the What if answers.
- The phase criteria ticked with their evidence; the decision log and the run summary; "Needs
  owner review": the texts by task, the prompts, the eval's estimate cases, the logged decisions.

Done when:
- [x] `test_phase11_flow.py` passes on replay (every request replayed as recorded, no setup
  change)
- [x] Every phase criterion is ticked with evidence or left open with its reason
- [x] `just lint test` green; STATUS.md says what the owner does next (migrate, sign-offs, 11.10)
  (backend 8852 passed, 4 skipped; frontend 685)

Notes:
- Opus, high (the test, the plan's outcome); the criteria, the run summary and STATUS.md by the
  orchestrator. The flow on Aleksi's seeded file in one rolled-back transaction: take-a-job
  (one catalog simulation equal to `POST /v1/scenarios/preview`, the thread listed and read
  back), job-and-move (`simulate_changes` only), subtenant (the estimate, `ai_estimate` on its
  slots), tax-on-pay (a referral), nothing stored across the four, threads by agent, the
  decision chat (`aleksi-appeal-time`, agent `chat`) answering, the export at schema 8.
- The 501 for `what_if` dropped from `api/chat.py`, `openapi.json` and `schema.d.ts` (only that
  entry changed on regeneration); `test_queries_agents_contract.py` lists `POST /v1/chat` as
  landed. Outside Owns: those four files.
- Phase review (2026-11-15, `main...HEAD`): nothing blocking; AGENTS.md's eight rules hold.
  Left: the form fills an optional input the simulation left out from the file, so its preview
  can differ from the answer's simulation (11.10); `answer.tsx`'s `?? []` fallback is dead;
  `NOT_IMPLEMENTED_RESPONSE` in `api/commands.py` unused again; `components/chat/simulation.tsx`
  imports from the What if route's modules.
- `just eval what_if` in replay on the final branch: no outcome differing. `just eval agents`:
  in-10 (L9).

---

## 11.10 Tuning and the owner's rating (attended, after the run)

Split (owner, 2026-11-16, with the plan): a prompt version needs a live recording and its review,
and the owner's rating of 20 answers takes the owner's own time, as 7.16 and 7.16b did. 11.10a
builds the rating sheet, tunes the prompts and records them; 11.10b reads the ratings back and
settles the gates and the alias. The form filling an optional input the simulation left out
(11.9's review) is a frontend fix, not tuning: moved to the "agent quality" task (STATUS.md).

Not part of `/run-phase 11`: attended sessions with the owner, as task 7.16b was.

## 11.10a The prompts tuned against the eval, the rating sheet
Status: done (2026-11-16)
Depends on: 11.9; owner: present for the live recordings
Suggested model: opus high

- Read the baseline: where the engine routing misses, which check drops the estimates, what the
  left-out statements were, why four turns were cut off and why est-03 was referred.
- The reasoning runaway first (four turns cut off at about 41,000 completion tokens): a reasoning
  setting on `raindeer-scenario` alone in `config.dev.yaml`, measured with `--only` on the four
  cases.
- Prompt versions against the eval, at most two of each, each recorded once with
  `just eval what_if --record`; the questions don't change. `what_if_answer` v3: the engine's ten
  assumptions with their sections, every estimate cited by a claim, its assumption texts in the
  person's language, an input's and a step's label in the person's language (a contract change:
  `openapi.json`, `schema.d.ts`, the frontend), the municipality from a lookup tool if the
  engine's data has names, else named in the answer (L10). `what_if_route` v2: What if's
  in-scope lines. The final versions also re-record `just record-what-if`.
- A rating sheet: `just eval what_if --rating-sheet` writes
  `evals/golden/what_if/owner-rating.yaml` from the final run (20 in-scope answers, each shown
  claim with its slot values and sources, each estimate with its working); the ratings are read
  back into the report without a gate.
- Live spend within 5 USD on the development mapping (owner, 2026-11-16).

Done when:
- [x] The rating sheet is written and read back (tests) (`test_eval_what_if_rating.py`;
  `evals/golden/what_if/owner-rating.yaml`, 18 answers, 67 claims, unrated)
- [x] The prompts' final versions are recorded against the eval, its invariants at 1.0, and
  `just record-what-if`'s cassettes replay on them (`just test`) (`eval-what-if-2026-11-16`;
  `what_if_answer` v3, `what_if_route` v2, with the repeat guard)
- [x] `just lint test` green; the prompts' statements of the law under "Needs owner review"
  (backend 8880 passed, 4 skipped; frontend 686; STATUS.md)

Notes:
- Opus 5.5, with the owner. Plan approved as proposed (the split, 5 USD ceiling, the lookup tool,
  labels in v3); two later choices by the owner in the session: keep v3 rather than a v4 after its
  recording, then add a loop guard when the subtenant fixture failed on v3's loop.
- Baseline read (2026-11-15 recording): the four failed turns each reasoned to 40,960 completion
  tokens and never answered; of the 15 statements left out, 8 called a total difference "total
  income before tax" or stretched one month's value to "from then on" (overstated, not stated),
  2 were the judge's `value_mismatch`, 3 were est-05's (L11); est-03 (electricity and insurance)
  went to `debt_advice` after the route's first answer was invalid. With reasoning capped, est-02
  and est-04 still failed: the model wrote "I have what I need, let me write the JSON" and called
  `get_parameters` (seven times) or `list_facts` again instead of answering.
- Changes: `reasoning_effort: medium` on `raindeer-scenario` only (`config.dev.yaml`; at the
  default four turns ran out of tokens; extraction keeps Qwen's default, ADR-0022's amendment of
  2026-11-16); `what_if_answer` v3 (the ten assumptions with their sections, the benefits' names
  as the app's texts give them in each language, a total as "wages and benefits together", one
  month per value, a baseline as "without the change", `benefit: null` for an amount about a
  rule, every estimate given by a claim, labels, find_municipality, answer in text before the
  JSON); `what_if_route` v2 (v1 plus one paragraph: the person's own costs are in scope; the
  catalog's lines stay word for word, as the test requires); the tool `find_municipality` (the
  engine's own municipality table by Finnish name, L10; What if only); labels on an estimate's
  inputs and steps in the person's language (domain, model output, view, `openapi.json`,
  `schema.d.ts`, the estimate card; a digit in one refuses the estimate, as in the subject); the
  rating sheet; `AgentRun.stop_on_repeat` (What if only): a call repeated with the same
  arguments isn't run, gets a fixed note (`repeated_call`), and the next request offers no tools.
- Recordings: v3 once in full (`just eval what_if --record`); `just record-what-if` on v3, where
  aleksi-subtenant looped on `list_facts` and failed, so `test_phase11_flow.py`'s estimate step
  would fail; with the owner's go, the guard, then only the cases whose recording held a
  repeated call recorded again: aleksi-subtenant and 13 eval cases (cat-01, 02, 04, 05, 09, 10,
  11, com-01, 05, 06, est-01, 02, 06). The guard changes no request of a run without a repeat, so
  the other 17 recordings stand; `just eval what_if` replays all 30 to the recorded outcomes.
- Result against the baseline (2026-11-15 → 2026-11-16): invariants 1.0 → 1.0; failed turns
  4 → 1 (est-04, cut off in reasoning); engine cases 16/18 → 17/18 (cat-08 asks what the utilities
  will be instead of calculating); estimates shown 2/6 → 2/6 (est-01 and est-03 now; est-06's
  estimate refused for a digit, est-02's and est-05's for naming toimeentulotuki, L7/L11);
  referrals 6/6 → 6/6, in-scope questions referred 1 → 0; statements shown 76 → 67, left out
  15 → 17 (two more answers now reach the judge); tool calls 30 → 76; estimated cost of a full
  recording 1.26 → 1.67 USD.
- Spend: the gateway's total went from 14.16 to 18.80 USD (4.64 of the 5 USD ceiling): two
  `--live`/`--record --only` runs on v2 (0.76), the v3 recording (2.36), `record-what-if` (0.53)
  and the re-recordings (about 1.0).
- `stop_on_repeat` carries weight: its note is in 13 of the 30 eval recordings and in
  aleksi-subtenant; once it fires the run has no tools for its remaining steps. Review (nothing
  blocking): a blank municipality name and a blank label now find none and show the identifier,
  the trace's finish says whether a repeat fired; L12 and L13 logged for the owner; no unit test
  asserts the What if agent sets the flag (the cassette replays do).
- Left for 11.10b or "agent quality": est-04 still runs out of reasoning tokens at medium (it
  called `find_municipality` four times with different names, so the guard didn't fire); the
  judge (`verify_claim`) twice gave `value_mismatch` for a claim stating an estimate's own amount
  (est-06 in the baseline, est-03 on v3 before the guard); sentences on a total still judged
  overstated in Swedish ("löner och stöd tillsammans"); the sheet has 18 answers, every in-scope
  answer that showed a claim, under the suite's 20.
- After the review: `test_phase11_flow.py` asserts the job-and-move turn's scenario tools (it now
  calls `find_municipality` first); the What if examples rewritten (`WRITE_EXAMPLES=1`, each
  estimate input's `label` as null). A first `just lint test` met three migration tests in a
  deadlock with the reviewer's parallel run on the same test database; the second run, alone,
  was green.
- New texts for sign-off (R4): the tool's progress text `chat.tool` → `find_municipality`: en
  "Looked up the municipality's number", fi "Haettiin kunnan numero", sv "Slog upp kommunens
  nummer".

## 11.10b The owner's rating, the gates and the alias
Status: done (2026-11-16)
Depends on: 11.10a; owner: present
Suggested model: opus high

- The owner rates the sheet; the ratings read back into the report.
- With the owner: whether the eval gets gates (proposal: the invariants at 1.0, engine cases at
  least 0.9, referrals 1.0, at most one in-scope referral, no failed turns, the rating at least
  0.95 as in the agents' eval), and whether the assistant's alias moves on the development
  mapping. A run of the eval on the showcase mapping needs the Anthropic key and the showcase
  smoke run (STATUS, "Later").

Done when:
- [x] The owner's rating is recorded with the eval's report, and the prompts in use are the
  versions it rated (`evals/reports/eval-what-if-2026-11-16.md`, "Owner's rating": 66 of 67,
  0.985, none stale; `what_if_route` v2 and `what_if_answer` v3, `agents/what_if.py`)
- [x] The decisions on gates and on the alias are recorded (an ADR-0033 amendment if one changes)
  (ADR-0033, "Amendments", 2026-11-16: the gates; the alias unchanged, in the same amendment and
  the notes below)

Notes:
- 2026-11-16, before the task: the owner's rating is in the sheet, 66 of 67 claims `supported`
  and cat-01's third claim `partly` (0.985), decided by the owner on the recommendation of the
  11.10a session, which checked every bracketed value against its cited source; 15 notes on the
  wording (a unit said twice, a minus sign after "lower", misspelled benefit names in com-01),
  accepted by the owner and left to "agent quality". The committed report still says "not
  measured": rewriting it with the rating is this task's first step. The `find_municipality`
  texts are signed off and L12 and L13 confirmed the same day; v3's statements of the law are
  still open.
- 2026-11-16, the session (Fable 5.2, with the owner). Plan approved as proposed: the gates as
  the task proposes them, the alias left where it is.
- Gates (ADR-0033 amendment 2026-11-16; `evals/what_if/suite.yaml`): engine cases with the
  expected simulation at least 0.9, referrals 1.0, at most one in-scope question referred, no
  failed turn, the owner's rating at least 0.95. As in the agents' eval, the rating is read from
  the sheet and fails nothing while unrated or changed, and a gate a run had nothing to measure
  on fails. On `eval-what-if-2026-11-16`: 0.944, 1.0, 0, **1 failed turn (est-04): fails**,
  0.985. The owner chose "no failed turn" over "at most one" (a threshold fitted to the result):
  `just eval what_if` exits 1 until "agent quality" records again; the eval isn't run in CI.
  Estimates shown (2/6) keep no gate.
- The alias: `raindeer-scenario` stays on Qwen 3.8 27B with `reasoning_effort: medium`. A move
  records all 30 eval cases and `record-what-if` again (about 2.2 USD of the 4.20 left under the
  23 USD cap) and makes the 18 rated answers stale; the mapping's other chat model, GPT-OSS 120B,
  is the estimate judge. No change to a mapping, so no amendment beyond the gates'.
- The report: `just eval what_if --rewrite-outcomes` (a replay, no gateway call) rewrote
  `evals/reports/eval-what-if-2026-11-16.{md,json}` with the gates and the rating (66 of 67,
  0.985; en 29/29, fi 14/15, sv 23/23; none stale, so the recorded answers are the rated ones);
  `outcomes.json` unchanged. The prompts in use: `ROUTE_PROMPT` `what_if_route` v2 and
  `ANSWER_PROMPT` `what_if_answer` v3 (`agents/what_if.py`). The report's JSON is format 2
  (`gates`; `failed` counts them).
- Left to "agent quality": est-04's cut-off, now the one failing gate; the rest of 11.10a's list.
- Review (`reviewer`): nothing blocking. Fixed: `docs/implementation-plan.md`'s phase 11 line
  still called the eval ungated; the CLI test's assertion on the failed-turns line was met by
  "FAILED" alone, now a pattern on the line; `invariants_hold` asserted directly; an ADR line
  reflowed. Left: the report's JSON gives a gate's `passed` but not whether a run measures it
  (only the owner's rating isn't), as the agents' report does.
- Checks on the final code: `just lint test` green (backend 8888 passed, 4 skipped; frontend
  686). `just eval what_if` in replay reproduces the recorded outcomes and exits 1 on the
  failed-turns gate, as decided.

---

## Run summary

Run 2026-11-14 to 2026-11-15 (`/run-phase 11`, stopped once at the owner's weekly usage limit
after 11.4's implementation and resumed; two more API limits mid-task, resumed in place).
Orchestrator: Opus 5.5. All nine run tasks done; two phase criteria open (below).

| Task | Commit | Model | Notes |
|---|---|---|---|
| 11.1 the `raindeer-scenario` alias | `8c2b195` | sonnet medium | smoke 4/4 live; cap 23 USD (L1) |
| 11.2 free-form changes in the engine | `4c233ce` | opus high | L2, L3 |
| 11.3 the contract, migration 0012 | `95081d1` | opus high | L4, L5 |
| 11.4 the assistant's tools and slots | `42598ee` (wip), `4015319` | opus high | L6 |
| 11.5 estimate checks, `verify_estimate` | `bcc95ea` | opus high | 11 cases live, 11/11; L7, L8 |
| 11.7 the assistant on the What if page | `e23395e` | sonnet high (worktree) | Playwright on `demo-up` |
| 11.6 the What if agent and its turn | `1a58af7` | opus high | 7 cases live; L9, L10 |
| 11.8 the What if eval | `072bd80` | opus high | 30 cases live, about 1.26 USD; L11 |
| 11.9 the flow, the plan's outcome | `15370b0` + this commit | opus high | |

Reviews: every task by the `reviewer`; blocking findings fixed in 11.5 (the number reader read
fragments of numbers) and 11.8 (the owner-review list); real bugs found by review tests in 11.6
(`_fit`) and 11.4 (an overflow crash). Live recordings (R2): 11.1's smoke, 11.5 (33 requests),
11.6 (two runs, v1 discarded), 11.8 (195 calls); no `budget_exceeded`; the gateway reports no
cost, so the spend is not verified (11.8's estimate about 1.26 USD).

Decisions taken on the owner's behalf: L2 to L11 in the Decision log; **to confirm**: L6 (a
statute amount's badge), L7 (the engine-covered check on the stated fields), L8 (e-11's label),
L9 (in-10 left to "agent quality"), L10 (municipality codes), L11 (est-02 and est-05).

Open criteria: the owner's part of the last one (`just migrate`, the sign-offs).

Owner review (STATUS.md, "Needs owner review"): the texts of 11.3 and 11.7 in fi, sv and en; the
prompts' statements of the law (11.5, 11.6); the labelled and eval estimate cases with their
sources (11.5, 11.8); L6 to L11.

Owner actions left (everything signed off and `just migrate` done, 2026-11-15): push and the pull request; task 11.10 (attended: the prompts' known gaps, the four
cut-off eval turns, the estimate names shown as the model's identifiers, the form's optional
inputs).

Not verified: the local and showcase mappings; the gateway's spend; the cases of `just eval agents` after in-10; the `reduced-motion`
Playwright project for the assistant's spec; Langfuse spans of 11.8's recording.
