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
- [ ] The Aleksi story runs in Playwright on the demo stack with the agents replayed, twice in a
  row with nothing sent to a model: the decision's explanation ready in the letter's language,
  its modes and a citation opened; a chat question answered with verified claims; the agent's
  proposal to track the appeal deadline accepted from the chat, the deadline then tracked on the
  page; the appeal's text drafted; DOCX and PDF downloaded; marked submitted
  (`frontend/e2e/aleksi.spec.ts`)
- [ ] axe clean (no serious violations) at 1280 and 360 px on each new state the story visits:
  the explanation's modes, a citation popover, the chat answer with its proposal, the draft with
  its drafted text
- [ ] No unit shown twice: a days slot in an explanation, a chat answer and a letter reads once
  (tests)
- [ ] Owner sign-off of phase 7's prompts before the demo recording (A.4), so a changed prompt
  doesn't make the recording stale; the new fi and sv texts signed off — the prompts approved
  2026-11-09 (owner, with phase 7's texts and data); the texts A.2 and A.3 add still to sign off
- [ ] `just lint test` and CI green on the pull request to `main`; the demo recording's date and
  spend in A.4's notes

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
Status: todo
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
- [ ] Each explanation and drafter state is tested on the API's real responses (fixtures saved
  from the dev stack, no personal data)
- [ ] A days slot reads once in an explanation and a letter (tests)
- [ ] axe clean at 1280 and 360 px on the modes, a popover and the drafted draft (checked in
  Chromium, noted)
- [ ] `just lint test` green; live spend in the notes

## A.3 The chat in the browser, and the proposal accepted from it
Status: todo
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
- [ ] Accepting the chat's proposal tracks the deadline and the page shows it without a reload
  (test)
- [ ] A catalog citation shows its entry's label (test)
- [ ] axe clean at 1280 and 360 px on an answer with a proposal and on a referral (checked in
  Chromium, noted)
- [ ] `just lint test` green; live spend in the notes

## A.4 The Aleksi story with the agents, recorded for the demo
Status: todo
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
- [ ] The story passes twice in a row on `just demo-up`, nothing sent to a model (the demo
  replays)
- [ ] axe clean at 1280 and 360 px on every new state it visits
- [ ] The recording's prompts, date and spend in the notes

## A.5 MVP checkpoint wrap-up
Status: todo
Depends on: A.4
Suggested model: sonnet medium

- The checkpoint's criteria ticked with evidence or left open with the reason; the
  implementation plan's outcome; STATUS and the owner checklist; the pull request to `main`
  opened by the owner.

Files: `docs/tasks/alignment.md`, `docs/implementation-plan.md`, `STATUS.md`,
`docs/owner-checklist.md`.

Done when:
- [ ] Every criterion ticked with evidence or left open with the reason
- [ ] CI green on the pull request to `main`
