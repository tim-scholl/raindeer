# Agent quality — the What if assistant recorded again, the demo with it

Goal: the What if eval passes its gates on a new recording, phase 11's cassettes and the agents'
eval case in-10 replay again, and the Aleksi demo story shows the assistant, with every model
answer replayed.
Spec: `STATUS.md` ("Later / parked ideas", the entries marked "agent quality");
`docs/implementation-plan.md`, "Revised order" (the paragraphs added 2026-11-09 and 2026-11-14);
`docs/tasks/phase-11.md` (decisions L9, L13, D11, D13; 11.9's review; the notes of 11.10a and
11.10b); `evals/reports/eval-what-if-2026-11-16.md`; `evals/golden/what_if/owner-rating.yaml`.
Decisions: ADR-0033 with its amendment of 2026-11-16 (the gates), ADR-0022 (the mappings, the
cap, the amendments of 2026-11-09 and 2026-11-16), ADR-0024 (claims and the verifier), ADR-0027
with its amendment of 2026-11-08 (the demo's cassettes).
Execution: attended, one task per session; the owner is present for every live call.
Branch: `agent-quality/recording`, from `main` once phase 11's pull request is merged.

Planned 2026-11-17 (no application code in that session). The owner chose the **core scope**:
the What if side, in-10 and the demo. The chat, verifier and redaction follow-ups are a second
part, not planned here ("Not in this task").

## Scope

In, each with its source:
- est-04's cut-off, the What if eval's one failing gate (11.10a's and 11.10b's notes; ADR-0033
  amendment 2026-11-16) → Q.4
- cat-08 asks for the utilities instead of calculating; est-06's estimate refused for a digit
  (11.10a's notes; STATUS) → Q.4
- the owner's 15 wording notes on the rating sheet: a unit said twice (11 claims), a minus sign
  after a word that says lower (3), misspelled benefit names in com-01 (1), a difference that
  reads as the total (cat-01's third claim, rated `partly`) → Q.4
- an estimate's labels in `verify_estimate`'s and the claim judge's renderings (L13) → Q.3
- `value_mismatch` for a claim stating an estimate's own amount (est-06, est-03); Swedish
  sentences on a total judged overstated (11.10a's notes) → Q.3
- the What if form fills an optional input the simulation left out (11.9's review) → Q.1
- in-10 of `just eval agents`, missing in replay since phase 10's `170f896` (L9) → Q.2
- phase 11's cassettes recorded again (D11) → Q.5
- the assistant in the demo story, its demo cassettes (D13) → Q.6
- the owner's rating of the new recording, the gates read → Q.7

Not in this task (the second part; the entries stay in `STATUS.md`, "Later / parked ideas"):
- 7.16b's follow-ups: `chat_answer` says where a value comes from, the chat's first message
  carries the letter's other rows, the verifier refuses claims of absence and provenance with
  labelled claims of that kind; the co-developer's unrated comments;
- 7.11: the labelled claims judged three times, the agreement reported (ADR-0024 amendment
  2026-11-09);
- 7.3b's redaction misses and 11.4's `ref-N` handle (ADR-0017);
- the alignment session's notes: no `catalog` passed to `verify_claims`, "already tracked" said
  of a proposed deadline, about one in five live chat turns failing, the explainer's and the
  drafter's wording (A.2), statements left out;
- a full recording of the agents' eval and its rating.
Any of these changes the chat's, the explainer's, the drafter's or `verify_claim`'s requests and
means the agents' recorders and eval recorded again, with a new rating of 20 answers.

## Rules for every task

- R1 The agents' side keeps its requests. The chat agent, the explainer, the drafter and
  `verify_claim` v1 keep their prompts, tool lists, tool outputs and structured output types byte
  for byte, as in phase 11; a judge request of a claim that cites no simulation and no estimate
  doesn't change. A fix that needs one of them changed stops the task: ask the owner, since it
  pulls the second part's recording in.
- R2 Cassettes are written once, in Q.2 (in-10), Q.5 (What if) and Q.6 (the demo). Before them
  the live calls are `--live` runs, which write none.
- R3 A case is recorded again only after a change that alters its request, or after a provider
  error; never the same request for another sample. Q.7 allows one second round. A gate still red
  after it is listed with its cause for the owner's decision; no threshold changes (ADR-0033).
- R4 Between Q.3's first request change and Q.5 the What if cassette tests are stale. Q.3 and Q.4
  commit as `wip:` with `just lint` green and `just test` green except the tests listed under
  "Stale until Q.5", which each task brings up to date from the failures it sees. Expected there:
  `backend/tests/agents/test_agents_what_if_cassettes.py`,
  `backend/tests/agents/test_agents_estimates_cassettes.py`,
  `backend/tests/integration/test_phase11_flow.py`, and `just eval what_if` in replay.
- R5 Each live task has a ceiling (below). A `budget_exceeded` answer or a reached ceiling stops
  the task at a `wip:` commit with what remains in `STATUS.md`. The gateway reports no cost to a
  session: the owner reads LiteLLM's spend page before and after each live task, and the task
  notes both figures.
- R6 New or changed texts are drafted in en, fi and sv and listed in the task's Notes for
  sign-off; a statement of the law a prompt gains goes under "Needs owner review".

## Budget

Live calls on the development mapping only. The gateway's cap is 23 USD with 18.80 spent
(STATUS, 2026-11-16), so 4.20 USD is left; the plan needs about 7.3 USD, so **the cap rises to
27 USD** before Q.2 (owner; `infra/litellm/config.dev.yaml`, `docs/local-environment.md`, then
`docker restart raindeer-litellm-1`).

| Task | Live calls | Ceiling USD | From |
| --- | --- | --- | --- |
| Q.2 | in-10's answer and any case after it that misses | 0.30 | about 0.04 an answer (7.16b: 32 answers, 1.12) |
| Q.3 | `record-estimates --live`, `eval what_if --live --only` on est-03, est-06 and two Swedish cases | 0.50 | the judge 0.04 for 33 requests (11.5); a turn 0.03 to 0.14 (the eval's report) |
| Q.4 | `eval what_if --live --only` on est-04 (three runs a variant), cat-08, est-06 and the cases with wording notes | 2.00 | est-04 0.14 a run; the others 0.04 to 0.10 |
| Q.5 | `record-estimates`, `record-what-if`, `eval what_if --record` | 3.00 | 0.04; 0.53 (11.10a); 1.67 estimated, 2.36 on the gateway for v3 before the repeat guard |
| Q.6 | the story recorded once, one retry | 0.50 | 0.083 (A.4) plus a What if turn |
| Q.7 | one second round, `--record --only` on the cases a change alters | 1.00 | as Q.4 |

Not known, for the owner to read before Q.2: the gateway's spend since 2026-11-16, Cerebras'
prepaid balance (auto-recharge is off; about 7 USD is needed), and the co-developers' spend
against the 40 € development share. 2026-11-17: the cap raised to 27 USD (`config.dev.yaml`,
`docs/local-environment.md`, the gateway restarted and serving it); the owner confirmed Cerebras'
balance covers the plan. The gateway's total read by the owner on 2026-11-17: **19.4189 USD**
(0.62 more than the 18.80 of 2026-11-16; no session noted a live call since, cause not known), so
7.58 USD is left under 27 against the ceilings' 7.30: a margin of 0.28 USD. Q.2's "before"
figure is this one unless the gateway's total moves first. The co-developers' spend against the
development share is still not read.

## Decisions

Taken by the owner on 2026-11-17 with the plan:
- [x] D1 Scope — full (13 tasks, about 13 USD, cap 35) / core — **core** (owner, 2026-11-17)
- [x] D2 The cap — **27 USD**, with the ceilings above (follows from D1)

Answered by the owner on 2026-11-17, each as recommended:
- [x] D3 The tree between Q.3 and Q.5 — `wip:` commits with the stale tests listed (R4) / each
  task records its own set, at about double the cost — recommendation: R4 — **R4** (owner, 2026-11-17)
- [x] D4 The branch — phase 11's pull request merged first, then `agent-quality/recording` from
  `main` / continue on `phase-11/what-if-assistant` — recommendation: merge first — **merged first**
  (owner, 2026-11-17: PR #15 merged as `e0e6e59`). The planning commits were made on the phase 11
  branch after the merge; Q.1 starts `agent-quality/recording` from `main` and cherry-picks them
- [x] D5 A red gate after the recording — one second round, then accepted with its cause (R3) /
  more rounds — recommendation: R3 — **R3** (owner, 2026-11-17)
- [x] D6 Who rates the What if sheet again (18 answers came back from the last recording) —
  recommendation: the owner, as in 11.10b; in-10 is rated only if it is one of the agents' 20
  sampled answers — **as recommended** (owner, 2026-11-17)
- [x] D7 est-04's levers — the prompt and `find_municipality` first; a reasoning setting on
  `raindeer-scenario` only with a measured need (an ADR-0022 amendment); no `max_tokens`
  (ADR-0022 amendment 2026-11-09) — recommendation: as written — **as written** (owner, 2026-11-17)
- [x] D8 The demo's What if question — recommendation: one turn; which question is settled at
  Q.6's plan from what the story's user has in the file — **as recommended** (owner, 2026-11-17)

## Stale until Q.5

(filled by Q.3 and Q.4 from the failures they see; R4)

---

## Q.1 The What if form keeps to the simulation's inputs
Status: done (2026-11-17)
Depends on: —
Suggested model: sonnet medium

- When the assistant's simulation prefills the form, an optional input the simulation left out
  stays empty instead of taking the file's value, so the form's preview is the answer's
  simulation (11.9's review; `docs/tasks/phase-11.md`, 11.7's and 11.9's notes).
- Look whether a provenance badge before a full stop still reads "Laskettu ." (A.3's note,
  `docs/tasks/alignment.md`); fix it if it does, note it if phase 10 removed it.
- No request to a model changes; no live call.

Files: `frontend/src/app/(app)/what-if/form.tsx`, `frontend/src/app/(app)/what-if/inputs.ts`,
`frontend/src/app/(app)/what-if/assistant.test.tsx`, `frontend/src/app/(app)/what-if/inputs.test.ts`.

Done when:
- [x] A Vitest case prefills the form from a simulation without an optional input and shows
  that the request the form sends holds the simulation's inputs and nothing from the file
  (`assistant.test.tsx`: preview and `save_scenario` requests; `inputs.test.ts`: `initialDrafts`)
- [x] The badge: noted as gone. `frontend/src/components/objects/claims.tsx` renders no
  `ProvenanceBadge`; phase 10's `0ae555e` moved the origin onto the values as underline marks
- [x] `just lint test` green (frontend 689 passed); `frontend/e2e/what-if-assistant.spec.ts`
  passes on `just demo-up` (1 passed, `default` project)

Notes:
- Sonnet 5.5, with the owner (2026-11-17). Status: done.
- Branch `agent-quality/recording` was cut from `origin/main` (`e0e6e59`): local `main` is stale.
  The three planning commits were cherry-picked; they remain on `phase-11/what-if-assistant`.
- Assumption taken: with a simulation's inputs the form uses no file defaults at all, a required
  input included (a simulation can't lack one). The engine never applies `default_from`
  (`domain/scenarios.py`, `queries/catalog.py`): it only fills the form.
- No text, prompt or request to a model changed; no live call, no spend.

## Q.2 in-10 recorded again, the agents' eval replays to its end
Status: done (2026-11-17)
Depends on: owner: the cap at 27 USD, the stack up on the development mapping
Suggested model: sonnet medium

- `just eval agents --record --only answer/in-10`: the document view's `actions` changed in
  phase 10's `170f896`, so the recorded request no longer matches (L9). Nothing in the agents'
  code changes (R1).
- Replay the eval after it. A case after in-10 that misses is recorded the same way only when
  its request differs from the recorded one for a named cause; each is listed with the cause.
- A re-recorded answer among the 20 of `evals/golden/agents/owner-rating.yaml` comes back
  unrated: list them for the rater (D6).

Files: `evals/fixtures/llm/agents/eval/`, `evals/reports/`, `evals/golden/agents/owner-rating.yaml`
(only if an answer in it changed).

Done when:
- [x] `just eval agents` in replay runs every case and reproduces the stored outcomes; its exit
  code and each failing gate are noted (the rating gate failed before, accepted in 7.16b)
  (exit 0; every measured gate passes; "owner-rated supported" is not run: 9 claims unrated)
- [x] Phase 11's open criterion "nothing recorded before the phase changes" is ticked in
  `docs/tasks/phase-11.md` with this evidence, or what still misses is listed with its cause
- [x] The cases recorded, the spend before and after (R5) and the answers to rate again are in Notes
- [x] `just lint test` green

Notes:
- Sonnet 5.5 medium, with the owner (2026-11-17). Status: done.
- Recorded, four cases, all for one named cause: the document view's `actions` is `[]` where
  `["retry_document"]` was recorded (phase 10's `170f896`, L9). Checked each time by diffing the
  request the replay sent with the recorded one: that field was the only difference.
  `answer/in-10` (the planned one), then `answer/in-31` (a failed `rental_agreement`),
  `answer/in-32` (a failed `unclassified` document) and `judge/c-77` (a case claim citing a
  failed `receipt`), all `unsupported_type`, each found when the replay stopped on it. A scan of every
  cassette under `evals/fixtures/llm/agents/eval/` finds no `retry_document` left.
- `just eval agents` in replay: exit 0, every case ran, outcomes reproduced. Gates: text without
  a digit, value slots, citations, referrals and verifier precision pass; "owner-rated
  supported" is not run (9 claims unrated). One failed run, in-11 (`agent_failed`), as in the
  recording before: not changed by this task. `outcomes.json` changed only for in-10, in-31 and
  in-32 (their fingerprints and counts; the token totals by the four calls).
- Spend (R5, read by the owner on LiteLLM's page): 19.4189 USD before, 19.5317 USD after:
  0.1128 USD for four recordings, under the 0.30 ceiling; 7.47 USD left under 27 against the
  later tasks' ceilings of 7.00.
- To rate again (D6): **in-10** (4 claims) and **in-31** (5 claims) of
  `evals/golden/agents/owner-rating.yaml` came back unrated, as their fingerprints changed; the
  other 18 answers keep their ratings (checked: identical claims, ratings and notes). in-32 is
  not in the sample. The sheet's line diff is large because the writer re-wraps its lines.
- in-10's recording needed a second model request (the first answer was `too_long`, the chat
  agent retried and answered); its turn did not fail. The run's `cut_off` log line is in-11's
  (the report lists `in-11: agent_failed`, as in the earlier recording). A recorded answer is not sampled again (R3).
- No agent code, prompt or text changed; no text to sign off.

## Q.3 The What if judges read an estimate's labels
Status: todo
Depends on: Q.2 (the cap and the spend read)
Suggested model: opus high

- An estimate's input and step labels go into `verify_estimate`'s rendering and into the claim
  judge's rendering of an estimate source (L13), so a label that says more than its input is can
  be refused.
- Read why `verify_claim` gave `value_mismatch` for a claim stating an estimate's own amount
  (est-06 on the baseline, est-03 on v3) and why Swedish sentences on a total ("löner och stöd
  tillsammans") are judged overstated; fix what the rendering of an estimate or a simulation
  causes. A cause in `verify_claim` v1's own text is R1's case: stop and ask.
- A labelled estimate with a label that overstates its input joins
  `evals/golden/what_if/estimates.yaml` (an expected refusal: owner's review, R6).
- Tests first; then `just record-estimates --live` and `just eval what_if --live --only` on the
  cases named above. First request change: R4 from here.

Files: `backend/src/raindeer/agents/estimates.py`, `backend/src/raindeer/agents/verifier.py`,
`backend/src/raindeer/agents/what_if.py`, `backend/src/raindeer/prompts/verify_estimate/` (a v2
only if the labels need a sentence), `evals/golden/what_if/estimates.yaml`, `backend/tests/agents/`.

Done when:
- [ ] Tests show the labels in both renderings, and that a judge request of a claim citing no
  simulation and no estimate is byte for byte what it was (R1)
- [ ] Live: the labelled estimates keep their expected verdicts and the overstating label is
  refused; the two `value_mismatch` cases and the Swedish totals are each fixed or listed with
  the cause found
- [ ] `just lint` green; `just test` green but for "Stale until Q.5", brought up to date; the
  spend before and after in Notes; a `wip:` commit

Notes:

## Q.4 `what_if_answer` v4: est-04, cat-08, est-06 and the wording
Status: todo
Depends on: Q.3
Suggested model: opus high

- est-04 first: at `reasoning_effort: medium` it called `find_municipality` four times with
  different names and reasoned past the output limit. Levers in D7's order; each variant is
  measured with three `--live --only est-04` runs.
- cat-08 calculates with what the person said (rent 720 € with water included) instead of asking
  for the utilities; est-06's estimate isn't refused for a digit in a label or an assumption.
- The owner's wording notes: no currency word after a value that carries its unit, no minus sign
  after a word that already says lower, the benefits' names as the app's texts give them, a
  difference never read as a total.
- At most two new versions (v4, v5), measured with `--live --only`; the questions don't change.
  `what_if_route` stays at v2. A changed tool or a reasoning setting is in this task too, the
  setting with its ADR-0022 amendment.

Files: `backend/src/raindeer/prompts/what_if_answer/` (a new version file),
`backend/src/raindeer/prompts/versions.lock` (`just prompts-lock`),
`backend/src/raindeer/agents/what_if.py`, `backend/src/raindeer/agents/tools.py` (only if
`find_municipality` changes), `infra/litellm/config.dev.yaml` and
`docs/adr/0022-hosted-model-providers.md` (only with a reasoning setting), `backend/tests/agents/`.

Done when:
- [ ] est-04 answers in three live runs of three on the final version, without a failed turn
- [ ] cat-08 holds its expected simulation and est-06 shows its estimate in a live run each, or
  the cause that remains is noted
- [ ] A live run of cat-01, com-01 and four more of the noted answers shows none of the four
  wording flaws (read by the session, listed in Notes)
- [ ] The final version is locked; a statement of the law it gains is under "Needs owner review"
- [ ] `just lint` green; `just test` green but for "Stale until Q.5"; the spend in Notes; `wip:`

Notes:

## Q.5 The What if cassettes recorded again
Status: todo
Depends on: Q.4; owner: present, the spend read
Suggested model: opus high

- On the final prompts and renderings, once each: `just record-estimates`, `just record-what-if`,
  `just eval what_if --record`.
- `just eval what_if --rating-sheet` writes the new sheet; the examples that hold What if
  answers are rewritten if their shape changed.
- The report `evals/reports/eval-what-if-<date>.{md,json}` with the invariants, the gates and the
  figures against `eval-what-if-2026-11-16`.

Files: `evals/fixtures/llm/what_if/` (`chat/`, `estimates/`, `eval/`), `evals/reports/`,
`evals/golden/what_if/owner-rating.yaml`, the tests of "Stale until Q.5".

Done when:
- [ ] `just lint test` green with every cassette replaying; "Stale until Q.5" is empty
- [ ] `just eval what_if` in replay reproduces the recorded outcomes; the four invariants at 1.0
- [ ] The report states each gate; a red one is listed with its case and cause for Q.7
- [ ] The rating sheet is written, unrated; the spend before and after in Notes

Notes:

## Q.6 The assistant in the Aleksi story, recorded for the demo
Status: todo
Depends on: Q.5
Suggested model: sonnet high

- `frontend/e2e/aleksi.spec.ts` gains the assistant on the What if page: the question of D8,
  the answer with its simulation, the prefilled form opened. At the plan: what the story's user
  has in the file (it signs in a fresh user and uploads one letter), and the form's months
  against the demo clock (STATUS, "Later", from 6.14).
- `just demo-record`, the story once, then `just demo-up` and the story twice, as in A.4. One
  run rewrites both demo cassettes, so the chat, the explanation and the draft are recorded
  again with it; their prompts are unchanged (R1).
- The demo's README names the assistant and the new record triggers.

Files: `frontend/e2e/aleksi.spec.ts`, `evals/fixtures/llm/demo/api.json`,
`evals/fixtures/llm/demo/worker.json`, `evals/fixtures/llm/demo/README.md`, `justfile` (only if
the demo stack doesn't yet replay the What if agent's calls).

Done when:
- [ ] On `just demo-up` the story passes twice in a row with nothing sent to a model, the
  assistant's steps included
- [ ] axe clean at 1280 and 360 px on the assistant's new states in the story
- [ ] `just lint test` green; the spend before and after in Notes

Notes:

## Q.7 The owner's rating, the gates and the wrap-up
Status: todo
Depends on: Q.5, Q.6; owner: the What if sheet rated
Suggested model: opus high

- The owner rates `evals/golden/what_if/owner-rating.yaml` (and the answers Q.2 listed, D6);
  `just eval what_if --rewrite-outcomes` reads the rating into the report.
- A red gate: one second round under R3 (a change, then `--record --only` on the cases it
  alters, and the cassettes of `record-what-if` it alters); after it the gate is green or listed
  with its cause and the owner's decision.
- Wrap-up: `STATUS.md` (the entries this task closed, the second part's entries kept),
  `docs/implementation-plan.md` (the outcome), `docs/tasks/phase-11.md` (L9, L13 closed), ADR-0033
  if a gate's decision changes.

Files: `evals/golden/what_if/owner-rating.yaml`, `evals/reports/`, `evals/fixtures/llm/what_if/`
(only in a second round), `STATUS.md`, `docs/implementation-plan.md`, `docs/tasks/phase-11.md`.

Done when:
- [ ] The report holds the owner's rating of the recorded answers, none stale
- [ ] `just eval what_if` exits 0, or each red gate is listed with its cause and the owner's
  decision (rule 6: the task then stays open on that criterion)
- [ ] The wording flaws the owner noted on the old sheet: counted on the new one, by kind
- [ ] `just lint test` green; the task's total spend against 7.3 USD in Notes

Notes:
