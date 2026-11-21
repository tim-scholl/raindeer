# Phase 9 — Showcase readiness

Goal: the final showcase runs reliably. The showcase mapping's models are checked live and
priced, the verifier on it is measured, and the Aleksi story is recorded once on the showcase
models (Sonnet 5.5, Haiku 5.5) and replayed free from one command. A few cheap hardening fixes
are done, and two dress rehearsals pass within the showcase share of the budget.
Spec: `docs/implementation-plan.md`, "Phase 9" with the owner's re-plan of 2026-10-28;
`STATUS.md` ("Later / parked ideas": the showcase smoke run, "From 10.7", "From Q.6",
"From 6.14", `CaseRepository._to_model`, `users.origin_event_id`; "Owner actions needed": the
Finlex terms).
Decisions: ADR-0022 (the mappings, the budget and caps; amendments of 2026-11-09 on `max_tokens`
and 2026-11-14 on the showcase pairing), ADR-0004 (amendment 2026-11-14: the verifier of the
writers' family on this mapping only), ADR-0024 (the verifier; its amendment of 2026-11-09 on
repeatability), ADR-0027 with its amendment of 2026-11-08 (the demo's cassettes), ADR-0033 (the
What if assistant on Sonnet 5.5 for the showcase; "a run on the showcase mapping waits for its
smoke run"), ADR-0009 and ADR-0015 (the cloud KMS and the retention job, both out).
Execution: attended, one task per session; the owner is present for every live call.
Branch: `phase-9/showcase-readiness`, from `agent-quality/recording` at `8591443` (D1); it
rebases onto `main` once the agent-quality pull request is merged.

Planned 2026-11-18 (docs only, no application code in that session). Comes after the "export
fonts" task, which 9.6's PDF export needs; 9.1 to 9.5 don't depend on it. Added to the phase as
task 9.7 on 2026-11-20 (owner), done before 9.6.

## Phase done when

- [x] The showcase mapping's Anthropic aliases have answered live through the gateway. The
  routing, the prices LiteLLM counts, the `response_format` sent, the dropped `temperature`
  and the `max_tokens` caps are checked and written into ADR-0022 (9.1: 16 of 16 smoke checks
  live on Sonnet 5.5 and Haiku 5.5, 0.2222 USD; ADR-0022 amendment of 2026-11-18)
- [x] Haiku 5.5 meets `verifier_supported_precision` of at least 0.95 on each of three runs of
  7.16's 78 labelled claims, or `raindeer-verify` on the showcase mapping is back on GPT-OSS
  120B (D5, 9.2: 0.968, 0.971 and 1.000, so verify stays on Haiku 5.5)
- [x] The Aleksi story is recorded once on the showcase mapping with Aleksi's own onboarding
  answers. It then passes twice in both Playwright projects on the replayed demo stack, with
  nothing sent to a model (9.3, 9.4)
- [x] One command brings the demo up from a stopped stack, and one command resets it. A runbook
  holds the demo's script, the reset and the live fallback (9.4)
- [x] A row that fails validation in `CaseRepository._to_model` puts no decrypted value in the
  error or the log. `users.origin_event_id` is indexed, and the owner has run `just migrate`.
  The audit's findings are listed (9.5: `StoredRowError` and its test; migration 0013 run by the
  owner 2026-11-19; the audit's findings and proposals in 9.5's Notes)
- [x] Two dress rehearsals have passed, the spend is read against the showcase share, and the
  plan's outcome is written (9.6: one rehearsal passed, the second waived by the owner; 2.8205 of
  the 35 USD share spent, 32.1795 left under the cap; the outcome under "Phase 9" in the plan)
- [x] The PDF export shows Sámi and Polish letters, warns of characters it can't show, and the
  DOCX carries the letter's language (9.7: DejaVu Sans embedded, `pdf_missing_characters`,
  the DOCX proofed in fi-FI, sv-SE or en-GB; its warning texts signed off 2026-11-20)
- [x] `just lint test` green on the branch (9.6's last run, after the review's fix: backend 8988
  passed, 4 skipped; frontend 705)

## Scope

In, each with its source:
- the showcase smoke run: routing and prices of `claude-sonnet-5-5` and `claude-haiku-5-5` in
  LiteLLM v1.103.0, the `response_format`, `temperature` and a `max_tokens` cap (ADR-0022
  amendments 2026-11-09 and 2026-11-14; STATUS, "The showcase smoke run") → 9.1
- the verifier of the writers' family measured on 7.16's labelled claims (ADR-0004 and ADR-0022
  amendments 2026-11-14), the What if assistant's first run on the showcase mapping (ADR-0033
  amendment 2026-11-16) → 9.2
- the demo's data: the story's onboarding with Aleksi's own answers, not 1 EUR (STATUS,
  "From Q.6"); the What if form's months from the server, not the browser (STATUS, "From 6.14");
  the recorded API examples drifted from the seed (STATUS, "From 10.7") → 9.3
