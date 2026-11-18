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

Empty: Q.5 recorded the What if cassettes on v5 and every test listed here by Q.3 and Q.4 replays
(`just test` on 2026-11-17: 8904 passed, 4 skipped); `just eval what_if` replays to its recorded
outcomes. Q.5's Notes say which two tests were brought up to date and why.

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
Status: done (2026-11-17)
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
- [x] Tests show the labels in both renderings, and that a judge request of a claim citing no
  simulation and no estimate is byte for byte what it was (R1)
- [x] Live: the labelled estimates keep their expected verdicts and the overstating label is
  refused; the two `value_mismatch` cases and the Swedish totals are each fixed or listed with
  the cause found
- [x] `just lint` green; `just test` green but for "Stale until Q.5", brought up to date; the
  spend before and after in Notes; a `wip:` commit

Notes:
- Opus 5.5, with the owner, 2026-11-17. Plan approved as proposed: the inputs' labels only in
  `verify_estimate` (it shows no working, so a step's label would give the judge nothing to
  check), both inputs' and steps' labels in the claim judge's rendering; no live Swedish run
  (Q.3 changes no request of theirs).
- Causes, read from the judges' recorded reasoning:
  - `value_mismatch` (est-03 on v3, interaction 5 of its cassette; est-06 on the 2026-11-15
    baseline, interaction 7): the claim's slot is `[estimate.value]`, the rendering held the
    amount under `"amount"`; the judge, told by `verify_claim` v1 that a value's name is a field
    of its source, found no such field. Fixed in the rendering, not v1's text (R1): the
    estimate opens with `"estimate": "estimate-N"` and holds its amount under `"value"`, as the
    simulation's rendering opens with `"simulation"` and holds `total_difference`.
  - The Swedish total (com-04, interaction 9, `partly`/`overstated`): "ökar dina löner och stöd
    tillsammans med 1897.48 EUR" read as the wages rising too, which they don't; the judge read
    `total_difference` right from the simulation. The wording's cause, not the rendering's:
    to Q.4 with the owner's wording notes (`what_if_answer` v3's "wages and benefits
    together").
- Changes: `estimate_text(cite, estimate)` in `agents/what_if.py`; `_shown` in
  `agents/estimates.py` adds an input's `label` only when written, so an unlabelled estimate's
  request is byte for byte as before (pinned); `verify_estimate` v2 (v1 plus: an input may give a
  `label`; a label says no more than its input is, else unsupported even with the right amount,
  the example a net wage labelled as the gross wage; `input_misused` covers it); the golden
  inputs take a `label` (`estimate_cases.py`); e-12 joins `estimates.yaml` (version
  2026-11-17): Aleksi's rent alone labelled "Nykyinen vuokra ja vesimaksu", expected
  `input_misused`, for the owner's review (R6). A first v2 that named the rent and water as its
  example was replaced after the review (the case would only have tested its own example); it
  was never committed or recorded, so its lock line was dropped and the final one locked.
- R1: `verifier.py`, the chat agent, the explainer, the drafter and `verify_claim` v1 untouched;
  the agents' cassette replays and `just eval agents` (replay, exit 0) pass. No new unit test
  pins a non-calculation judge request: the replays match by request hash.
- Live (no cassette written; R2):
  - `just record-estimates --live` on the final v2: 10 of 12 as labelled, e-12 refused (2 of 3
    runs; 3 of 3 on the first v2). e-11 kept (3 of 3) and e-06 kept (2 of 3) against their
    labels; both are borderline on v1 too: one `--live --case` run each on v1 the same day kept
    e-11 3 of 3 and e-06 2 of 3 (recorded on v1 2026-11-15: e-11 1 of 3, e-06 0 of 3). Sample
    variance, not v2; accepted by the owner 2026-11-17, read again in Q.5's recording.
  - `just eval what_if --live --only est-03 --only est-06` stops at est-01's stale replay (R4)
    before any live call. Run instead through the eval's own runner on the two cases alone, into
    scratch cassettes outside the repo: both estimates refused by the digit check (a digit in a
    label or an assumption, Q.4's est-06 item), so no claim judge ran. The claim judge then got
    the two recorded `value_mismatch` requests with the source in the new layout, three times
    each: `supported`/`stated` 6 of 6.
- Spend (owner's readings of the gateway's total): 19.5317 USD before, 19.7703 after the first
  runs, 19.8215 after the review's re-run: **0.2898 USD** of the 0.50 ceiling. 7.18 USD left
  under 27 against Q.4 to Q.7's 6.50 of ceilings.
- `just lint` green; `just test`: 16 failed, all under "Stale until Q.5", 8877 passed (the
  frontend didn't run after the backend's failures; Q.3 changes no frontend file); after the
  review's prompt change the touched folders again (`tests/agents/test_agents_what_if.py`,
  `test_agents_estimates.py`, `tests/prompts`, `tests/evals`): 972 passed.

## Q.4 `what_if_answer` v4: est-04, cat-08, est-06 and the wording
Status: done (2026-11-17)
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
- [x] est-04 answers in three live runs of three on the final version, without a failed turn
  (v5: 3/3, the estimate shown)
- [x] cat-08 holds its expected simulation and est-06 shows its estimate in a live run each, or
  the cause that remains is noted (v5: both)
