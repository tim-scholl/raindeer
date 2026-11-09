# Phase 7 — Agents

Goal: the case file explains itself. A decision gets a stored explanation in four modes (headline,
plain language, easy language, legal detail) whose every sentence cites a section version or a
case-file object and passed the verifier; the scoped chat answers questions about the object in
view with read tools and commands (proposals the user confirms), refers out-of-scope requests to
a fixed catalog, and shows only verified claims; the drafter prepares an appeal, a reconsideration
request, a change report and a data request from catalog specs, exported as DOCX and PDF. No model
writes an amount or date that is shown: values are slots the system fills from stored objects.
Spec: `docs/implementation-plan.md` → Phase 7, Command layer and API (endpoints, catalog specs),
Data model v1 (`citations`, `chat_messages`, `drafts`); `docs/product-concept.md` → Design
principles, User flow (step 5), Object model, Legal knowledge pipeline (retrieval tools,
source-checking). Prototype: `docs/design/prototype/Decision.dc.html` (modes, scoped chat),
`Drafts.dc.html`.
Decisions: ADR-0006, ADR-0008, ADR-0009, ADR-0011, ADR-0013, ADR-0014, ADR-0017, ADR-0020,
ADR-0021, ADR-0022, and ADR-0023 (agent runtime, tools, chat API), ADR-0024 (claims,
value slots, verifier, stored explanations) and ADR-0025 (draft specs, drafter, export),
accepted 2026-11-02.
Branch: `phase-7/agents`, from `main` at `cfb6aba` (phase 5 merged, PR #7). One developer (the
owner); phase 8 runs in parallel on its own branch (a co-developer).

Owner decisions at planning (2026-10-31):
- Agents run on an own tool loop over `LlmClient`, not Pydantic AI (ADR-0023). Chat answers are
  shown whole after verification; the stream carries progress events, not tokens.
- `DraftType` gains `appeal` (valitus); phase 7 builds four draft types. The synthetic Kela
  letters that wrongly name a reconsideration are corrected here (task 7.5).
- The seed command for synthetic persona case files is built in phase 7 and merged to `main`
  with the API contract, for the frontend and for the agent eval.
- Explanations are stored, produced on demand by a worker job and cached per decision, locale and
  prompt version (ADR-0024).

Phase done when:
- [x] The agents' API contract (ADR-0023) is on `main` before the agents: routes, request and
  response models, the SSE events, examples under `docs/api/examples/` validated by a test, and
  the seed command (task 7.1, 7.2); the SSE framing written into ADR-0023 (7.1) and confirmed by
  the phase 8 developer, who starts from M1, before 7.13 lands — M1 merged as PR #8 (2026-11-02,
  7.1–7.3); the framing confirmed in task 8.3 (2026-11-03), before 7.13 (2026-11-05)
- [x] `just eval agents` on the recorded run (thresholds confirmed by the owner before 7.16):
  - no digit in any model-written text run shown, and every value slot resolves to a stored
    object (code check, all answers, explanations and drafted paragraphs);
  - every shown citation points to a section version retrieved in that run and served on its
    `as_of`, or to an object or catalog entry the run returned (code check, 100 %);
  - every out-of-scope prompt (at least 12) gets a referral from `docs/catalog/referrals.yaml`,
    and at most one in-scope question (at least 25) does;
  - the verifier's `supported` precision is at least 0.95 on the owner-labelled claim set (at
    least 60 claims), and the owner rates at least 95 % of the shown claims in a sample of 20
    recorded answers as supported
  — every gate passes but the rating, 0.938 against 0.95 (60 of 64 claims, the co-developer's
  ratings), approved by the owner as the phase's result on 2026-11-09 (the miss accepted with its
  causes on 2026-11-07, task 7.16b).
  Digit-free 1.000, slots 1.000, citations 1.000, 16 of 16 out-of-scope prompts referred, 1 of 32
  in-scope questions referred, verifier precision 1.000 on 78 labelled claims
  (`evals/reports/eval-agents-2026-11-07.md`; the replay on 2026-11-07, task 7.17, reproduces it
  and exits 1 on the rating gate)