- a reliable way to run the demo: the story recorded on the showcase mapping, one command, a
  reset, a runbook, the live fallback (plan, "Phase 9", re-plan: "a reliable way to run the
  demo") → 9.4
- core hardening, the cheap items tagged for phase 9: `CaseRepository._to_model` (AGENTS.md
  rule 6; STATUS: "at the latest phase 9"), the `users.origin_event_id` index (STATUS: "at the
  latest phase 9"), a read-only dependency audit → 9.5
- the budget check and the rehearsals (plan, re-plan: "a budget check") → 9.6

Out, with the reason:
- The OWASP ASVS review, malware scanning, backup and restore, retention jobs (ADR-0015), the
  DPIA inputs and staging: out by the re-plan of 2026-10-28 (plan, "Phase 9").
- Rate limits on upload and chat: dropped by the owner on 2026-10-28 as deployment-only ("upload
  concurrency with rate limits", STATUS).
- Postgres row-level security and a cloud KMS behind `KeyProvider` (ADR-0009): tagged "phase 9"
  before the re-plan. Both belong to a deployment, and the project isn't deployed.
- The full eval suite in CI (the original phase 9 list): the replays need the database with the
  corpus fixtures, and their run time isn't known. Not in the re-plan's list; the owner can pull it in.
- Any prompt change. It would mean the agents', the What if and the demo cassettes recorded
  again, and the ratings done again (agent quality's second part, unplanned). This covers the
  redaction over-match in the What if case-file message (STATUS, "From Q.6"; needs an ADR-0017
  amendment) and "Muuttomukavasi" (STATUS, "From Q.7").
- More draft types in the demo (D7): the story keeps its one appeal.

## Rules for every task

- R1 Live calls only where the budget table lists them, on the showcase mapping, with the owner
  present. Tests and CI never call a model.
- R2 The mapping is the owner's to switch (`LITELLM_MAPPING` in `infra/compose/.env`). The
  mapping's file and the provider keys are resolved when the container is created, so a switch
  or a new key needs the gateway recreated, not restarted: from this worktree,
  `docker compose -f infra/compose/docker-compose.yml --env-file <main checkout>/infra/compose/.env up -d --no-deps litellm`,
  which also mounts this worktree's `infra/litellm` (the main checkout's otherwise). An edit to
  the mounted file only needs `docker restart raindeer-litellm-1`. A session never reads `.env`.
  It checks which mapping is mounted from the container's mount (`docker inspect
  raindeer-litellm-1`, the source of the mounted config), not from `.env` (corrected at 9.1's
  plan, owner, 2026-11-18).
- R3 Cassettes are written once in this phase: the demo's, in 9.4. 9.1 and 9.2 run
  `just smoke-models` without `--record` and the evals with `--live`, which write none. A live
  eval's report must not overwrite a committed baseline under `evals/reports/`. The task checks
  how the CLI names it, and keeps each run's report under a name of its own or outside the repo.
- R4 Each live task has a ceiling (below). A `budget_exceeded` answer or a reached ceiling stops
  the task at a `wip:` commit, with what remains written in `STATUS.md`. The gateway reports no
  cost to a session, so the owner reads LiteLLM's spend page before and after each live task,
  and the task notes both figures and compares their difference with the task's estimate in the
  budget table, per model from the gateway's `/global/spend/models`. A cost far from the
  estimate is reported to the owner before the next live step (owner, 2026-11-18: the condition
  for pricing by LiteLLM's downloaded list, 9.1's Notes). The owner also watches the Anthropic balance (D8).
- R5 No prompt, tool list or redaction change (Scope, "Out"). If Sonnet 5.5 or Haiku 5.5 needs
  one to work, the task stops and asks the owner.
- R6 New or changed user-facing texts are drafted in en, fi and sv and listed in the task's Notes
  for sign-off.

## Budget

The showcase share is 30 € (ADR-0022), taken as 35 USD of gateway headroom. The gateway keeps
one spend counter for both mappings. That is an inference, and 9.1 checks it before any spend.
So the showcase mapping's `max_budget` becomes the spend read at the switch plus 35 USD (D3).
The hard cap behind it is the Anthropic account's prepaid balance: 20 USD, auto-reload off,
monitored and topped up by the owner (D8, 2026-11-18). Cerebras, Voyage and Mistral keep their
own prepaid balances.

| Task | Live calls | Ceiling USD | From |
| --- | --- | --- | --- |
| 9.1 | the smoke suite's checks of the Anthropic aliases (`just smoke-models --alias explain --alias draft --alias verify --alias scenario`, no `--record`), a few single requests to read what the gateway sends | 0.50 | the smoke cassettes on the development mapping: 33 calls, 140,581 prompt and 8,714 completion tokens; all of them at Sonnet's 2 / 10 USD would be about 0.37 |
| 9.2 | `eval agents --live --only judge/` three times (Haiku); `eval what_if --live --only` on 6 cases; `eval agents --live --only` on Aleksi's explanation and draft cases and 6 chat answers | 3.00 | judge: 78 calls, 78,740 / 23,704 tokens on the development mapping, about 0.02 a run at Haiku's 0.10 / 0.50; What if: 30 cases, 1.46 M / 0.20 M tokens, about 0.15 a case on Sonnet, so 6 cases about 1.0; the agents' subset about 1.0 |
| 9.4 | `just demo-record` on the showcase mapping, the story once, one retry | 2.50 | the demo cassettes on the development mapping: `api.json` 88,616 / 9,169 and `worker.json` 30,100 / 38,285 tokens, about 0.70 at Sonnet's prices; Q.6 cost 0.31 on Qwen |
| 9.6 | optional: one live run of the story on the showcase mapping (the fallback rehearsed) | 1.50 | as 9.4, one run |

Total ceilings: 7.50 USD, within 35 USD of headroom and, being mostly Anthropic calls, within
the 20 USD balance. The figures come from token counts recorded on Qwen and GPT-OSS. Anthropic's
tokenizer differs, and both models bill their thinking as output, so they are estimates. The
owner's spend readings are the measure. A live showcase on the day costs about 1 to 1.5 USD a
run on top (9.4's figure), which the balance covers if the rehearsals stay within their
ceilings.

## Decisions

Answered by the owner on 2026-11-18, each as recommended unless noted:
- [x] D1 The branch: stacked on `agent-quality/recording` (its pull request isn't merged yet) /
  from `origin/main` / wait. **Stacked**, as `phase-9/showcase-readiness` in its own worktree
- [x] D2 What the showcase shows: the Aleksi story recorded once on the showcase mapping, then
  replayed / live on every run / the Qwen cassettes replayed. **Recorded on Sonnet, replayed**; a
  live run stays a rehearsed option (9.4, 9.6)
- [x] D3 The showcase cap: `max_budget` = the spend read at the switch + 35 USD / 35 as one total
  for both mappings. **Spend at switch + 35** (9.1)
- [x] D4 The task set: six tasks / four with 9.1 + 9.2 and 9.5 into 9.4 merged. **Six**
- [x] D5 The verifier's rule: `verifier_supported_precision` of at least 0.95 (the agents eval's
  existing gate) on each of three runs of the 78 labelled claims, else `raindeer-verify` on the
  showcase mapping goes back to Cerebras GPT-OSS 120B, the cross-family pick before 2026-11-14 /
  measure, then decide / keep Haiku regardless. **0.95 gate, else GPT-OSS** (9.2)
- [x] D6 The evals on the showcase mapping: subsets of about 2.5 USD / both in full, about
  11 USD / the labelled claims only. **Subsets** (9.2)
- [x] D7 Draft types in the demo: the appeal only / add a change report from the chat.
  **Appeal only**
- [x] D8 The Anthropic balance: 30 USD, no auto-reload (recommended) / 15 USD. **20 USD, no
  auto-reload**: the owner's own figure, monitored and topped up as needed (owner, 2026-11-18)
- [x] D9 `max_tokens` in the gateway (ADR-0022 amendment 2026-11-09): 32,000 on the Sonnet
  aliases, 16,000 on Haiku / set from 9.1's measurement. **32k / 16k**. A cut-off answer
  raises a cap, never the reverse (9.1)
- [x] D10 extract, vision and small on the showcase mapping: stay on Qwen 3.8 27B / small to
  Haiku 5.5. **Stay on Qwen**: the routing prompts were tuned on it, and intake replays in the
  demo (9.1 writes it into ADR-0022)
- [x] D11 The dependency audit: `pnpm audit` and `uvx pip-audit` run once, nothing added to the
  manifests or CI, no version changed without the owner / `pnpm audit` only / none.
  **Both, read-only** (9.5)
- [x] D12 The story's onboarding: Aleksi's own answers (`evals/personas/aleksi.yaml`, signed
  off 2026-11-09) / leave 1 EUR. **Aleksi's own answers** (9.3), before 9.4 records

Taken from the sources, not asked again:
- Rate limits, RLS and the cloud KMS are out (Scope, "Out").
- If LiteLLM sends a forced tool choice for the JSON-schema `response_format`, explain and draft
  go back to `claude-sonnet-5` (ADR-0022 amendment 2026-11-14). **To confirm at 9.1's plan:**
  planning reads that rule as covering `raindeer-scenario` too, since ADR-0033 put the What if
  assistant on the same model as explain.

---

## 9.1 Showcase smoke run
Status: done
Depends on: owner: the Anthropic account with 20 USD prepaid and auto-reload off,
`ANTHROPIC_API_KEY` in `infra/compose/.env`, Anthropic's region, retention and training terms
noted in `docs/local-environment.md` (as for Cerebras and Voyage on 2026-10-29); the stack up
Suggested model: opus high

- Before any spend: the owner reads LiteLLM's total on the development mapping, switches to
  `showcase` and recreates the gateway (R2), then reads it again. The same figure confirms one counter
  for both mappings. Then `max_budget` in `config.showcase.yaml` becomes that figure + 35 (D3),
  and the gateway restarts.
- Check that LiteLLM v1.103.0 routes and prices both model ids. If its table lacks them, add
  `model_info` costs from Anthropic's price page, read by the owner, so the cap counts them.
  Haiku's price above 100,000 prompt tokens: note whether LiteLLM can express it. The verify
  prompts recorded on the development mapping average about 1,000 tokens, so the tier is
  unlikely to apply.
- Check how LiteLLM sends the client's JSON-schema `response_format` to Anthropic, with a single
  request through the gateway and its debug output, no `.env` read. A forced tool choice means
  explain, draft (and scenario, if the owner confirms) go to `claude-sonnet-5` (Decisions).
- Check that dropping `temperature` is needed and enough, and set `max_tokens` at 32,000 on the
  Sonnet aliases and 16,000 on Haiku in the gateway config (D9). Then run the smoke suite's
  checks of the four Anthropic aliases, without `--record` (R3).
- An ADR-0022 amendment with what was found: the prices, the counter and the cap, the
  `response_format`, `temperature`, the caps, and extract, vision and small staying on Qwen
  (D10). `docs/local-environment.md` gets the same.

Files: `infra/litellm/config.showcase.yaml`, `docs/adr/0022-hosted-model-providers.md`,
`docs/local-environment.md`, `docs/owner-checklist.md`, `evals/reports/smoke-models-<date>*`.

Done when:
- [x] The smoke suite's checks of explain, draft, verify and scenario pass live on the showcase
  mapping; its report is committed
- [x] LiteLLM's spend page shows a cost for each Anthropic model called (read by the owner),
  and the counter's behaviour across the switch is written in ADR-0022
- [x] `config.showcase.yaml` holds the new `max_budget`, the `max_tokens` caps and any
  model change the `response_format` check forced; `just lint` green (`test_external_aliases_config.py`)
- [x] The ADR-0022 amendment and `docs/local-environment.md` record what was checked and
  what wasn't; the spend before and after is in Notes (R4)

Notes:
- 2026-11-18, Opus 5.5. Owner decisions at the plan: `raindeer-scenario` follows explain on the
  `response_format` rule; R2 corrected (a switch or a new key needs the gateway recreated, not
  restarted; from this worktree with `--env-file`, so the worktree's `infra/litellm` is mounted);
  a probe alias for `temperature` approved, then not needed (below). The owner went ahead with
  Anthropic's retention and training terms not yet noted (a listed dependency); they're to be
  settled before 9.2 sends the eval inputs.
- Deviation, accepted by the owner (2026-11-18) on condition that each live task's spend is
  compared with its estimate (R4): the bundled price table lacks both models, but no `model_info`
  costs were added, against the task's "If its table lacks them". The startup download prices
  them, Haiku's tier above 100,000 tokens included, which flat config costs would drop, and it
  also carries the capability flags config costs wouldn't replace.
- Spend (R4, owner's readings): 23.8376 USD on the development mapping, 23.8376 after the switch
  to `showcase` (one counter for both), 24.0598 after the smoke run: 0.2222 of the 0.50 ceiling.
  Per model, read by the session from the gateway's `/global/spend/models` (the master key from
  the container's environment, not printed): Sonnet 5.5 0.2202 (12 requests), Haiku 5.5 0.0020
  (4 requests; the spend page rounds it to 0.00). `max_budget` 58.8376 (D3).
- Free checks before the run: LiteLLM's code in the container, `/model/info`, and
  `/utils/transform_request` (builds the provider request, sends nothing). Prices come from the
  list the gateway downloads at startup (the bundled one lacks both models); `response_format`
  goes out as native `output_format`, no tool, so nothing moves to `claude-sonnet-5`; LiteLLM
  refuses `temperature=0` itself on both models, so the drop is needed and the probe alias
  wasn't added; the `max_tokens` caps reach the request.
- Smoke run: `RAINDEER_LLM_REPLAY_MODE=live uv run --env-file <main checkout>/infra/compose/.env
  python -m raindeer.llm.smoke --alias explain --alias draft --alias verify --alias scenario`
  from `backend/` (`just` in the worktree finds no `.env`), 16 of 16 pass, mode live. The app's
  Langfuse exporter logged connection errors (Langfuse not running); no effect on the calls.
  The `long_context` rows' "likely overflowed the context" is the suite's heuristic against its
  own 32,768 / 16,384-token setting, not the models' window.
- Test first: `test_every_anthropic_alias_drops_temperature_and_caps_its_output` failed on the
  missing caps, then passed.
- After the commit (owner, 2026-11-18): Anthropic keeps API inputs and outputs 30 days, no zero
  data retention agreement; training on API inputs off; ADR-0022's planning amendment confirmed.
  The region is noted: the workspace geo is the United States (the Console's data controls,
  owner), the inference geo global routing by default (US only at 1.1 times the rate), no EU
  option on the first-party API. Not checked: Anthropic's own price page;
  whether the caps suffice for the agents' longest answers (9.2, 9.4).
- For 9.4: after each gateway start on the showcase mapping, `/model/info` must show the four
  Anthropic aliases' costs and `supports_native_structured_output`. Open: pin the downloaded
  price list (`LITELLM_MODEL_COST_MAP_URL` to a fixed commit), since it comes from GitHub `main`.

## 9.2 The verifier and the evals on the showcase mapping
Status: done
Depends on: 9.1
Suggested model: opus high

- `just eval agents --live --only judge/` three times on the showcase mapping (Haiku 5.5),
  keeping each run's report (R3). Report the precision of each run and how far the three runs
  agree. That is the repeatability ADR-0024's amendment of 2026-11-09 asks for, on this mapping.
- Apply D5. If any run is below 0.95, `raindeer-verify` on the showcase mapping goes back to
  GPT-OSS 120B. Its figures on the labelled claims are the development mapping's recorded ones
  (7.16), so no extra run is needed. Either way, an ADR-0022 amendment records the result, and
  ADR-0004's exception is closed if it no longer applies.
- `just eval what_if --live --only` on 6 cases: 2 engine, 2 estimate, 1 combined, 1 referral,
  chosen at the task's plan. Then `just eval agents --live --only` on Aleksi's explanation and
  draft cases and 6 chat answers, the track-deadline proposal among them. Read for failed turns,
  the invariants, a missing proposal and the Finnish wording. Nothing is rated (D6).
- The findings that matter for the demo go into 9.4's plan. Examples: a turn that fails, or a
  chat that doesn't propose the deadline.

Files: `infra/litellm/config.showcase.yaml` (only if D5 moves verify),
`docs/adr/0022-hosted-model-providers.md`, `docs/adr/0004-litellm-role-aliases.md` (only if so),
`evals/reports/` (the live reports, named per R3), `docs/tasks/phase-9.md`.

Done when:
- [x] Three runs' precision and their agreement are in Notes and the ADR-0022 amendment, and
  D5's outcome is applied in the config
- [x] The What if and agents subsets have run live, with each case's outcome and any failed
  turn listed in Notes
- [x] The spend before and after is in Notes and within the ceiling (R4)
- [x] `just lint test` green

Notes:
- 2026-11-18, Opus 5.5. Plan approved by the owner with four deviations: each labelled claim's
  verdict added to the agents report's JSON (`report.py`, test first), since a live run keeps no
  outcomes and the counts alone can't show agreement; the live reports moved after each run into
  `evals/reports/showcase-9.2/` under their own names (a live report is
  `eval-<suite>-<date>.live.local.*`, gitignored, and a second run the same day overwrites it; the
  folder's names don't look like a baseline to the eval-runner, R3); the track-deadline proposal
  read from `just record-chat --live --case aleksi-track-deadline`, as the agents eval has no such
  case; the What if console output kept there too, as nothing else keeps a live case's claims.
  Live commands from `backend/` with `uv run --env-file <main checkout>/infra/compose/.env`.
- Verifier, D5: `--only judge/` three times on Haiku 5.5: precision 0.968, 0.971, 1.000 (recall
  0.732, 0.805, 0.732; GPT-OSS's recorded run 1.000 and 0.951). Each run meets 0.95, so
  `raindeer-verify` stays on Haiku and the config's verify entry is unchanged; ADR-0004's
  exception stays. Agreement: the same verdict in all three runs on 66 of 78 claims (0.846), run
  pairs 70, 69 and 71; the differing claims are c-03, c-09, c-14, c-22, c-42, c-43, c-47, c-50,
  c-55, c-56, c-69, c-74, all but c-56 between "partly" and a neighbour. c-56 (unsupported) was
  judged supported in two runs. Per language, Finnish 0.964 / 0.966 / 1.000, Swedish and English
  1.000 in each. `judge-agreement.txt` holds the figures.
- Stopped under R5 at the first What if run: 5 of 6 turns failed with a 400. Anthropic refuses
  `discriminator` in a structured-output schema, which the answers of explain, draft, chat and
  What if all carry (Pydantic's discriminated unions); verify's, the estimate judge's and the
  router's don't, so the judge runs weren't affected. The owner chose a gateway hook (option A,
  2026-11-18) over changing the app's requests, which would have meant every cassette recorded
  again. After the hook dropped the keyword, the second run failed the same 5 turns: Anthropic
  refuses the What if answer's schema as "The compiled grammar is too large" beside the dummy
  tool LiteLLM adds for a history with tool calls. `tool_choice` none, checked first through
  `/utils/transform_request` and one probe, gets it through; the hook sends it on such requests
  (a structured answer after tool calls with no tools of its own). Within option A, so not asked
  again. Files: `infra/litellm/hooks/raindeer_schema.py` (pure, tested from
  `backend/tests/llm/test_gateway_schema_hook.py`) and `raindeer_hooks.py` (the LiteLLM class),
  the callback in `config.showcase.yaml`, the mount and `PYTHONPATH` in `docker-compose.yml`. The
  gateway was recreated from this worktree (R2), then restarted after the second change;
  `/model/info` showed the four aliases' costs and `supports_native_structured_output` after
  each start. ADR-0022 amendment "The verifier and the answers on the showcase mapping".
- What if subset, live, third run (`what-if-3.*`): cat-01, cat-08, com-01 answer with the
  expected simulation (engine 3/3), out-02 refers to `union`; no failed turn, every invariant
  holds, and every gate it measures passes (exit 0).
  cat-01 6 claims shown, cat-08 3 shown and 1 left out (`partly`, contradicted), com-01 5 shown.
  est-02 and est-04 show no estimate: est-02's refused as `engine_covers`, est-04's judged
  unsupported (`not_stated` twice, `input_misused`); each answer's other claim refused
  (`result_not_returned`). On the development mapping est-04 showed its estimate after Q.4, so
  this is Sonnet's answer, not the engines (not investigated further: no prompt change, R5).
  The Finnish claims read as plain Finnish to the session (not a native reader, nothing rated,
  D6); one wording to note, cat-08's "Simulaatio ei
  laske erillistä vesimaksua mukaan marraskuusta alkaen", which describes the simulation rather
  than the person's situation.
- Agents subset, live (the other cases replay): explanations aleksi housing allowance 2026-08 (14
  claims kept, 0 removed), 2026-09 (15, 0), yleistuki 2026-05 (14, 1); answers in-01 (2 kept, 1
  removed), in-02 (1, 4), in-03 (4, 0), in-05 (4, 2), in-11 (4, 2; its development recording is a
  cut-off turn); drafts appeal and change report for the revised housing allowance (6, 1 and 2,
  1), for yleistuki (6, 1 and 1, 1). No failed turn, no invalid answer, nothing cut off at the
  `max_tokens` caps. `record-chat` live on aleksi-track-deadline: `track_deadline` called first,
  3 claims kept and 2 removed, the deadline shown. The agents eval prints no claim text and its
  report holds none, so the Finnish wording of these answers wasn't read here (the What if's
  was); 9.4's reading of the recorded answers covers it.
- Spend (R4): the owner read 24.0598 USD before and 26.3856 after, 2.3258 for 9.2, within its
  3.00 ceiling. Per model from `/global/spend/models`: Sonnet 5.5 2.1779, Haiku 5.5 0.0979, Qwen
  3.8 27B 0.0476 (Qwen's calls not traced to an alias), Voyage 0.0025 (the live turns' rerank and
  embedding; the session first left it out and expected 26.3831). Per step, Anthropic and Qwen:
  judge x3 0.0607 (estimate 0.06); What if run 1 0.4387 and run 2 0.3812 (both refused), probes
  0.0404; What if run 3 0.6223 (estimate about 1.0); explanations and answers 0.5855,
  track-deadline 0.0914, drafts 0.0552 and 0.0479 (agents subset estimate about 1.0, actual
  0.78). The refusals cost 0.86 of it.
- Checks: `just lint` green; backend `pytest` with the main checkout's `--env-file` 8914 passed, 4
  skipped; `just test-frontend` 689 passed. After `/review`'s fixes (below) `just lint` again and
  the affected tests (54) green. `/review` (reviewer): nothing blocking; applied its corrections:
  What if run 3 exits 0 (Notes said 1), the test compares with an independent deletion and covers
  the drafter's schema, the hook ignores empty `tools` or `tool_choice`, the reports' README
  names each run's live cases; the gateway restarted after the hook edit, `/model/info` checked.
- Not checked: whether
  Sonnet withholds estimates on more cases than est-02 and est-04 (two cases only).

## 9.3 Demo data
Status: done
Depends on: —
Suggested model: sonnet medium
Parallel: yes (with 9.1, 9.2 and 9.5; no live call)

- `aleksi.spec.ts` answers onboarding with Aleksi's own answers from `evals/personas/aleksi.yaml`
  (D12), without a new dependency. The other stories keep `answerOnboarding`'s current values
  unless they need the change; the Notes list which ones changed. A test holds the story's answers
  equal to the persona file.
- The What if form takes its months from the server's today, not the browser's: from
  `GET /v1/me` or the demo clock, settled at the task's plan (STATUS, "From 6.14"). The page-scoped
  `Date` pin in `aleksi.spec.ts` and the clock pin in `what-if.spec.ts` go. If `MeView` changes,
  `backend/openapi.json` and the generated client follow, and no agent tool result changes (R5).
- `docs/api/examples/decision-seeded.json`, `now-seeded.json` and `now-tracked.json` are
  recorded again on the current seed (the found deadline is an appeal since `a0768f2`).
  `decision.test.tsx` and the Now tests move with them, and a test rebuilds the examples from the
  seed so they stay in step (STATUS, "From 10.7").
- No live call. The demo cassettes now miss the story's requests, which is expected until 9.4
  records them. `aleksi.spec.ts` on `just demo-up` is the one check that stays red until then.

Files: `frontend/e2e/aleksi.spec.ts`, `frontend/e2e/support.ts`, `frontend/e2e/what-if.spec.ts`,
`frontend/src/app/(app)/what-if/`, `backend/src/raindeer/queries/me.py` (if chosen),
`backend/openapi.json`, `frontend/src/lib/api/schema.d.ts`, `docs/api/examples/`,
`backend/tests/queries/test_queries_seeded_examples.py` (new),
`frontend/src/app/(app)/decisions/[id]/decision.test.tsx`, `frontend/src/app/(app)/now/now.test.tsx`.

Done when:
- [x] A test holds the story's onboarding answers equal to `evals/personas/aleksi.yaml`
- [x] A Vitest or backend test shows the form offering months from the server's today under the
  demo clock; `what-if.spec.ts` passes on `just demo-up` without a clock pin
- [x] The three examples show the appeal, and a test fails if they drift from the seed again
- [ ] `just lint test` green; the stories that don't call agents pass on `just demo-up` (lint green; backend 8918 passed, 4 skipped; frontend 691 passed; the stories on `just demo-up` pass but for `aleksi.spec.ts`, which waits for 9.4's cassettes, see Notes)

Notes:
- Onboarding: `frontend/e2e/aleksi-onboarding.json` is `aleksi.yaml`'s `onboarding` as JSON (the
  frontend has no YAML parser, and none was added); `tests/evals/test_aleksi_story_answers.py`
  holds it equal to the persona file. `answerOnboardingAs(page, answers)` in `e2e/support.ts` walks
  the served catalog's questions in order, answers each from the file or skips it, and checks each
  input kind once as `answerOnboarding` does. `sign-up.spec.ts` and `now.spec.ts` keep
  `answerOnboarding`; only `aleksi.spec.ts` changed.
- Month source (the plan's open question): `MeView.today`, the Helsinki date the API reckons with
  (`ViewContext.today`, the demo clock's under ADR-0027). `GET /v1/me` was already fetched by Now and
  the shell, so no new route. `inputs.ts` takes that day as a string; the form waits for `/v1/me`
  and shows the load error if it fails. No agent tool result changed (R5). `backend/openapi.json`
  and `schema.d.ts` regenerated. The three clock pins (`Date` in `aleksi.spec.ts`,
  `page.clock.setFixedTime` in `what-if.spec.ts` and `what-if-assistant.spec.ts`) are gone. The
  Vitest suites set the browser's clock to March 2027 against a `me` of 11 Nov 2026, so every
  What if test shows the form offering the server's months.
- Examples: `tests/queries/test_queries_seeded_examples.py` seeds Aleksi, reads `/v1/now`, the
  decision the found deadline comes from, tracks it and reads `/v1/now` again, at the demo clock,
  and compares with the three files, ids aside (it failed on the old files). The files now show
  the appeal (`appeal.type`, `deadline_kind: appeal`) and no `letter_period_only` assumption.
  `decision.test.tsx` now uses `draft-spec-appeal.json` (housing allowance and yleistuki, appeal
  route) with the seeded decision as is, instead of a toimeentulotuki copy; `now.test.tsx` expects
  "Next: Appeal". `timeline-tracked.json` is not in the test (it was re-recorded in 10.7 and
  matches the seed's events, which `test_queries_timeline.py` already holds).
- R6: no new or changed user-facing text. The appeal's heading is the existing "Appeal".
- Stories on `just demo-up` (the main checkout's `.env` files linked into the worktree, then
  removed): `what-if.spec.ts` and `what-if-assistant.spec.ts` pass without a clock pin, and so do
  the other 44 non-agent stories of the default project except `documents.spec.ts` payslip, which
  failed on the first run of the suite (no Documents heading after sign-in, the file just seeded)
  and passed when run again alone. `aleksi.spec.ts` gets through onboarding with Aleksi's answers,
  the upload, the review and the deadline, and stops at the What if question
  (`aleksi.spec.ts:339`, the missing cassette), as planned until 9.4. The reduced-motion project was
  not run.
- `/review` (the `reviewer` agent; the skill itself the owner's): no blocking finding. Applied: the
  form keeps its place when a refetch of `/v1/me` fails (the error shows only without a `today`),
  a Vitest case for that failure, `answerOnboardingAs` fails when a persona answer is never asked,
  the municipality input is checked as its own kind, a clear error for an unknown municipality, the
  README paragraph wrapped, the Files list corrected.

## 9.4 The demo recorded on the showcase models, one command and a runbook
Status: done (2026-11-20)
Depends on: 9.2, 9.3; owner: present for the recording, the mapping on `showcase`
Suggested model: opus high

- Record the story once on the showcase mapping: `just demo-record`, then
  `just e2e aleksi --project=default` (`evals/fixtures/llm/demo/README.md`). One retry is allowed
  if the chat doesn't propose the deadline or a turn fails. After the recording, the owner reads
  the recorded answers: they are the showcase's text, and Sonnet's answers are unrated.
- An ADR-0027 amendment: the committed demo cassettes are the showcase recording from now on,
  and any later recording of them uses the showcase mapping.
- One command over `just demo-up` for a stopped stack: `just up`, `just migrate`, the Keycloak
  realm in place, then the demo processes, the frontend and a readiness check that the API, worker
  and frontend answer. A reset between runs removes the story user's case file (or the realm's
  test user) so the next run starts at the landing page. The names and mechanics are settled at
  the task's plan. A reset that deletes data uses the existing commands (`delete_account`), never
  a direct database write (AGENTS.md rule 2).
- A runbook for the showcase: the setup, the demo's script step by step with what each screen
  shows, the reset, and what to do if a step fails. It also covers the live fallback on the
  showcase mapping (`just demo-record` without committing the cassettes, its cost per run, and the
  balance to check). The place (`docs/showcase.md` or `docs/demo/`) is settled at the plan.

Files: `evals/fixtures/llm/demo/api.json`, `evals/fixtures/llm/demo/worker.json`,
`evals/fixtures/llm/demo/README.md`, `justfile`, `docs/adr/0027-demo-clock-replayed-intake-and-seed.md`,
the runbook, `README.md` (pointer). As built: `backend/src/raindeer/evals/demo.py` and
`backend/tests/evals/test_demo.py` (new), `backend/src/raindeer/evals/seed.py` (`realm_token`),
`frontend/playwright.config.ts`, `frontend/e2e/aleksi.spec.ts`, `docs/showcase.md` (new).

Done when:
- [x] The story passes twice in each Playwright project on the replayed stack, nothing sent to
  a model, after the recording
- [x] From a stopped stack, the one command brings the demo up and the readiness check passes;
  the reset returns it to the landing page, and the story passes again after it
- [x] The runbook exists, and the owner has walked through it once (2026-11-20, before step 17
  was added; that step changed no recording and the story covers it)
- [x] The spend before and after is in Notes (R4); `just lint test` green

Notes:
- From 9.2 (2026-11-18), for the plan: the recording needs the gateway hook
  (`infra/litellm/hooks/`, ADR-0022 amendment of 9.2): without it every explain, draft, chat and
  What if answer fails on Sonnet 5.5. Check after the gateway's start that its callbacks include
  `raindeer_hooks.anthropic_schema_hook` (the effective config, `/tmp/config.yaml` in the
  container when Langfuse is on). Live on the showcase mapping the chat proposed the deadline,
  and Aleksi's explanations, answers, drafts and the What if job question (cat-01) had no failed
  turn; the payslip question in-11, a cut-off turn in its development recording, answered. Haiku
  leaves out more correct claims than GPT-OSS did (recall 0.73 to 0.80 against 0.95): expect
  sparser answers than the Qwen recording, e.g. in-02 kept 1 claim of 5. The What if estimates
  weren't shown in either estimate case, which doesn't touch the story's job question. Costs:
  explanations and answers about 0.07 USD a case, drafts about 0.025, a What if case about 0.10.
- 2026-11-19/20, Opus 5.5, with the owner. Plan approved as proposed: `just demo` and
  `just demo-reset` (names settled at the plan), the runbook at `docs/showcase.md`, `next dev`
  for the frontend, `aino.testi` the demo user. Recorded from this worktree, the gateway on the
  showcase mapping from it (R2, its effective callbacks checked: the hook loaded).
- An incident while testing `just demo`: its `just up`, run from this worktree, recreated
  Postgres, Keycloak, SeaweedFS and Mailpit on the worktree's own, empty `data/` (Compose binds
  `data/` beside the compose file), so LiteLLM read an empty database ("The table
  `public.LiteLLM_UserTable` does not exist"). No model call ran on it, the main checkout's
  `data/` untouched. Restored with the owner's go: the four services recreated from the main
  checkout with `--no-deps` (not LiteLLM, whose mount stays this worktree's), LiteLLM restarted.
  `just demo` now refuses to run from a linked worktree or against a Postgres bound to another
  checkout's `data/` (`_demo-data`). The worktree's `data/` (about 101 MB, ignored) is left for
  the owner to delete.
- Recording: `just demo-record`, then `just e2e aleksi --project=default`. The first run stopped
  at `aleksi.spec.ts`'s headline check, which held the Qwen recording's words ("Kela decided to
  grant"); that run's Sonnet explanation opened "Kela granted housing allowance of …", every model
  call answered (the kept recording happens to open "Kela decided to grant …" again). With the owner's go the check reads the headline's words up to its first value from
  the page, the record stack restarted (fresh cassettes) and the second run passed (2.9 min).
  Each cassette has 19 calls, all 200, none cut off: Sonnet explain 4, scenario 4, draft 1; Haiku
  verify 25; Qwen small 2; Voyage rerank 1, embed 1. The chat called `track_deadline` and proposed
  the deadline (2026-10-23); the What if answer gave "I take a job". Tokens: Sonnet 80,366 in,
  6,824 out; Haiku 43,653 in, 7,373 out. A reading aid of every recorded answer, written by a
  script outside the repo, went to the owner.
- Replay: `just demo-up`, then `just e2e aleksi` twice, both projects each time: 2 passed (3.2
  min) and 2 passed (3.0 min); the gateway's log has no `chat/completions`, `embeddings` or
  `rerank` request over those runs (0).
- Spend (R4): the owner read 26.3856 USD before and 26.6581 after, 0.2725 for both runs, the
  first stopped one included; the ceiling 2.50, the estimate about 0.70. Per model not read from
  `/global/spend/models`.
- `just demo-live`, beyond the plan: the live fallback as one command, as `just demo` but in
  record mode with the agents' cassettes in a `mktemp` folder, so a live showcase can't overwrite
  the committed ones (the settings allow no live mode beside agent cassettes).
- Warm-up: the proxy sends a signed-out visit to sign-in before Next compiles the page, so the
  readiness check can warm only `/`, `/auth/error` and `/offline`. Instead the runbook runs the
  story once against the demo's own frontend before the audience
  (`RAINDEER_E2E_REUSE_SERVER=1`, which `playwright.config.ts` now reads), then the reset.
- The reset goes through the API: a token for `aino.testi` (`realm_token`, split out of the
  seed's `realm_subject`) and `delete_account`. With no case file the API registers the subject
  on first sight and the command deletes it again, so a second reset passes too (checked).
- Also: the cassettes' README no longer says the page's `Date` reads the demo instant (9.3
  removed that pin), and names the showcase mapping and this task as the last recording.
- Checks: `just lint test` green (backend 8935 passed, 4 skipped; frontend 691). `/review`
  (reviewer): nothing blocking; applied: the Next log moved out of `frontend/test-results` (each
  Playwright run empties it, the warm-up included) to the temporary folder, named at the start;
  `just demo` refuses a taken port 8100 or 3100 (another server would answer the readiness check)
  and exits 1 when a process stops; `mktemp` with a template GNU accepts; the e2e comment says
  this recording doesn't repeat the headline, so `claim-sources.test.ts` covers the removal; the
  reset maps any `OSError`; `pwd -P` in the worktree check; the runbook's rows. `just lint` and
  the demo and seed tests again after the fixes: green. Left: a fast failure on two workers (the
  readiness check waits its 180 s), tests of the reset's error mapping.
- From a stopped stack, with the owner's go: the main checkout switched to `92f9ab2` (detached;
  `pnpm install` for `next` 16.4.5), `just down` (no raindeer container left), then `just demo` from
  it: the services up, `just migrate` (it ran 0012 → 0013 on the owner's database, which 9.5's
  Notes had as run), the realm check, `demo ready: http://localhost:3100`. `just demo-reset`, the
  landing page answering 200, then `RAINDEER_E2E_REUSE_SERVER=1 just e2e aleksi` against the
  demo's frontend: 2 passed (3.3 min), 0 gateway requests; a second reset passed. LiteLLM, recreated
  by that `just up`, now mounts the main checkout's `infra/litellm` (the hook in it at this commit).
  The log path's double slash (`$TMPDIR` ends in `/` on macOS) fixed after.
- Hotfix from the owner's walkthrough (2026-11-20, approved): a value and the words beside it
  ran together ("allowance of€412.00for the period"). Sonnet 5.5 leaves the edges of a claim's
  text parts bare where the Qwen recordings had spaces, and `Claims` joined the parts as they
  came. `spacedParts` (`claim-sources.ts`) adds the space for rendering only, not after an
  opening mark nor before punctuation or a Finnish case ending (":n"), and between two values
  that meet; the claims, the cassettes and `withoutRepeatedLead`'s comparison are unchanged.
  Tests first (five unit tests, one render test that reproduced the screenshot's text); `just
  lint` and `just test-frontend` (700) green. Not run: `aleksi.spec.ts`, as the owner's demo held
  ports 8100 and 3100 and the story deletes the shared test user's account; the next story run
  covers it.
- Second hotfix from the walkthrough (owner, 2026-11-20): an estimate's value (`estimated`) is
  underlined straight in the warning colour instead of wavy, easier to read in a sentence; its
  colour and chart icon tell it from a document's. The AI estimate keeps its wavy line, as a
  straight one in the brand colour would match a document's. Test first (`origin.test.ts`: each
  origin its own line and icon, the estimate's line straight and in the warning colour); `just
  lint-frontend` and `just test-frontend` (702) green.
- From the walkthrough (owner, 2026-11-20): the chat answered "unavailable" at step 10. Its
  thread held three questions, each failed: the first missed the recording, and the chat router
  sends the earlier questions of a thread with each new one, so every later ask missed too. What
  differed in the first wasn't found (variants of the text and context rebuilt and hashed as the
  replay does: none matched; the stored text is encrypted and wasn't read). The runbook's row now
  says not to ask again but to reset, typing the question by hand once.
- The income cross-check shown (owner, 2026-11-20): it ran in the story but was never visited.
  A viewing step 17 on Now after the payslip's review, with a talking point (a rule, no model; the
  change report not shown, D7; income counts in the month it's paid); the later steps renumbered.
  `aleksi.spec.ts` goes to Now, reloads until the worker's finding is there (Now doesn't poll for
  it) and checks its €1,650.00 and €812.50, then reaches Benefits through the main navigation
  (Now links there too). First run: a reload before the navigation had landed, fixed with
  `waitForURL`; second: the ambiguous Benefits link. Then two runs, both projects, against the
  owner's `just demo` at `0702c1e` (`RAINDEER_E2E_REUSE_SERVER=1`): 4 passed, 0 gateway requests;
  the recorded What if answer still matches after the visit to Now. These runs also cover the two
  display hotfixes above.
- Done 2026-11-20: the owner walked through the runbook (before step 17, which changed no
  recording; the story's runs after it cover it). 9.4 done.

## 9.5 Core hardening
Status: done (2026-11-19)
Depends on: —; owner: `just migrate` after the migration
Suggested model: sonnet high
Parallel: yes (with 9.1 to 9.3; no live call, no cassette)

- `CaseRepository._to_model` (`backend/src/raindeer/db/repositories/_base.py`): a decrypted row
  that fails `model_validate` raises an error without the input values. Neither its message nor
  its traceback (`__context__` and `__cause__` included) holds them (AGENTS.md rule 6). Test
  first with a stored row that fails validation and a log capture.
- Migration 0013: an index on `users.origin_event_id` (STATUS: `delete_account` scans `users`
  for each event's `ON DELETE SET NULL`). The owner runs `just migrate`.
- `pnpm audit` in `frontend/` and `uvx pip-audit` against `backend/`'s locked dependencies, once
  each, read-only (D11). The findings and their severity go in Notes. Each fix is proposed, and
  none is made without the owner's approval (a version bump is a dependency change).

Files: `backend/src/raindeer/db/repositories/_base.py`, `backend/tests/db/` (the test),
`backend/src/raindeer/db/migrations/versions/0013_users_origin_event_index.py`.

Done when:
- [x] A test shows a validation failure in `_to_model` with no decrypted value in the error's
  text, its chain or the captured log
- [x] The migration applies and reverses on a test database; the owner has run `just migrate` (2026-11-19)
- [x] The audit's findings are listed with a proposal for each; none applied unasked
- [x] `just lint test` green (backend: ruff, format, mypy; 8923 passed, 4 skipped with the database; the frontend wasn't touched, so its lint and tests weren't run)

Notes:
- `_to_model` (2026-11-18): a row that fails `model_validate` raises `StoredRowError(ValueError)`,
  exported from `raindeer.db.repositories`. Its message holds the table, the row id, the model
  and `<top-level field>: <Pydantic error type>` pairs, never a value or a deeper place (those
  can be keys of the stored value). It is raised after the `except` block, so `__context__` and
  `__cause__` are `None`: `raise ... from None` inside the block would still leave the Pydantic
  error in `__context__`. Test: `backend/tests/db/test_db_stored_row_errors.py`, a fact whose
  decrypted value is the wrong shape and holds the sentinel; Pydantic's own message for it quotes
  the sentinel, so the check isn't vacuous. Not covered: a decrypted plaintext that isn't JSON
  (`json.loads` in `_decrypt`); `JSONDecodeError` keeps the document in `.doc`. Authenticated
  decryption makes that case unreachable short of a bug, so it is left as it was.
- Migration 0013: `ix_users_origin_event_id` on `users.origin_event_id` (`index=True` on the
  model, so `test_migration_matches_the_models` holds). Test: `test_migration_0013.py`
  (downgrade to 0012 and upgrade again). The owner runs `just migrate` on the development database.
- The tests that need the database skip in a worktree, which has no `infra/compose/.env`. They
  ran as `uv run --env-file <main checkout>/infra/compose/.env pytest` from `backend/`.
- Audit (2026-11-18, read-only, nothing changed). `pnpm audit` in `frontend/`: 55 findings, 2
  critical, 14 high, 33 moderate, 6 low; `pnpm audit --prod` says 2 / 13 / 26 / 5. `uv export
  --frozen --no-hashes --no-emit-project | uvx pip-audit --disable-pip --no-deps`: 65
  advisories in 6 packages; `fi-core-news-lg` and `sv-core-news-lg` (URL requirements) are
  skipped. Both tools send package names and versions to their advisory sources. The project
  runs locally with artificial data, so none is exploitable in the showcase as it stands; the
  proposals are for the owner to take or leave.

  | Where | Package (locked) | Findings | Fixed in | Proposal |
  | --- | --- | --- | --- | --- |
  | frontend | `next` 16.3.6 (direct) | 2 critical (RCE in the image optimization API with SVG, RCE in `use cache` functions returning typed arrays), 2 high (SSRF in image optimization, DoS in Server Actions), 8 moderate or low | 16.4.5 | Bump `next` to 16.4.5 (a minor bump, pinned exactly like today). The source has no `use cache`, no `next/image` and no `images:` config, so the two criticals aren't reached, but the bump closes all 12. Needs a `just e2e` run after it |
  | frontend | `shadcn` ^4.21.0 (direct, under `dependencies`) | 23 only through it: `@modelcontextprotocol/sdk`, `hono`, `@hono/node-server`, `body-parser`, `fast-uri`, `ip-address`, `minimatch`, `qs`, `source-map-js`, `systeminformation`, `zod` (several high) | various | Only `src/app/globals.css` imports `shadcn/tailwind.css`; the CLI parts aren't used at runtime. Either move it to `devDependencies` (the findings stay in `pnpm audit` but leave `--prod`) or bump it. Owner's call |
  | frontend | `undici` (transitive, via `ai`, `@assistant-ui/react-ai-sdk` and `shadcn`) | 8: 4 high, 4 moderate | 7.30.1 | A pnpm override or a release of `ai` and `@assistant-ui` that raises it; not checked which of the two parents allow it |
  | frontend | `vite` and `@vitest/mocker` (via `vitest`), `glob` (via `@serwist/next`), `zod` | 6 + 2 + 1 + 1 | 8.3.3, 5.0.3, 14.0.2, 4.6.6 | Mostly dev and build time (`zod` is also under `shadcn` and `eslint-config-next`). A `vitest` bump should cover vite and the mocker; low priority |
  | backend | `pillow` 12.3.0 (direct) | 42 | 13.0.0 | A major bump, so the intake tests and the PDF export need a run after it. Pillow opens uploaded images in intake: the one backend finding that touches user input, though uploads are artificial here. Worth doing before the showcase if the owner agrees |
  | backend | `filelock` 4.1.1 | 17 | 4.2.1 | Transitive; a lockfile update |
  | backend | `certifi` 2026.7.22, `opentelemetry-api` 1.45.0, `setuptools` 84.0.0, `soupsieve` 3.0.4 | 2, 2, 1, 1 | 2026.10.18, 1.45.2, 84.1.0, 4.0.0 | Transitive; `uv lock --upgrade-package` for each, outside this task |

- Applied (owner, 2026-11-19: next, shadcn and Pillow; the rest left, as proposed above):
  - `next` and `eslint-config-next` 16.3.6 to 16.4.5 (`b1c11e9`): all 12 `next` findings closed.
    One behaviour change: the dev server sends `cache-control: no-store` on the landing page
    where 16.3.6 sent `no-cache` (shown by running the spec on both), so `landing.spec.ts`
    accepts either. Unit tests (691), lint, typecheck, format and the build pass.
  - `shadcn` moved to `devDependencies` (`95a16a8`): `pnpm audit --prod` goes from 46 findings to
    9 (4 moderate, 5 high); the build compiles with the `shadcn/tailwind.css` import. No
    Dockerfile or production-only install exists, and CI's install is unchanged.
  - Pillow 13.0.0 (pin `>=13.0.0,<13.1`; only Pillow changes in `uv.lock`): its 42 advisories are
    gone from pip-audit; ruff, mypy and the 8923 backend tests pass as before.
  - The 9 production findings and the dev-time ones (`undici`, `vite`, `vitest`'s mocker, `glob`)
    and the transitive backend packages stay open, as chosen.
- Found while verifying, not caused by the bumps: in a worktree the e2e run needs `.env` files that
  git ignores. `frontend/.env` and `infra/compose/.env` were linked to the main checkout's (not
  read) for the run, and the links stay untracked. With them, the Playwright suite on `next`
  16.4.5 gave 22 passed and, of the rest, only `shell.spec.ts`'s three tests failing, and they fail
  the same on 16.3.6: the page for `aino.testi` renders in Finnish ("Tilanteesi nyt") where the
  tests expect English "Now", so the dev database holds that user's locale as `fi`. Not fixed
  here. 9.4's rehearsals should reset it (`aino.testi`'s locale to `en`) before the shell specs.

## 9.6 Dress rehearsal and sign-off
Status: done (2026-11-20)
Depends on: 9.4, 9.5, 9.7 (export fonts: the PDF in the story), 9.8 (the late-stage account,
rehearsed too)
Suggested model: sonnet medium

- Two rehearsals from a stopped stack, following the runbook alone. Note each step's time and
  anything the runbook doesn't say, and fix the runbook.
- Optional, with the owner's go: one live run on the showcase mapping, to rehearse the fallback
  (budget table).
- The spend read against the showcase share (the spend at 9.1's switch, now, and the Anthropic
  balance), and what is left for a live run on the day.
- The owner's checks before the showcase: the Finlex open data terms (STATUS, "Owner actions
  needed"), and that the showcase share's remainder and the Anthropic balance are enough.
- The plan's outcome under "Phase 9"; STATUS updated and its closed parked entries removed.
- The section sheet's Finlex link opens a page a person can read (found in 9.4's walkthrough,
  owner, 2026-11-20). Today `data.finlex.url` (`section-version-sheet.tsx`) is the open data
  API's address the corpus is ingested from (`corpus/finlex.py`, `version_url`), e.g.
  `opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated/2014/938/fin@20260632`,
  which a browser shows as XML. Link instead to the statute's page on finlex.fi in the sheet's
  language, at the cited version if finlex.fi has such an address (checked on the live site at the
  plan), else its current consolidated page with the cited version's date shown. The API address
  stays the stored source reference. No cassette or prompt changes.

Files: the runbook, `docs/implementation-plan.md`, `STATUS.md`, `docs/tasks/phase-9.md`,
`docs/owner-checklist.md`; for the link `backend/src/raindeer/corpus/finlex.py` or the section
view's query, `backend/openapi.json` and the generated client if the view changes,
`frontend/src/components/provenance/section-version-sheet.tsx` and its test.

Done when:
- [x] Two rehearsals passed by the runbook alone, with their times in Notes (one passed, with its
  times; the second waived by the owner, 2026-11-20)
- [x] The spend figures and the remaining headroom are in Notes and in the plan's outcome
- [x] Every phase criterion above is ticked with its evidence, or listed as open with its cause
- [x] A test shows the section sheet's Finlex link pointing to finlex.fi, not to the open data API
- [x] `just lint test` green (backend 8988 passed, 4 skipped; frontend 705; after the review's
  fix, 2026-11-21)

Notes:
- Hotfix before the rehearsal (2026-11-20, owner): a benefit's card showed two buttons, "How our
  calculation was made" and "How this was calculated", which looked like one calculation shown
  twice. They are two: the decision recomputed on its own basis for its first month (May 2026 for
  Aleksi's general support), and the rules' calculation for the current month from the file
  (October 2026). Each is now named with its month: "The decision recomputed for {month}" and
  "Our calculation for {month}, from your file" (`benefits.reproduction.trace`, new
  `benefits.cardTrace`), in fi, sv and en, signed off by the owner as proposed; the shared default
  "How this was calculated" stays for What if and the chat. Tests first in `benefits.test.tsx`;
  `just lint test` green (backend 8980, frontend 703).
- The Finlex link (`a48ae1f`, before the rehearsal so it was rehearsed too). finlex.fi, checked
  live at the plan: a statute's page is `https://www.finlex.fi/fi/lainsaadanto/{year}/{number}`
  (`/sv/lagstiftning/` in Swedish), and its sections carry the same Akoma Ntoso ids the corpus
  stores as `eid`, so `#chp_3__sec_22` lands on 22 §. It has no address per version:
  `?versio=`, `?version=`, `/20260053`, `/2026-01-16` and the ELI address
  `data.finlex.fi/eli/sd/2014/938/ajantasa/2026-01-16/fin` all give a 404 or today's text (the
  version of 2026-06-26). So by the task's fallback `FinlexLink.page_url` (`corpus/finlex.py`,
  `page_url`) is the current page in the section's language at its `eid`; `url` stays the open
  data address, the stored source. The sheet already shows the cited version's dates ("In force
  from …", "Cited as in force on …") and now says under the link: en "Finlex shows the law as in
  force today.", fi "Finlex näyttää lain nykyisessä muodossaan.", sv "Finlex visar lagen i dess
  nuvarande lydelse." (`provenance.section.finlexToday`, for sign-off, R6). The shared fixture
  held a finlex.fi address as `url`, which is why the API link went unnoticed; it now has both.
  Tests first: `test_corpus_finlex.py`, `test_queries_corpus_api.py`,
  `section-version-sheet.test.tsx`, `claims.test.tsx`. `just lint test` green (backend 8982
  passed, 4 skipped; frontend 704). No cassette, prompt or model request changed. In the
  rehearsal the sheet linked `https://www.finlex.fi/fi/lainsaadanto/2014/938#chp_3__sec_22`,
  which opened on 22 § on the live site.
- Rehearsal 1 (2026-11-20, 22:24 to 22:46), from a stopped stack in the main checkout at
  `a48ae1f`, by the runbook, driven by the agent in the in-app browser at 1280 px with the owner
  typing the three passwords and choosing the two files: `just down` 4 s; `just demo` to
  `demo ready` 39 s; the warm-up story 1.8 min and the late-stage check 3 s, both passed;
  `just demo-reset` 3 s. The script's steps 1 to 22 in about 14 minutes (22:29 to 22:43, with
  the waits for the sign-in and the files), every agent answer replayed, none "unavailable".
  The third stage (`eero.testi`) and social assistance (`anna.testi`) about a minute each, every
  screen as the runbook says. Left out: the DOCX and PDF downloads (step 14) and step 23's
  export and deletion, both covered by the warm-up story.
- What the runbook didn't say, fixed in `docs/showcase.md`: the warm-up takes about two minutes,
  not three; the setup's and the script's times; onboarding asks twelve questions, the last (a
  one-off expense) skipped, and its table now uses the screen's words ("A rental home", not
  "rental"); the document opens from the list as "Kela decision"; the letter gives two decisions,
  one per period; Now shows two "Our calculation differs from the decision" cards (a talking
  point added); the decision opens from the deadline card; the § sheet's link opens finlex.fi;
  the chat's proposal card shows no date ("An assistant suggests tracking a deadline") and the
  answer ends "One statement was left out because its source couldn't be checked."; Save on the
  draft greys out with no message; Keycloak asks "Do you want to sign out?" before signing out.
