# Alignment session — the MVP checkpoint

Goal: phase 8's frontend on phase 7's agents, in a real browser. On the demo stack, the Aleksi
story reads the explanation of his decision, asks the chat about it and accepts the agent's
proposal to track the appeal deadline, has his appeal drafted, downloads it as DOCX and PDF and
marks it submitted, with every model answer replayed. This is the MVP checkpoint of the revised
order (`docs/implementation-plan.md`, "Revised order", step 3).
Spec: `docs/implementation-plan.md` → Phase 7 and Phase 8 (outcomes); `docs/product-concept.md`
→ User flow (step 5); prototype `docs/design/prototype/Decision.dc.html` (modes, scoped chat,
citation popovers), `Drafts.dc.html`. Hand-offs: `docs/tasks/phase-8.md` (8.13 and 8.14 notes,
"For the alignment session"), `docs/tasks/phase-7.md` (7.14 and 7.17 notes).
Decisions: ADR-0023 (chat API and stream), ADR-0024 (claims, slots, explanations), ADR-0025
(drafter, export), ADR-0026 (session, proxy, client, i18n), ADR-0027 (demo clock, replayed
intake) with its amendment of 2026-11-08 (the agents in the demo, recorded on the demo's own story),
accepted 2026-11-09.
Branch: `alignment/mvp`, planned on top of `phase-7/agents` at `65d19da`; `main` merged into it
once M3 (phase 7) is merged, before A.1 starts.

Planned 2026-11-08. What the planning found:
- Phase 8 built the explanation modes (`decisions/[id]/explanation.tsx`), the drafter's text and
  the export (`drafts/[id]/draft.tsx`) and the chat panel (`components/chat/`) against the
  contract, tested on its examples; the routes answered 501 then. What is left is the real
  agents in a real browser, the gaps that shows, and the story.
- The agents' requests depend on the day. Replayed on the demo instant (2026-10-05 09:00), the
  explanation recorded on Aleksi's seeding day misses its cassette (checked by moving
  `test_phase7_flow.py`'s clock). The Playwright story (`frontend/e2e/aleksi.spec.ts`) doesn't
  use the seed either: it signs in a fresh test user, answers onboarding with the first choices
  and uploads and reviews one letter. So the demo needs its own agent cassettes, recorded on the
  story's own state: the ADR-0027 amendment (accepted 2026-11-09, task A.1).
- Known gaps: a days slot reads "30 päivää päivää" (the frontend's `format.ts` adds the unit,
  the models write it too; 7.14 notes); a catalog citation shows one generic label
  (`claims.tsx`, "shortcut"); the story tracks the deadline with the decision page's button, not
  through the chat's proposal.

Phase done when:
- [x] The Aleksi story runs in Playwright on the demo stack with the agents replayed, twice in a
  row with nothing sent to a model: the decision's explanation ready in the UI's language
  (ADR-0024; English in the story, the letter in Finnish; owner, 2026-11-09, task A.4), its
  modes and a citation opened; a chat question answered with verified claims; the agent's
  proposal to track the appeal deadline accepted from the chat, the deadline then tracked on the
  page; the appeal's text drafted; DOCX and PDF downloaded; marked submitted
  (`frontend/e2e/aleksi.spec.ts`) — A.4, 2026-11-09: `just e2e aleksi` twice on one `just
  demo-up` (37.9 s, 33.3 s) and twice again after the review's changes, no `llm.cassette_miss`,
  no gateway call in the replay window, the cassettes unchanged. Not checked by the story: that
  the explanation is in English (the cassettes pin it)
- [x] axe clean (no serious violations) at 1280 and 360 px on each new state the story visits:
  the explanation's modes, a citation popover, the chat answer with its proposal, the draft with
  its drafted text — in the story itself (A.4: `check`, and `expectNoSeriousViolations` with
  `expectNoOverflow` for the chat's panel and sheet); before that on the dev stack in Chromium
  (A.2: the modes, the citation sheet, the drafted appeal at both widths; A.3: at 1280 px the
  answer with its proposal, the outcome, a referral, a failed turn, at 360 px the sheet with the
  history and with the outcome)
- [x] No unit shown twice: a days slot in an explanation, a chat answer and a letter reads once
  (tests) — A.2: `claims.test.tsx` (model text in fi, sv and en), the recorded explanation in
  `decision.test.tsx`, the drafted appeal in `draft.test.tsx`, the letter's bare count in
  `test_drafts_drafted.py` (7.14, backend); each frontend test fails with the old `format.slot`. The chat answer has no
  days-slot test of its own: `chat/answer.tsx` renders its claims with the same `Claims` that
  `claims.test.tsx` tests
- [x] Owner sign-off of phase 7's prompts before the demo recording (A.4), so a changed prompt
  doesn't make the recording stale; the new fi and sv texts signed off — the prompts approved
  2026-11-09 (owner, with phase 7's texts and data); A.2's texts approved 2026-11-09 (owner);
  A.3's `chat.proposal.accepted` (all three branches), `chat.proposal.dismissed` and
  `provenance.catalog` approved as written 2026-11-10 (owner)
- [x] `just lint test` and CI green on the pull request to `main`; the demo recording's date and
  spend in A.4's notes — `just lint test` green locally (A.5 and A.6 notes); the recording's
  date (2026-11-09) and spend (about 0.083 USD) in A.4's notes; CI green on `alignment/mvp` at
  `56f4c5e` (owner, 2026-11-10; the agent couldn't see the run), the pull request to `main`
  opened by the owner with A.5's closing commit (docs only)

Who runs what: any developer with the provider keys may record (A.4) within their gateway's cap;
the recording needs the full local stack (`just up`, Keycloak). Tests, CI and `just demo-up`
replay. The owner accepts the ADR-0027 amendment, signs off the prompts and texts, and opens the
pull request.

Budget: the agents are called live only for manual checks in A.2 and A.3 (on the dev stack,
cents per explanation or turn) and for one recording of the story in A.4 (an estimate, well under
1 USD on the development mapping).

Not in this session:
- The agent eval's follow-ups from 7.16b, 7.3b's redaction misses and the verifier's
  repeatability → the "agent quality" task after demo testing; the PDF's glyphs and the DOCX's
  language → the "export fonts" task before phase 9 (owner, 2026-11-09; STATUS "Later / parked
  ideas"). `add_obligation` and `answer_onboarding` stay out of the agents' tools and no
  `max_tokens` cap until phase 9 (ADR-0023 and ADR-0022 amendments, 2026-11-09).
- Explanations in more contexts than the decision page, chat on other pages, scenario
  explanations → phase 6 and later.
- A screen-reader pass (NVDA, VoiceOver) and a phone install → phase 9.

Order: A.1, A.2 and A.3 in parallel (all after M3 is merged in) → A.4 → A.5. A.2 and A.3 check
on the dev stack with the live gateway, so they don't wait for A.1's record mode.

---

## A.1 The agents in the demo: record mode and replay
Status: done (2026-11-09)
Depends on: M3 merged into `alignment/mvp`; owner: the ADR-0027 amendment (accepted 2026-11-09)
Suggested model: opus high

- `RAINDEER_LLM_REPLAY_MODE=record` with `RAINDEER_LLM_CASSETTES` allowed only with
  `RAINDEER_FIXED_NOW` and synthetic mode: each process (API, worker) writes the answers of its
  agent calls to its own cassette under `evals/fixtures/llm/demo/`; intake keeps replaying its
  cassettes. Read `raindeer.llm.replay` first: how `ReplayTransport` writes in record mode (it
  rewrites one cassette per transport) decides whether a process writes per request or on exit.
  As built: a new setting `RAINDEER_LLM_AGENT_CASSETTES` names the demo directory, and a process
  writes per request (ADR-0027, "Built in task A.1").
- `just demo-record` (the demo stack in record mode) and `just demo-up` replaying the intake and
  the demo cassettes; the external aliases as recorded.
- Tests first: record through a fake gateway (`MockTransport`), then replay the same requests from
  the directory; record mode refused without the fixed clock or synthetic mode.

Files: `backend/src/raindeer/config.py`, `backend/src/raindeer/llm/`, `backend/src/raindeer/api/app.py`,
the worker's model setup, `justfile`, `docs/adr/0027-demo-clock-replayed-intake-and-seed.md`,
tests.

Done when:
- [x] A recorded call replays from the demo directory in the API and in the worker (tests) —
  `test_the_api_records_its_agent_calls_and_replays_them`,
  `test_the_worker_records_the_agents_while_intake_replays` (`backend/tests/test_demo_mode.py`)
- [x] Record mode is refused at startup without `RAINDEER_FIXED_NOW` and synthetic mode (test) —
  `test_the_agent_cassettes_are_refused_without_the_demo_clock`,
  `test_record_mode_without_synthetic_data_is_refused`; and record mode from settings outside the
  demo, `test_record_mode_from_settings_outside_the_demo_is_refused`
- [x] `just demo-up` still replays the story's intake: `just e2e aleksi` passes as before —
  2026-11-09, 1 passed (23.6 s) with the demo directory holding only its README; no cassette miss
  in the API's or the worker's log
- [x] `just lint test` green — 2026-11-09, backend 7265 passed, 4 skipped (the two files that
  skipped before), frontend 318 passed

Notes:
- `main` merged into `alignment/mvp` first (`f103a0b`, PR #12's merge commit, no file changes).
- `RAINDEER_LLM_AGENT_CASSETTES` (a directory) instead of a list in `RAINDEER_LLM_CASSETTES`
  (owner, at the plan): recorded in record mode, replayed with the intake's in replay mode;
  refused without the fixed clock, and recording with it needs the intake directory.
- `ReplayTransport` rewrites its cassette after every call (atomically), so each process writes per
  request; a new run replaces each process's cassette from its first call. The API records to
  `api.json` (`record_as="api"`), the worker's agents to `worker.json`; the worker keeps a second
  client that only replays intake (`raindeer/worker/models.py`). `record_as` is
  `Literal["api", "worker"]`.
- `CassetteDirectoryTransport` takes several directories, refuses a missing one, and accepts one
  without cassettes beside another (the demo directory before A.4's recording, kept in git by its
  README).
- `just demo-up` and `just demo-record` share the private recipe `_demo`; the README in
  `evals/fixtures/llm/demo/` says how to record.
- Not run: a live `just demo-record` (A.4 records the story); no live spend in A.1.
- Review: nothing blocking. Applied: a test for record mode outside the demo, an explicit error
  instead of an `assert` (`model_copy` skips validation), `record_as` as a `Literal`, the ADR's
  note that the evals' record mode is unchanged. Left: blocking file writes per recorded call (one
  recording run), the order of the `demo-record` comment lines (cosmetic).
- The local Playwright browsers were behind the installed Playwright 1.64.1 (build 1248);
  installed with `pnpm exec playwright install chromium` (owner's approval).

## A.2 The explanation and the drafter in the browser
Status: done (2026-11-09)
Depends on: M3 merged into `alignment/mvp`
Suggested model: sonnet high
Parallel: yes (with A.1 and A.3; A.2 owns `format.ts` and `claims.tsx` until A.3 starts its catalog label)

- On the dev stack with the live gateway and a seeded user (`just seed aleksi --user …`): the
  explanation requested, preparing, ready and failed on the decision page; the four modes; a
  legal citation's popover as `Decision.dc.html` shows it (label, heading, the date it is
  served on).
- The days slot shown once: decide where (the frontend renders the slot without its unit in
  model text, or the prompts stop writing the unit; the letters already write the count bare),
  with the owner, then fix it and test it in each place a slot shows.
- The drafter's text: requested, preparing, ready with its drafted fields and removed claims;
  DOCX and PDF downloaded in a real browser (Chromium), the file names as the API gives them.
- What the browser shows wrong gets fixed and a test: layout at 1280 and 360 px, focus, axe.

Files: `frontend/src/app/(app)/decisions/[id]/`, `frontend/src/app/(app)/drafts/[id]/`,
`frontend/src/components/objects/` (`claims.tsx`, `format.ts`), `frontend/src/messages/*/`,
tests; a prompt only if the owner picks that fix for the days slot (a new version and an eval
run, AGENTS.md).

Done when:
- [x] Each explanation and drafter state is tested on the API's real responses (fixtures saved
  from the dev stack, no personal data) — `docs/api/examples/explanation-preparing.json`,
  `-recorded.json`, `-failed.json`, `draft-preparing.json`, `draft-drafted.json`,
  `draft-text-failed.json`, `draft-spec-appeal.json`, validated by
  `test_queries_agents_examples.py`; used in `decision.test.tsx` and `draft.test.tsx` ("on the
  drafter's recorded responses"); `none` stays on the existing examples (its shape as recorded)
- [x] A days slot reads once in an explanation and a letter (tests) — `claims.test.tsx` (fi, sv,
  en model text), the recorded explanation (`decision.test.tsx`) and drafted appeal
  (`draft.test.tsx`); the letter's bare count in `test_drafts_drafted.py` (7.14). Each test fails
  with the old `format.slot` in `claims.tsx`
- [x] axe clean at 1280 and 360 px on the modes, a popover and the drafted draft (checked in
  Chromium, noted) — 2026-11-09, a temporary Playwright spec on the dev stack (not committed):
  each mode, the citation sheet and the drafted appeal at both widths, no serious violations, no
  horizontal overflow after the fix below
- [x] `just lint test` green; live spend in the notes — 2026-11-09, backend 7274 passed, 4 skipped
  (as before), frontend 327 passed; `just lint-frontend` again after the review's changes; spend
  below

Notes:
- Days slot (owner, at the plan): the frontend shows a count of days bare inside model text
  (`format.slotInText`, used by `Claim`), since the models write the word after it in its case,
  as the letter does; no prompt change, so no eval run and no stale recording. Standalone slots
  (`decision.tsx`'s appeal row, `fields.tsx`'s slot fields) keep the unit. The hand-written
  `explanation-ready.json` wrote the slot without the word; its text now has "päivää", as the
  recordings do.
- Citation (owner, at the plan): the existing sheet, not a popover (the prototype has none: its
  "Legal detail" shows citation buttons); it gains the citation's `as_of`, "Cited as in force on
  {date}" (`provenance.section.citedAsOf`; fi "Viitattu {date} voimassa olleessa muodossa", sv
  "Hänvisningen avser lydelsen den {date}"; approved by the owner 2026-11-09).
- Recorded on the dev stack (development mapping, the dev clock): `just seed aleksi --user
  aino.testi`, the explanation in Finnish (ready in about 10 s) and the appeal drafted from the
  September decision (about 20 s, no claim removed); the failed ones in Swedish with the LiteLLM
  container stopped for a minute, failed after the worker's retries. How in
  `docs/api/examples/README.md`.
- Found in the browser and fixed, each with a test: (1) the request buttons ("Explain this
  decision", "Write the text") left the page and focus fell to the body; the section's heading
  takes focus after the request (`Section`'s `headingRef`; the explanation through `mutateAsync`,
  since its button's component unmounts; checked in Chromium with the routes intercepted); (2) at 360 px a
  period slot on one line (`whitespace-nowrap`, 312 px in the headline) widened the decision
  page past the screen; a period now wraps between its dates, amounts and dates still don't.
- Checked in Chromium and passing: focus back on the citation after Escape; DOCX and PDF
  downloaded as `appeal-2026-11-09.docx` and `.pdf` (an OOXML file and a one-page PDF), the
  names from the API; the English explanation requested in the browser pane, preparing then
  ready; a Swedish draft's text requested again from the failed state (ready, focus kept).
- Live spend: at most 0.14 USD, the gateway's total for 2026-11-09 (Qwen 0.117, GPT-OSS 0.022);
  this session's calls were the Finnish and English explanations, the Finnish and Swedish
  appeals and the failed Swedish requests (no call reached a provider while the gateway was
  down).
- Agent quality seen in passing, for the "agent quality" task: the explainer's legal mode cites
  938/2014 17 § and 22 § (application, decision) rather than the appeal sections; the
  appeal's demand quotes 34 § in the law's own voice ("tämän lain nojalla"); a monthly amount
  reads "1 650,00 € kuukaudessa" after "kuukausittainen tulo" (the same cause as the days, not a
  doubled unit).
- For A.3 (the chat): chat answers render `Claims` too, so a days slot there is bare now; no
  chat example has one. The fix relies on the models writing the word after the count, which no
  prompt asks for (`explain_decision` v1, `draft_appeal` v1, `chat_answer` v3 only name "the
  number of days to appeal"): a later prompt version should keep that, or the slot reads "30".
- Review (reviewer agent): nothing blocking. Applied: the explanation's focus through
  `mutateAsync` (the per-call `onSuccess` ran only by TanStack's notify timing); focus on the
  heading instead of a wrapper holding the whole letter; the reviewer's fi and sv phrasing. Left:
  the cast of the appeal catalog in `draft.test.tsx`; the fi regex assumes a one-word badge.
- Sign-in pitfall (owner, 2026-11-09): `http://localhost:8080` opens Keycloak's admin console
  in the master realm, which has no `aino.testi` ("Invalid username or password"); sign in from
  the app (`http://localhost:3100`), which leads to the `raindeer` realm.

## A.3 The chat in the browser, and the proposal accepted from it
Status: done (2026-11-09)
Depends on: M3 merged into `alignment/mvp`
Suggested model: sonnet high
Parallel: yes (with A.1 and A.2; its `claims.tsx` change after A.2's, or in one of them)

- On the dev stack with the live gateway: a question on the decision page answered with claims,
  tool lines and object cards; a referral; a failed turn asked again; earlier threads from
  `GET /v1/chat/threads`.
- The agent's proposal (a `finding` among the answer's objects) accepted from its card, and the
  decision page then shows the deadline tracked (the queries the accept invalidates).
- A catalog citation shows its entry's own label (the "shortcut" in `claims.tsx`), from what the
  API serves or from i18n texts per referral code, whichever the contract gives.
- 8.13's open items: the command tools' `chat.tool` texts checked against the tools the agent
  offers; the decision page's two columns beside the panel at 1280 and 1600 px.

Files: `frontend/src/components/chat/`, `frontend/src/components/objects/claims.tsx`,
`frontend/src/messages/*/chat.json`, tests.

Done when:
- [x] Accepting the chat's proposal tracks the deadline and the page shows it without a reload
  (test) — `decision.test.tsx` ("tracks the deadline when the chat's proposal is accepted"): the
  decision page with its chat panel, a stream naming the proposal, Accept posting
  `accept_finding`, the page showing "Tracked" and the chat its outcome; fails when the decision
  isn't refetched. Checked live in Chromium (below)
- [x] A catalog citation shows its entry's label (test) — `claims.test.tsx`: a referral's
  organisation in fi, sv and en, the guide for any other entry
- [x] axe clean at 1280 and 360 px on an answer with a proposal and on a referral (checked in
  Chromium, noted) — 2026-11-09, below
- [x] `just lint test` green; live spend in the notes — 2026-11-09, `just lint` and `just test` green on the final diff: backend 7277 passed, 4 skipped (as before), frontend 337 passed; spend below

Notes:
- Catalog label (owner, at the plan): the contract serves a catalog citation as its entry's key
  only (`referral.legal_aid`, ADR-0024), so the label comes from i18n: `provenance.catalog` is a
  select over the referral codes, each the organisation's name from `docs/catalog/referrals.yaml`;
  any other entry (e.g. `draft.appeal.recipient`) keeps "rAIndeer's guide". Found: no agent passes
  `catalog` to `verify_claims` (chat, explainer, drafter), so every catalog claim is refused and
  the API serves none today; wiring it means a prompt and verifier change, for the "agent quality"
  task.
- `chat.tool` checked against the chat's 16 tools (`chat_tools`): all covered; the unused
  `list_decisions` text removed. `test_agents_chat_texts.py` (7.13) now asks for exactly the
  offered tools and for a catalog label per referral code.
- Accepting from the chat already worked by `useCommand`'s invalidation of every view; the test
  pins it. Found in the browser: after Accept or Dismiss the finding leaves `/v1/now` and the card
  fell back to a plain "Finding" card, saying nothing. Now (owner, 2026-11-09) the card is replaced
  by its outcome, focused, as a `role="status"` line (as `document-detail.tsx` does): "Accepted:
  the deadline is now tracked." or "Dismissed: nothing was changed." (`chat.proposal.*`, new fi,
  sv and en texts to sign off). `ActionButtons` takes `onRun(action, result)` and runs
  `mutateAsync`; a refusal keeps the card with its message (test). The outcome is the panel's
  own state: after a reload, or in a reopened sheet, the plain card again, since no view gives a
  finding's status (its "Where this comes from" shows the accept).
- Live pass on the dev stack (2026-11-09, Chromium, a temporary Playwright spec against the
  running `just api` and Next, not committed), as `eero.testi` seeded with `just seed aleksi
  --user eero.testi` (`aino.testi`'s deadline was already tracked, and another session was using
  the stack): a question answered with claims, tool lines and the proposal's card; the proposal
  accepted, the deadline "Seurannassa" without a reload (the decision re-read), the outcome
  focused; the history after a reload; a tax question answered by the referral alone; a failed
  turn ("Avustaja ei pystynyt vastaamaan tällä kertaa.") asked again and answered; the outcome in
  the 360 px sheet. axe (no serious violations) at 1280 px on the answer with its proposal, after
  the accept, on the referral and the failed turn; at 360 px on the sheet with the history and
  with the outcome. No horizontal overflow at 360, 1280 and 1600 px; the decision page's two
  columns beside the panel at 1600 px, one column at 1280 px (as 8.13 set). The first failed turn
  was made in the browser (the real answer's event swapped for the server's `agent_failed`
  event, so LiteLLM wasn't stopped under the other session); the server had stored it answered,
  so that thread shows the question twice after a reload. Two later turns failed for real
  (`agent_failed`) and were asked again from the panel.
- Live spend: at most 0.59 USD, the gateway's 96 calls from 15:00 to 15:26 UTC on 2026-11-09
  (`raindeer-explain` 0.55, the rest `verify`, `small`, `rerank`, `embed`); it may hold another
  session's calls on the same gateway. About ten chat turns, each with its agent loop and the
  verifier, at roughly 0.05 USD a turn.
- For A.4: asked "Voitko seurata tämän päätöksen valitusaikaa minulle?" on a fresh seed, the agent
  proposed tracking in most turns, but one turn answered without proposing, and one failed after
  its `track_deadline` call (the proposal then waits in Now; a failed turn shows no card). The
  recording needs a run where the proposal shows; the replay is then stable. (Counts per turn not
  kept: each re-seed deleted the earlier threads.)
- Agent quality seen in passing, for the "agent quality" task: the turn that didn't propose
  answered with a verified claim that the deadline "seurataan jo" (is already tracked) while it
  was only proposed; two of about ten live turns failed with `agent_failed`; a removed claim in
  most answers ("Yksi väite jätettiin pois"); a provenance badge before a full stop reads
  "Laskettu ." (`Claim` puts a space before the badge).

## A.4 The Aleksi story with the agents, recorded for the demo
Status: done (2026-11-09)
Depends on: A.1, A.2, A.3; owner: phase 7's prompts signed off (a later prompt change means a new
recording)
Suggested model: sonnet high

- `aleksi.spec.ts` gains the agent steps where the story already passes: on the decision page,
  the explanation (headline, a mode, a citation popover); a question in the chat, its proposal
  accepted (instead of the "Track deadline" button); on the appeal, its text drafted (the user's
  own words stay as 8.14 fills them); DOCX and PDF downloaded; submitted.
- Recorded once with `just demo-record` and `just e2e aleksi` (live, a key holder present), the
  cassettes committed; then `just demo-up` and the story twice on replay.
- Notes: the recording's date, the prompt versions it was recorded on, its spend (from the
  cassettes' token counts), and how to re-record.

Files: `frontend/e2e/aleksi.spec.ts`, `frontend/e2e/support.ts`, `evals/fixtures/llm/demo/`.

Done when:
- [x] The story passes twice in a row on `just demo-up`, nothing sent to a model (the demo
  replays) — 2026-11-09, `just e2e aleksi` twice on one `just demo-up`: 1 passed (37.9 s), 1
  passed (33.3 s); no `llm.cassette_miss` in the API's or the worker's log, each run's
  explanation, chat answer and letter verified as recorded (15 of 15, 2 of 4, 8 of 8 claims
  kept); the gateway's log has no call from the replay window (33 in the recording run's); the
  cassettes unchanged by the replays. Again after the review's changes, on a new `just demo-up`:
  1 passed (37.9 s), 1 passed (33.2 s), no miss, no gateway call, the cassettes unchanged
- [x] axe clean at 1280 and 360 px on every new state it visits — in the story (`check`, or
  `expectNoSeriousViolations` and `expectNoOverflow` for the chat's two layouts): the explanation
  in each mode, the citation's sheet, the chat answer with its proposal (the 1280 px panel and
  the 360 px sheet), the decision after the accept, the draft with its drafted letter
- [x] The recording's prompts, date and spend in the notes — below

Notes:
- Language (owner, at the plan): the explanation and the chat follow the UI's locale (ADR-0024),
  English where the story visits them; the letter is Finnish, its own language. The phase
  criterion now says "in the UI's language".
- The story's new steps (`aleksi.spec.ts`): "Explain this decision", the three modes, the first
  section citation in the explanation (its sheet); the question "Can you track the appeal
  deadline of this decision for me?" in the panel beside the decision, its proposal's Accept,
  "Accepted: the deadline is now tracked." focused and the page's "Mark done"; on the appeal, its
  own words saved, "Write the text", preparing until the letter is recorded; DOCX and PDF
  downloaded as `appeal-2026-10-05.docx` and `.pdf` (checked by their first bytes); ready and
  submitted as before. The "Track deadline" button and the empty chat sheet are gone from the
  story (the sheet now shows the answer). `AGENT_TIMEOUT` (180 s) covers a live recording; the
  test's limit is 600 s. `support.ts` unchanged.
- Recorded 2026-11-09 (17:45–17:46 UTC) on the development mapping (Cerebras `qwen-3.8-27b` for
  explain, draft and small, `gpt-oss-120b` for verify), the demo instant 2026-10-05 09:00, on the
  prompts `chat_answer` v3, `chat_route` v1, `explain_decision` v1, `draft_appeal` v1,
  `verify_claim` v1 (`prompts/versions.lock`). `api.json`: 8 calls (the chat: route, its agent
  loop, verification); `worker.json`: 23 calls (the explanation, the letter, their
  verification). No embedding or rerank call in the story.
- Spend from the cassettes' token counts (LiteLLM's prices in `docs/local-environment.md`): about
  0.083 USD. Qwen 17,016 in / 34,698 out (0.068), GPT-OSS 28,344 in / 5,974 out (0.014). A first
  run, discarded, spent at most about 0.05 USD more: its wait for the letter passed at once ("No
  text yet." isn't what an undrafted letter shows), so the story submitted and deleted the
  account before the worker's job ran (`draft_text_gone`) and nothing was drafted. The wait is
  now for "Writing the text…" to show and go.
- The chat proposed tracking on the first try in both runs (A.3 saw a turn without a proposal);
  the replay is then fixed.
- Re-recording (`evals/fixtures/llm/demo/README.md`, now saying when and the dev stack to stop):
  after a change to the story's steps up to the letter, an agent's prompt or tools, the
  redaction, the uploaded document or the demo instant. Stop the dev API, Next and worker (one
  worker only, or a dev worker takes the jobs live on the real clock; ports 8100 and 3100),
  `just demo-record`, `just e2e aleksi` once, stop it, `just demo-up` and the story twice. If the
  chat answers without its proposal, the run fails at Accept: record again.
- Review (reviewer agent): nothing blocking. Applied: the citation step waits for the section's
  own title (the sheet opens on a loading title, so axe could run on that); the letter step
  waits for "Write the text" to go, then for "Writing the text…" (replayed, the job may finish
  before the refetch, so preparing might never show); "Track deadline" gone after the accept;
  the README's re-record triggers and the dev-stack warning. Left: no check that the
  explanation is in English (the cassettes pin it); the chat's answer shows "2 statements were
  left out" in the demo (kept 2 of 4), for the "agent quality" task. The story passed twice
  more on `just demo-up` after these changes (above).
- `just lint` and `just test` green (2026-11-09): backend 7277 passed, 4 skipped (as before),
  frontend 337 passed; `just lint-frontend` again after the review's changes.
- The dev stack another session had running (`just api`, Next, a dev worker) was stopped for the
  recording (owner's approval) and not restarted.

## A.5 MVP checkpoint wrap-up
Status: done (2026-11-10)
Depends on: A.4
Suggested model: sonnet medium

- The checkpoint's criteria ticked with evidence or left open with the reason; the
  implementation plan's outcome; STATUS and the owner checklist; the pull request to `main`
  opened by the owner.

Files: `docs/tasks/alignment.md`, `docs/implementation-plan.md`, `STATUS.md`,
`docs/owner-checklist.md`.

Done when:
- [x] Every criterion ticked with evidence or left open with the reason — 2026-11-09: three
  ticked (the story on replay, axe, the unit once), two open (A.3's texts; CI on the pull
  request), each with its evidence or reason under "Phase done when"; the texts signed off
  2026-11-10 (owner), so only CI is open
- [x] CI green on the pull request to `main` — green on `alignment/mvp` at `56f4c5e`, which the
  pull request carries (owner, 2026-11-10); this closing commit changes docs only

Notes:
- `just lint` and `just test` green on the final tree (2026-11-09): backend 7277 passed, 4
  skipped (as before), frontend 337 passed. No code changed since A.4.
- The outcome is in `docs/implementation-plan.md`, "Revised order", step 3.
- PR #12 (M3) is merged, but its CI run wasn't seen: `gh` isn't installed and the repository is
  private (the browser pane got a 404). So 7.17 stays in progress until the owner confirms the
  run (STATUS, owner checklist).
- Review (reviewer agent): nothing blocking. Applied: the plan's outcome names which gaps were
  seen in the demo and which on the dev stack (A.3); the backend letter test isn't said to fail
  on a frontend function; the axe evidence gives A.3's widths per state; the A.3 texts in
  "Needs owner review" list all three branches of `chat.proposal.accepted`, so the sign-off
  covers what ships. Left: a chat-specific days-slot test (the chat answer is covered through
  the shared `Claims`).

## A.6 The chat's object cards: only what the answer cites, each named
Status: done (2026-11-10)
Depends on: A.3; found by the owner trying the chat on 2026-11-10 (before the pull request)
Suggested model: opus high

The owner asked about the decision in view and got one claim and seven cards each reading only
"Fact". Two causes: the answer's objects were every object any tool returned (`_returned` in
`agents/chat.py`; `list_facts` returns the whole case file's facts), not what the answer uses;
and a card showed only its type, since the stream gives `{type, id}` alone (`object-card.tsx`).
Not a slip against the contract (ADR-0023 said the cards come from what the tools returned) but
a design gap; the heading "Mentioned in this answer" wasn't true.

- The answer's objects: the objects its kept claims cite, then the findings the command tools
  created (an agent's proposal), without the object in view; once each, in that order. The tool
  events keep every reference they returned. Nothing sent to a model changes.
- Each card names its object from the views the UI already reads; the type alone only where no
  view gives a name.
- ADR-0023 amended (owner, 2026-11-10, with this plan).

Files: `backend/src/raindeer/agents/chat.py`, `backend/tests/agents/test_agents_chat.py`,
`frontend/src/components/chat/object-card.tsx`, its tests, `docs/adr/0023-*.md`.

Done when:
- [x] An answer's objects are what its kept claims cite plus its proposals, not the object in
  view (test) — `test_agents_chat.py`: "the cards are what the answer cites, not what the tools
  read" (`list_facts` returns every fact; one cited fact is the only card, the decision in view
  none), the first answer's cited deadline now its card; the proposal's finding still the card
  (unchanged test). Both failed before the change
- [x] A card names its object (test) — `chat-panel.test.tsx`: a decision, document, draft,
  deadline, obligation, fact and benefit by their page's name, a fact missing from the file and
  the types without a view by their type, the origin button named after the object; axe clean
- [x] `just lint test` green; the agent eval as before; the Aleksi story twice on `just demo-up`
  — 2026-11-10: backend 7278 passed, 4 skipped, frontend 338 passed; `just lint` and the chat
  and example tests again after the review's changes. `just eval agents` on replay: every gate
  line as in `eval-agents-2026-11-07.md` (the rating's 0.938 the accepted miss). The story on one
  `just demo-up`: 1 passed (41.1 s), 1 passed (34.3 s), no `llm.cassette_miss`, the cassettes
  unchanged

Notes:
- Order of the cards: the cited objects in claim and citation order, then the proposals; a
  finding both cited and returned shows once (`test_a_proposal_to_track_a_deadline_…` keeps its
  single card). The verifier already limits a claim's citations to objects the run saw.
- Names (no new texts): a fact by its `file.factKey` label, a deadline or obligation by its kind,
  a draft by its type, a document by `DocumentName`, a benefit by its code, a decision as its
  page titles it; each from the query its page uses (`["file"]`, `["timeline"]`,
  `["decisions", id]`, `["documents"]`, `["drafts"]`, `["benefits"]`), so the cache is shared and
  a card costs at most one request per view. Until the view answers, or for a scenario, a
  finding Now no longer lists or an object without a page, the type as before.
- Answers stored before A.6 keep their objects (the owner's thread with seven "Fact" cards stays
  as it is; a new question shows the new cards).
- Review (reviewer agent): nothing blocking. Applied: the contract examples
  (`chat-answer.sse`, `chat-thread.json`) no longer list the decision in view among the answer's
  objects, and the first chat-panel test now expects the deadline's card and no decision card;
  four comments that described the old `objects` reworded. Left: react-query's default retries
  before a deleted object falls back to its type (the pages behave the same)