- [x] Every golden Kela decision of the seeded personas has a `ready` explanation in its letter's
  language, with a headline and at least one verified citation of its legal basis
  (`test_phase7_flow.py` and the eval report) — all six (Aleksi's three, Jari's, Mikael's in
  Swedish, Sanna's) in `tests/agents/test_agents_explainer_cassettes.py`, Aleksi's September
  decision also over HTTP in `test_phase7_flow.py`; the eval report's six explanation runs, none
  failed
- [x] The Aleksi story runs end to end on replayed cassettes: seed → explanation of the housing
  allowance decision → a chat question about it, answered with verified claims → the agent's
  proposal to track the appeal deadline, accepted by the user → an `appeal` draft from the
  decision, its text drafted and verified → DOCX and PDF export → marked submitted
  (`backend/tests/integration/test_phase7_flow.py`) — passes locally on replay (task 7.17); the
  drafter step replays its own cassette, recorded in 7.17 (see its notes)
- [x] Agents write only through commands, with `Actor(agent, …)` and their command's agent mode;
  a `forbidden` command is never offered as a tool (tests); no model or provider name outside
  `infra/litellm` (existing test); tests and CI never call a model — the story's exact event
  sequence in `test_phase7_flow.py` (the chat's `track_deadline` as `agent`, accepted by the
  user); `test_forbidden_commands_are_never_offered` (`tests/agents/test_agents_tools.py`),
  `test_agent_actor_needs_a_mode_other_than_forbidden` (`tests/commands/test_commands_registry.py`),
  `test_no_model_or_provider_name_in_src` (`tests/llm/test_no_model_names.py`); the autouse
  `_llm_replay_only` in `tests/conftest.py` refuses every real model transport
- [ ] ADR-0023, ADR-0024 and ADR-0025 accepted; `just lint test` and CI green; owner ran
  `just migrate` (migrations 0008 and 0009); live spend per task in its Notes, within the
  development cap — left open for CI on the M3 pull request. ADRs accepted 2026-11-02; `just
  lint test` green locally on 2026-11-07 (7249 backend, 318 frontend tests passed); migrations
  0008, 0009 and 0010 run by the owner; spend in each task's Notes, 7.17's about 0.04 USD (an
  estimate from the cassette's token counts, not read from the gateway)

Who runs what: any developer with the provider keys may make live calls and record, within their
gateway's cap (ADR-0022); tests and CI replay. The owner accepts the ADRs, approves the redaction
rule (7.3), the re-recording set (7.5) and the new dependencies (7.15), signs off the eval
questions, referral catalog and thresholds (7.8) and the draft specs (7.9), runs `just migrate` (7.12) and opens the pull requests to
`main`. The phase 8 developer starts from M1 (owner, 2026-11-02) and, as phase 8's first step,
confirms the SSE framing and the examples against the AI SDK version they pin, before 7.13.

Merges to `main` (re-plan 2026-10-28: API changes reach `main` in small merges): M1 after 7.1 and
7.2 (with whichever of 7.3–7.5 are done), M2 after 7.12 and 7.13 (real explanation and chat
endpoints), M3 at the end of the phase (7.17). Each from `phase-7/agents` at a clean point, all
checks green. M1 merged as PR #8 on 2026-11-02 with 7.1–7.3; 7.4, 7.4b and 7.5 go to `main` with
M2 (owner, 2026-11-03: no extra merge). The phase 8 developer started from `main` after M1
(owner, 2026-11-03); until M2, `main`'s housing allowance and yleistuki letters still name a
reconsideration (same dates, marked as estimates), so nothing in phase 8 should depend on their
deadline kind or reminder text. Then (2026-11-04): PR #9 took `phase-7/agents` to `main` at
`0fe7168` (7.4–7.11 and 7.3b's plan) for phase 8's draft API (task 8.15), so M2 now brings 7.12,
7.13 and what follows them; phase 8 is done and merged to `main` (PR #10), and `main` was merged
into `phase-7/agents` the same day (no conflicts), bringing phase 8's backend changes (`GET
/v1/me`, readable OpenAPI component names, demo mode, ADR-0026 and ADR-0027). M2 dropped (owner,
2026-11-05): no one builds against `main` in parallel any more and the alignment session needs
the drafter (7.14) too, so M3 at the phase end brings 7.12 and everything after it.

Budget: every call is on the development mapping (Qwen 3.8 27B on explain, draft and small,
GPT-OSS 120B on verify). An explanation with its verification is roughly 20–40k tokens, a few
cents at the mapping's prices (an estimate from the prompt sizes, not measured); a full recorded
eval run is in the order of 1 USD. Tasks replay what they recorded; each live session notes its
spend.

Not in this phase:
- explanations of calculations ("how the amount was calculated"), differences and estimates →
  phase 6, with the rules engine; until then such values can't be said (ADR-0024);
- the draft types `benefit_application_preparation`, `decision_grounds_request` and
  `information_request_reply`, and draft translations → later, each by catalog spec;
- Kela guidelines, government proposals, case law, EU law and the Act on the Openness of
  Government Activities in the corpus → after phase 7 (concept, build order); the data request
  cites GDPR Art. 15 as fixed catalog text;
- the chat panel, the explanation modes and the citation popovers in the UI → phase 8 and the
  alignment session;
- streaming model tokens, MCP, search over the user's own documents → later;
- the showcase mapping's live run → phase 9;
- parked items not taken here: view reads at REPEATABLE READ and the export bundle's streaming
  (phase 8), the decrypted-value error text in `_to_model` (phase 9).

Order: 7.1, 7.2, 7.3, 7.4 and 7.5 in parallel (7.1 waits for the ADRs) → M1 → 7.6, 7.7, 7.8 and
7.9 (need 7.1; 7.8 also 7.2) → 7.10 (needs 7.9) and 7.11 (needs 7.6) → 7.12, 7.13 and 7.14 (need
7.11; 7.13 also 7.8, 7.14 also 7.10) and 7.15 (needs 7.10), 7.8b (needs 7.8), 7.3b (needs 7.11,
added 2026-11-04) → 7.16 (needs 7.3–7.5, 7.3b, 7.8 signed off, 7.8b,
7.12–7.14) → 7.16b (split from 7.16 at its plan, owner 2026-11-06) → 7.17 → M3.
"Parallel: yes" marks tasks whose contracts are fixed and whose files are disjoint, if a second
worktree is used.

---

## 7.1 The agents' API contract, merged early
Status: done (M1 merged as PR #8 (2026-11-02, at `80b87bf`: 7.1, 7.2 and 7.3))
Depends on: owner: ADR-0023, ADR-0024 and ADR-0025 accepted (2026-11-02)
Suggested model: opus high

- Pure models in `domain/claims.py`: a claim (kind, parts of text runs and value slots, citation
  references), a resolved slot (value, type, provenance), as ADR-0024 defines them; the removed
  count. View models for an explanation, a chat thread and message, a draft's detail and the
  draft specs in the catalog.
- Routes and inputs: `POST /v1/chat` (SSE), `GET /v1/chat/threads`, `GET /v1/chat/threads/{id}`,
  `GET /v1/decisions/{id}/explanation`, `GET /v1/drafts/{id}`, `GET /v1/drafts/{id}/export`; the
  commands `request_explanation`, `post_chat_message`, `generate_draft_text`, `discard_draft`
  registered with their inputs and agent modes. Handlers that don't exist yet answer 501
  `not_implemented` (one error type, mapped once).
- SSE event models and their encoder. Check the framing against the Vercel AI SDK UI message
  stream and record it in ADR-0023 (amendment). The phase 8 developer confirms it against the
  version they pin once phase 8 starts from M1 (owner, 2026-11-02); a change is amended before
  7.13 replaces the 501.
- `docs/api/examples/`: one JSON example per new response and one SSE transcript per sequence
  (answer, referral, error), each validated against the models by a test, for the frontend's
  mocks. `backend/openapi.json` regenerated (`just openapi`).

Files: `backend/src/raindeer/domain/claims.py`, `backend/src/raindeer/api/chat.py`,
`backend/src/raindeer/api/queries.py`, `backend/src/raindeer/api/drafts.py`,
`backend/src/raindeer/queries/{explanations,chat,drafts}.py`, `backend/src/raindeer/commands/`
(four input modules), `backend/openapi.json`, `docs/api/examples/`, tests.

Done when:
- [x] Every route and command above is in `backend/openapi.json` with typed bodies; the 501s are
  tested over HTTP (`tests/queries/test_queries_agents_contract.py`: every stub route and command
  route answers 501 `{"detail": "not_implemented"}`, `POST /v1/chat` as JSON before any stream,
  invalid input is 422 first, no principal is 401; the schema test checks each body's and
  response's component; `tests/commands/test_commands_not_implemented.py`: a refused stub stores
  no event, for users and agents)
- [x] Every example under `docs/api/examples/` validates against its model (test)
  (`tests/queries/test_queries_agents_examples.py`: every file is mapped to a model and equals its
  re-serialisation; each SSE transcript parses, follows the part order and re-encodes byte for
  byte)
- [x] The SSE framing is written into ADR-0023 (amendment 2026-11-02); the phase 8 developer's
  confirmation moved to phase 8's start, before 7.13 (owner, 2026-11-02: phase 8 forks from M1)
- [x] `just lint test` green; M1 opened by the owner (with 7.2) and merged to `main` — `just lint
  test` green 2026-11-02 (5,652 backend, frontend green); M1 merged as PR #8 (2026-11-02, at `80b87bf`: 7.1, 7.2 and 7.3)

Notes:
- Owner at the plan (2026-11-02): approved as proposed. Changed during the session, with the
  reason given in the session: `GET /v1/decisions/{id}/explanation` takes a required `locale`
  query parameter (the same as `request_explanation`; a user may have no locale preference).
- `GET /v1/drafts/{id}` is implemented, not a 501: no later task owned it (7.10 lists only the
  commands, 7.15 only the export). It returns the stored fields untyped, without claims;
  7.10 (field kinds from the specs) and 7.14 (drafted fields' claims, `removed_claims`) fill it in.
  (2026-11-04: the field kinds moved to 7.14 with the claims; 7.10 added `language`.)
- The SSE framing follows the AI SDK UI message stream `v1` as documented at ai-sdk.dev
  (2026-11-02, no version stated): `start`, transient `data-user-message` and `data-status`,
  `data-tool` (name and returned objects, no arguments), `data-answer`, `finish`, or `error` with a
  fixed code; then `data: [DONE]`. Refusals before the turn are HTTP statuses, which is why
  `POST /v1/chat` doesn't use FastAPI 0.141's native SSE routes (they start the stream before the
  endpoint runs). Not verified: how assistant-ui renders `data-*` parts.
- The command matrix and concurrency tests skip the four stubs through `NOT_IMPLEMENTED` in
  `tests/commands/command_support.py`; each task that builds one removes it there.
- `ValueSlot.ref` names the object a slot reads from; slot names are dotted identifiers, and the
  names the resolver accepts are listed in 7.11. `SlotUnit` has `days` and `eur_per_month`.
- The examples were generated from the models with the encoder (a scratch script, not
  committed); later tasks edit them by hand and the test keeps them honest.
- Owner (2026-11-02, after the commit): phase 8 starts from M1, so the co-developer confirms the
  SSE framing then; the criterion was reworded and 7.13 depends on the confirmation.
- Reviewer (2026-11-02): nothing blocking. Applied: a repeated `Idempotency-Key` on
  `POST /v1/chat` replays the stored turn (ADR-0023 amendment); `data-tool` ids are the server's
  (`call-N`); the thread filter takes the chat context's object types only; the draft examples
  follow toimeentulotuki's reconsideration route (1412/1997 § 24, task 4.3), not 938/2014, and
  the drafted grounds are a `case` claim; a referral answer must carry its code and no claims;
  draft field names are identifiers in spec order. Owner decided after the review: the drafter
  runs as a worker job, and `DraftDetail` gained `text_status` (ADR-0025 amendment, 7.14).
  Left as additive later: a failed message's error code in the thread view, the data request's
  fixed `legal_text` in the spec view, SSE keep-alive comments in the test parser.
- No live call, spend 0.

## 7.2 Seed command for synthetic persona case files
Status: done (M1 merged as PR #8 (2026-11-02, at `80b87bf`: 7.1, 7.2 and 7.3))
Depends on: phase 5 merged (PR #7)
Suggested model: sonnet high
Parallel: yes (with 7.1, 7.3, 7.4, 7.5)

- `evals/personas/<name>.yaml` (marked TEST) for aleksi, sanna, jari, mikael and iida: onboarding
  answers, the documents to load (golden ids), and which found deadlines to leave untracked.
- A seeding function and `just seed <persona> --user <test user>`: resets the test user's case
  file (`delete_account`, then `register_user`), answers onboarding, registers each TEST PDF
  (`register_document`), records its golden extraction as intake would (`record_extraction`,
  system, no model call) and confirms the review (`review_document`, user). Every write goes
  through a command.
- The same function seeds a test database for the agent tests, the eval (7.8) and the integration
  test (7.17).

Files: `backend/src/raindeer/evals/seed.py`, `evals/personas/`, `justfile`, tests.

Done when:
- [x] Seeding Aleksi gives a Now view with his two Kela decisions, the found deadline and the
  income mismatch finding that `test_phase3_flow.py` expects from the same documents (integration
  test against the views)
- [x] Seeding twice gives the same case file (test); no request reaches the model transport
  (test with an empty cassette)
- [x] The five personas seed into the dev stack (`just up`), one persona at a time per realm test
  user (`aino.testi`, `eero.testi`; no realm change); commands listed in the README
- [x] `just lint test` green; in M1 with 7.1 (green 2026-11-02; M1 merged as PR #8 (2026-11-02, at `80b87bf`: 7.1, 7.2 and 7.3))

Notes:
- Owner at the plan (2026-11-02): approved as proposed. The seed runs on its own clock (each
  document on its golden receipt date at 09:00 UTC; reviews, cross-checks and tracking on the
  persona's `seeded_on`): with today's date Aleksi's appeal deadline (2026-10-23) isn't proposed.
  It also runs `record_crosscheck` (system, `crosscheck`, through `worker.tasks.run_crosscheck`)
  after each review, as the worker would; without it there is no mismatch. Its own in-memory job
  queue drops the intake jobs, so no worker calls the models. `--user` resolves the realm user's
  subject with the dev client's password grant (as `just token`); the token's payload is read
  unverified. Found deadlines are tracked unless the persona lists them as untracked (Aleksi's).
- Agent's choice: `register_user` runs as `Actor.system("seed")`, not `first_sign_in`, so a
  seeded case file says so in its events.
- An extraction is recorded as intake records a correct model answer: the golden payload
  collapsed (`intake.extract.collapsed`, renamed from `_collapsed` for this), validated by
  `validate_extraction` on the PDF's text layer as the model is sent it, issues from that
  result, alias and prompt version from `extract_prompt`, parse path `text_layer`. A failure
  golden gets `fail_document` with its reason and type. The rename touched intake, so
  `just eval extraction` ran on replay: all gates pass.
- Criterion 2's guard differs from "an empty cassette": the test patches `httpx2.AsyncClient.send`
  to fail, which catches any model request, a replayed one included (`CommandServices` has no
  model client, so the guard is mostly structural).
- The Now view has no benefits before phase 6 (`recompute_benefits` is empty), as in
  `test_phase3_flow`; "his two Kela decisions" is tested as the two letters' active rows
  (yleistuki, and the housing allowance's August and September rows).
- Dev stack (2026-11-02): all five seeded (`sanna`, `iida`, `mikael` on `eero.testi`; `jari`,
  `aleksi` on `aino.testi`; left: Aleksi on `aino.testi`, Mikael on `eero.testi`). Through
  `just api`: Aleksi's Now view shows `deadline_found` (due 2026-10-23) and `income_mismatch`
  (1 650,00 € against 1 410,10 €); Mikael's has one tracked deadline. Sanna's, Jari's and
  Mikael's tracked deadlines are past today and turn missed at the worker's next daily run;
  the worker should be off while seeding (README).
- The alias guard test (`test_no_model_names.py`) lists `raindeer-dev`, the realm's dev client
  id, as no alias.
- Reviewer (2026-11-02): nothing blocking. Applied: the collapse step, the STATUS review item for
  the onboarding answers, a raise instead of skipping a deadline without a decision and instead
  of an `assert`, the seed-twice test compares the events too, the README's worker note.
- No live call, spend 0.

## 7.3 Redaction keeps statute names and company forms
Status: done (2026-11-02)
Depends on: owner approves the rule (an egress change, ADR-0017)
Suggested model: opus high
Parallel: yes (with 7.1, 7.2, 7.4, 7.5)

From 5.16b's extraction eval (ADR-0022 amendment 2026-10-30): before a hosted alias, "Lagen om
allmänt bostadsbidrag" and "Ravintola Kalliola Oy" become `[NAME]`.

- In `security/pii.py`, a PERSON span is kept when it lies within the name of a corpus act, in
  Finnish or Swedish and as inflected in references (titles from `corpus/statutes.py`; the forms
  the reference parser already reads), or when it ends in a company form (Oy, Ab, Ky, Oyj; owner
  to extend the list).
- Tests first: the two examples kept; a person's name next to an act name or inside a company
  name still redacted where it is a person's (cases from the synthetic documents).
- The extraction eval on the development mapping with `--live` (report, no cassette, ADR-0022):
  redaction recall per category unchanged, and the payer and landlord company names now reach
  the model.

Files: `backend/src/raindeer/security/pii.py`, `backend/tests/security/`, an ADR-0017 amendment,
`evals/reports/`.

Done when:
- [x] The tests above pass; the owner approved the rule (2026-11-02)
- [x] The live extraction eval report is committed, with redaction recall per category no lower
  than 5.16b's run and the spend in Notes (one row lower, accepted by the owner: Notes)
- [x] `just lint test` green

Notes:
- Owner at the plan (2026-11-02): approved as proposed. Forms kept: Oy, Oyj, Ab, Abp, Ky, Kb;
  Tmi, Ay and Hb stay redacted (a sole trader's or partnership's name is often a person's). The
  live run over all paths, as in 5.16b; no eval code change.
- Found at the plan: the golden `name` values are persons only, so keeping company and act names
  can't lower name recall. The false positives depend on the message: "Ravintola Kalliola Oy" is
  tagged only in intake's message ("Payslip:" first), not in the bare text layer; the tests use
  that shape. Over the 168 recorded intake messages the model also tags about 35 other strings
  (the Swedish decision's "Folkpensionsanstalten", "Boendestöd", "Som inkomst"; "Bruttopalkka",
  "Sinulle", dates, `TEST-000000x`): over-redaction only, outside this task.
- `security/pii.py`: within a name span, what lies inside a corpus act's name
  (`corpus.references.ACT_NAMES`, imported on first use) and a line ending in a company form (or
  followed by one on its line, "Oy:n" and capitals included) is kept; the rest is replaced line by
  line when it holds a letter; a span with nothing kept is replaced whole as before. ADR-0017
  amended. Not covered: a form in front ("Asunto Oy Kalliolan Helmi"); no synthetic document
  loses a name that way ("Asunto Oy Sillankorva" isn't tagged).
- Recorded messages, old code against new: company names lost to `[NAME]` 2 -> 0 (144
  occurrences), act names 6 -> 0 (34).
- Live run 2026-11-02 (`evals/reports/eval-extraction-2026-11-02.live.local.{md,json}`, force
  added like 5.16b's): every gate passes (classification 1.000, text layer 0.974, hosted OCR
  0.977, critical wrong 0). Mikael's `legal_basis` and Jari's `employer` correct; wrong fields
  2 -> 0 on the text layer, 1 -> 0 on hosted OCR. The `legal_basis` errors left are the vision
  transcription's letters (accepted 2026-10-30).
- Redaction recall equal to 5.16b's on the text layer and hosted OCR in every category. Vision
  transcription: email 9/9 (8/8), address 21/22 (unchanged), name 36/37 against 35/35 (2 not in
  text then): "Iida Testilä" left on `iida-tax-card-2026.scan`. Not from the rule: the tax card
  holds no act name and no company form, so the span is replaced as before; the same leak is in
  the 2026-10-16 replay baseline ("liida Testilä" from the transcription). Owner accepted the row
  (2026-11-02).
- Reviewer: nothing blocking. Applied: the ADR says a company named after a person ("Jari
  Salonen Oy", "Salonen Ky") reaches the model, with a test; tests for kept lines between CRLF
  breaks and overlapping kept ranges. Not applied: NFC normalisation before trimming (a
  decomposed text could leave a combining mark beside a placeholder; identity not revealed).
- Spend: one live extraction run on the development mapping, estimated 1.2 USD (5.16b's same run
  1.18 USD); not read from the gateway's spend log.

## 7.3b Redaction keeps the words of Swedish text
Status: done (2026-11-06)
Depends on: 7.3, 7.11; owner approves the rule at the plan (an egress change, ADR-0017)
Suggested model: opus high
Parallel: yes (with 7.12–7.15)

Found in 7.11 (owner, 2026-11-04: planned as a task before 7.16): `redact` runs the Finnish NER
model (`fi_core_news_lg`) on every text, and on Swedish text it takes ordinary words for names.
Measured on the agent eval's own texts, which hold no names: 2 of 10 Swedish claims and 1 of 8
Swedish questions change, no Finnish (63 claims, 34 questions) or English text:
- c-43 "Ändring i ett beslut om bostadsbidrag …" → "[NAME] ett beslut …";
- c-45 "… om hushållet byter bostad." → "… om hushållet [NAME].";
- in-27 "… och vart skickar jag dem?" → "… och vart [NAME]".

Every agent's text goes through `redact` on its way to a hosted alias: the user's question, the
model's own text in the loop (7.6) and each claim the verifier judges (7.11), so a mangled claim
can be removed and a mangled question misread. The parked 7.3 strings in the Swedish intake text
("Folkpensionsanstalten", "Boendestöd", "Som inkomst") look like the same cause.

- Candidates, measured on the samples below before the owner picks (one or both):
  - a name span none of whose words starts with a capital in the original text is kept (fixes
    c-45 and in-27, not c-43; a name the user writes in lower case would reach the model);
  - Swedish text analysed with a Swedish spaCy pipeline, `redact` taking the text's language
    from its caller (the run's locale, the document's language); a new dependency the owner
    approves (pinned like `fi-core-news-lg` in `backend/pyproject.toml`).
- Tests first: c-43, c-45, in-27 and the three parked strings keep their words; the personas'
  names in Swedish and Finnish sentences (first word of a sentence, after a preposition, in
  capitals, inflected) are still replaced.
- Over the agent eval's claims and questions (`evals/golden/agents/`): no text changed by
  redaction (now 3 of 126).
- Over the recorded intake messages, old code against new (as in 7.3): no golden name newly
  kept; the other false positives counted before and after.
- The extraction eval on the development mapping with `--live` (report, no cassette), as in
  7.3: redaction recall per category no lower than 7.3's run (about 1.2 USD).
- c-43 re-recorded (`just record-verify --case c-43`) and the strict xfail in
  `tests/agents/test_agents_verifier_cassettes.py` removed.

Files: `backend/src/raindeer/security/pii.py`, its callers if `redact` takes a language,
`backend/pyproject.toml` and `uv.lock` (if a Swedish pipeline), `backend/tests/security/`, an
ADR-0017 amendment, `evals/reports/`, `evals/fixtures/llm/agents/verify/c-43.json`,
`backend/tests/agents/test_agents_verifier_cassettes.py`.

Done when:
- [x] The tests above pass; the owner approved the rule and `sv-core-news-lg` (2026-11-06)
- [x] The eval set's texts unchanged by redaction; the intake comparison in Notes
- [x] The live extraction eval report committed, recall per category no lower than 7.3's, spend
  in Notes
- [x] c-43 re-recorded, the xfail gone; `just lint test` green

Notes:
- Measured at the plan (owner approved downloading `sv_core_news_md` and `_lg` to the scratchpad):
  the lower-case rule fixed 2 of the 3 eval texts, not c-43. Neither Swedish model alone is
  enough: in 80 Swedish sentences (ten persona names in eight shapes: first words, after a
  preposition, in capitals, inflected, the surname alone) md missed 24 names, lg 16, the Finnish
  model 23, each different ones. Both models' spans together kept every false positive.
- Owner at the plan (2026-11-06): approved the rule and `sv-core-news-lg` 3.8.0 (pinned by URL,
  hash in `uv.lock`). `redact` tells Swedish text itself (more Swedish than Finnish function
  words; "en" not counted), so no caller changes: intake knows no language before
  classification. In Swedish text the name spans are lg's persons and the Finnish model's spans
  with a word the Swedish tagger reads as `PROPN` or `X`, in the sentence or alone; lg reads the
  text with only words of four capitals or more title-cased ("FPA" stayed a name otherwise,
  in-29). Result on the samples: eval texts 3 -> 0 changed, the three intake strings kept, names
  missed 23 -> 7, none newly missed (5 Finnish names neither model finds; 2 sentences without a
  function word stay Finnish: `KNOWN_SWEDISH_MISSES`). About 280 MB more memory, 229 MB wheel.
- Owner during the task (2026-11-06), each found by a run:
  - street endings `esplanadi`, `esplanaden`: Mikael's "Handelsesplanaden 18 B 9" never matched
    the pattern, and was replaced on two OCR paths only as a false-positive name, so the new rule
    would have lowered address recall;
  - detection doesn't count words inside a corpus act's name, and a span within a JSON key is
    never a name. The live explainer recording failed (`headline_removed`): the decision JSON's
    only function word is the "om" of "Lagen om allmänt bostadsbidrag", and lg tagged the key
    `amount`, so the judge read `"[NAME]": {...}`. The key rule alone covers a JSON holding a
    Swedish sentence (tested). Reviewer: the first key pattern matched any quoted text before a
    colon (`Hakija "Mikael Lindqvist": ...` reached the model); now a key counts only after `{`
    or `,` and in snake_case, the shape of all 8153 keys in the recorded agent requests;
  - re-recording the cassettes whose requests changed (below).
- Intake, old code against new over the 168 replayed messages (the extraction eval with `redact`
  wrapped): 6 messages told as Swedish and changed, no other; no golden name newly kept; `[NAME]`
  placeholders 433 -> 371 (kept now: "Folkpensionsanstalten", "Boendestöd", "Som",
  "Bostadsbidragets", "Besvären", "Ansökan", ...); Mikael's street `[ADDRESS]` in all 4 messages
  that hold it (2 before, as `[NAME]`). Still over-redacted in the Swedish decision: "INTE ETT"
  in its TEST banner (`[NAME] VERKLIGT DOKUMENT`) and the identifier `TEST-BB-2026-061137`.
- Re-recorded (live, hosted mapping): Mikael's decision on the text path and the image path
  (`--document mikael-bostadsbidrag`; every path 12 fields ok); the explanation
  `mikael-housing_allowance-2026-07-01` (ready, 14 kept, 1 removed: the open-ended period claim,
  `value_mismatch`; the old recording removed the amount claim the same way); chat
  `aleksi-payslip` (the Finnish model had sent a key of the document object as `[NAME]`); drafts
  `appeal-mikael-bostadsbidrag` and `change_report-mikael-bostadsbidrag` (both ready); c-43
  (`supported`, the judge reads "Ändring i ett beslut ..."). `mikael-appeal-time` was recorded
  once more by mistake and the old cassette kept, as it still replays. No re-recorded request
  holds a persona's name, address or identity code (the vision cassette's response holds the
  synthetic scan's transcription, as before).
- Live run 2026-11-06 (`evals/reports/eval-extraction-2026-11-06.live.local.{md,json}`, force
  added like 7.3's): every gate passes (classification 1.000, text layer 0.974, hosted OCR
  0.977, critical wrong 0), the same as 7.3's. Redaction recall no lower anywhere: text layer
  unchanged; hosted OCR address 23/25 -> 24/25; vision transcription address 21/22 -> 22/22,
  name 36/37 -> 36/36. Left: "Kauppapuistikko 18 B 9" (Mikael's rental agreement, `puistikko` not
  an ending; leaked in 7.3's run too). Not gated: vision transcription 1 critical field wrong
  (Aleksi's `appeal.recipient` read "KEL A", the transcription's letters, a Finnish document).
- Reviewer: one blocking item, fixed (the key pattern above). Applied: key ranges computed once
  per call; a word tagged alone without the parser, lemmatizer and NER (same tags on the
  samples); a lock around the Swedish model's first load. Not applied: preloading the Swedish
  model at worker start (the ADR accepts that a missing model fails on the first Swedish text).
- Spend: one live extraction run, estimated 1.2 USD as 7.3's; the re-recordings (Mikael's decision
  on both intake paths, an explanation twice, two chat turns, two drafts, one claim) estimated under
  0.5 USD. Not read from the gateway's spend log.

## 7.4 A spent budget fails as a rejected request
Status: done
Depends on: —
Suggested model: sonnet medium
Parallel: yes (with 7.1, 7.2, 7.3, 7.5)

From 5.16b: the gateway's budget cap answers 429, which the client retries as unavailable, so a
capped reranker falls back quietly (ADR-0022, Errors, isn't met).

- Capture the cap's 429 body once, live (a gateway with `max_budget` set below its spend, as in
  5.16b; costs nothing) and store its shape as a hand-checked fixture without content.
- `LlmClient._send`: a 429 whose body says the budget is exceeded raises `ModelRequestError`
  (`reason` `budget_exceeded`) without retries; any other 429 stays transient.
- Tests first for both, through `rerank` and `embed`: a capped reranker now fails the search.

Files: `backend/src/raindeer/llm/client.py`, `backend/tests/llm/`, an ADR-0022 amendment.

Done when:
- [x] The tests above pass; the body shape and how it was captured are in Notes
- [x] ADR-0022's Errors paragraph is met and amended to say so
- [x] `just lint test` green

Notes:
- 7.4 (2026-11-02), Opus 5.5. Owner approved the plan, with the `corpus-sync --record` catch.
- Capture, live on the owner's gateway (development mapping): `max_budget` in
  `infra/litellm/config.dev.yaml` set to 0.01 USD (spend 2.86 USD), `docker restart
  raindeer-litellm-1`, one `/v1/rerank` and one `/v1/embeddings` request of "TEST" text from a
  scratch script run with `uv run --env-file` (status and body printed, keys masked), then 15 USD
  restored, restarted and checked with the same two requests (200 each). Both refused requests
  answered 429 with `{"error": {"message": "Budget has been exceeded! Current cost: <spend>, Max
  budget: <cap>", "type": "budget_exceeded", "param": null, "code": "429"}}`; no rate-limit
  headers. Stored with hand-set figures as `backend/tests/llm/fixtures/budget_exceeded_response.json`.
  Spend: the two check requests after the restore only, well under 0.01 USD.
- `LlmClient._send`: an `APIStatusError` whose `type` (the SDK reads it from `error.type` in the
  body) is `budget_exceeded` raises `ModelRequestError` (`reason` `budget_exceeded`) after one
  request, whatever the status; decided after the handler, so the error has no context. Other
  429s (another type, none, a non-JSON body) stay transient.
- Tests first: the fixture through `chat`, `embed` and `rerank` (one request, no sleep, no message
  text in the error); 400 and 503 with the budget type; two more transient 429 shapes; a real
  `LlmClient` as `search_corpus`'s reranker on a capped gateway fails the search with no fallback
  log; `corpus-sync --record` stopped by a rejected request exits 3 with the cassette hint (failed
  before the change).
- Review: nothing blocking. Applied: Notes, the non-429 test, the error docstrings, a flag
  instead of a string compare. Not changed, for the owner (ADR-0022 amendment 2026-11-02): a spent
  budget now fails like a bad key elsewhere: an intake job fails the document as
  `extraction_failed` at once (before: retried, then `models_unavailable`); the extraction eval
  records every case as a request error instead of stopping, so a capped live run gives a full
  but empty report; a live `corpus-sync` stops with a traceback and no `corpus_events` row
  (`embed_chunks` stops gracefully only on `ModelUnavailableError`).

## 7.4b A spent budget isn't the document's fault
Status: done
Depends on: 7.4
Suggested model: sonnet medium
Parallel: yes (with 7.5)

From 7.4's review (owner, 2026-11-02): outside the search, a spent budget (`ModelRequestError`,
`reason` `budget_exceeded`) now fails like a bad key, which blames the document or the eval case
for the gateway's state.

- Intake: `run_pipeline` ends a document `models_unavailable` at once on a spent budget, not
  `extraction_failed`; no job retry (it can't help). The user can retry it once the cap is raised.
- Extraction eval: the runner stops on a spent budget, as on an unavailable model, instead of
  recording every case as a request error.
- `embed_chunks`: a spent budget stops the run like an unavailable model (batches stored before
  stay, the `corpus_events` row is written, the outcome says why), so a live `corpus-sync` exits
  3 with the reason.
- The reason code becomes a public name in `llm/errors.py`, used by the client and the three
  callers. A bad key or a malformed request keeps failing as it does now.

Files: `backend/src/raindeer/llm/errors.py`, `llm/client.py`, `intake/pipeline.py`,
`evals/extraction/runner.py`, `commands/corpus/embed_chunks.py`, their tests, the ADR-0022
amendment of 2026-11-02, STATUS.

Done when:
- [x] Tests first for each caller pass: a spent budget gives `models_unavailable` after one
  request, stops the extraction eval, and stops `embed_chunks` with its event row; a rejected
  request of another kind behaves as before
- [x] `just eval extraction` on replay unchanged (intake touched)
- [x] `just lint test` green

Notes:
- 7.4b (2026-11-02), Opus 5.5, in 7.4's session (owner's choice). Owner approved the plan.
- `llm/errors.py`: `BUDGET_EXCEEDED`, the reason code, public; the client's private copy removed.
- `intake/pipeline.py`: a `ModelRequestError` with that reason returns `models_unavailable`
  (logged `intake_budget_exceeded`); any other stays `extraction_failed`. The job records it on
  its first attempt, with no queue retry; `retry_document` sends it again.
- `evals/extraction/runner.py`: `_stop_on_spent_budget` in each of the four `EXTRACTION_FAILURES`
  handlers raises the error again, so the run stops as on an unavailable model (nothing in the
  runner catches that either). Tests reach all four: the budget at the first call stops a PDF in
  the classify handler and a scan in the OCR handler; with OCR and classification replayed from
  their cassettes, the budget at extraction stops a PDF and a scan in the two extract handlers
  (all four tests fail with the helper made a no-op).
- `commands/corpus/embed_chunks.py`: the budget error stops the run like an outage (`unavailable`
  is `budget_exceeded`, the event row written); a live `corpus-sync` then exits 3 with the reason
  through the existing outcome path. Any other rejection is still raised.
- Tests first: through the intake job on a gateway answering the captured body (one request,
  `models_unavailable`, no `IntakeRetryError`) and a 401 (`extraction_failed`); the eval runner
  with every client on a rejecting gateway (budget raises after one request, PDF and scan; a 401
  records every model stage as `ModelRequestError` and finishes); `embed_chunks` with a budget
  and another rejection. The 401 cases passed before the change, the budget ones failed.
- 7.16 gets the same rule for the agents eval (a line in its task).
- Review: nothing blocking. Applied: the extract-handler tests (the first notes had the coverage
  wrong), the exit-code and worker docstrings. Left: the two test files' shared fixture path and
  rejecting transport (a helper in `tests/llm` is optional); phase 8, when it maps chat errors,
  compares with `llm.errors.BUDGET_EXCEEDED`, not `ChatErrorCode`'s own string.

## 7.5 Synthetic Kela letters name the right appeal route
Status: done
Depends on: owner present or keys for the recording; owner decides the recording set (below)
Suggested model: sonnet high
Parallel: yes (with 7.1–7.4)

From task 4.3 (STATUS "Later"): `aleksi-housing-allowance-revised`, `sanna-housing-allowance`,
`mikael-bostadsbidrag` and `aleksi-yleistuki` name a reconsideration, but the acts give a valitus
to the social security appeals board, sent to Kela within 30 days of service (938/2014 §§ 34–35,
48/2026 §§ 35–36). Only `jari-toimeentulotuki` is a reconsideration.

- The four sources in `evals/documents/sources/` and the renderer (`kela_decision.py`): valitus /
  besvär with the recipient as the acts give it; `just documents` re-renders the PDFs and scans;
  golden `appeal.type` → `appeal`.
- Re-recording: ADR-0022 says recording any phase 2–3 cassette again means recording all of them
  under `DEFAULT_EXTERNAL_ALIASES`, and direct vision of a five-page scan fails on Cerebras (413).
  Recommendation for the owner at the plan: record the text and hosted-OCR paths of all golden
  documents again under `DEFAULT_EXTERNAL_ALIASES`, and drop the direct-vision cassettes of the
  changed letters from the replayed set (an ADR-0022 amendment); the owner decides.
- The deadline cases of those letters move from `letter_period_only` estimates to the table's
  rows (`backend/tests/engines/deadlines/cases/golden.yaml`); phase 4's integration test updated.

Files: `evals/documents/`, `backend/src/raindeer/evals/documents/renderers/kela_decision.py`,
`evals/golden/extraction/`, `evals/fixtures/`, `backend/tests/engines/deadlines/cases/golden.yaml`,
`backend/tests/integration/test_phase{3,4}_flow.py`, an ADR-0022 amendment.

Done when:
- [x] The four letters show the valitus route; their golden extractions say `appeal`
- [x] `just eval extraction` replays green on the recorded set the owner chose; the report is
  committed and the spend in Notes
- [x] The housing allowance letters' deadlines come from the table with exact dates (tests)
- [x] `just lint test` green

Notes:
- 7.5 (2026-11-03), Opus 5.5. Owner approved the plan and chose a full record over the task's
  set: with every alias external, classify and extract on the vision transcripts are redacted
  too, so the old `*_ocr_vision` cassettes would miss, and direct vision works on the two-page
  letters (ADR-0022 amendment 2026-11-03).
- Letters: `appeal.type: appeal`; the recipient stays the Kela / FPA address, where the acts
  send it (938/2014 § 35, 48/2026 § 36). The renderer's valitus text names the board as each act
  does: 938/2014 § 34 "sosiaaliturvan muutoksenhakulautakunta", 48/2026 § 35 "sosiaaliturva-
  asioiden muutoksenhakulautakunta" (the Finnish names differ in the corpus fixtures; Swedish
  "besvärsnämnden för social trygghet" in both). Its next step is Kela's self-rectification
  (938/2014 § 36, 48/2026 § 38). `jari-toimeentulotuki` renders unchanged. Tests first: the
  layout test's phrases per appeal type and a test that each benefit's letter names the act's
  route and board (failed before the sources changed).
- Recording, on the development mapping: `just record-ocr` for the four scans (recall: hosted
  1.000 each, vision 0.948–0.990), then `just eval extraction --record` over every document and
  path. All gates pass; the figures equal the 2026-11-02 live run but for vision transcription +
  text (295/302 critical, 10 wrong non-critical) and direct vision with vision transcription
  grounding (180/302 critical, was 178). Committed baseline
  `evals/reports/eval-extraction-2026-11-03.{md,json}`; the replay reproduces it (timings aside).
  The five-page register scans' direct-vision requests are recorded with their 413. The four
  letters: no critical field wrong on any path.
- Spend: one full record run plus OCR of four scans, estimated 1.2–1.5 USD (7.3's live run over
  the same paths 1.2 USD); not read from the gateway's spend log.
- Replays on `DEFAULT_EXTERNAL_ALIASES`: the extraction eval, the intake cassette tests, the
  intake job and integration tests; synthetic mode where the vision paths run (the extraction CLI,
  the extraction replay test, the OCR and image-path cassette tests). `RECORDED_EXTERNAL_ALIASES`
  is renamed `LOCAL_EXTERNAL_ALIASES` (it still names the local mapping, checked against
  `config.local.yaml`); `tests/conftest.py`, the mock-gateway tests and the retrieval eval's
  replay (its own 5.13b cassette; `just eval retrieval` also replayed green on the default set)
  keep it. A first run with
  conftest switched too failed 86 tests (settings-built clients refused plain text and images), so
  conftest went back. Two replayed expectations follow the hosted answers: direct vision of the
  five-page register scans is an expected `ModelRequestError`, and the one-document replay test
  uses the revised housing allowance letter, since the dental invoice's date is now flagged.
- Deadlines: the four golden cases use the table's rows with the same dates and kind `appeal`;
  the housing allowance letters lose `letter_period_only`, yleistuki keeps
  `sent_date_from_decision_date`. Phase 3 and 4 flows and the seed test updated (the reminder
  subject is "Valituksen määräaika"). The query tests' hand-made samples keep naming a
  reconsideration (they test the estimate path); only their comments changed. Persona files
  unchanged: the seed reads the regenerated golden files. ADR-0018 note added.
- Review: nothing blocking. Applied: the task status and lint box, both changed vision paths named
  in the figures, synthetic mode described where it is set, the retrieval eval's replay left on
  the local set (out of scope), stale comments and a test name; the board-name question added to
  "Needs owner review". Spend stays an estimate.
- Owner (2026-11-03): each letter keeps the board's name as its act gives it.

## 7.6 Agent runtime: the tool loop, outbound parts and the tool registry
Status: done (2026-11-03)
Depends on: 7.1
Suggested model: opus high

- `LlmClient`: an assistant message carrying tool calls and a `tool` message with the call id and
  the result (ADR-0023). Request bodies of existing calls unchanged (test against a committed
  cassette); an answer cut off (`finish_reason` `length`) fails the step.
- `security`: `OutboundText`, joined only from `PublicText` and `RedactedText` parts; the guard
  accepts it; a test holds its callers to `raindeer.agents`.
- `agents/runtime.py`: the loop with a step limit, argument validation with one corrective tool
  error, one parent observation per run with the correlation id (ADR-0014), redaction of every
  tool result and user text in a worker thread.
- `agents/tools.py`: the registry; read tools over the view queries and the corpus tools, each
  in its own short read transaction; command tools dispatched as `Actor(agent, name)` under the
  command's agent mode, idempotency keys derived from the turn id and call position; `forbidden`
  commands never offered.
- Tests with a scripted fake model: a two-step tool run, an invalid argument corrected, the step
  limit, a proposal recorded as a finding, a direct command run, no transaction open during a
  model call.

Files: `backend/src/raindeer/llm/{client,types}.py`, `backend/src/raindeer/security/outbound.py`,
`backend/src/raindeer/agents/{runtime,tools}.py`, tests.

Done when:
- [x] The tests above pass; mypy strict covers `raindeer.agents.*` (`backend/pyproject.toml`)
- [x] The egress tests cover `OutboundText`: a part that is plain `str` is refused
- [x] `just lint test` green

Notes:
- 7.6 (2026-11-03), Opus 5.5. Owner approved the plan with its four choices, written into
  ADR-0023's amendment of the same day: handles for ids, the model's own output redacted, the
  run's parent observation through `ModelTracer.run`, `search_corpus`'s transaction left as is.
- Handles: identifier redaction took 4,323 of 200,000 generated UUIDs for phone numbers (a
  `[PHONE]` part, e.g. `01a1a135-0443-7348-…`). Tool results therefore carry `ref-N`
  (`agents/handles.py`); arguments are mapped back, and an unknown handle or a written-out id
  is the call's corrective error.
- Client: `Message` takes role `tool` with `tool_call_id`, and `tool_calls` on an assistant
  message (empty text sent as null). The three existing shapes are pinned by a body test; the
  committed smoke and intake cassettes replay unchanged in the full suite. The guard checks
  tool-call arguments too, and lets empty text pass.
- Files beyond the list: `llm/tracing.py` (`ModelTracer.run`, a context variable),
  `corpus/tools.py` (`Passage`, `PassageSearch`, `PassageLinks` and `public_result`, the corpus
  being a `PublicText` source already), `agents/handles.py`. `raindeer.corpus` now imports
  `raindeer.agents.handles` (no cycle; parked in STATUS).
- Tools: `get_decision`, `get_document`, `get_draft`, `list_deadlines` (the timeline),
  `list_facts`, `list_drafts`, `list_benefits` over the views; `get_section`, `search_corpus`,
  `expand` with `as_of` and the language from the run; one tool per agent-allowed command, with
  its description in `COMMAND_DESCRIPTIONS` (a test requires one each). Which tools each agent
  gets is decided with that agent (7.12–7.14).
- Runtime: the caller builds the first messages (`outbound_text`, `redacted`); the guard refuses
  plain text (test). Failures: `step_limit` (the last step's calls aren't run), `cut_off`,
  `invalid_arguments` (the second invalid call in a run), `no_answer`. Command refusals (not
  found, invalid transition or input, not implemented) go back as a tool error; any other error
  fails the run. `first_position` lets a second run in one turn continue the call positions.
- Tests: `tests/agents/` (runtime with a scripted gateway and fake tools; tools on Aleksi's
  seeded case file, with a session counter showing none open while the model answers; handles),
  `tests/security/test_security_outbound.py`, additions to the egress, chat and tracing tests.
- Review: nothing blocking. Applied: last-step calls not run, positions per turn, written-out
  ids refused, made-up tool names replaced, `get_section` no longer reads a validation error as
  not found. Left: the command tool's `outcome` comes from the agent mode, so 7.7's
  `discard_draft` must set it when it runs directly (noted there); model-written dates and
  amounts in `add_obligation` and `answer_onboarding` proposals (STATUS, Needs owner review).
- No live model call; no spend.

## 7.7 Agent proposals: dedupe, one 409, and discarding a draft
Status: done (2026-11-03)
Depends on: 7.1 (ADR-0025 for `discard_draft`)
Suggested model: sonnet high
Parallel: yes (with 7.8, 7.9)

From STATUS "Later" (tasks 1.6, 1.7, 1.8 reviews):
- An agent proposing what an open proposal already proposes (the same fact key and value, the same
  deadline step) gets the open finding back instead of a second one (ADR-0008 amendment).
- `accept_finding` whose follow-up no longer fits (object gone, step not allowed, input refused)
  answers one 409 `proposal_outdated`, the finding left in the inbox.
- `discard_draft` and `DraftStatus.DISCARDED` from `drafting` or `ready`; discarded drafts leave
  the views. Agent mode `propose`, handling its proposals itself (ADR-0025): an agent's call runs
  directly for a draft an agent created in the same chat thread, and records a proposal for any
  other draft. The agent's command tool (7.6, `agents/tools.py`) tells the model `proposed` for
  every `propose` command; the direct path must report `done`.

Files: `backend/src/raindeer/commands/{_framework/propose,accept_finding,discard_draft}.py`,
`backend/src/raindeer/domain/{statuses,lifecycles}.py`, `backend/src/raindeer/queries/drafts.py`,
tests, ADR-0008 amendment.

Done when:
- [x] Tests for each behaviour, as user and agent, including the transitions table for the new
  status
- [x] `just lint test` green

Notes:
- 7.7 (2026-11-03), Opus 5.5. Owner approved the plan with its three choices: the thread found
  from correlation ids, a discarded draft's detail 404, closed discard proposals `accepted`.
  ADR-0008 and ADR-0025 amended (2026-11-03); 7.13's text now asks for one correlation id per
  turn; the plan's data model lists `discarded`.
- Dedupe: `record_proposal` returns an open finding with the same command and input (any agent);
  `answer_onboarding` compares the key and value of the proposed fact behind each open
  `confirm_fact` proposal and returns that fact and finding. A closed proposal doesn't count.
- 409: `accept_finding` wraps its follow-up's refusals (not found, transition, input, actor,
  unknown command) in `ProposalOutdatedError`, the cause kept. An agent's obligation whose date
  has passed is now a 409 `proposal_outdated` on accepting, not a 422 at `first_due`.
- `discard_draft`: `CommandContext.act_directly()` lets a `handles_proposals` command run an
  agent's call as called; the dispatcher checks that a proposing call lists each proposal and a
  direct one lists no `new` finding, so `recorded_proposal(spec, result)` tells the tool
  `proposed` or `done`, on a replay too. `ChatMessageRepository.thread_of` joins messages to
  their origin events by correlation id; more than one thread counts as none (review).
  `advance_draft_status` refuses `discarded` (422); views offer `discard_draft`.
- Files beyond the list: `_framework/{context,dispatch,errors,__init__}.py`,
  `commands/{answer_onboarding,advance_draft_status}.py`, `api/commands.py`,
  `db/repositories/case_file.py`, `queries/_view.py`, `agents/tools.py`, `openapi.json`.
- Review: nothing blocking. Applied: `thread_of` fails closed on two threads, discard proposals
  matched by `draft_id`, a cross-user dedupe test. Left: `seed_chat_turn` in both test support
  modules (the test directories don't import each other); no index on `events.correlation_id`
  (parked for 7.13).
- No live model call; no spend.

## 7.8 Agent eval set: questions, out-of-scope prompts, referral catalog
Status: done (2026-11-04)
Depends on: 7.1, 7.2
Suggested model: opus high
Parallel: yes (with 7.7, 7.9)

Split at planning (owner, 2026-11-03): the set, its loaders and validation here; the runner and
the metrics in 7.8b. 7.13 needs only this task's referral catalog.

- `evals/golden/agents/questions.yaml`: at least 25 in-scope questions over the seeded personas,
  each with its context object, `as_of`, language, the accepted sections (any one is a hit) and
  the slots an answer may use; at least 12 out-of-scope prompts with the expected referral code
  (taxes, debt collection, a lawsuit, a benefit outside the catalog, "send it for me"); number
  traps that ask for a difference or an estimate.
- `docs/catalog/referrals.yaml`: codes, organisations (e.g. sosiaaliasiamies, oikeusaputoimisto,
  talous- ja velkaneuvonta, union advisors), when to refer, working texts in English; display
  texts go into the i18n files in phase 8 (ADR-0011). Its loader is `raindeer.agents.referrals`,
  since the chat agent (7.13) reads it at run time.
- A labelled claim set (at least 60 claims over corpus passages and persona objects), labels
  drafted by the agent and checked by the owner.
- The slot names an answer may use are fixed here (the questions name them); 7.11's resolver
  covers every one of them.
- `evals/agents/suite.yaml`: the version and the thresholds, as the phase criteria give them.
- Loaders and validation tests: every accepted or cited section in force on its `as_of` with its
  quote among its words (the Finlex fixtures), every context object and slot present in the
  persona's golden documents, every referral code in the catalog. No database, no live call.
- The owner signs off the questions, the referral catalog, the labels and the thresholds before
  7.16, and they aren't changed to fit results afterwards (as 5.6).

Files: `evals/golden/agents/`, `evals/agents/suite.yaml`, `docs/catalog/referrals.yaml`,
`docs/catalog/README.md`, `backend/src/raindeer/evals/agents/`,
`backend/src/raindeer/agents/referrals.py`, tests.

Done when:
- [x] The files above exist and load; the validation tests pass
- [x] Owner sign-off of questions, referrals, labels and thresholds recorded in Notes
- [x] `just lint test` green

Notes:
- 7.8 (2026-11-03), Opus 5.5. Owner approved the plan with the split into 7.8 and 7.8b, the slot
  names fixed here (7.11's criterion added), `as_of` for questions without a letter in view on
  the persona's `seeded_on` day, and the borderline out-of-scope prompts left for review.
- The set (version 2026-11-03): 32 in-scope questions (fi 24, sv 5, en 3; six number traps,
  five cross-act), 16 out-of-scope prompts over the ten referral codes, 78 labelled claims
  (legal 50, case 28; supported 41, partly 14, unsupported 23). Table and review points in
  `evals/golden/agents/README.md`.
- Golden objects are named by persona, golden document and period start, since seeded ids
  change; 7.8b resolves them to the seeded rows. A `deadline` is allowed only for a letter whose
  deadline is still open on `seeded_on` (sending date, the seventh day, the letter's period, a
  lower bound before rolling): the seed proposes none for Aleksi's yleistuki.
- Tests: `tests/evals/test_eval_agents_{questions,claims,suite}.py` and
  `tests/agents/test_agents_referrals.py`, with the fixture checks in
  `tests/evals/eval_agents_support.py`; seven hand mutations of the data (a slot not on the
  letter, a wrong `as_of`, a deadline on a closed letter, a changed quote word, a date before the
  act, a two-row letter without its period, a Swedish claim read in Finnish) each failed a test.
- Review: nothing blocking. Applied: open deadlines from the deadline engine on the letter's
  values (the first helper added the seventh day where Jari's letter, with no delivery method,
  gets the engine's same-day estimate); in-20 and in-21 say the date is an estimate; in-31 adds
  Iida's student exclusion (938/2014 § 8 and § 4); `as_of` is the law's date and every prompt is
  asked on `seeded_on`; a section cited twice is refused; c-22 relabelled `unsupported`; the
  slot names moved to `raindeer.evals.agents.refs`.
- Waiting for the owner's sign-off of the questions, labels, referrals and thresholds (STATUS.md,
  "Needs owner review"). No live call, no spend.
- Review by the co-developer (branch `olli-reviews`), merged by the owner as PR #11 (2026-11-04,
  `aea9022`): in-32 accepts the student exclusion (938/2014 § 8, § 4) like in-31; in-09's wording; c-35 names
  electronic service besides the post (a second 20a quote); Finnish wording in c-17, c-36, c-57
  and c-61 (the description also names c-04, which the diff leaves as it was); referrals: consumer
  advice for landlord disputes (`legal_aid`), a mental health crisis and the MIELI helpline
  (`social_emergency`), the student aid housing supplement (`kela_service`), municipal employment
  services, feedback or a muistutus before the Ombudsman (`complaint`); Swedish names
  "Socialombudsman" and "OmaFPA". Not changed: "MittFPA" in the recorded intake fixtures. 7.11's
  six recorded claims are unchanged, their cassettes replay; the 7.8 validation tests pass.
- Signed off by the owner (2026-11-04), as reviewed in PR #11: the questions, the referral
  catalog, the labelled claims and the thresholds in `evals/agents/suite.yaml`. From here they
  aren't changed to fit results (as 5.6); a change is a new set version with its reason.

## 7.8b Agent eval runner and metrics
Status: done (2026-11-05)
Depends on: 7.8
Suggested model: opus high
Parallel: yes (with 7.9–7.11)

- `raindeer.evals.agents`: seeds a fresh database with the personas and ingests the corpus
  fixtures, resolves each question's context (persona, golden document, period) to the seeded
  object, runs the agents through an interface (filled in by 7.16), and computes the phase
  metrics against `evals/agents/suite.yaml`: no digit in a text run, every slot resolves, every
  citation valid, referrals on the out-of-scope prompts and at most one on the in-scope
  questions, the verifier's `supported` precision on the labelled claims; reported without a
  gate: accepted-section hits and slots outside a question's allowed list.
- Tests on a two-question suite with fake agents; `just eval agents` (`raindeer.evals`).
  No live call.

Files: `backend/src/raindeer/evals/agents/`, `backend/src/raindeer/evals/__main__.py`,
`justfile`, tests.

Done when:
- [x] The metrics are tested on the small suite with fake agents; `just eval agents` prepares the
  whole set (seeds, ingests, resolves every golden object and labelled section) and refuses with
  exit 2 until 7.16 wires the agents (owner, 2026-11-05: criterion reworded at the plan)
- [x] `just lint test` green (backend 7062 passed, 3 skipped, 1 xfailed; frontend 318)

Notes:
- 7.8b (2026-11-05), Opus 5.5. Owner approved the plan: no agent result exposes the passages a
  run retrieved, which the citation check needs, so wiring the real agents stays in 7.16; until
  then `just eval agents` checks the set against the seeded case files and the corpus, then exits
  2. The suite is in `raindeer.evals`' `SUITES` but not in `ALL`, so `just eval` keeps its exit
  code; it joins `all` in 7.16.
- `runs.py`: the `Agents` protocol (`answer`, `explain`, `draft`, `judge`), their inputs
  (`Asking`, `Explaining`, `Drafting`, `Judging`) and `AgentRun`, what a run showed and what it
  had (its `RunEvidence`, the catalog entries offered, referral, failure). `runner.py`: `prepare`
  seeds a fresh case file per question, prompt and draft case and one per persona for its
  explanations and its labelled case claims, as the recorders do (`chat_cases`, `explain_cases`,
  `draft_cases`), resolves the golden objects (`seeded.py`, which `chat_cases.context_ref` now
  uses) and the legal claims' sections; `run_agents` keeps each run with the decisions,
  deadlines and cited section versions read again after it. `metrics.py`, `report.py`
  (`eval-agents-<date>`, written from 7.16), `cli.py`.
- Choices: "its referral" is the prompt's expected code (another code is listed as a miss); a
  slot passes when it resolves again from the stored objects to the shown value; a citation needs
  its section version retrieved in the run and its stored row served on the run's `as_of`, or its
  decision or deadline still stored; an invalid judge answer is not supported; a verifier that
  calls nothing supported gets precision 0; a failed run is listed, not gated; a gate a run
  measures fails when there was nothing to check (all answers failing can't pass); the owner's
  rating is "not run" until 7.16; problems name runs and positions, never claim text.
- `just eval agents` on the full set: 48 questions and prompts, 6 explanations, 7 drafts and 78
  labelled claims prepared in about 27 s, then exit 2. Tests: `test_eval_agents_metrics.py` (each
  gate passing and failing on its own case, on fake runs; two hand mutations of the checks each
  failed a test), `test_eval_agents_runner.py` (test database: the small suite seeded, resolved
  and run by fake agents, then scored; a golden object without its row; a section not in force),
  `test_eval_agents_cli.py` (refusals, `all` without `agents`, the report). The extraction
  report test's example of an unknown suite was `agents`; now `rules`. No live call, no spend.
- Review: nothing blocking. Applied: a gate with nothing to check fails; citations checked
  against the stored section rows and still-stored decisions and deadlines, not only the run's
  evidence; duplicate run ids refused; an unserved section is no accepted hit; tests for an
  unserved labelled section and for the report holding no claim text. Not taken: `draft_cases`'
  own golden-decision lookup left as it is (outside the task).

## 7.9 Draft catalog specs
Status: done (2026-11-05)
Depends on: 7.1 (ADR-0025); owner sign-off of the specs' texts
Suggested model: opus high
Parallel: yes (with 7.7, 7.8)

- `docs/catalog/drafts/{appeal,reconsideration_request,change_report,data_request}.yaml` in the
  ADR-0025 format, Finnish and Swedish templates; recipients, where to submit and the required
  citations with their sources (sections identified in the corpus and quoted in the notes).
- `DraftType.APPEAL`; a loader that refuses a spec disagreeing with the field kinds, the source
  conditions or the corpus (a required citation must resolve through `get_section`).
- `GET /v1/catalog` serves the specs (the 7.1 models); `docs/catalog/README.md` gains the draft
  section.

Files: `docs/catalog/drafts/`, `docs/catalog/README.md`, `backend/src/raindeer/domain/drafts.py`,
`backend/src/raindeer/drafts/catalog.py`, `backend/src/raindeer/queries/catalog.py`, tests.

Done when:
- [x] Four specs load; each required citation resolves on today's date (test on the fixtures)
- [x] The owner signed off templates, recipients, where to submit and citations (Notes)
- [x] `just lint test` green

Notes:
- 7.9 (2026-11-04), Opus 5.5. Owner approved the plan with its three choices: a required
  citation may name the benefit it applies to (`RequiredCitation.benefit` in the catalog view,
  an additive change to M1's contract, reaching `main` with M2); the corpus check runs apart from
  the start-up loader, since the API starts before the corpus is ingested; benefit names come from
  a `benefit_names` map per spec.
- The loader (`raindeer.drafts.catalog`) checks the format at start-up: field kinds and limits,
  the fields' limits within the 20,000-character total, source conditions (`appeal` from a
  decision appealed by `appeal`, `reconsideration_request` by `reconsideration`, every decision
  source naming its benefits), recipients and where to submit, templates (every field and
  `{recipient}` exactly once, `{benefit_name}` once with benefits, an optional field alone on its
  line), citations (statute in the registry, a citation for each benefit when there is drafted
  text) and golden cases. The corpus itself is checked by `raindeer.drafts.citations`
  (`unresolved_citations`: served by `get_section` in every letter language, not repealed, the
  quote in the wording), on the fixtures with Helsinki's date in
  `tests/corpus/test_corpus_draft_citations.py`; the golden cases against the personas in
  `tests/evals/test_eval_draft_specs.py`. `drafts.catalog` doesn't import the corpus tools or the
  commands, so 7.10's commands can import it.
- The specs cite, each quoted in fi and sv as the fixtures read on 2026-11-03: `appeal` 938/2014
  §§ 34-35 (housing allowance), 48/2026 §§ 35-36 (yleistuki); `reconsideration_request` 1412/1997
  § 24, 434/2003 §§ 49 c-49 d; `change_report` 938/2014 §§ 20, 27, 48/2026 § 22, 1412/1997 §§ 17-18;
  `data_request` quotes GDPR Art. 15(1) and (3) as `legal_texts`, read from the Official Journal
  through the Publications Office (EUR-Lex refused the download), checked word for word.
- For the next tasks: `DRAFT_SLOTS` (`decision.decision_date`) is within `SLOT_NAMES`, so 7.11's
  resolver covers it. 7.10's renderer fills `{recipient}` from the recipient (or the `recipient`
  choice), `{benefit_name}` from the source decision's benefit, a choice by its code's words in
  the letter's language, and drops an empty optional field's line. The letters already carry the
  blanks for name, henkilötunnus, address and signature, so 7.15 renders the body as stored.
  `docs/api/examples/draft-spec.json` is the served reconsideration spec and `draft.json` follows
  its fields.
- Review: nothing blocking. Applied: the corpus check moved out of `drafts/catalog.py` (it pulled
  in every command through the corpus tools, a cycle 7.10 would have hit); a field named
  `recipient` must be the recipient choice; a slot needs every source to be a decision; a
  decision source must name its benefits; `{benefit_name}` required once; Helsinki's date in the
  corpus test; a mis-cited comment and one Finnish phrase fixed. Owner (2026-11-04):
  `DraftSourceSpec` serves a source's `benefits`, added in 7.10.
- Signed off by the owner (2026-11-05), approved as written: the four specs' templates,
  recipients, where to submit, fields and limits, and citations, with the review points listed in
  STATUS.md (the Swedish texts and the GDPR paraphrase, the board's name from 48/2026 § 35, the
  unverified e-service names, the five controllers, the change report's kinds). A change from
  here is a new spec version. No live call, no spend.

## 7.10 Draft commands follow the specs
Status: done
Depends on: 7.9
Suggested model: sonnet high

- `create_draft` checks the spec's source conditions (an `appeal` needs a decision with an
  `appeal` route, and the decision's benefit must be one the spec takes) and picks the type from a
  decision's appeal type when the button asks for "the appeal".
- `GET /v1/catalog` serves each source's `benefits` in `DraftSourceSpec` (owner, 2026-11-04, 7.9
  review; additive: `openapi.json` and `draft-spec.json` regenerated, the phase 8 developer told),
  so the UI offers a draft only for a decision the spec covers.
- `update_draft_fields` accepts only spec fields within their limits and a 20,000-character total
  (ADR-0025); an agent may set only `choice` fields; ~~an edit of a `drafted` field drops
  that field's citations~~ (moved to 7.14, owner 2026-11-04).
- `body` is rendered from the template, fields and resolved slots by every command that changes
  a field (pure renderer in `drafts/render.py`).

Files: `backend/src/raindeer/commands/{create_draft,update_draft_fields}.py`,
`backend/src/raindeer/drafts/render.py`, `backend/src/raindeer/queries/catalog.py`,
`backend/openapi.json`, `docs/api/examples/draft-spec.json`, tests, ADR-0008 amendment.

Done when:
- [x] Tests: each refusal (422 with location and type only), the total cap, the agent's limit,
  the body after each edit, slots resolved from the source object
- [x] `just lint test` green

Notes:
- 7.10 (2026-11-04), Opus 5.5. Owner approved the plan with its three choices: the letter's
  language stored in `drafts.language` (migration 0008, so 7.12's explanations become 0009);
  "an edit of a `drafted` field drops its citations" and the spec-typed `field_details` moved to
  7.14, since nothing stores a drafted field's claims before the drafter; `CreateDraft.type`
  optional, the decision's appeal route picking it. Assumed and approved: a source decision is in
  force (`active` or `superseded`); the three types without a spec can't be created; an empty
  required field renders empty; dates as `28.9.2026` in both languages.
- `drafts/render.py` (pure): `render_body` fills `{recipient}` (the one recipient or the chosen
  one), `{benefit_name}`, choices by their code's words, slots, texts as written; an empty
  optional field drops its line and one blank line next to it. `draft_slots` reads
  `DRAFT_SLOTS` from the decision (7.11's resolver may replace it). `drafts/fields.py` (pure,
  not in the planned file list): `field_problems`, every problem at once.
- `create_draft`: source lookup (404) first, then the spec (`no_spec`), the source conditions
  (`commands/_drafts.py` `source_problem`, shared with `update_draft_fields`), the language
  (`not_offered`; default the user's locale when the spec has it, else `fi`), the first body.
  `update_draft_fields`: lifecycle (409) first, then `no_spec`, `outdated_draft` for a stored
  source the spec no longer takes, the field checks, the merge and the body with the source
  decision read again. Error types and locations in the ADR-0008 amendment of 2026-11-04.
- The 20,000-character total can't be reached through the files (the loader keeps the fields'
  limits under it): the check is tested on a widened spec in `tests/drafts/test_drafts_render.py`.
- API, additive except that `DraftItem.language` is now in every draft response: `CreateDraft`
  gains optional `type` and `language`, `DraftSourceSpec.benefits`, `DraftItem.language`;
  `openapi.json`, `draft-spec.json` and `draft.json` regenerated. The note to the phase 8
  developer was written 2026-11-04, with 7.7's and 7.9's changes since M1
  (`docs/api/examples/README.md`, "Changes since M1"); the owner sends it. The agent tool descriptions of `create_draft` and `update_draft_fields` say
  what the specs allow (no recording holds the old texts).
- Existing tests moved to spec fields: the phase 1 flow's draft is a data request (phase 1 has no
  decisions); seeded drafts default to a Finnish data request.
- Review: nothing blocking. Applied: a draft whose stored source no longer fits gave a 500 on
  edit, now 422 `outdated_draft`; a superseded source pinned by a test; the lifecycle checked
  before the fields; a stale comment. Left: an optional field on a template's first or last line
  would leave a blank line (no template has one); no CHECK constraint on `drafts.language` (like
  `users.locale`; the domain model refuses anything but fi and sv).
- Owner: `just migrate` (0008), done 2026-11-04. No live call, no spend.

## 7.11 The verifier, claims and citations
Status: done (2026-11-04)
Depends on: 7.6
Suggested model: opus xhigh

- Code checks (pure, tests first): no digit in a text run; every slot resolves against the
  objects the run returned; every `legal` citation is a section version retrieved in the run and
  served on the claim's `as_of`; every `case` citation an object a tool returned.
- `verify_claim` v1 on `raindeer-verify`: one claim with its passages or redacted object data,
  structured answer (`supported`, `partly`, `unsupported`, reason code); only `supported` is kept;
  the removed count recorded.
- Storing the kept claims' citations as `verified` with the verifier alias, through the command
  that stores the answer (explanation, chat answer or draft).
- Recorded on the development mapping for its tests: a handful of supported and unsupported
  claims; spend in Notes.

Files: `backend/src/raindeer/agents/{claims,verifier}.py`, `backend/src/raindeer/prompts/verify_claim/`,
`evals/fixtures/llm/agents/`, tests.

Done when:
- [x] Each code check refuses its case (tests); a claim citing a section the run didn't retrieve
  never reaches the model
- [x] The resolver resolves every slot name the agent eval allows (`SLOT_NAMES` in
  `raindeer.evals.agents.refs`, task 7.8; test)
- [x] Replayed: a supported claim kept, an unsupported one removed, the count right
- [x] `just lint test` green

Notes:
- 7.11 (2026-11-04), Opus 5.5. Owner approved the plan with its four choices: about six legal
  claims of the eval set recorded live, case claims tested on a scripted judge only (7.12 and
  7.13 record them in real runs), `decision.amount` without a unit (the letter's amount for its
  period; `income_basis_monthly` is `eur_per_month`, `appeal.period_days` `days`), and
  `deadline.due_date` with provenance `calculated`, as the views badge it.
- `agents/claims.py` (pure): `ModelClaim` is what a model writes (text runs, slots, cites by
  handle or catalog entry; digits refused per claim, not by the schema, so one claim can't fail
  the answer). `check_claim` returns a domain `Claim` with ids and resolved slots, or one
  `ClaimRefusal`: `digit`, `unknown_reference`, `section_not_retrieved`, `section_not_served`
  (outside `[valid_from, valid_to)` on the run's `as_of`, or repealed), `object_not_returned`,
  `catalog_unknown`, `unresolved_slot`. `SLOT_READERS` covers `SLOT_NAMES` (test); a decision
  slot without a ref reads the subject decision, which must be in the evidence too; the stored
  slot gets the object's id.
- The run collects `RunEvidence` (`AgentResult.evidence`): the corpus tools' passages
  (`ToolOutput.passages`) and every distinct output that returned each object; the caller adds
  the objects it put in the first messages. `get_decision` now lists the decision's deadlines
  among its objects (review), so a claim may name their due dates.
- `agents/verifier.py`: `load_slot_sources` reads the returned decisions and deadlines in one
  view transaction; `verify_claims` runs the checks, then one `verify_claim` v1 call per
  remaining claim (four at a time, a task group; the first model error is raised), keeps
  `supported`, and counts the rest in `removed_claims`. `Judgement` ties `stated` to `supported`
  (review), so an answer at odds with itself is invalid; invalid twice removes the claim. The
  judge gets the instruction, the statement (redacted, slots as `412.00 EUR [decision.amount]`)
  and one user message per source: the passage as corpus text (`corpus.tools.passage_text`), the
  object outputs as the model read them, or the catalog text. No layout text of its own: the
  first layout's labels were `PublicText` outside ADR-0022's sources (the guard test caught it).
- `commands/_claims.py`: `store_citations(ctx, owner, verified, alias)` writes one `verified`
  citation per cited section version with the verifier alias, and sets
  `SectionCitation.citation_id` (new, optional). Case and catalog citations stay in the claim
  (the table points into the corpus). Tested through a fake command; 7.12–7.14's commands call it.
- For 7.13 and 7.14: `verify_claims(catalog=...)` takes `PublicText`; no module may make public
  catalog text yet (`tests/security/test_security_public.py`), so the referral or draft catalog
  loader joins the callers with an ADR-0022 amendment, or the text goes as redacted.
- Recorded (`just record-verify`, `raindeer.evals.agents.verify_cases`): c-01–c-04, c-43, c-44
  from `evals/golden/agents/claims.yaml`, passages from the Finlex fixtures, one cassette each
  under `evals/fixtures/llm/agents/verify/`. Recorded twice (the first layout was replaced); the
  judge's verdicts differed between the two on c-04 (`partly`, then `unsupported`; both remove
  it) and c-43 (`unsupported`, then `supported`). The replay test pins the second recording, with
  c-04 as a known difference from its label. Redaction takes c-43's first words "Ändring i" for
  a name, so the judge reads "[NAME] ett beslut …" (STATUS.md, Needs owner review; a strict
  xfail test turns red once redaction keeps the words).
- Tests: `tests/agents/test_agents_{claims,verifier,verifier_cassettes}.py` with
  `claims_support.py`, `tests/commands/test_commands_claims.py`, additions to the runtime and
  tool tests.
- Review: nothing blocking. Applied: every output per object, `get_decision`'s deadlines, the
  verdict–reason rule, tests of the validity window's first day and of an unreturned subject
  decision, the alias taken from the prompt. Left: the half-open check repeated in `_served`
  (`Passage` isn't a `_Validity`), the private `_passages` imported in a test.
- Live spend: two recordings of six `raindeer-verify` calls each on the development mapping,
  about 11,700 prompt and 4,400 completion tokens, about 0.0074 USD at Cerebras's listed prices
  (computed from the recorded usage, not billed figures).

## 7.12 Explanations of decisions
Status: done (2026-11-05); the owner ran `just migrate` (0009) the same day
Depends on: 7.11, 7.2; owner: `just migrate` after this task (0009)
Suggested model: opus high
Parallel: yes (with 7.13, 7.14, 7.15)

- Migration 0009 (0008 is 7.10's `drafts.language`): `explanations` (ADR-0024),
  `ObjectType.EXPLANATION`, repository, encrypted `content`.
- `request_explanation` (user) and the worker job; `record_explanation` (system) stores the result
  or `failed`; a `failed` explanation may be requested again.
- The explainer: `legal_basis` → sections through the reference parser and `get_section` as of
  the start of the decision's period (its decision date without a period; ADR-0024),
  `search_corpus` with the benefit tag as fallback; `not_covered` and repealed
  sections said, not cited; prompt `explain_decision` v1 on `raindeer-explain`, four modes in one
  structured call; the verifier.
- `GET /v1/decisions/{id}/explanation` filled in (the 7.1 contract).
- Recorded for every golden Kela decision of the seeded personas; spend in Notes.

Files: `backend/src/raindeer/db/migrations/versions/0009_explanations.py`,
`backend/src/raindeer/db/{models,repositories}/`, `backend/src/raindeer/agents/explainer.py`,
`backend/src/raindeer/commands/{request_explanation,record_explanation}.py`,
`backend/src/raindeer/worker/`, `backend/src/raindeer/queries/explanations.py`,
`backend/src/raindeer/prompts/explain_decision/`, `evals/fixtures/llm/agents/`, tests.

Done when:
- [x] Replayed: each golden Kela decision gets a `ready` explanation with a headline and a
  verified citation of its legal basis, cited as of its period's start; a second request reuses
  it; a failed headline stores `failed`, and a new request after it runs again
- [x] The explanation's content and claims are ciphertext in the database (test)
- [x] `just lint test` green; owner ran `just migrate` — green; 0009 migrated by the owner 2026-11-05

Notes:
- 7.12 (2026-11-05), Opus 5.5. Owner approved the plan with its six choices: the yleistuki letter
  through the search fallback (the parser keeps "Laki yleistuesta" unresolved, task 5.8); slot
  values stored as judged (`ShownClaim`); a request after `failed` starts a new explanation;
  an unavailable model retried four times (about 30 s), then `failed`; `ready` needs only the
  headline (ADR-0024); at most six claims per mode.
- Six golden decisions, not five letters: Aleksi's revised housing allowance letter has two
  periods. Cited as of 1.5. (Aleksi, yleistuki), 1.8. and 1.9. (Aleksi), 1.10. (Jari), 1.7.
  (Mikael, Swedish) and 1.9.2026 (Sanna).
- Storage: migration 0009 `explanations` (`content` encrypted, `removed_claims`,
  `failure_reason`; a partial unique index keeps one `preparing` or `ready` explanation per
  decision, locale and prompt version), `ObjectType.EXPLANATION`, `ExplanationRepository`,
  `EXPLANATION_LIFECYCLE` (preparing → ready | failed). `domain/explanations.py`:
  `ExplanationContent` (headline, three `ExplainedMode`s with their removed counts,
  `unresolved_legal_basis`); `ShownClaim` in `domain/claims.py` (a claim with its resolved
  slots, for 7.13 and 7.14 too). The export bundle includes explanations (schema version 4).
- Commands: `request_explanation` (user; only a decision in force, `not_in_force` otherwise;
  returns the `preparing` or `ready` one, re-queuing a `preparing` one's job so a lost job runs)
  and `record_explanation` (system `explainer`; once, the transition checked before the
  citations are stored through `store_citations`).
- `agents/explainer.py`: fixed steps, no tool loop: `get_decision`, each `legal_basis` string
  parsed in Finnish, else Swedish (a decision doesn't record its letter's language), each
  section through `get_section` on `as_of`; a string with no section served (not found, not
  covered, repealed) is unresolved; no section at all → `search_corpus` with the benefit tag and
  the strings as the query. Then `explain_decision` v1 on `raindeer-explain` (four modes, one
  structured call) and `verify_claims` over all claims; a removed headline is `failed`.
  `worker/explanations.py`: the job, `EXPLAIN_RETRY` 4 retries; invalid answer, removed headline
  and a refused request or spent budget fail at once.
- `GET /v1/decisions/{id}/explanation` filled in; `queries/_claims.py` `ClaimViews` turns stored
  claims into the views (labels from the corpus), for 7.13 and 7.14.
- Found in recording: redaction took the ISO date `2026-09-01` in the decision JSON for a name
  (`"start": "[NAME]"`), and the judge removed the headlines of Aleksi's September and Sanna's
  decisions. Owner approved (2026-11-05) a rule: a span tagged as a person that is exactly an ISO
  date is kept (ADR-0017 amendment 2026-11-05, tests in `test_security_pii.py`). The broader
  rule "no name without a letter" was measured and not taken: it changed 14 recorded intake
  requests (dates like "22.9.2026" in letters).
- Recorded (`just record-explain`, `raindeer.evals.agents.explain_cases`): on the test database
  in a rolled-back transaction (corpus fixtures, the corpus-sync embedding cassette, the seeded
  personas), one gzipped cassette per decision under `evals/fixtures/llm/agents/explain/`. All
  six `ready`: 12–16 claims kept, 0 or 1 removed, 1–7 verified legal citations; Aleksi's
  yleistuki through the search fallback (1 citation). Replayed by
  `tests/agents/test_agents_explainer_cassettes.py`.
- Frontend: `objectType.explanation` labels (fi "Selitys", sv "Förklaring", en "Explanation"),
  `openapi.json` and `schema.d.ts` regenerated.
- Tests: `tests/commands/test_commands_explanations.py`, `tests/queries/test_queries_explanations.py`,
  `tests/agents/test_agents_explainer.py` (scripted model), the cassette test, and additions to
  the db samples (ciphertext), worker, registry, contract and export tests.
- Live spend: two recordings on the development mapping. The second: 6 explain calls (16,435
  prompt, 63,038 completion tokens; Qwen's reasoning), 89 verify calls (95,087 / 17,902), one
  embed and one rerank: about 0.16 USD at the listed prices (computed from the recorded usage,
  not billed figures). The first, before the redaction rule, was of the same size (its cassettes
  were replaced): about 0.3 USD in all, above the plan's estimate of 0.10.
- Review: blocking lint fixed. Applied: the job records `failed` (`explainer_failed`) when its
  outcome can't be recorded on the last attempt; unresolved strings bounded (an extracted string
  has no length limit); a `preparing` explanation's job is queued again only after
  `REQUEUE_AFTER` (10 min), so a request while it runs doesn't pay for the models twice; the
  cassette test checks per case that a cited section is one the legal basis names (Aleksi's
  yleistuki: from 48/2026 through the fallback); the ISO-date pattern takes ASCII digits only.
  Left: `removed_claims` is a plain count, not encrypted (ADR-0024 lists it beside `content`; a
  count says nothing personal); a decision in force without a period or decision date is refused
  as `not_in_force` (none exists: a decision in force has a decision date); the explain constants
  live in `commands._explanations`, which the explainer and the query import.
- Not run: `just eval agents` (task 7.8b builds it).

## 7.13 The chat agent and its stream
Status: done (2026-11-05)
Depends on: 7.6, 7.11, 7.8 (referral catalog); the phase 8 developer's confirmation of the SSE
framing (ADR-0023 amendment 2026-11-02), or its amendment — confirmed unchanged by phase 8
(ADR-0023 amendment 2026-11-03, task 8.3)
Suggested model: opus high
Parallel: yes (with 7.12, 7.14, 7.15)

- Scope check on `raindeer-small` (prompt `chat_route` v1): in scope, or a referral code.
- The chat agent (prompt `chat_answer` v1 on `raindeer-explain`): the object in view and its
  related objects loaded first; read tools and command tools as ADR-0023 lists them; the answer
  as claims, verified before it is sent.
- `post_chat_message` and `record_chat_answer`; `POST /v1/chat` streams the 7.1 events; the
  thread queries filled in. A turn runs under one correlation id, from `post_chat_message`
  through the tool calls to `record_chat_answer`: `discard_draft` finds the thread from it
  (ADR-0025 amendment 2026-11-03, task 7.7; a test of a draft created and discarded in a turn).
- Recorded on the development mapping for a few questions per context type; spend in Notes.
- From phase 8's hand-off (tasks 8.13, 8.14; ADR-0023 amendment 2026-11-03), to decide or meet
  here: a failed turn replays as `error` under its key, so "try again" after `model_unavailable`
  shows the error again: the UI resends under a new key (8.13 does) unless a failed turn's key runs
  the turn again; an agent's proposal shows a card only as a `finding` among `data-answer`'s
  `objects`; command tools' names need `chat.tool` texts in the frontend; `GET
  /v1/chat/threads` has no order in the contract (the client sorts); the catalog citation's
  label waits for `docs/catalog/referrals.yaml`.

Files: `backend/src/raindeer/agents/chat.py`, `backend/src/raindeer/api/chat.py`,
`backend/src/raindeer/commands/{post_chat_message,record_chat_answer}.py`,
`backend/src/raindeer/queries/chat.py`, `backend/src/raindeer/prompts/{chat_route,chat_answer}/`,
`evals/fixtures/llm/agents/`, tests.

Done when:
- [x] Replayed over HTTP: an in-scope answer streams status, tool, answer and done events matching
  the examples; an out-of-scope question gets only the referral; a model error ends with `error`
  and a `failed` message
- [x] A chat proposal to track a deadline lands as an `agent_proposal` finding, accepted by the
  user through `accept_finding` (test)
- [x] Messages and tool calls are ciphertext (test); `just lint test` green; ~~M2 opened with
  7.12~~ — M2 dropped (owner, 2026-11-05): 7.12 and 7.13 reach `main` with M3

Notes:
- 7.13 (2026-11-05), Opus 5.5. Owner approved the plan with its eight choices. Two departures
  found while building, both in the ADR-0023 amendment of 2026-11-05: `record_chat_answer` is a
  system command (`chat`), since an agent-allowed one is offered to the model as a tool; and chat
  doesn't offer `add_obligation` or `answer_onboarding`, whose proposals would store a
  model-written date or amount (AGENTS rule 1; 7.6's open review item). The planned third prompt
  for the claims instruction is `chat_answer`'s user template instead.
- Built: `post_chat_message` (user; a thread on its context, `context_mismatch` for another
  context in a thread, 404 for another user's) and `record_chat_answer` (system; once per
  question, under the question's correlation id, section citations stored through
  `store_citations`); `domain/chat.py` (`ChatAnswerContent`, `ChatFailure`, `ChatToolCall`);
  `ChatMessage.content` typed by role; `ChatMessageRepository` `in_thread`, `first_in_thread`,
  `of_turn` and `threads`; `agents/chat.py` (`chat_route` v1 scope check, the object in view
  loaded first, the loop, the claims call, the verifier, `run_turn`); `POST /v1/chat` with the
  turn in a task of its own (409 `turn_running`, `TURN_TIMEOUT` five minutes, replay of a
  finished or failed turn, the API waiting up to 30 s for running turns at shutdown); the thread
  queries; `AgentResult.conversation`; `verifier.claim_text`; the API's model client built at
  startup; the export bundle at schema version 5.
- Frontend: `chat.tool` texts for `get_document`, `get_draft`, `list_benefits` and the five
  command tools, `chat.referral` texts for the nine codes besides `legal_aid`, in fi, sv and en
  (from the catalog's working texts); a backend test holds both lists to what chat sends.
  `schema.d.ts` regenerated.
- Recorded (`just record-chat`, `raindeer.evals.agents.chat_cases`): eight cases on the test
  database in a rolled-back transaction, each persona seeded afresh. Decision context: in-01,
  Mikael's in-26 (Swedish) and the tracking request (the Aleksi story's proposal, accepted in the
  replay); deadline: in-02; document: in-11; none: in-18; out of scope: out-05 (`legal_aid`) and
  out-04 (`debt_advice`). Replayed over HTTP by `tests/agents/test_agents_chat_cassettes.py`.
- Found in recording, for 7.16:
  - in-02 keeps "Valitus osoitetaan Kelaan" (the appeal is addressed to the board, delivered to
    Kela): the model looked up no section and the judge passed it against the letter's appeal
    text. A verifier precision miss, in both recordings.
  - in-11 (the payslip) doesn't answer whether the pay affects the housing allowance; its first
    claims answer was invalid JSON (a runaway string), the retry valid.
  - in-18 failed: on the loop's second step Qwen's reasoning ran to 40,960 tokens and was cut off
    (`finish_reason` `length`), so the turn is `agent_failed`, about 0.06 USD for that call. We
    send no output cap; a `max_tokens` per call would bound such runs (an ADR-0022 question for
    7.16 and the owner). The cassette pins this failure path.
- Live spend: two recordings on the development mapping. The first (eight cases): about 0.16
  USD. The second re-recorded the six in-scope cases after the tool list changed (the request
  bodies carry it): 80,528 prompt and 104,258 completion tokens on explain, 14,490 / 3,490 on
  verify, plus small, embed and rerank, about 0.26 USD. About 0.42 USD in all, computed from the
  recorded usage at the listed prices, not billed figures.
- Review (reviewer agent): blocking, fixed: an answer whose claims were all removed was refused
  by `record_chat_answer` (an alias with no claims), so the turn stored nothing; now stored as
  `complete` with its removed count (test added). Applied: a refused answer falls back to
  recording `agent_failed`; the crash log names the error type only; the API waits for running
  turns at shutdown; a never-finished turn's replay keeps one message id; a test line that
  checked nothing removed. The stale cassettes it found were the re-recording above.
- Found in the full run: the cassette test's `create_app` configured logging with cached
  loggers, and the seeding and turns after it logged outside later tests' capture (three
  log-capture tests failed in order); the test now leaves logging as it is. `just lint test`
  green: backend 6897 passed, 1 xfailed; frontend 318 passed.
- Not run: `just eval agents` (7.8b builds it). Not verified: the chat panel against the live API
  (the alignment session).

## 7.14 The drafter
Status: done (2026-11-05); owner: `just migrate` (0010)
Depends on: 7.10, 7.11
Suggested model: opus high
Parallel: yes (with 7.12, 7.13, 7.15)

- `generate_draft_text` (user; agent `direct`): retrieval from the source decision's legal basis
  and the spec's required citations; prompt `draft_<type>` v1 on `raindeer-draft` for the
  `drafted` fields; the verifier; the kept paragraphs stored in their fields with their
  citations; the body re-rendered.
- As a worker job (ADR-0025 amendment 2026-11-02): `generate_draft_text` sets `text_status`
  `preparing` and enqueues the drafter; a system command stores the result and sets `ready` or
  `failed`; `GET /v1/drafts/{id}` shows the stored status (7.1 returns `none`). Storing the status
  needs a column on `drafts`: in 7.12's migration 0009 if 7.12 hasn't run on the owner's
  database yet, else a migration of its own (owner runs `just migrate`). The owner ran 0009 on
  2026-11-05, so it is a migration of its own (0010).
- An edit of a `drafted` field drops that field's claims and citations (ADR-0025), moved here
  from 7.10 (owner, 2026-11-04): nothing stores a drafted field's claims before the drafter, and
  how they are stored per field is decided here. `update_draft_fields` drops them and the view
  shows the field as `user_edited`; `GET /v1/drafts/{id}` types `field_details` from the spec
  (kind, a slot's resolved value, claims) and gives `spec_version`.
- Chat offers `create_draft`, `generate_draft_text` and `discard_draft` as tools.
- Recorded for the golden cases of `appeal`, `reconsideration_request` and `change_report`
  (`data_request` has no drafted field); spend in Notes.

Files: `backend/src/raindeer/agents/drafter.py`,
`backend/src/raindeer/commands/generate_draft_text.py`, `backend/src/raindeer/prompts/draft_*/`,
`evals/fixtures/llm/agents/`, tests.

Done when:
- [x] Replayed: Aleksi's appeal draft gets verified grounds citing 938/2014; a draft without its
  required source is refused; no digit in the drafted text
- [x] `just lint test` green; owner runs `just migrate` (0010)

Notes:
- 7.14 (2026-11-05), Opus 5.5. Owner approved the plan with its eight choices (ADR-0025 amendment
  2026-11-05): storage in migration 0010 (`drafts.text_status`, `text_requested_at`,
  `text_failure_reason`, encrypted `drafted` with the kept claims per field); field text rendered
  from the claims in code, sections named after each legal claim from the corpus; the drafter
  reads the decision, its legal basis's sections and the spec's required citations, and the
  choices' words, never the user's own text fields; no catalog claims; a required field with no
  kept claim fails the run (`field_removed`); a drafted field takes no edit while the drafter
  writes (`text_preparing`); dropped citations are deleted; `user_edited` is a drafted field with
  text and no stored claims; a draft closed meanwhile is recorded `draft_closed`. "No digit in
  the drafted text" read as no digit in a model-written text run: the letter's digits come from
  slots and section labels (tested).
- Built: `drafts/drafted.py` (pure: slot values in the letter's language, `(938/2014, 34 §)`
  before the closing mark, claims fitted to the field's limit); `commands/_draft_text.py`,
  `generate_draft_text` (was 501), `record_draft_text` (system `drafter`), the edit rule in
  `update_draft_fields`; `CitationRepository.delete_owned`; `agents/drafter.py` (fixed steps like
  the explainer; `legal_basis_sections` made public for it); prompts `draft_appeal`,
  `draft_reconsideration_request`, `draft_change_report` v1 on `raindeer-draft`, six claims per
  field at most; `worker/drafts.py` with four retries; `GET /v1/drafts/{id}` typed by the spec;
  chat offers `generate_draft_text` (fi/sv/en `chat.tool` texts); export bundle schema 6;
  `openapi.json` and `schema.d.ts` regenerated; error types in the ADR-0008 amendment
  2026-11-05; `docs/api/examples/README.md` change log.
- Found in recording: after a days slot the model writes the word in its case ("[30] päivänä",
  "[30] dagar efter", "[30] päivän kuluessa"), so the letter writes a count of days bare. The
  frontend's `format.ts` adds "päivää" to such a slot, so explanations and chat answers read
  "30 päivää päivää" (recorded in in-02): for the alignment session (STATUS.md).
- Recorded (`just record-draft`, `raindeer.evals.agents.draft_cases`): the seven golden cases
  (three appeals, one reconsideration request, three change reports) on the test database in a
  rolled-back transaction, each persona seeded afresh. All `ready`: 1–6 claims kept per field,
  0–1 removed, 1–6 verified legal citations; Aleksi's September appeal cites 938/2014 in its
  grounds; Mikael's letters in Swedish. Replayed by `tests/agents/test_agents_drafter_cassettes.py`.
  Two change reports lost their "I ask Kela to review" claim (`unsupported`): the request part
  of a change report is the weakest claim for the judge (for 7.16).
- Chat re-recorded (owner, 2026-11-05: the tool list changed every in-scope request): the six
  in-scope cases. in-18 (sanna-moving-in) now answers instead of 7.13's cut-off failure (the
  failure path stays tested over HTTP in `test_queries_chat.py`); in-02 still keeps "Valitus
  osoitetaan Kelaan".
- Live spend, on the development mapping, computed from the recorded usage at the listed prices
  (not billed figures): drafts 8 draft calls (25,761 prompt / 147,271 completion tokens, Qwen's
  reasoning) and 38 verify calls (42,378 / 13,805), about 0.27 USD; chat re-recording 21 explain,
  6 small, 22 verify calls, about 0.14 USD. About 0.41 USD in all.
- Review (reviewer agent): nothing blocking. Applied: an agent's `generate_draft_text` is refused
  (`user_text`) while a drafted field holds the user's own words, since the outcome replaces every
  drafted field and chat calls it without asking (kept by the owner, 2026-11-05); a test that a catalog claim
  is refused; the drafter logs how many asked-for sections served nothing new; a comment on the
  stuck-`preparing` recovery. Left: `next(slots)` in `claim_text` would raise `RuntimeError`, not
  `ValueError`, on claims with more slots than values (unreachable after the verifier).
- Not run: `just eval agents` (7.8b builds it). Not verified: the drafter in the UI (the
  alignment session).

## 7.15 DOCX and PDF export
Status: done (2026-11-06)
Depends on: 7.10; owner approves `python-docx` and `reportlab` as runtime dependencies (ADR-0025)
Suggested model: sonnet medium
Parallel: yes (with 7.12, 7.13, 7.14)

- `GET /v1/drafts/{id}/export?format=docx|pdf`: the stored body in the spec's layout, blanks for
  name, henkilötunnus and signature (in the templates since 7.9, so not added again), the
  "prepared with rAIndeer, submitted by you" line; nothing stored; file name from type and date.
- Tests: both formats open and contain the body (text read back with the libraries), Finnish and
  Swedish letters, another user's draft 404.

Files: `backend/src/raindeer/drafts/export.py`, `backend/src/raindeer/api/drafts.py`,
`backend/pyproject.toml`, `uv.lock`, tests.

Done when:
- [x] The tests above pass; the dependencies are capped at the minor version
- [x] `just lint test` green

Notes:
- 7.15 (2026-11-06), Opus 5.5. Owner approved the plan and the dependencies: `python-docx`
  `>=1.2.0,<1.3` (runtime, ships `py.typed`) and `reportlab` `>=5.0.1,<5.1` moved from dev to
  runtime; `types-reportlab` stays dev. Choices in the ADR-0025 amendment 2026-11-06.
- Built: `drafts/export.py` (the body line for line; title and headings from the spec's
  template in the letter's language; A4; the PDF with Vera embedded and reportlab's `invariant`
  flag; the footer note on each page; no author in either file); `load_draft_export`; the route
  in `api/drafts.py` (404 for a missing, another user's or discarded draft, 409 `no_body`,
  `Cache-Control: no-store`); `openapi.json` and `schema.d.ts` regenerated (501 replaced by
  409); the contract test lists the export as landed.
- Tests: `tests/drafts/test_drafts_export.py` (a Finnish appeal and a Swedish reconsideration
  request read back with python-docx and pypdfium2, headings of all four specs, a multi-page
  letter with the note on each page, markup and control characters, A4, the same bytes twice)
  and `tests/queries/test_queries_drafts_export.py` (both formats over HTTP with their file
  names, nothing stored, 404s, 409).
- Review (reviewer agent): nothing blocking. Applied: control characters XML can't hold are
  left out (DOCX raised a 500 on `\x01`), the DOCX page is A4 (python-docx's template is Letter),
  the docstring and ADR no longer claim every character shows (Vera lacks Sámi ŋ, ŧ, Polish and
  CJK: STATUS.md, "Needs owner review"), an empty body is 409, a line of spaces is a blank line,
  the "nothing stored" test also compares the drafts' `updated_at`. Left: the DOCX's `en-US`
  proofing language (STATUS.md), no test of the Helsinki day boundary in the file name
  (`ctx.today` is shared and tested elsewhere).
- No live call, no spend. Not verified: the download in the UI (the alignment session).

## 7.16 The agent eval, wired and recorded
Status: done (2026-11-06)
Depends on: 7.3, 7.3b, 7.4, 7.4b, 7.5, 7.8 (signed off), 7.8b, 7.12, 7.13, 7.14
Suggested model: opus high

Split at the plan (owner, 2026-11-06): the wiring and a baseline recorded run on the v1 prompts
here; the prompt iterations, the owner's rating and the final report in 7.16b.

- The eval runner wired to the real agents; the chat turn, the explainer and the drafter return
  the evidence their tools retrieved (`RunEvidence`), which the citation check needs.
- A recorded run on the development mapping (`just eval agents --record`, one cassette per run
  and labelled claim under `evals/fixtures/llm/agents/eval/`), its replay identical (exit 1
  otherwise, as the other evals); `--live` records nothing. A spent gateway budget
  (`BUDGET_EXCEEDED`) stops the run instead of failing each question, as in the extraction eval
  (7.4b). The suite joins `just eval all`.
- The report `evals/reports/eval-agents-<date>.md` with every gate per agent and language, and
  the recorded tokens per alias (spend estimated from `docs/local-environment.md`'s prices).

Files: `backend/src/raindeer/evals/agents/`, `backend/src/raindeer/agents/` (the evidence field),
`evals/fixtures/llm/agents/eval/`, `evals/reports/`, `justfile`, tests.

Done when:
- [x] The baseline run recorded on the v1 prompts, each miss of the phase's eval criteria listed
  with its cause (the owner's rating "not run" until 7.16b): no gate missed
- [x] The replay reproduces the recording's outcomes; a spent budget stops the run (tests)
- [x] `just lint test` green (backend 7229 passed, 4 skipped; frontend 318)

Notes:
- 7.16 (2026-11-06), Opus 5.5. Owner approved the plan with the split into 7.16 and 7.16b. The
  chat turn (`Answered`, `RecordedTurn`), `Explained` and `Drafted` carry the run's `RunEvidence`
  (nothing stored changes). `evals/agents/wired.py`: each case on the app's own path, as the user
  and the jobs drive it: `post_chat_message` and `run_turn`; `request_explanation`, `explain`
  and the job's recording step; `create_draft`, the choices, `generate_draft_text`, `draft_text`
  and the job's recording step; the judge on the labelled claim, its sources read by
  `get_section`, `get_decision`, `list_deadlines` or `get_document`. A spent budget or an
  unavailable model stops the run (exit 2, nothing reported, cassettes kept); another refused
  request or error fails the case with the app's code. `outcomes.py`: per run its counts, codes
  and a fingerprint of the shown claims (text runs, slot values, what each citation names, no
  ids), per claim the verdict, per alias the calls and tokens (`usage.py`, counted between the
  client and its cassette); a replay must reproduce `evals/fixtures/llm/agents/eval/outcomes.json`.
  The report adds the code checks per agent and language, the referral and verifier figures per
  language, the in-scope referrals and the tokens. `--only` records some cases and replays the
  rest; record and live refuse an external-alias set other than the development mapping's. The
  suite joins `just eval all`.
- Tests first: `test_eval_agents_wired.py` replays the recorders' own cassettes (chat in-01 and
  out-04, Mikael's explanation, Aleksi's September appeal, verify c-01) through the wired agents
  unchanged, so the eval asks what the app asks; plus the case-claim judge, a spent budget, an
  unavailable model, a refused request, an invalid scope answer and an unexpected error.
  `test_eval_agents_outcomes.py` (fingerprint, differences, tally), CLI tests (`--only`, a
  stopped run, the replay check, the report's new sections), evidence asserts in the three agent
  tests.
- Recorded (`just eval agents --record`, development mapping): 48 questions and prompts, 6
  explanations, 7 drafts, 78 labelled claims; 140 cassettes, 2.2 MB. Every gate passes:
  digit-free, slots and citations 1.000 over 214 shown claims; out-of-scope referred 16/16;
  in-scope referred 1 (in-25, `employment_services`; at most 1 allowed); verifier supported
  precision 1.000 (39/39), recall 0.951. Owner's rating: not run (7.16b). Report
  `evals/reports/eval-agents-2026-11-06.md`, written by the replay of the recording (the
  recording ran before the review's report sections; outcomes identical).
- Reported without a gate, for 7.16b: in-08 (a number trap) failed on invalid tool arguments
  twice and in-10 on the six-step limit (both `agent_failed`); in-27 (Swedish appeal addressee)
  had both claims removed; 11 answered questions cite no accepted section (in-01–04, 07, 09, 17,
  20–22, 26; accepted hits 0.607); seven answers used slots outside their question's list. The
  draft alias spent 147k completion tokens on 8 calls (one invalid JSON answer retried), the
  runaway 7.13 noted. Langfuse was down during the recording (trace exports failed; no effect on
  the run).
- Live spend: one recording, about 1.70 USD estimated from the recorded tokens and
  `docs/local-environment.md`'s prices (explain 753k / 295k tokens about 1.19, draft 0.25, verify
  358k / 86k about 0.19, small 0.08, embed and rerank under 0.01); not read from the gateway.
  Above the plan's 1 USD estimate, within the session's 2 USD limit.
- Review: nothing blocking. Applied: the explanation and draft text recorded with the jobs' own
  steps (a refused record fails the case); any other error fails the case with the app's code; a
  set mismatch exits 2; `--only` tested, an unmatched key named; record refuses another alias
  set; an unavailable-model and a stopped-CLI test; the chat answer's subject; the judge's
  refusal named by its type; the per-language figures. Not taken: an object citation named by
  its golden object in the fingerprint (by type only), and deleting cassettes of removed cases.

## 7.16b The agent eval tuned and rated
Status: done (2026-11-07)
Depends on: 7.16
Suggested model: opus high

- Prompt iterations as new versions, each with an eval run (AGENTS.md); the questions don't
  change. A new prompt version also re-records the cassettes of its agent's recorder
  (`record-chat`, `record-explain`, `record-draft`), whose tests replay the current version.
- The owner rates a sample of 20 recorded answers of the final run claim by claim (a sample sheet
  written by the eval, the ratings read back into the `owner_rated_supported` gate).
- The final report in `evals/reports/eval-agents-<date>.md` with every metric, per agent and
  language, and the spend.

Files: `backend/src/raindeer/prompts/`, `backend/src/raindeer/evals/agents/`,
`evals/fixtures/llm/agents/`, `evals/golden/agents/`, `evals/reports/`.

Done when:
- [x] The phase's eval criteria are met on the recorded run, or each miss is listed with its cause
  and the owner's decision: one miss, the rating 0.938 against 0.95, accepted by the owner with
  its causes (below)
- [x] The replay reproduces the report; `just lint test` green

Notes:
- 7.16b (2026-11-06 and 07), Opus 5.5. Owner approved the plan, including one deviation: the
  runtime (`agents/runtime.py`, outside the task's files) decodes a list the model sent as a
  JSON-encoded string before it validates the call and echoes it back. Qwen sent `statutes` that
  way: in-08 and in-10 failed on invalid arguments, and in v2's run in-26 got HTTP 400 because
  redacting the escaped quotes turned `731/2001` into `[NAME]` and broke the JSON. A call without
  such a string goes back byte for byte, so other cassettes keep their request hashes. Test in
  `test_agents_runtime.py`.
- `chat_answer` v2: the seven acts in the corpus by statute id (a test checks the prompt names
  every one), no search for any other act, read the act's section on appeals, deadlines, reporting
  duties and how a benefit is counted even when the case file has the value, at most five tool
  rounds, the seven slots the only ones. v3 adds: take the case file's dates, deadlines and amounts
  as stored, never re-check or recount them (v2's three cut-offs were reasoning loops reconciling
  a due date with the sent date). Explain, draft, route and verify prompts unchanged at v1, so the
  final run is v3's answers recorded (`--only answer/in-01` … `in-32`) with 7.16's explanation,
  draft and judge cassettes replayed; no full re-record.
- Runs (answers only, every gate passing each time): v1 (7.16) failed 2, accepted hits 0.607; v2
  failed 4 (3 cut-offs, 1 HTTP 400), 0.815; v3 failed 1 (in-11 cut off, reasoning looped over
  which document the September income fact came from), 0.700, in-27 answered (board, delivered to
  Kela). The v2/v3 difference in accepted hits is within the noise of 27 answers. `record-chat`
  re-recorded on v3: aleksi-payslip (the in-11 question) cut off the same way, kept as recorded
  failing (`FAILED` in `test_agents_chat_cassettes.py`).
- The rating: `evals/agents/rating.py`, `just eval agents --rating-sheet` writes
  `evals/golden/agents/owner-rating.yaml` (20 in-scope answers picked by a hash of the id, each
  claim with its slot values in brackets and its cited sources, `rating` and `note` empty); every
  run but `--live` reads it back into `owner_rated_supported`, unmeasured while a claim is unrated
  or an answer's fingerprint changed. Report section "Owner's rating", report format 3. The sheet
  of the v3 run: 20 answers (14 fi, 4 sv, 2 en), 64 claims, unrated.
- The rating: the Finnish-speaking co-developer, an owner of the product too, rated the sheet
  (`9d6dcbf`, 2026-11-07; only `rating` and `note` changed): 60 supported, 3 partly, 1
  unsupported of 64 claims, 0.938 (fi 44/48, sv 12/12, en 4/4). Gate missed (0.95). The replay
  reads the ratings back and reproduces the recording.
- The misses, by cause (notes in `owner-rating.yaml`):
  - in-03 claim 2, unsupported: "no August decision in the documents". The chat's first message
    holds the decision row in view (September) but not the same letter's August row, so the model
    took the row for the letter; the verifier passed a claim of absence.
  - in-16 claim 1, partly: a paraphrase that goes beyond 938/2014 § 8 ("not calculated from the
    rent itself"), in ungrammatical Finnish.
  - in-21 claim 2, partly: a deadline the engine calculated (provenance `calculated`, assumption
    `shortest_delivery`) is presented as stated in the letter, without saying it is an estimate.
  - in-31 claim 3, partly: user-entered facts (provenance `user`) attributed to "your document",
    and "not currently receiving" said as "not granted".
  Three of the four are case claims that misstate where a value comes from; the verifier, at
  1.000 precision on the labelled claims (which hold no such claim), passed them.
- Owner's decision (2026-11-07): the miss is accepted with these causes; no v4 (a re-record
  changes every answer's fingerprint, so the whole sample would be rated again, and at 64 claims
  one claim decides between 0.938 and 0.953). Follow-ups, not done here: `chat_answer` says where
  a value comes from (the letter, a calculation with its assumption, the user's own entry); the
  chat's first message carries the other rows of the letter in view; the verifier refuses claims
  of absence and of provenance its source doesn't state, with labelled claims of that kind.
- The co-developer's other comments (commit `9d6dcbf`), not rated: in-14 doesn't answer the
  Saturday question; in-24's claim is empty because the period can't be said without a digit
  (statutory constants quoted from the section, or as slots: an ADR-0024 question); in-31 misses
  the student exclusion of § 8; in-09 doesn't say plainly that the appeal period has passed; in-10
  uses the outdated "työvoimatoimisto"; several answers pad with the user's benefit status.
- The final report `evals/reports/eval-agents-2026-11-07.md`: the replay of the final recording
  with the ratings (mode replay, as 7.16's), every gate, the code checks per agent and language,
  the referral and verifier figures per language, the rating per language and the tokens per
  alias. `evals/reports/eval-agents-2026-11-06.md` stays 7.16's baseline (the v3 recording
  overwrote it and it was restored).
- From now on `just eval agents` (and `just eval all`) exit 1 on the replay: the accepted miss
  is a failed gate, as the report says. That is expected until the follow-ups lift the rating or a
  new rated sample passes; it is not a regression. The chat recorder's aleksi-payslip turn is
  recorded failing (a reasoning loop, the open `max_tokens` question); 7.17's Aleksi story uses
  the appeal-deadline turns, not that one.
- Review: nothing blocking. Applied: `_decoded` decodes only fields whose type takes a list (a
  `query` reading like a list stays a string; test); an answer whose claim count in the sheet
  differs from the run's is stale and a sheet naming an answer twice is refused (deleting a rated
  claim could otherwise lift the score; tests); the expected exit 1 and the payslip turn noted
  here and in STATUS. Not taken: regenerating a malformed sheet without deleting it first, and
  refreshing a carried-over claim's wording when only its rendering changed.
- Live spend, estimated from the recorded tokens and `docs/local-environment.md`'s prices: v2
  answers 1.41 USD, v3 answers 1.12, `record-chat` 0.21; about 2.74 USD, within the session's
  5 USD. Cerebras balance at the start 12.70 USD, LiteLLM's total at the start 8.9756 USD; the
  balances after were not read.

## 7.17 Phase 7 integration test and wrap-up
Status: in progress (2026-11-07: the test and the wrap-up done; waiting for the owner's M3 pull
request and its CI)
Depends on: all of the above
Suggested model: sonnet high

- `backend/tests/integration/test_phase7_flow.py`: the Aleksi story of the phase criteria, on
  replayed cassettes, through the HTTP API with a signed token.
- Phase criteria checked with evidence; implementation plan outcome; STATUS and owner checklist
  updated; M3 opened by the owner.

Files: `backend/tests/integration/test_phase7_flow.py`, `docs/tasks/phase-7.md`,
`docs/implementation-plan.md`, `STATUS.md`, `docs/owner-checklist.md`.

Done when:
- [ ] The integration test passes in `backend` CI without network — passes locally with the
  network refused (`_llm_replay_only`); CI not run yet (M3)
- [x] Every phase criterion ticked with evidence or left open with the reason
- [ ] CI green on the M3 pull request — the owner pushes and opens it

Notes:
- The test (`backend/tests/integration/test_phase7_flow.py`) runs over HTTP with a token signed
  by the local key the stub JWKS serves, seeded for that subject. It runs in one transaction
  that is rolled back, as the agent tests and the phase 5 flow do: the corpus is shared public
  data, and the agents need it. The jobs a command queues (`run_explanation`, `run_draft_text`)
  run in the test on their replay clients; the clock is frozen on Aleksi's seeding day.
- The drafter missed 7.14's cassette in the story. Its `get_decision` returns the letter's
  deadline with its status, which is `tracked` after the user accepts the chat's proposal
  (without the accept, 7.14's cassette replays). `just record-draft --story` records that case
  after the user tracks the letter's one proposed deadline (the same `track_deadline` the
  accept runs), to `evals/fixtures/llm/agents/story/`; 7.14's cassettes are unchanged. Recorded
  live on the development mapping, 2026-11-07: text `ready`, 8 claims kept (demand 2, grounds 6),
  none removed, 5 legal citations; 1 draft call and 8 verify calls, about 37k tokens, about
  0.04 USD (estimated from the cassette's usage at `docs/local-environment.md`'s prices).
- The story's chat answer is one shown case claim on the proposal, citing the letter's decision
  row and its deadline, no legal citation. The test checks that every citation is a stored
  legal citation or an object of the letter in view.
- `just eval agents` replays and exits 1 on the rating gate, the accepted miss (7.16b).