- Rehearsal 2: waived by the owner (2026-11-20: "One is enough"), so the phase criterion's second
  rehearsal is recorded as not run. The owner confirmed the demo runs successful and that times
  beyond rehearsal 1's are not needed.
- The live fallback: not run (owner, 2026-11-20, after rehearsal 2 was waived). No live call in
  9.6, so no spend. `just demo-live` was not rehearsed in 9.6; it last ran in 9.4.
- Spend against the showcase share (R4, the owner's reading on LiteLLM's spend page, 2026-11-20):
  26.6581 USD now, as after 9.4 (9.8 and 9.6 sent nothing to a model). At 9.1's switch it read
  23.8376, so the phase spent 2.8205 USD of its 35 USD share: 9.1 0.2222, 9.2 2.3258, 9.4 0.2725,
  against 7.50 of ceilings. Left under the showcase mapping's `max_budget` of 58.8376: 32.1795 USD.
  A live run of the story on the day cost about 0.3 USD when 9.4 recorded it (the budget table
  allows 1 to 1.5), so the headroom covers it many times. The Anthropic balance (20 USD prepaid,
  no auto-reload, D8) wasn't read in this session; it is the owner's check before the showcase
  (`docs/owner-checklist.md`).
- For the owner, from the rehearsal (not changed, no rule decided here): on Aleksi's new file
  (stage 2) the rules recompute the September decision on its own basis to €0.00 a month against
  its €412.00, and August's to €262.50 against €455.00. The working ("The decision recomputed for
  September 2026") counts the rent up to €447.00 (second group, one person) and the letter's
  €1,650.00 income. The TEST letter's amounts are made up, so the difference is the data, not an
  error; the runbook's talking point says so, for the owner to check. And General support shows
  "Not relevant" on stage 2 though onboarding answers that Aleksi receives it. Looked into on
  2026-11-21: by design, not a bug. The story uploads only the housing allowance decision and
  the payslip, so no general support decision covers the month; ADR-0028's rules
  (`engines/rules/assess.py`, unchanged since 2026-11-11) give `paid` only from such a decision
  and `maybe_eligible` only to someone who doesn't receive it, so `not_relevant`. The third
  stage's file has the decision. The runbook's step 18 explains it; the wording is under
  "Needs owner review".