- [x] A live run of cat-01, com-01 and four more of the noted answers shows none of the four
  wording flaws (read by the session, listed in Notes) (v5: cat-01, cat-04, cat-05, cat-12,
  com-01, com-06, and com-04's Swedish total)
- [x] The final version is locked; a statement of the law it gains is under "Needs owner review"
  (`what_if_answer` v5; STATUS)
- [x] `just lint` green; `just test` green but for "Stale until Q.5"; the spend in Notes; `wip:`
  (16 failed, all listed, 8887 passed; 1.6581 USD)

Notes:
- Opus 5.5, with the owner, 2026-11-17. Plan approved as proposed, with the four choices as
  recommended: `--live --only` runs only its cases and prints the answer; cat-08 by one general
  sentence; `find_municipality` gives the housing allowance group; est-06's English labels fixed
  with the digit rule.
- Causes, read from the 2026-11-16 cassettes: est-04's case file holds `housing.municipality`
  905, `find_municipality` searched by name only, so the model guessed names (Kuusamo, Kittilä,
  Rääkkylä; the last came back as `[NAME]`, a redaction miss for the second part) and reasoned
  to the 40,960-token limit. est-06: a step label "The total increase over 12 months" (a digit),
  and the subject, labels and assumption in English, copied from v3's English example. cat-08:
  the utilities fact (25 €) has no label, so the model asked what it covered.
- Changes: `find_municipality` finds a municipality by its number too (`905`, `91`) and gives
  each its `housing_allowance_group` (the engine's table; Åland `null`); `what_if_answer` v4,
  then v5 (both locked; v5 in use). v4: the municipality looked up by the case file's number, its
  group the `group_N` of the `max_costs` parameters (938/2014 § 10); a separate charge that ends
  takes the utilities to zero; no digit or number in words in a subject, label or assumption,
  the example's texts in the answer's language; no currency word after a slot, a signed
  difference after a verb with no direction, a difference never said as the amount; the Finnish
  benefits' names in their basic form; "wages and benefits together" word for word per language.
  v5: no municipality name or group number in a claim ("your municipality's group"); a case
  claim has no slot; cat-08's sentence on the charge as a calculation claim citing the
  simulation; the month phrases in fi and sv. The eval's CLI: `--live --only` runs only the
  named cases (the others' replays are stale until Q.5) and prints each live case's shown claims
  and estimates as the rating sheet does, and what was left out with its reason.
- Live, on scratch cassettes outside the repo through the eval's own runner (as Q.3), so each
  answer could be read; no cassette in the repo written (R2). One plain `--live --only est-04`
  run first, the same answer as the scratch run.
  - v4: est-04 twice, no failed turn (64k tokens), the group found (905 → `group_3`) and 246 €
    computed, but the estimate refused for a digit ("grupp 3" in a label) and a case claim with
    made-up fact slots refused. Nine more cases: no failed turn, engine 8/8, est-06's estimate
    shown with Finnish labels; none of the four wording flaws; three claims left out
    (`partly/not_stated`): cat-08's case claim on the charge, com-01's "Tampere" (the case file
    holds the number), com-04's "[NAME]" (redaction, second part). Finnish month phrases
    misspelled ("jatkumiskuissa").
  - v5 (final): est-04 three runs of three answered, the estimate shown (246 €, labels in
    Swedish, "din kommuns grupp"), nothing left out. cat-08 holds its expected simulation, est-06
    shows its estimates (30 €/month and 360 €), cat-01, cat-04, cat-05, cat-12, com-01, com-04 and
    com-06: engine 8/8 with the expected simulation, no claim left out in any of the 12 runs, no
    failed turn.
  - Wording on v5, read by the session: no currency word after a slot, no minus sign after a word
    that says lower, the benefits' names right in all three languages, every total said with
    `scenario_total` and every difference with "muuttuu"/"förändras med" (cat-01's "palaavat
    ennalleen: [0,00]" now reads the fifth month's total). The Swedish total reads "summan av din
    lön och dina stöd förändras med". Left, none of the four flaws: a typo in cat-08 ("ei lasse"
    for "ei laske"), a number in words ("kuuden kuukauden" in cat-01 and cat-08, "de sex
    månaderna" in com-04; no code check reads number words), com-01 saying one month's total
    holds "seuraavina kuukausina".
- Spend (owner's readings of the gateway's total): 19.8215 USD before, 20.6895 after v4 (0.868),
  21.4796 after v5: **1.6581 USD** of the 2.00 ceiling, as the eval's own estimate (0.868 and
  0.790). 5.52 USD left under 27 against Q.5 to Q.7's 4.50 of ceilings.
- Review (`reviewer`): R1 holds (`find_municipality` is in `SCENARIO_TOOLS` alone). Blocking:
  v4/v5's statements of the law were missing from "Needs owner review"; added (the group as the
  `max_costs` parameters' `group_N`, 938/2014 § 10; an ending separate charge taking the
  utilities to zero). Fixed: the CLI's docstrings (a live run without `--only` prints every
  case; a live subset's gates are read on the subset alone), a test for a live run without
  `--only`, `isascii()` before `isdigit()`, a literal `group_3` in the group test. Left in v5's
  text, since v5 is the version measured and a third version isn't allowed: its cat-08 sentence
  says "from then on" where v3's kept rule warns against it for a claim without the months'
  slots; "a fact's value goes into an estimate as an input" could read as a reason to estimate;
  "the case file holds neither" (it holds the municipality's number). For the owner and Q.5:
  none changed an answer in the twelve v5 runs.
- New texts for sign-off (R6): no user-facing text changed. The prompt's fixed phrases, model
  texts: fi "palkkasi ja tukesi yhteensä", sv "summan av din lön och dina stöd", en "your wages
  and benefits together"; the month phrases fi "ensimmäisenä kuukautena", "työn
  alkamiskuukautena", "seuraavina kuukausina", sv "den första månaden", "den månad jobbet
  börjar", "de följande månaderna".

## Q.5 The What if cassettes recorded again
Status: done (2026-11-17)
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
- [x] `just lint test` green with every cassette replaying; "Stale until Q.5" is empty
  (backend 8904 passed, 4 skipped; frontend 689)
- [x] `just eval what_if` in replay reproduces the recorded outcomes; the four invariants at 1.0
- [x] The report states each gate; a red one is listed with its case and cause for Q.7 (none red;
  the owner's rating "not run" until Q.7)
- [x] The rating sheet is written, unrated; the spend before and after in Notes (20 answers, 77
  claims, every `rating: null`; 2.0509 USD)

Notes:
- Opus 5.5, with the owner, 2026-11-17. Plan approved as proposed, with a reading of the
  gateway's total between the recorders and the eval recording.
- Recorded once each on `what_if_answer` v5 and `verify_estimate` v2, in the task's order:
  - `just record-estimates`: 12 cases, e-12's cassette and outcome new. 10 as labelled; e-06 and
    e-11 kept 2 of 3 against labels that drop them, as in Q.3's live runs. The owner accepted
    them again as sample variance ("accept, list them"): `test_agents_estimates_cassettes.py`
    lists them in `ACCEPTED_AGAINST_LABEL` and expects them kept, so a recording that flips them
    fails the test; their labels stay as their derivations give them.
  - `just record-what-if`: 7 cases, no failed turn, 6 answers and the tax referral.
    `aleksi-takes-a-job` now opens with a `case` claim (v5: a case claim has no slot) citing the
    file's facts, so `test_phase11_flow.py` requires a case claim to hold no slot and cite only
    objects, every other claim to cite only the simulation, and at least one claim of the
    simulation.
  - `just eval what_if --record`: 30 cases, then `just eval what_if --rating-sheet` in replay,
    which reproduced every outcome and wrote the sheet. The What if examples' test passed, so no
    example's shape changed and none was rewritten.
- Against `eval-what-if-2026-11-16` (the report itself holds no comparison): invariants 1.0 →
  1.0; failed turns 1 → 0 (est-04 answers); engine cases 17/18 → 18/18 (cat-08 calculates);
  referrals 6/6 → 6/6, in-scope questions referred 0 → 0; estimates shown 2/6 → 4/6 (est-01,
  est-03, est-04 at 246 €, est-06); statements shown 67 → 87, left out 17 → 9; tool calls 76 →
  60; model calls 237 → 245; estimated cost of a full recording 1.67 → 1.56 USD. Every measured
  gate passes; `just eval what_if` exits 0.
- Reading the report: est-02 and est-05 show no estimate and leave three statements out each:
  both estimates are dropped by the code checks as `engine_covers` (they name toimeentulotuki,
  L7/L11), as on 2026-11-16, not a regression. est-06 shows two estimates, 30 €/month and the
  expected 360 €. The "Owner's rating" section lists the answers changed against the old sheet
  of 18, written before `--rating-sheet` replaced it; the committed sheet holds 20 answers (the
  suite's sample), all unrated, and Q.7's `--rewrite-outcomes` rewrites that section.
- The referral cases' cassettes (out-01 to out-06, `aleksi-tax-on-pay`) were written again
  with the full runs; their one request kept its hash and its answer is byte for byte the same,
  only the recording's metadata changed (no new sample, R3).
- Langfuse wasn't running: the trace exporter's connection errors in the recorders' output are
  noise, no call failed.
- Spend (owner's readings of the gateway's total): 21.4796 USD before, 21.9681 after the two
  recorders (0.4885), 23.5305 after the eval (1.5624): **2.0509 USD** of the 3.00 ceiling. 3.4695
  USD left under 27 against Q.6's and Q.7's 1.50 of ceilings.
- Review (`reviewer`): nothing blocking; R1 holds (no cassette outside `what_if/` and no source
  file changed), R2/R3 hold, no secret or personal data in the 55 new or changed files. Taken:
  the comparison, the stale list, the spend and how to read the report into these Notes; the flow
  test's "at least one claim of the simulation". Left: the referral cassettes as they are (above).
- New texts for sign-off (R6): none.

## Q.6 The assistant in the Aleksi story, recorded for the demo
Status: done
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
- [x] On `just demo-up` the story passes twice in a row with nothing sent to a model, the
  assistant's steps included
- [x] axe clean at 1280 and 360 px on the assistant's new states in the story
- [x] `just lint test` green; the spend before and after in Notes

Notes:
- What the story's user has in the file: nothing earned. The first live recording got no
  simulation: the engine has no earned-income baseline (`income.earned_monthly_gross`, a periodic
  fact that only a document such as a payslip gives), returned `missing_fact` and the model asked
  for the wages. So the story now uploads the golden payslip
  (`aleksi-payslip-2026-09.pdf`, also replayed from the intake cassettes) and sends its review
  before the Benefits step; a probe confirmed the baseline then exists. Not in the plan; the
  recording and the replays include the extra intake calls.
- The story's assistant steps (`aleksi.spec.ts`): the question of D8 ("If I got a full-time job
  at 1,600 euros a month from November for three months?"), the answer's "I take a job" group, its
  calculation opened to the "Result" group, "Open in the form" and the form's prefilled values
  (gross pay 1600, start month 2026-11-01, "Three months"), and the 360 px sheet in both themes.
  `checkScreen` runs on the simulation (`11.7-assistant-simulation`) and on the form
  (`11.7-assistant-form`); the sheet's states get axe and the overflow check. With
  `RAINDEER_SCREENSHOTS=1` those two write screenshots; none were taken, as no text is new.
- The form's months against the demo clock (the known limitation from 6.14): the form offers
  months from today's date, the demo's clock is fixed at 2026-10-05 and Playwright's own clock
  (`page.clock`) fakes timers too, which broke `expectNoMotionOnRefetch` (a stub route slows the
  request events it counts, and a fixed time makes TanStack's data fresh, so no refetch happens).
  The story therefore overrides `Date` in the page only while the form opens and restores it
  before `checkScreen`. The limitation itself is unchanged (STATUS, "Later").
- `frontend/e2e/support.ts`, `expectNoOverflow`: the What if result's month tables sit in a box
  that scrolls sideways (WCAG 1.4.10 exempts tables), and at 360 px the assistant's sheet showed
  them as overflowing. The check now exempts an element only inside a table that sits in such a
  scrolling box. Reviewer's blocking finding on my first version: it exempted everything in a box
  with a computed `overflow-x` of `auto`, which `overflow-y: auto` also produces (the chat's
  thread, sheets, drawers), so almost nothing could fail; narrowed as above, the story passed
  twice in both projects afterwards.
- Recorded on 2026-11-18 with `just e2e aleksi --project=default` on `just demo-record` (the
  recording command in the demo README names the project: a plain `just e2e aleksi` also runs
  the reduced-motion project, which would be a second live run). One failed run first (no
  simulation, the missing baseline above), then one that recorded. `api.json`: 20 interactions in
  `raindeer-scenario` (6), `raindeer-small` (2), `raindeer-explain` (3), `raindeer-verify` (9);
  `worker.json`: `raindeer-verify` 21, `raindeer-draft` 1, `raindeer-explain` 1. The What if turn:
  the first `preview_scenario` call was rejected (`replaces_current_job`, a guard answer), the
  second returned the `take_job` simulation the answer cites.
- Replays: on `just demo-up` the story passed twice in both Playwright projects, default and
  reduced-motion, before the reviewer's change and again after it (4 runs of 2 projects). Nothing
  was sent to a model: the stack replays; the gateway's total is the check (below).
- R1: the chat, explainer, drafter and `verify_claim` v1 requests are unchanged; the reviewer
  compared hashes of prompts, tools and `response_format` against the committed cassettes. Only
  the samples were recorded again.
- Spend (owner's readings of the gateway's total): 23.5305 USD before, 23.6801 after the first
  run (0.1496, the one without the simulation), 23.8376 after the recording and the replays
  (0.1575): **0.3071 USD** of the 0.50 ceiling (the one retry the plan allowed). 3.1624 USD left under 27
  against Q.7's 1.00 of ceiling.
- Findings outside the task, parked in STATUS: the redaction over-matches in the What if case-file
  message (`"unit": "EUR"` becomes `"[NAME]"`, and the municipality fact's id `ref-5` too, so the
  answer can't cite it; the earlier chat cassette had the same artefact); `answerOnboarding`
  records the rent as 1 EUR, so the demo's answer says the housing allowance stays at zero (expect
  that at the demo).
- Review (`reviewer`): one blocking finding, the overflow check, taken (above); the rest were nits
  (`window.RealDate` as the stash for the real `Date`, left as it is).
- New texts for sign-off (R6): none.

## Q.7 The owner's rating, the gates and the wrap-up
Status: done (2026-11-18)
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
- [x] The report holds the owner's rating of the recorded answers, none stale
  (`evals/reports/eval-what-if-2026-11-18.md`: 77 of 77 claims in 20 answers rated supported,
  1.000; no answer "changed since rated")
- [x] `just eval what_if` exits 0, or each red gate is listed with its cause and the owner's
  decision (rule 6: the task then stays open on that criterion) (every invariant and gate holds;
  no second round)
- [x] The wording flaws the owner noted on the old sheet: counted on the new one, by kind (none
  of the four kinds; below)
- [x] `just lint test` green; the task's total spend against 7.3 USD in Notes (backend 8904
  passed, 4 skipped; frontend 689 passed; 4.4187 USD)

Notes:
- Opus 5.5, with the owner (2026-11-18). The sheets are thousands of lines, nearly all of it cited
  sources (about 152,000 characters against 6,800 of claims), so the owner rated from a reading
  aid: a script (not committed) wrote `evals/reports/q7-rating-view.local.md` (ignored), each claim
  with only the rows it needs and a machine pre-check: every bracketed value looked up in what the
  claim cites (sign and named month included), and the old sheet's four wording flaws by pattern.
  The pre-check wrote no rating. Checked against the old, rated sheet (`a909e30`): it flagged 14
  of the owner's 15 notes and nothing else (it missed cat-01.3, a difference of 0,00 read as a
  total); a wrong value, a flipped sign and a wrong ordinal month injected into new claims were
  each flagged. On the new sheet it flagged nothing: 67 claims with every value found, 10 without
  values to read against their source; of the agents' 9 claims, 7 are statements of the law and
  2 state what the case file holds.
- The owner's rating: **all supported**, no notes: the What if sheet's 77 claims and in-10's 4 and
  in-31's 5 on the agents' sheet (D6).
- `just eval what_if --rewrite-outcomes`: reproduced the recorded outcomes (no outcome file
  changed); every invariant and gate holds, owner-rated supported 1.000 (en 28/28, fi 23/23, sv
  26/26). The rewrite names its report by the run's date, so the rated report is
  `eval-what-if-2026-11-18.{md,json}` (mode replay, "outcomes and report rewritten from the
  recorded cassettes"); `eval-what-if-2026-11-17` stays as the recording wrote it, with the rating
  "not run". The CLI's docstring says "under the recording's name", true only on the recording's
  day; left as it is.
- `just eval agents` in replay: every gate passes, owner-rated supported **0.954** (62 of 65
  claims, threshold 0.95). The agents' CLI has no rewrite, so the figure is in the ignored
  `eval-agents-2026-11-18.replay.local.md`; the committed `eval-agents-2026-11-17.md` keeps "not
  run".
- Wording flaws on the new sheet, by kind (old sheet → new): a unit said twice 11 → 0; a minus
  sign after a word that says lower 3 → 0; misspelled benefit names 1 → 0; a difference that
  reads as the total 1 → 0. Seen in the reading aid, outside the four kinds: "Muuttomukavasi" in
  com-03's first and third claims, not a Finnish word; the owner rated both supported without a
  note.
- No second round: no gate red, no cassette recorded, no live call.
- Spend: none in Q.7 (both evals replay). The task's total from the owner's gateway readings:
  19.4189 → 23.8376 USD, **4.4187 USD** against the plan's 7.3 (Q.1 0, Q.2 0.1128, Q.3 0.2898,
  Q.4 1.6581, Q.5 2.0509, Q.6 0.3071, Q.7 0); 3.1624 USD left under the 27 USD cap.
- New texts for sign-off (R6): none. ADR-0033 unchanged: no gate's decision changed.
- Review (`reviewer`): nothing blocking; two wording points (the agents' claims, the owner's
  review items in STATUS' Next) and three nits taken. `just lint test` green.