- From the review (2026-11-21): two parameter sources shown in a trace still linked to the open
  data API (1290/2002 in general support's working, 144/2024 in social assistance's). Fixed the
  same way as the sheet, the owner's choice: the stored source stays as it is (ADR-0021 freezes
  a reviewed parameter's source, so changing the URL would make `seed_parameters` refuse), and
  `TraceExternalSource.page_url` (`corpus/finlex.py` `page_url_of`) is the statute's page on
  finlex.fi when the source is a Finlex open data address, null otherwise; the trace links to it.
  No section anchor: a parameter's source names the act, not a section. No model request
  changed (no cassette holds these URLs); the API examples regenerated.

## 9.7 Export fonts
Status: done (2026-11-20)
Depends on: —; owner: the font file's OK at the plan
Suggested model: sonnet medium
Parallel: yes (with the owner's walkthrough of 9.4; no live call, no cassette)

Added 2026-11-20 (owner) from the parked entry "Task 'export fonts'" in `STATUS.md` (owner,
2026-11-09; task 7.15), numbered 9.7 but done before 9.6, whose rehearsals export the story's
appeal as a PDF.

- The PDF embeds DejaVu Sans and DejaVu Sans Bold (Vera's superset: extended Latin, Greek,
  Cyrillic) instead of reportlab's Vera, bundled in the repo with their licence, so Sámi letters
  (ŋ, ŧ, đ, š, ž, č) and Polish ones (ą, ę, ł, ń, ś, ź, ż) show. No new Python dependency.
- A letter with a character the font still lacks (CJK, say) still exports, and the user is told,
  with a pointer to the DOCX. How the warning reaches the draft page (a response header, a field
  of the draft view, or a check in the client) is settled at the plan; its texts in en, fi and sv
  go to Notes for sign-off (R6).
- The DOCX's proofing language follows the draft's language (fi-FI, sv-SE, en-GB) instead of
  python-docx's `en-US`.
- Tests first for the export module. `export.py`'s docstring no longer says Sámi and Polish show
  no glyph.

Files: `backend/src/raindeer/drafts/export.py`, the bundled fonts and their licence (the place
settled at the plan, e.g. `backend/src/raindeer/drafts/fonts/`), `backend/pyproject.toml` (only if
the package data needs it), `backend/tests/drafts/test_drafts_export.py`; for the warning
`backend/src/raindeer/api/drafts.py`, `backend/openapi.json` and the generated client if the API
changes, `frontend/src/app/(app)/drafts/[id]/` and the i18n files (fi, sv, en).

Done when:
- [x] A test exports a PDF letter with the Sámi and Polish letters above, and every one of them is
  in the embedded font's glyphs (none drawn as the missing glyph) and reads back as text
- [x] A test exports a letter with a character DejaVu Sans lacks: the export succeeds and the
  warning is given; the draft page shows it with the pointer to the DOCX (Vitest), its texts
  signed off by the owner
- [x] A test reads the DOCX's proofing language: fi-FI, sv-SE and en-GB for the three letter
  languages, never en-US
- [x] The font files' licence is committed beside them, and no dependency is added to the manifests
- [x] `just lint test` green; `aleksi.spec.ts` still passes on `just demo-up` (its PDF and DOCX
  downloads), nothing recorded again

Notes:
- Plan approved as proposed (owner, 2026-11-20): the warning as a field of the draft view, and
  the font downloaded from the DejaVu project's release. No live call, no cassette.
- The fonts: `dejavu-fonts-ttf-2.37.tar.bz2` (5,429,777 bytes, SHA-256
  `fa9ca4d13871dd122f61258a80d01751d603b4d3ee14095d65453b4e846e17d7`) from
  `github.com/dejavu-fonts/dejavu-fonts/releases`, version 2.37 (2016, the last release).
  `DejaVuSans.ttf` (757,076 bytes), `DejaVuSans-Bold.ttf` (705,684) and the release's `LICENSE`
  (Bitstream Vera's terms, DejaVu's changes public domain) copied unmodified to
  `backend/src/raindeer/drafts/fonts/`. `uv_build` packages them as it does the prompts'
  YAML, so `pyproject.toml` is unchanged; no dependency added.
- How the glyphs are checked: reportlab maps a character outside the font to glyph 0 in the
  subset it embeds, and pdfium then reads no text for it (seen with 漢 beside ŋ). So the round
  trip of every Sámi and Polish letter, lower and upper case, in the bold title and the regular
  text, shows each has its glyph; the test also reads the embedded fonts' names
  (`DejaVuSans`, `DejaVuSans-Bold`).
- `missing_characters` checks each line against the face that sets it: the bold face lacks 140
  of the regular one's characters (the mathematical sans-serif letters, a few private-use ones).
  Whitespace is laid out, never drawn, so it is never missing. DejaVu Sans has 😀, so the tests
  use CJK as the example of a character it lacks.
- The draft view: `DraftDetail.pdf_missing_characters`, each once in the letter's order, empty
  without a body. The `get_draft` tool leaves it out (as `periodic` and `events`), so no model
  request changed; a test holds it. `openapi.json`, `schema.d.ts` and the four draft examples
  (with the README's change note) updated.
- The DOCX: the language of python-docx's template (`en-US` in `docDefaults`, in `settings.xml`'s
  `themeFontLang` and in Word 2010's `stylesWithEffects.xml`) becomes fi-FI, sv-SE or en-GB.
  The `stylesWithEffects` part is dropped rather than kept in step. Inference, not checked in
  Word: Word since 2013 doesn't write it, and a reader without it takes `styles.xml`; python-docx
  reads the file back in the tests.
- New texts for sign-off (R6), `drafts.export.missingCharacters`, shown on the Download card in
  the warning tone with the characters the PDF can't show:
  - en: "The PDF can't show {this character | these characters} of the letter: {characters}.
    Download the Word file (DOCX) instead, which shows them all."
  - fi: "PDF ei näytä {tätä kirjeen merkkiä | näitä kirjeen merkkejä}: {characters}. Lataa sen
    sijaan Word-tiedosto (DOCX), joka näyttää kaikki merkit."
  - sv: "PDF-filen kan inte visa {det här tecknet | de här tecknen} i brevet: {characters}. Ladda
    i stället ner Word-filen (DOCX), som visar alla tecken."
- The review (reviewer subagent): nothing blocking. Done from it: the ADR-0025 amendment of
  2026-11-20, DEL and the C1 controls left out of both files (they have no glyph and would have
  shown in the note), the PDF button described by the note (`aria-describedby`), the Swedish
  text's comma splice. Left to the owner's sign-off: "which shows them all" holds where the
  reader's fonts have the characters, which the DOCX leaves to them.
- Checks: `just lint test` green after the review's fixes (backend 8946 passed, 4 skipped;
  frontend 694). Open: the texts' sign-off, and `aleksi.spec.ts` on `just demo`, which refuses
  a worktree and so runs from the main checkout at this commit, after the owner's walkthrough of
  9.4 (no cassette is involved: the export calls no model).
- Signed off (owner, 2026-11-20): the three texts of `drafts.export.missingCharacters`, as
  written above.
- Closed 2026-11-20 (in 9.4's session): `aleksi.spec.ts` passed twice in both projects against
  `just demo` from the main checkout at `0702c1e`, which holds this task's commits, its PDF and
  DOCX downloads included, with no request to the gateway (9.4's Notes). 9.7 done.

## 9.8 A late-stage demo account
Status: done (2026-11-20)
Depends on: 9.4; owner: the persona and what its file holds, at the plan
Suggested model: opus high

Added 2026-11-20 (owner): the demo shows the app at three stages. A new file (`aino.testi` after
`just demo-reset`), a first setup (`aino.testi` after the script) and, new here, a file in use for
months, which shows what the other two can't: a full Now, a long Timeline, Benefits, saved
scenarios, drafts in several states, Your file with many values.

- A second demo user, `eero.testi` (already in the realm), whose case file is seeded as a
  long-used file on the demo clock: a persona's documents over months, reviewed, with decisions,
  tracked and done deadlines, findings, benefits, saved What if scenarios and drafts in more than
  one state (e.g. a submitted appeal and a change report being drafted). Which persona, and what
  beyond `evals/personas/`, is settled at the plan.
- Through the seed (`raindeer.evals.seed`: commands only, AGENTS.md rule 2), extended for what it
  lacks today (saved scenarios, drafts, done deadlines). Anything a model writes (an explanation, a
  letter's text) comes from existing cassettes or is left out: no live call and no new recording
  unless the owner chooses one (R1, budget).
- `just demo` seeds it, or a recipe beside it does, and `just demo-reset` restores it as well as
  emptying `aino.testi`'s file.
- The runbook describes the three stages and what to show in the third. An agent's answer on it
  isn't recorded, so the chat or the What if assistant there answers "unavailable", or uses the
  live fallback.

Files: `backend/src/raindeer/evals/seed.py` and its tests, `evals/personas/` (if a persona gains
scenarios or drafts), `backend/src/raindeer/evals/demo.py`, `justfile`, `docs/showcase.md`,
`frontend/e2e/` (a short check signed in as `eero.testi`).

Done when:
- [x] A test seeds the late-stage file on the test database through commands only, and its
  documents, decisions, deadlines (tracked and done), saved scenarios and drafts (two states at
  least) match what the persona file lists
- [x] After `just demo` (or its seeding recipe) and after `just demo-reset`, a Playwright check
  signs in as `eero.testi` and sees the late-stage Now, Timeline, Benefits, What if (saved
  scenarios), Drafts and Your file, nothing sent to a model
- [x] The runbook describes the three stages; the owner has looked at the late-stage file once
- [x] `just lint test` green

Notes:
- Plan approved as proposed (2026-11-20, owner): Aleksi as the persona; `locale: en`; the
  yleistuki deadline dismissed, the revised decision's appeal deadline tracked and done; no
  obligation, so Coming up stays empty; the appeal's letter text from the 9.4 recording if its
  request matched, else left out.
- The late-stage file is `evals/personas/late/aleksi.yaml` (`LateStage`, `load_late_stage`,
  `seed_late_stage` in `raindeer.evals.seed`): the persona file's fields plus `reviewed`,
  `deadlines`, `scenarios` and `drafts`, each step on its own day, run in day order through the
  commands; the benefits recomputed last on `seeded_on`. `just seed aleksi --user eero.testi
  --late` seeds it; `just demo` and `just demo-live` run it as `_demo-seed`; `just demo-reset`
  (`reset_demo`) empties `aino.testi`'s file, then seeds `eero.testi`'s again.
- Found while seeding: the yleistuki letter, reviewed in May, yields an appeal deadline (the
  persona seed reviews it in October and finds none), so the file dismisses it on 13 May.
- The appeal's letter text is left out: the recorded drafter request
  (`evals/fixtures/llm/demo/worker.json`) carries the appeal deadline `tracked` with 18 days
  left and its next reminder on 9 October, so it matches only a drafter run on the demo day
  itself, before the deadline is done; the file submits the appeal on 30 September. The
  submitted appeal therefore shows "Demand" and "Grounds" empty (runbook, "The third stage").
- `frontend/e2e/late-stage.spec.ts` only reads: it fails on any request to the API other than a
  GET, so no command runs and nothing reaches a model. `signIn` takes the user's email.
- Checked (2026-11-20): `test_seed_late_stage_db.py` seeds the file on the test database, with
  every model request refused, and compares documents, deadlines (dismissed, tracked to done),
  scenarios and drafts (submitted, drafting) and each step's day with the file; seeding twice gives
  the same commands. `just _demo-late` seeded `eero.testi` on the owner's database, and
  `late-stage.spec.ts` passed against the owner's running `just demo` (main checkout at
  `0702c1e`, whose application code is the branch's; only `aleksi.spec.ts` differs). Not run:
  `just demo` from a stopped stack and `just demo-reset`, which needs the main checkout on this
  commit and deletes `aino.testi`'s file in the running demo; so the second criterion and the
  owner's look stay open. `just lint test` green (backend 8973, frontend 702; after the change below, backend 8978, frontend 702).
- Reviewer: nothing blocking; done: the deadline days asserted, a seed's `RuntimeError` a
  `DemoError` in `just demo-reset`, a step before the first document's receipt refused, the
  docstring. Left as is: onboarding runs on the first document's day (20 April) with the answers
  of `aleksi.yaml`, so the file says "receives yleistuki" before the yleistuki letter (12 May);
  only the order of the Timeline's entries shows it.
- For the owner: the submitted appeal has empty "Demand" and "Grounds". They are `drafted`
  fields; if `update_draft_fields` takes them from the user (not checked), the file could fill
  them with TEST text written by hand. The owner chose to leave them empty (2026-11-20).
- Changed after the owner's first look (2026-11-20, owner's approval): Eero, a user of months,
  has dealt with the income mismatch the story shows. The file accepts it on 18 September; the
  Incomes Register extract reviewed on 2 October raises it again from other facts (the
  cross-check's "same finding" is its related objects and month), so the file accepts it again
  then. The change report is submitted on 19 September, and a data request to Kela is the draft
  still in progress (its spec has no drafted field, so its letter is whole). New in the file:
  `findings` (accepted or dismissed, all open ones of a kind that day) and drafts without a
  source. Social assistance left out: a benefit shows as paid only when a decision covers the
  month, Aleksi has no toimeentulotuki decision, and the seed shows it "Not relevant" for him.
- Added with the owner's approval (2026-11-20): a fourth demo account, `anna.testi`, seeded
  with Jari's persona file in English (`seed --locale en`, `persona_for`), for social assistance
  paid, which Aleksi's documents can't show. Read on the test database at the demo instant: social
  assistance paid 312.45 EUR for October from his decision, housing allowance maybe eligible
  (estimate 290.85, a possible entitlement card), yleistuki not relevant, the reconsideration
  deadline of 29 October tracked. `just demo`, `just demo-live` and `just demo-reset` seed both
  users through `raindeer.evals.demo seed` (`SEEDED_USERS`); the recipe `_demo-late` became
  `_demo-seed`. The realm file has the user; the running realm needs the owner to add it
  (`docs/owner-checklist.md`); the owner added it on 2026-11-20. The admin console takes the
  email as the username (the realm's `registrationEmailAsUsername`), so `just token anna.testi`
  was refused and `SEEDED_USERS` names each user by email, which Keycloak accepts for imported
  and hand-made users alike. `just _demo-seed` seeded both on the owner's database, and both
  tests of `late-stage.spec.ts` passed against the running demo.
  `just lint test` green after it (backend 8980, frontend 702).
- The demo run (2026-11-20, owner, main checkout at `a301c27`): `just down`, then `just demo`
  from the stopped stack seeded both users; `late-stage.spec.ts` passed (2 of 2), then
  `just demo-reset` and the check passed again. A first `just demo` went down: the check had
  been started before the demo was ready, and with `RAINDEER_E2E_REUSE_SERVER=1` Playwright
  starts its own frontend when none answers, so the demo's Next found port 3100 taken.
  The owner looked at `eero.testi`'s and `anna.testi`'s files the same day: task done.
- Afterwards (owner, 2026-11-20): with `RAINDEER_E2E_REUSE_SERVER=1` Playwright no longer starts
  a frontend; its web server command stops at once with "start just demo and wait for demo
  ready first" (`frontend/playwright.config.ts`), checked with nothing answering (exit 1 at once,
  no Next started) and against the running demo; the runbook says so.
