# Phase 8 — Frontend

Goal: the Next.js PWA that shows the case file: sign-in through Keycloak behind a
backend-for-frontend, onboarding, upload and document review, Now, Timeline, decision detail,
Drafts, Your file with provenance, and Benefits and What if as far as data exists without the
rules engine; every user action through the same commands the API offers, every value with its
origin, every string in fi, sv and en. The chat panel, explanations and drafts are built against
phase 7's API contract (on `main` since M1, PR #8: routes, view models, `docs/api/examples/`; the
agents answer 501 until their phase 7 tasks land) and completed in the alignment session after
phases 7 and 8 (the MVP checkpoint).
Spec: `docs/implementation-plan.md` → Phase 8, Revised order, Command layer and API, Stack
decisions (frontend rows); `docs/product-concept.md` → Design principles, User flow, Object model,
Technical stack → Frontend; `docs/design/prototype/` (visual reference; no onboarding, upload,
document list or Your file screens there — those follow the same tokens and components).
Decisions: ADR-0003 (custom Next.js, BFF), ADR-0008 (commands, idempotency, propose semantics),
ADR-0009 (deletion signs the user out), ADR-0010 (access tokens), ADR-0011 (findings rendered
from kind and payload through i18n), ADR-0015 (upload limits; HEIC), ADR-0016 (document review),
ADR-0026 (session, proxy, client, i18n;
accepted 2026-11-02), ADR-0027 (demo clock, replayed intake, seed;
accepted 2026-10-30, amended 2026-11-02); phase 7's ADR-0023 (chat API and stream), ADR-0024
(claims, value slots, explanations) and ADR-0025 (draft specs, drafter, export). Phase 8's two
ADRs were numbered 0023 and 0024 at planning; phase 7's reached `main` first.

Owner of phase 8: Parke (planning, 2026-10-30), who accepts its ADRs and dependencies and signs
off its strings. Phase 7 (Tim) runs in parallel.

Branches (owner, 2026-10-30, amended from the plan's early merges): the whole phase, backend
tasks 8.1 and 8.2 included, goes on one branch, `phase-8/frontend`, merged to `main` in one PR at
the end. Tim can't merge to `main`; phase 7 merges when Parke approves its PR. The changes are
additive (a query, settings, the clock, the demo tooling). Re-planned (owner, 2026-11-02): Tim
merged phase 7's contract and seed (7.1, 7.2) to `main` as M1 before phase 8's frontend started,
and `main` was merged into `phase-8/frontend` then (ADRs renumbered, 8.2's seed replaced by 7.2's,
`backend/openapi.json` regenerated); later phase 7 merges (M2, M3) are merged in the same way. As in `docs/workflow-README.md` §4,
the session log goes into the task's Notes and the commit message; `STATUS.md` is updated on
`main` after the merge, not on the branch.

Decisions from planning (owner, 2026-10-30):
- The seed replays the real intake on the recorded cassettes (ADR-0027), no live model calls.
  Replaced 2026-11-02 (owner): phase 7's `just seed <persona> --user` writes the golden
  extractions through the commands (task 7.2, ADR-0027 amendment).
- The demo and end-to-end "today" is a fixed clock, `2026-10-05T09:00+03:00`, allowed only with
  synthetic data (ADR-0027).
- Benefits and What if render the existing views with honest empty states; their full screens
  come with phase 6. No illustrative amount or date from the prototype is ever rendered
  (AGENTS.md rule 1).
- HEIC needs no converter: the file input accepts only PDF, JPEG and PNG, and iOS converts HEIC
  photos to JPEG for such an input (the phone check was dropped in 8.7a, owner, 2026-11-03); anything else shows the API's
  415 as a readable message.
- Parked items closed for the university project (not deployed, one user at a time): the views'
  READ COMMITTED reads, the export held in memory (the UI downloads the existing JSON), deleting
  the Keycloak account with `delete_account` (the UI signs out and links Keycloak's account
  console).

Phase done when:
- [x] The Aleksi story passes end to end in Playwright against the local stack on the fixed demo
  clock, with intake replayed: sign in, onboarding, upload and review a document, Now with the
  findings, decision detail, track the deadline, start the draft the decision's appeal route gives
(an `appeal` for Aleksi's housing allowance decision, ADR-0025; tasks 7.5 and 7.9),
  fill a field, mark it ready and submitted, Your file with a value's provenance, switch the
  language, export, delete the account (`just e2e`, 8.14) — passes twice in a row on one stack
  (8.15a, 2026-11-04, `frontend/e2e/aleksi.spec.ts`); the field editor lists the spec's fields
  until 7.14 types `field_details` (8.15a Notes)
- [x] axe reports no serious or critical violation on every page and dialog the story visits, at
  desktop and mobile widths (8.14) — `check()` in `aleksi.spec.ts` at 1280 and 360 px (report in
  8.14 Notes)
- [x] Every user-facing string comes from `src/messages/{fi,sv,en}`; a test fails on a key missing
  in any locale; every finding kind (`new_decision`, `income_mismatch`, `deadline_found`,
  `possible_entitlement`, `rule_change`, `agent_proposal`, `document_review`) renders a title in
  all three locales from kind and payload (ADR-0011) (8.5); the Finnish and Swedish texts are
  signed off by the owner (2026-11-04, as written except the discard words, 8.15a Notes)
  (`src/messages/messages.test.ts`, `src/components/objects/finding-card.test.tsx`)
- [x] No amount, date or deadline on any screen is produced by the frontend: each comes from an
  API field and carries its provenance (`Sourced` values show their badge) (8.5, reviewed in 8.14)
  — `expectOnlyValues` in the component tests; reviewed in 8.14 (Notes)
- [x] The frontend uses only the generated client; `just lint` fails when `schema.d.ts` doesn't
  match `backend/openapi.json` (8.3) — `just lint-frontend`
- [x] The app installs as a PWA (manifest, service worker, offline page) and every screen works
  at 360 px width without horizontal scrolling (8.12, 8.14) — `e2e/pwa.spec.ts`; the story's
  `check()` on every app screen (8.14 Notes)
- [x] The chat panel renders streamed text, citations and object cards from phase 7's contract on
  recorded or mocked streams, scoped to the object in view (8.13); wiring to the live agents is
  the alignment session's — `src/components/chat/chat-panel.test.tsx`
- [ ] CI `frontend` green (lint, typecheck, Prettier, Vitest, build); CI `backend` green with the
  8.1 and 8.2 changes — open: the owner pushes the branch and opens the PR

Suggested order: 8.1 → 8.2 (backend) → 8.3 (first the chat stream's framing confirmed for
phase 7) → 8.4 → 8.5 → 8.6–8.13 (parallel; 8.13 on the recorded streams) → 8.14 → 8.15 (the
draft API of 7.7–7.10, merged early in PR #9) → the phase PR.

---

## 8.1 API additions for the frontend: `GET /v1/me` and readable schema names
Status: done except telling Tim (merges with the phase)
Depends on: phase 5 merged (PR #7)
Suggested model: sonnet medium
Branch: `phase-8/frontend` (committed with the plan on `phase-8/plan`, renamed 2026-10-30)

- `GET /v1/me` (query, no write): locale, plain language, email reminders, the required
  onboarding questions still missing, and the onboarding catalog version. A first request
  registers the user as every endpoint does (ADR-0010).
- Readable OpenAPI component names for the generated client (STATUS parked item from 1.9):
  `Sourced_date_` → `SourcedDate`, `Money-Output` → `Money`, `Money-Input` → `MoneyInput` and
  the like, renamed in the generated document; the API's validation unchanged.
- Regenerate and commit `backend/openapi.json` (`just openapi`).

Files: `backend/src/raindeer/queries/me.py`, `backend/src/raindeer/api/queries.py`,
`backend/src/raindeer/api/app.py`, `backend/openapi.json`, tests.

Done when:
- [x] `GET /v1/me` returns the preferences after `update_preferences` and the onboarding state
  after `answer_onboarding`; 401 without a token (tests)
- [x] `backend/openapi.json` has no component name containing `_` brackets or `-Input`/`-Output`
  for the types above; a test lists the component names and fails on a new one of those forms
- [x] Every existing API test passes unchanged; `just lint test` green
- [x] Tim told that `openapi.json` changes (component names) when phase 8 merges; the task merges
  with the phase, not on its own (owner, 2026-10-30) — `main` with the renamed components merged
  into `phase-7/agents` on 2026-11-04

Notes:
- 2026-10-30, Opus 5.5, Parke. `GET /v1/me` (`queries/me.py`): `locale`, `plain_language`,
  `email_reminders`, `onboarding.catalog_version` and `onboarding.missing_required` (question ids
  in catalog order). A required question is missing while its `show_if` matches and its key has
  no confirmed fact; proposed facts answer nothing and satisfy no `show_if`.
- Owner decisions at the plan: the catalog version a user answered isn't stored anywhere, so
  `/v1/me` returns the current version and `missing_required` covers a changed catalog (no
  migration, no command change). The `-Input`/`-Output` shapes are not equal (responses mark
  defaulted fields required, `DomainModel`), so merging them would loosen the response types;
  `create_app` overrides `app.openapi` and renames the components after generation instead, with
  every ref string rewritten (discriminator mappings included) and clashes refused. Model titles
  don't change ref names in Pydantic. Work committed on `phase-8/plan`.
- Tests first: `tests/queries/test_queries_me.py` (defaults, preferences, answers, hidden and
  proposed, the `answered` rule), `/v1/me` in the 401, isolation and typed-schema tests,
  `tests/test_openapi.py` (readable names, refs resolve, clash refused).
- Reviewer: nothing blocking. Fixed: the deviations recorded here, a failed rename no longer
  leaves the raw schema cached, the `answered` rule tested. Not done: `/v1/me` decrypts every
  confirmed fact (fine at this size). Two `delete_account` failures in the reviewer's run came
  from running alongside the session's own full run on the same test database; the session's
  run passed. `just lint test` green (5554 backend, frontend green).
- Open: tell Tim that `openapi.json` changes (component names); after the phase merge, close the
  parked OpenAPI-names item in `STATUS.md` on `main`.

## 8.2 Demo mode: fixed clock, replayed worker and `just seed`
Status: done
Depends on: 8.1, owner: ADR-0027 accepted (2026-10-30)
Suggested model: opus high
Branch: `phase-8/frontend`

- `RAINDEER_FIXED_NOW`: a frozen `Clock` for the API and the worker, refused at startup without
  `RAINDEER_SYNTHETIC_DATA_ONLY=true`, warning logged while set (ADR-0027).
- `RAINDEER_LLM_CASSETTES`: in `replay` mode the worker answers from every cassette in the
  directory; move `MultiCassetteTransport` from the tests into `raindeer.llm.replay`.
- `just seed <user>`: Aleksi's case file through commands, in-process, on the cassettes, each
  upload on its golden receipt date; refuses a non-empty case file. Move the shared helpers of
  `tests/integration/integration_support.py` into `raindeer.dev` so the phase 3 flow test and
  the seed share them.
- `just demo-up`: API and worker with the demo settings (fixed clock, replay, cassette directory);
  README quick start gets the three commands.
- Check first whether any prompt or validation reads the current date (a fixed clock different
  from the golden receipt date could miss the cassette); record the answer in Notes.

Files: `backend/src/raindeer/config.py`, `backend/src/raindeer/commands/_framework/context.py`,
`backend/src/raindeer/api/app.py`, `backend/src/raindeer/worker/__main__.py`,
`backend/src/raindeer/llm/replay.py`, `backend/src/raindeer/dev/` (new), `justfile`,
`backend/tests/integration/integration_support.py`, `infra/compose/.env.example`, `README.md`.

Done when:
- [x] The API and the worker refuse to start with `RAINDEER_FIXED_NOW` and without synthetic data;
  with both, `GET /v1/now` reports `today` = 2026-10-05 (tests)
- [x] The worker in replay mode with the cassette directory takes an uploaded golden Aleksi PDF
  from `received` to `extracted` without a network call; a document without a recorded answer
  ends `failed` with the model-outage reason (tests)
- [x] `just seed eero.testi` on an empty case file leaves Now with the housing allowance
  deadline proposed (2026-10-23), the September income mismatch finding and the documents
  reviewed; run twice, the second run refuses and writes nothing (integration test plus a manual
  run on the dev database, output in Notes)
- [x] `test_phase3_flow.py` passes on the moved helpers; `just lint test` green

Notes:
- 2026-10-30, Opus 5.5, Parke. Settings `fixed_now` (aware datetime) and `llm_cassettes`; a
  model validator refuses the first without `synthetic_data_only` and the second outside replay
  mode, so both processes stop at `get_settings()`. `clock_from_settings` (command framework)
  gives `FrozenClock` and logs `fixed_clock` at warning; `create_app` and the worker use it.
- Replay: `MultiCassetteTransport` moved to `raindeer.llm.replay`; `CassetteDirectoryTransport`
  loads every cassette under the directory (skipping `outcomes.json`, `pages.json`). A miss is
  logged with its hash and raised as a connection error, so the client reports the model
  unavailable and intake fails `models_unavailable` on the last attempt (in `demo-up`, after the
  queue's hour of retries). `LlmClient.from_settings` without a transport now refuses replay and
  record mode unless the directory is set: before, the worker in replay mode called the gateway
  live.
- Date check (asked by the task): no prompt reads the date (no template variable in
  `prompts/`; classify says "received" in prose only), so the cassettes don't depend on the
  clock. Validation's `date_range` rules read `received_on`, the upload's clock date: the seed
  uploads on each golden receipt date. An upload in `demo-up` gets 2026-10-05 instead; the
  requests still match the cassettes, but a date rule may judge differently from the golden file
  (for 8.7's manual checks). Deadlines come from the decision's own dates (sent, served), not
  from `received_on`.
- Found: the cassettes match only with `RAINDEER_LLM_EXTERNAL_ALIASES=raindeer-ocr` (as recorded;
  the dev `.env` lists every alias, which redacts differently). `demo-up` sets it; nothing leaves
  the machine in replay. Added to ADR-0027, with the lost-job sweep not running on a frozen clock.
- Seed (`raindeer.dev.seed`): in-process app with the dev database and S3, the user's token from
  `just token`, an in-memory queue run inline and a settable clock. Onboarding on the first
  receipt date (2026-04-20), the nine golden Aleksi PDFs in the phase 3 order on their receipt
  dates, intake on the cassettes, reviews and cross-checks at 2026-10-05 09:00. Refused when the
  case file has documents or facts, or without `RAINDEER_SYNTHETIC_DATA_ONLY=true`; a failure
  partway prints how to start over (delete the account). The onboarding answers are agent-chosen
  synthetic values from his documents: 1 adult, 0 children, rental at 780,00 €, `tampere`,
  `unemployed`, yleistuki and housing allowance yes, toimeentulotuki no.
- Helpers moved from `tests/integration/integration_support.py` to `raindeer.dev.support` (`Api`
  takes a token callable; the tests pass a stub-signed one); `Steps` and the table dumps stay in
  the tests. Phases 1, 3, 4 and 5 flow tests pass on them.
- Manual run on the dev database (2026-10-30): `just seed eero.testi` →
  `seeded: today 2026-10-05, findings ['deadline_found', 'income_mismatch']`; again →
  `seed refused: the case file of user 01a18ea2-… isn't empty; nothing written` (exit 1). With
  `just demo-up`, `GET /v1/now` as eero.testi: today 2026-10-05, `deadline_found` due 2026-10-23
  and `income_mismatch`; the API and the worker each logged `fixed_clock`; stopping one stops both.
- Reviewer: nothing blocking in the code. Fixed: the Notes, the seed's synthetic-data check and
  partial-run message, the record-mode message, `demo-up` stopping both processes, the ADR note,
  a stray scratch file. Not done: logging cassettes that fail to load (the two non-cassette JSON
  files would warn on every start); `raindeer.dev` imports `httpx` from the dev group, as
  `raindeer.evals` does with reportlab. Not checked: a fresh upload through the running demo
  worker (covered by the replay tests; 8.7 checks it in the UI).
- `just lint test` green (5575 backend, frontend green).
- 2026-11-02, Opus 5.5, Parke: `main` at M1 merged in. Task 7.2's `just seed <persona> --user`
  replaces this task's `just seed <user>` (owner): `raindeer.dev` removed, the helpers back in
  `tests/integration/integration_support.py`, `MultiCassetteTransport` kept in
  `raindeer.llm.replay`; ADR-0027 amended, README demo steps now `just seed aleksi --user
  eero.testi` then `just demo-up` (Aleksi seeded on 2026-10-04, his deadline left proposed). The
  third criterion holds through 7.2's own tests (`tests/integration/test_seed.py`); not rerun by
  hand on the dev database. `just lint test` green (5,746 backend).

## 8.3 Frontend foundation: dependencies, generated client, i18n, tokens and shell
Status: done except CI `frontend` (pending the push)
Depends on: 8.1 merged, owner: ADR-0026 accepted and its dependencies approved
Suggested model: opus high
Branch: `phase-8/frontend`

- Add the approved dependencies with pinned versions; remove the stray `cn` package.
- `openapi-typescript` → `src/lib/api/schema.d.ts` from `backend/openapi.json` (`pnpm gen:api`,
  checked in `just lint`); `openapi-fetch` client on `/api/v1`; TanStack Query provider;
  `useCommand` (idempotency key per action, view invalidation, error mapping to messages).
- `next-intl` without routing, messages per area in `src/messages/<locale>/`, the key-parity test.
- Design tokens from `docs/design/prototype/README.md` as Tailwind theme variables, Newsreader and
  Public Sans through `next/font`; light only (the prototype has no dark theme).
- First (phase 7 waits for it before 7.13): pin the AI SDK (`ai`, `@ai-sdk/react`) and
  assistant-ui as ADR-0026 lists them, and confirm ADR-0023's stream framing (amendment
  2026-11-02) against them: `useChat` consumes `docs/api/examples/chat-*.sse` with a custom
  transport sending `{thread_id?, context?, message, locale}` and the `Idempotency-Key` header;
  `data-user-message` (transient) reaches `onData`; assistant-ui renders the `data-*` parts.
  Record the result for Tim as an ADR-0023 amendment proposal, or "confirmed", in Notes.
- App shell: navigation (Now, Benefits, Timeline, Documents, What if, Drafts, Your file),
  desktop side or top bar and mobile bottom bar as in `Main.dc.html` and `M_Now.dc.html`, skip
  link, landmarks, focus styles; empty route pages for each view.

Files: `frontend/package.json`, `frontend/src/lib/api/`, `frontend/src/i18n/`,
`frontend/src/messages/`, `frontend/src/app/layout.tsx`, `frontend/src/app/(app)/…`,
`frontend/src/app/globals.css`, `frontend/src/components/shell/`, `justfile`.

Done when:
- [x] The stream framing is confirmed against the pinned AI SDK, or the needed change is proposed
  as an ADR-0023 amendment and sent to Tim (a Vitest test replays the three example streams)
- [x] `just lint` fails when `schema.d.ts` is stale (checked by editing `openapi.json` locally)
- [x] The key-parity test fails on a key missing in one locale (checked) and passes on the files
- [x] `useCommand` sends a new `idempotency-key` header (UUID) per action and invalidates the views (Vitest)
- [x] The shell renders every navigation entry in fi, sv and en; axe finds no violation on it
  (Vitest with `axe-core`)
- [ ] `just lint test` and `pnpm build` green; CI `frontend` green — local part green (see Notes); CI pending the push

Notes:
- 2026-11-03, Opus 5.5, Parke. Stream framing **confirmed** for Tim, no change needed: ADR-0023
  amendment 2026-11-03 (sent with this commit; task 7.13 builds on the 2026-11-02 framing as
  written). `src/lib/chat/transport.test.tsx` replays the three example streams through `useChat`
  and through assistant-ui (`useAISDKRuntime`, data parts by name). Found: transient parts reach
  only `onData`, so 8.13 reads the status line and the thread id there.
- Owner decisions (2026-11-03, at planning): `cn` stays (it is the house `cn`'s implementation, a
  `clsx` + `tailwind-merge` replacement; the ADR called it stray); `@assistant-ui/react-ai-sdk`
  added; the mobile bar keeps the prototype's four tabs (Now, Documents, What if, Drafts) plus
  "More" with Benefits, Timeline and Your file. ADR-0026 amendment 2026-11-03.
- Versions pinned exactly, about a week old: pnpm 12's release-age policy refused the day-old
  latest ones, and no exception was added (`pnpm-workspace.yaml` only sets `allowBuilds`; the
  build scripts of next-intl's optional `@parcel/watcher` and `@swc/core` stay off).
- Client: `openapi-fetch` with base URL `/api` (the generated paths start with `/v1`).
  `useCommand(name)` types the input and result from `schema.d.ts`; the key is made per `mutate`
  call and passed as a mutation variable, so a retry of the same action keeps it; a success
  invalidates every query. `ApiError` carries the status and the API's code; `errorKey` maps the
  codes the API returns to `errors.<code>`, anything else (a new code, a 5xx, a network error) to
  `errors.unknown`.
- i18n: `next-intl` without routing; `src/messages/<locale>/<area>.json`, gathered per locale in
  `src/messages/<locale>/index.ts` (a new area adds one import per locale), and typed through
  `AppConfig` from the English files. The locale is `Accept-Language` among fi, sv, en, else fi
  (`pickLocale`, tested); the user's preference from `GET /v1/me` waits for 8.4's session
  (`shortcut:` comment in `src/i18n/request.ts`). The shell and error texts in fi and sv are the
  agent's drafts, for the owner's sign-off.
- Tokens: the prototype's colours as the shadcn variables in `globals.css` (ground → background,
  card, border, input as the button border, accent as the hover tint, side bar as `#EDE9E0`,
  `warning` added); dark theme removed; `:focus-visible` outline in the accent colour; Public Sans
  and Newsreader (with its optical-size axis) through `next/font`.
- Shell: one `nav` landmark for both layouts (two would repeat the label for screen readers and
  in axe); skip link to `main#main`; empty pages under `src/app/(app)/` with the entry's name as
  the heading; `/` redirects to `/now`. Checked by `next start` with curl: `lang` and texts
  follow `Accept-Language`. Not checked in a browser at 360 px or desktop width: 8.14's
  Playwright and axe run does that with real CSS (jsdom applies none).
- Vitest: `vitest.config.mts` (jsdom, Vite's own tsconfig paths, no plugin) and
  `vitest.setup.ts`, which resolves relative `Request` URLs as a browser does.
- `just lint-frontend` regenerates the types to stdout and diffs them against `schema.d.ts`;
  checked by renaming a property in `backend/openapi.json` (fails, exit 1) and restoring it.
- Reviewer: nothing blocking. Fixed: a resend (`regenerate`) of a later question dropped its
  `thread_id` under the same key (the API would answer 409), so the transport keeps the whole
  request per question, tested on a second turn; ADR-0023's retry line corrected and the failed
  turn's replay raised for Tim; the "More" list follows its button in the DOM (focus order) and
  `aria-controls` is set only while it is open; `mutate` passes TanStack's per-call options.
- `just lint test` green (5,746 backend, 26 frontend), `pnpm build` green; CI `frontend` runs on
  the next push.

## 8.4 Sign-in through the BFF and the API proxy
Status: done
Depends on: 8.3, owner: `RAINDEER_WEB_SESSION_KEY` (new) and the existing `KEYCLOAK_WEB_CLIENT_SECRET` in the
frontend's local env (the agent stops and asks; values never printed)
Suggested model: opus high

- Login, callback and logout routes with `openid-client` (code + PKCE + state) against
  `raindeer-web`; encrypted session cookie, refresh before expiry, logout through Keycloak's
  end-session endpoint (ADR-0026).
- `app/api/v1/[...path]/route.ts`: streaming proxy with the bearer token, `Cookie` stripped,
  `Origin` check on `POST`; 401 from the API after a failed refresh sends the user to sign in.
- Signed-out pages redirect to sign-in; the signup "deal" screen (concept, user flow step 1) is
  the first page after the first sign-in, before onboarding (8.6 fills it).
- Playwright set up (`just e2e`, local stack and `just api` required; not in CI, which has no
  Keycloak): sign in as `aino.testi`, see the empty Now, sign out.

Files: `frontend/src/app/auth/…`, `frontend/src/app/api/v1/[...path]/route.ts`,
`frontend/src/lib/session/`, `frontend/middleware.ts` or `proxy.ts` (Next.js 16 name),
`frontend/e2e/`, `frontend/playwright.config.ts`, `frontend/.env.example`, `justfile`.

Done when:
- [x] Unit tests: the cookie round-trips encrypted and is refused when tampered with; refresh
  happens under 30 s left; a `POST` with a foreign `Origin` gets 403; the proxy never forwards
  `Cookie` and streams a multipart body unchanged
- [x] `just e2e` signs in, loads `/v1/now` through the proxy, signs out, and a second visit asks to
  sign in again
- [x] No token appears in browser JavaScript (`document.cookie` has no session value; the
  Playwright test checks) or in the Next.js log
- [x] `just lint test` green

Notes:
- 2026-11-03, Opus 5.5, Parke. `src/lib/session/`: `cookie.ts` (JWE `dir` + `A256GCM` under
  `RAINDEER_WEB_SESSION_KEY`, 32 bytes base64url; `HttpOnly`, `SameSite=Lax`, `Secure` on an
  `https:` origin), `oidc.ts` (`openid-client` v6: discovery cached per process and retried
  after a failure, `allowInsecureRequests` only for an `http:` issuer; code + PKCE + state; the
  login state in a second sealed cookie for 5 minutes), `session.ts` (refresh under 30 s left,
  `safeReturnTo`, the `Origin` check). Errors are logged by name only (openid-client's messages
  can quote the token response); `/auth/callback` is left out of the dev request log (the code).
- `/api/v1/*` isn't behind `proxy.ts`: Next 16's proxy buffers request bodies (10 MB by default,
  uploads allow 20 MB), so the route handler refreshes the token itself and stores the new
  cookie. `proxy.ts` only checks for a valid sealed cookie on page visits and sends anything
  else to `/auth/login?returnTo=…`. A 401 from the proxy (no session, failed refresh) makes the
  client (`openapi-fetch` middleware) navigate to sign-in. The proxy forwards `accept`,
  `accept-language`, `content-type`, `idempotency-key`, `last-event-id` and returns
  `content-type`, `content-disposition`, `cache-control`, `retry-after`, `x-content-type-options`;
  no `content-length` (bodies streamed); an unreachable API is a JSON 502 (`api_unavailable`).
  `POST` needs the app's `Origin` (`HEAD` and `GET` don't).
- Deal screen (owner, at the plan): the session doesn't know a first sign-in, so the callback
  lands on `/welcome` while `GET /v1/me` lists missing required onboarding answers, else on
  `returnTo`. `src/app/welcome/page.tsx` is a placeholder with "Continue" to Now; 8.6 fills it.
  The locale from `/v1/me` moved to 8.6 (owner, at the plan; noted there).
- Logout is a form `POST` (the `Origin` check) to `/auth/logout`: the cookie is cleared, then
  Keycloak's end-session with `client_id` and `post_logout_redirect_uri`; without the ID token
  Keycloak asks to confirm. With Keycloak unreachable the app's session still ends (to `/`).
- No cookie chunking: the session cookie is 2,644 bytes with the local realm's tokens; the e2e
  asserts under 4,000 (ADR-0026 splits it only past 4 KB).
- Env: `frontend/.env.local` (`.env.example`) holds `RAINDEER_WEB_SESSION_KEY` (generated by the
  agent, never printed) and `KEYCLOAK_WEB_CLIENT_SECRET` (copied from `infra/compose/.env` by the
  owner); `RAINDEER_WEB_ORIGIN`, `RAINDEER_OIDC_ISSUER` and `RAINDEER_API_URL` have the local
  defaults. The e2e reads only `KEYCLOAK_TEST_USER_PASSWORD` from `infra/compose/.env`.
- Playwright: `just e2e` starts `next dev` itself (`exec`, since `pnpm dev` puts Next in its own
  process group, which outlived the run) and logs it to `test-results/next.log`, which the test
  scans for a JWT. Chromium installed with `pnpm exec playwright install chromium`.
- Found on the way: the shell spread `key` into `NavLink` (React warning since 8.3); Next's dev
  overlay badge then covered the side bar's Sign out. Props passed explicitly. `next dev` writes
  `AGENTS.md` and `CLAUDE.md` into `frontend/`: off with `agentRules: false`.
- Reviewer: fixed an open redirect (`returnTo=/%09/evil.example/`: the URL parser drops tabs and
  newlines; and, found in the second pass, `/.//evil.example/`, whose dot segments resolve to a
  path starting `//`: `safeReturnTo` now resolves against the app's origin, compares origins and
  refuses a path starting `//`),
  `x-content-type-options` and `retry-after` passed through, logout clears the cookie when
  Keycloak is down, the e2e no longer loads the whole infra `.env`, `HEAD` allowed without
  `Origin`, a JSON 502. Not done: a guard against a 401 loop when the API refuses a valid token
  (wrong audience, clock skew); a network error during refresh signs out like `invalid_grant`
  (ADR-0026 allows it). The refresh is unit-tested with a mocked token endpoint only: the e2e
  ends before the 300 s token expires.
- `just lint test` green (5,746 backend, 67 frontend), `pnpm build` green, `just e2e` passes
  against the local Keycloak and API (sign-in through `/welcome`, `/api/v1/now` 200 through the
  proxy, sign-out, a second visit on Keycloak's login). The Finnish and Swedish texts in
  `auth.json` are the agent's drafts, for the owner's sign-off.

## 8.5 Object components: values with provenance, findings, actions
Status: done
Depends on: 8.4
Suggested model: opus high

- Formatting components: `Amount`, `DateValue`, `DueDate` (days remaining, calm wording), `Period`,
  all from API values through `Intl`; `ProvenanceBadge` for the five provenance kinds (document,
  calculated, estimated, told by you, unknown) opening the provenance drawer
  (`GET /v1/provenance/{type}/{id}`).
- `FindingCard` rendered from kind and payload for every finding kind, with the view's `actions`
  as buttons (accept, dismiss, or the follow-up such as Track); `document_review` links to the
  document's review.
- Cards for deadline, obligation, draft reply and draft summary entries, shared by Now, Timeline
  and the chat panel (8.13).
- `Claims`: a claim list (ADR-0024) rendered as text runs and value slots, each slot formatted
  from its resolved value with its provenance, each claim's citations opening the section version;
  shared by the explanation (8.9), drafted fields (8.10) and chat answers (8.13).
- Component tests on fixtures taken from the API's response shapes (typed by `schema.d.ts`).

Files: `frontend/src/components/objects/`, `frontend/src/components/provenance/`,
`frontend/src/messages/*/objects.json`, tests.

Done when:
- [x] Every finding kind renders a title and body in fi, sv and en from its payload (tests, one
  per kind and locale)
- [x] A test fails if any card renders an amount or date not taken from its props (cards get
  values only as API types; reviewed)
- [x] The provenance drawer shows the origin chain of a fact from a document and of one told by
  the user (component tests on fixtures)
- [x] Action buttons call `useCommand` with the command the view lists and nothing else (tests)
- [x] `Claims` renders `docs/api/examples/explanation-ready.json`'s claims with every slot from
  its resolved value and no other number (test)
- [x] axe finds no violation on each component (Vitest)

Notes:
- 2026-11-03, Opus 5.5, Parke. `src/components/objects/`: `format.ts` (`useValueFormat`: money
  from cents, dates at UTC midnight with `timeZone: "UTC"` so a calendar date never moves a day,
  timestamps in Europe/Helsinki, now set in `src/i18n/request.ts`), `values.tsx` (`Amount`,
  `DateValue`, `Timestamp`, `Period`, `DueDate` with the API's `days_remaining` in calm words and
  its badge), `finding-card.tsx`, `entry-cards.tsx` (deadline, obligation, draft reply, draft
  summary, `TimelineEntryCard` by kind), `action-buttons.tsx`, `claims.tsx`, `fixtures.ts` (typed
  by `schema.d.ts`, synthetic). `src/components/provenance/`: badge, drawer
  (`GET /v1/provenance/…`), section version sheet (`GET /v1/corpus/section-versions/{id}`).
  `src/components/ui/button.tsx` and `sheet.tsx` from `shadcn add` (no new dependency), adapted:
  the house `cn`, the close label from i18n, 44 px buttons as the prototype's `.btn`.
- next-intl's rich values take only strings, numbers and dates, so values are formatted to text
  (`useValueFormat`) and passed into the messages; components wrap the same functions.
- Owner decisions (at the plan): links to `/documents/{id}` (8.7), `/decisions/{id}` (8.9),
  `/drafts/{id}` (8.10); a finding's model-written `title`/`body` isn't shown (uncited, rule 7);
  the provenance history labels 15 commands, others "Changed". Action buttons run only the actions
  that need just the object's id (`inputKey` in `action-buttons.tsx`); the draft actions and
  `correct_fact` belong to their screens. A slot's badge doesn't open the drawer (a slot has no
  object id); an object citation opens that object's chain.
- The "no other number" check: `expectOnlyValues` (`src/test-utils.tsx`) removes the expected
  formatted values, written as literals, from a card's text and fails on any digit left; a test
  proves it fails on a stray one. Run on every Finnish finding card, the entry cards and the
  example explanation's claims. `renderIn` throws on a missing message.
- Reviewer: nothing blocking. Fixed: a section version's `valid_to` is exclusive
  (`corpus/history.py`), so it shows as "no longer in force from" instead of an inclusive range;
  the agent proposal names the proposed command (`select` on `track_deadline`,
  `dismiss_deadline`, else generic) so Accept isn't blind (rule 3); axe on the value components,
  the plain badge and the object citation dialog; date, boolean and code slots tested; catalog
  citations no longer look like buttons. Kept: `isKey` instead of `t.has` (typed messages refuse
  a plain string). Not done: Accept and Dismiss can both be clicked before the refetch (each
  button has its own command); amounts in finding cards carry no badge (finding payloads are
  plain `Money`, not `Sourced`; the task text doesn't ask; noted for 8.8 and 8.9).
- `shortcut:` comments: a `code` slot shows the raw code until 7.11 lists its code slots; a
  catalog citation shows one label until 8.13 renders the entry's.
- Not checked: colour contrast (axe in jsdom applies no CSS; 8.14's Playwright and axe run does),
  the cards on a real page (8.8 places them). The fi and sv texts in `objects.json` and
  `provenance.json` are the agent's drafts, for the owner's sign-off.
- `just lint test` green (5,746 backend, 117 frontend), `pnpm build` green.

## 8.6 Onboarding and preferences
Status: done
Depends on: 8.5
Suggested model: sonnet medium
Parallel: yes

- The deal screen (reads what you give it, never logs in or sends for you), language and
  plain-language choice (`update_preferences`).
- The locale from the user's preference (`GET /v1/me`) before `Accept-Language`, ADR-0026: the
  `shortcut:` in `src/i18n/request.ts` (moved from 8.4, owner, 2026-11-03). The deal screen is
  `src/app/welcome/page.tsx`, the callback's landing while onboarding is missing (8.4).
- The questionnaire from `GET /v1/catalog` → `onboarding`: one question per screen, `show_if`
  rules, value types and units, back and skip for optional questions; `answer_onboarding` per
  answer; question texts in fi, sv and en keyed by question id (the catalog's `text_en` is the
  English working text).
- After onboarding: the upload checklist (documents to bring, where to find them) leading to 8.7.

Files: `frontend/src/app/(app)/onboarding/`, `frontend/src/messages/*/onboarding.json`, tests.

Done when:
- [x] Every catalog question has text in all three locales (test reads the catalog fixture)
- [x] `show_if` hides and shows questions as the catalog says (tests on each rule form)
- [x] Answers appear in Your file as told by you after reload (Playwright, or Vitest on fixtures
  if 8.11 isn't merged yet) — Vitest on fixtures: the questionnaire reloads from `GET /v1/file`'s
  confirmed facts (provenance `user`) and resumes; the Your file page is 8.11's
- [x] Keyboard-only completion works; axe clean (jsdom; the real-browser run is 8.14's)

Notes:
- 2026-11-03, Opus 5.5, Parke. Deal screen `src/app/welcome/` (the deal in three points, then
  `preferences-form.tsx`: language and plain language through `update_preferences`, then a full
  load of `/onboarding` so the root layout renders the new locale). Questionnaire
  `src/app/(app)/onboarding/`: `questions.ts` (pure: `shown` as `queries/me.py`, `visible`,
  `parseCents` by string arithmetic, `answerOf`/`draftOf`), `answer-input.tsx` (text with unit
  for integers and money, radios for booleans and codes, date input, municipality by name),
  `questionnaire.tsx` (one question per screen, Back, Skip for optional questions, one
  `answer_onboarding` per answer, an unchanged answer not resent, resume from the confirmed facts
  of `GET /v1/file`), `checklist.tsx` (the five extracted types with where to find them, to
  `/documents`). Messages in `onboarding.json`, question texts and code labels keyed by question
  id; the deal in `auth.json`.
- Owner decisions (at the plan): the municipality question uses a bundled list
  (`onboarding/municipalities.json`: Statistics Finland's classification `kunta_1_20260101`,
  308 municipalities with fi and sv names, from data.stat.fi, CC BY 4.0; Finnish names in English)
  picked by name through a native datalist, its answer the three-digit number; the checklist
  lists all five types whatever the answers; `email_reminders` is left for 8.11.
- Locale (ADR-0026): a `raindeer_locale` cookie carries the preference so a render needs no API
  call. The callback sets it from `GET /v1/me` only once onboarding is done (registration gives
  every user `fi`, so until the deal screen asks, the browser's language applies); the deal
  screen sets it after `update_preferences`. `request.ts`: cookie, then `Accept-Language`, then
  `fi`. The `shortcut:` from 8.4 is gone.
- The catalog fixture: `docs/api/examples/onboarding-catalog.json`, kept equal to the served
  catalog by `test_queries_agents_examples.py`; the frontend tests every question's text and
  every code's label against it in fi, sv and en. The API sends a question's codes sorted by name,
  so the radios follow the messages' order ("other" last).
- Focus: after Next, Skip or Back it moves to the new question's field (a screen reader reads
  the group's legend with it); after the last answer to the checklist's title.
- Reviewer: nothing blocking. Fixed: a failed background refetch no longer replaces the
  interview with the load error; Back and Skip are disabled while an answer is being saved; a
  refused answer's message is cleared on moving; focus on the checklist; a callback test for the
  cookie rule. Known limits, not fixed: emptying an optional question that has an answer (or
  skipping it) keeps the earlier fact (removing it would be `dismiss_fact`, the owner's call);
  skipped optional questions are asked again after a reload (skips aren't stored); the deal
  screen preselects the rendered locale, not the saved one, so a user who hasn't finished
  onboarding and signs in on another browser sees that browser's language; logout keeps
  `raindeer_locale`; the unchanged check compares JSON (the API's key order matches today);
  the housing utilities question ("on top of the rent") is also asked of owner-occupiers
  (catalog wording, for the owner's content review).
- `shortcut:` comment: no input for a `period` answer (no catalog question asks for one).
- After the review (owner, 2026-11-03): the proxy's `api_unavailable` (502 when the API is down)
  has its own message in `errors.json` instead of "Something went wrong" (found when the deal
  screen's save failed with the API stopped).
- The fi and sv texts in `onboarding.json` and the new `auth.json` keys (questions, code labels,
  where-to-find texts) are the agent's drafts, for the owner's sign-off.
- `just lint test` green (5,748 backend, 170 frontend), `pnpm build` green.

## 8.7 Documents: upload, processing, review

Split (owner, 2026-11-03) into 8.7a (list, upload, processing, detail) and 8.7b (the review),
one session each. Decisions at the plan (owner, 2026-11-03):
- `MissingValueItem` gets `periodic: bool` (the fact key's), so the review asks a month for a
  monthly key and a date for any other when the document's validity is unknown (8.7b).
- The review corrects a decision's authority, benefit, decision date, sent date, delivery method,
  period, amount and income basis; `legal_basis` and `appeal` are shown, not edited (the user
  confirms or dismisses the whole decision) (8.7b).
- The Playwright test starts from an empty case file: it deletes `aino.testi`'s case file
  (`delete_account`) and signs in again (8.7b).
- The HEIC check on a phone or the iOS simulator is the owner's (8.7a). Dropped (owner, 2026-11-03): HEIC isn't a supported type, so a HEIC file gets the 415 message; no phone check for now.

## 8.7a Documents: list, upload, processing and detail
Status: done
Depends on: 8.5, 8.2 (demo worker for manual checks)
Suggested model: opus high
Parallel: yes

- Documents list (`GET /v1/documents`) with status and failure reason; upload by file picker and
  drag and drop (`accept` PDF, JPEG, PNG), the API's 413/415/422/503 shown as messages; duplicate
  upload goes to the existing document.
- Polling while a document is `received` or `parsing`; "processing delayed" when the API says
  `delayed`; retry for `failed` (`retry_document`).
- Document detail (`GET /v1/documents/{id}`): the original file (download), proposed facts and
  decisions, missing values, read only; the review form is 8.7b's.
- ~~Check on a phone (or the iOS simulator) that a HEIC photo arrives as JPEG; note the result.~~ Dropped (owner, 2026-11-03).

Files: `frontend/src/app/(app)/documents/`, `frontend/src/messages/*/documents.json`, tests.

Done when:
- [x] A 415 and a 413 show readable messages, and a duplicate upload opens the existing document
  (tests)
- [x] The list polls while a document is `received` or `parsing` and stops after (tests);
  `delayed` and a failure reason show, and a `failed` document offers retry
- [x] The detail shows the read values with their provenance and links the original file
- [x] axe clean on list and detail (jsdom; the real-browser run is 8.14's)
- [x] ~~The HEIC check is in Notes (owner)~~ — dropped (owner, 2026-11-03): HEIC is not a supported type and gets the 415 message (tested); not checked on a phone

Notes:
- 2026-11-03, Opus 5.5, Parke. `src/app/(app)/documents/`: `upload.tsx` (a label-wrapped file
  input and a drop zone; `POST /v1/uploads` as `FormData` through openapi-fetch's
  `bodySerializer`, which leaves the boundary to the browser; the API's refusal codes from
  `documents.upload.error`, anything else from `errors`; a duplicate opens the document already
  there; several dropped files ask for one at a time instead of uploading any; a `role="status"`
  line says "uploading" and "added"), `document-status.tsx` (status, `delayed`, failure reason,
  retry through `ActionButtons`; `processing` and `POLL_MS`, 3 s), `documents.tsx` (the list,
  refetched while any document is `received` or `parsing`), `[id]/document-detail.tsx` (read
  only: facts with value, validity and provenance badge, decisions with benefit, authority and
  decision date, missing values, the original file as a download link through the proxy).
- Labels: fact keys in `documents.factKey`, nested by category (next-intl refuses dots in keys),
  for the six keys the document specs map; `expenses.large_recent_kind`'s codes and the
  authorities in `documents.json` too. A document still being read shows "New document" instead
  of `unclassified`'s "unrecognised document".
- Test setup: Vitest 5's jsdom fetch shim can't read a jsdom 30 Blob's bytes, so any request
  with a file in its `FormData` failed in tests; `vitest.setup.ts` rebuilds such a body as Node's
  `FormData` (through jsdom's `implForWrapper`), to drop when Vitest catches up.
- Reviewer: nothing blocking. Fixed: the upload's progress and success announced (WCAG 4.1.3),
  the decision date labelled, the pending label dimmed and `aria-disabled`, the shim's versions
  named. Known limits, not fixed: the download link saves the API's JSON error if the file is
  gone or storage is down (`shortcut:` comment); a fact key without a label shows the raw key
  (none today); no `h1` while the detail loads; the drop zone's highlight flickers over its
  children.
- Not run: a live browser check through the proxy (blocked in this session: it reads the test
  user's password from `infra/compose/.env`); 8.7b's Playwright run covers upload to review.
- The fi and sv texts in `documents.json` are the agent's drafts, for the owner's sign-off.
- `just lint test` green (5,748 backend, 182 frontend), `pnpm build` green.

## 8.7b Documents: the review
Status: done
Depends on: 8.7a
Suggested model: opus high
Parallel: yes

- The review form on the document detail that builds `review_document`'s input (ADR-0016):
  confirm, correct or dismiss each proposed value, fill or skip each missing one, confirm (with
  field corrections) or dismiss each proposed decision; the decision's values from
  `GET /v1/decisions/{id}`.
- `periodic` on `MissingValueItem` (backend, `backend/openapi.json` regenerated).
- Recorded detail responses per extracted type in `docs/api/examples/`, checked against their
  models by `test_queries_agents_examples.py`.

Files: `frontend/src/components/review/`, `frontend/src/app/(app)/documents/[id]/`,
`frontend/src/messages/*/documents.json`, `frontend/e2e/documents.spec.ts`, `docs/api/examples/`,
`backend/src/raindeer/queries/documents.py`, tests.

Done when:
- [x] Uploading a golden Aleksi PDF with the demo worker running shows it through `parsing` to the
  review, and submitting the review leaves the document `reviewed` and its facts confirmed
  (Playwright: `e2e/documents.spec.ts` on `just demo-up`, also with `--repeat-each 2`)
- [x] The review form produces a valid `review_document` input for each document type's fixture
  (Vitest against the generated type and a recorded API response: `review.test.ts`; "valid" is
  the TypeScript type and the expected inputs, the backend model is exercised by the Playwright run)
- [x] axe clean on the review (jsdom, every recorded type; the real-browser run is 8.14's)

Notes:
- 2026-11-03, Opus 5.5, Parke. Owner approved at the plan: `value_type` on `MissingValueItem`
  next to `periodic` (the review picks a money field or a code list without a key-to-type table of
  its own); `parseCents` moved to `src/lib/money.ts` with a `centsText` for prefills.
- Backend: `MissingValueItem.value_type` and `.periodic` from the fact key's spec; tests for a
  monthly money key and a one-off code key.
- `docs/api/examples/`: `document-{payslip,incomes-register-extract,invoice,rental-agreement,
  kela-decision}.json` and `decision-proposed.json`, recorded through the integration harness on
  the replayed cassettes (a scratch test, not committed): Aleksi's payslip 2026-09, register
  extract, dental invoice and yleistuki, Iida's rental agreement (its utilities are a missing
  value). Replayed intake gives no missing value with an unknown validity, so that branch is
  tested on a copy of the payslip example with one added.
- `src/components/review/`: `review.ts` (pure: the draft to `review_document`'s input, or the
  ids of the fields without an answer; decision corrections only for the fields the user changed,
  in the API's order; a month for a periodic key's unknown validity, sent as its first day; the
  required decision fields, an end without a start or before it, amounts as `parseCents` reads
  them), `review-form.tsx` (a fieldset per value with confirm, change, remove; a missing value
  with its input, the month or date when unknown, and skip; a decision with keep or remove and its
  fields prefilled from `GET /v1/decisions/{id}`, `legal_basis` and `appeal` shown; fields marked
  after a first send, `role="alert"` for the summary and the API's refusal), `labels.ts` (the
  fact label and value hooks, moved from the detail). The detail shows the review while the
  document is `extracted` and "Review saved." (`role="status"`) after; the read-only parts only an
  extracted document reached (missing values, "To check") are gone.
- e2e: `documents.spec.ts` deletes `aino.testi`'s case file, signs in again, uploads the golden
  payslip, sees it being read, opens it, sends the review and checks the document `reviewed` and
  its fact confirmed. `e2e/support.ts` shares the sign-in with `sign-in.spec.ts`, whose deal-screen
  step looked for a link (a button leading to onboarding since 8.6). `workers: 1`: both specs use
  the one test user, and this one deletes its case file.
- Reviewer: nothing blocking. Fixed: a "change" back to the value read is sent as a confirmation
  (a correction would make the document's value the user's and drop a one-off key's `valid_to`);
  months and dates must exist (`2026-13`, `2026-02-31`); each field says what to enter (WCAG 3.3.3)
  and the € is in the messages and the field's description; the first field without an answer
  takes the focus after a send, "Review saved." after a saved one (the form is gone); the
  authority, benefit and delivery lists are checked against the API's enums; the missing values'
  hint reworded for the review. Not fixed (owner, 2026-11-03): a refusal by the command
  (`month_taken`) shows the generic message and marks no field (`shortcut:` comment).
- `shortcut:` comments: only money and code values have inputs (no document maps another type);
  Safari and Firefox show the month field as text (the format is in its label); every document
  code offered for any code key; the command's refusals not mapped to fields.
- The local stack for Playwright: the owner's `just api` and Next dev stopped (owner's go),
  `just demo-up` run and stopped after.
- `just lint test` green (5,755 backend, 215 frontend), `pnpm build` green, `just e2e` 2 passed.
- The fi and sv texts under `documents.review` are the agent's drafts, for the owner's sign-off.

## 8.8 Now
Status: done
Depends on: 8.5, 8.2 (seeded data)
Suggested model: sonnet medium
Parallel: yes

- `GET /v1/now`: findings inbox, coming up, open deadline count, drafts needing action, reminders,
  benefits summary and expected monthly total when present (hidden when null), layouts after
  `Main.dc.html` and `M_Now.dc.html`.
- Accepting or dismissing a finding and tracking a deadline update the view in place.

Files: `frontend/src/app/(app)/now/`, `frontend/src/messages/*/now.json`, tests.

Done when:
- [x] On the seeded case file Now shows the deadline found on 23 October with Track, the income
  mismatch and the review cards (Playwright on the seed, or Vitest on the recorded response)
- [x] Track moves the deadline from the inbox to coming up without a reload (test)
- [x] An empty case file shows the onboarding prompt, not empty boxes (test)
- [x] Desktop and 360 px layouts match the prototype's structure (screenshots in Notes); axe clean

Notes:
- 2026-11-03, Opus 5.5, Parke. `docs/api/examples/now-seeded.json` and `now-tracked.json`:
  `seed_persona("aleksi")` on the integration harness read at the demo clock, before and after
  `track_deadline` on the found deadline (a scratch test, not committed); checked as `NowView` by
  `test_queries_agents_examples.py`. Seeded Now has two findings (`income_mismatch`,
  `deadline_found` for 2026-10-23), nothing coming up, no benefits (no rules engine before phase 6).
- `now/now.tsx`: the 8.5 components in `Main.dc.html`'s order: the date from `today`, summary
  cards (expected monthly total with its badge, hidden when null; open deadlines with the next
  tracked one as a `DueDate`), the findings with an "N new" pill, then coming up, benefits, drafts
  needing action and reminders (each hidden when empty). One column below `lg`. "In place" is
  `useCommand`'s invalidation of every view. The onboarding prompt shows only when `/v1/file` has
  no fact and the view is empty; a file with facts and nothing new shows the sections' own empty
  lines. `objects.benefitStatus` added for the benefit rows (for 8.12 to reuse).
- Owner decisions (at the plan): the seed reviews every document, so the review card is tested on
  a copy of the recorded response with one `document_review` finding added; not built: the
  prototype's "possibly unclaimed" card, "built from N documents", Undo, the Ask bar (8.13).
  Reminders are titled by `about.type` (the view has no name for the object); finding amounts
  still carry no badge (plain `Money` in payloads, as in 8.5).
- Tests (`now.test.tsx`): the seeded view with Track and the mismatch and no number besides the
  API's (`expectOnlyValues`), the review card's link, Track moving the deadline to coming up and
  the count to 1 without a reload, the empty file's prompt, a file with facts without it, the
  total, benefits and reminders, Finnish with its singular ("1 uusi"); axe on seeded, empty and
  full views.
- Screenshots on `just demo-up` after `just seed aleksi --user aino.testi` (Finnish, his locale),
  taken by a scratch Playwright script that also checked no horizontal scroll at 360 px and
  tracked the deadline on the real stack: `docs/tasks/screenshots/8.8-now-desktop.png`,
  `8.8-now-mobile.png`, `8.8-now-mobile-tracked.png` (the mobile bar sits mid-page in a full-page
  capture). At 360 px the page also shows the open deadlines card, which `M_Now.dc.html` leaves out.
- Reviewer: nothing blocking. Fixed: the empty-file false positive (a file with documents and no
  new finding), the next deadline's date as `DueDate` with its badge instead of plain text, fi and
  sv plurals for "N new", two summary columns instead of three.
- `just lint test` green (5,757 backend, 223 frontend), `pnpm build` green. A first backend run
  failed 125 tests (JWKS and Keycloak stubs on 127.0.0.1): macOS's system proxy (127.0.0.1:10808)
  excepted `localhost` but not `127.0.0.1`, so urllib sent the stub requests to the proxy; green
  with `NO_PROXY=127.0.0.1,localhost` and with the proxy off.
- The owner's `just api` and Next dev were stopped for the screenshots (owner's go) and the demo
  stack stopped after; aino.testi now holds Aleksi's seeded case file with the deadline tracked.
- The fi and sv texts in `now.json` and `objects.benefitStatus` are the agent's drafts, for the
  owner's sign-off.

## 8.9 Timeline and decision detail
Status: done
Depends on: 8.5
Suggested model: sonnet medium
Parallel: yes

- Timeline (`GET /v1/timeline`): deadlines, obligations and draft replies by date, after
  `Timeline.dc.html`; complete or dismiss where the entry's actions allow.
- Decision detail (`GET /v1/decisions/{id}`): authority, benefit, period, amount, income basis,
  legal basis, appeal instructions, each with provenance; corrected fields marked; its deadlines
  with Track; citations linking to the section version (`/v1/corpus/section-versions/{id}`).
- "Draft request" starts the draft type the catalog gives for the decision's `appeal.type`
  (`appeal` or `reconsideration_request`, ADR-0025) from the decision (`create_draft` with the
  source object) and opens it in Drafts.
- Explanation (`GET /v1/decisions/{id}/explanation?locale=`, ADR-0024): the modes as tabs with
  `Claims` (8.5) when ready; when `none` or `failed`, a button sends `request_explanation`. Built
  on `docs/api/examples/explanation-*.json`: the route answers 501 until task 7.12, shown as an
  empty area with no text that reads as an explanation.

Files: `frontend/src/app/(app)/timeline/`, `frontend/src/app/(app)/decisions/[id]/`,
`frontend/src/messages/*/timeline.json`, `…/decision.json`, tests.

Done when:
- [x] The seeded housing allowance decision shows every field with its badge and the deadline
  with Track (test on the recorded response)
- [x] "Draft request" creates one draft of the catalog's type, linked to the decision; a second
  click doesn't create a second (idempotency key per click, tests)
- [x] The explanation renders the ready example, offers the request on `none`, and shows the empty
  area on 501 (tests)
- [x] A citation opens the cited section's text in the right language
- [x] Desktop and mobile layouts after `Decision.dc.html` and `M_Decision.dc.html`; axe clean

Notes:
- 2026-11-03, Opus 5.5, Parke. New recorded examples: `docs/api/examples/decision-seeded.json`
  (Aleksi's housing allowance decision, September's row, its found deadline proposed with Track)
  and `timeline-tracked.json` (after `track_deadline`), from `seed_persona("aleksi")` on the
  integration harness at the demo clock (a scratch test, not committed); checked by
  `test_queries_agents_examples.py`. The seeded decision has no citations (phase 7 writes them),
  so the citation is tested on a copy with one added.
- `decisions/[id]/decision.tsx`: the fields with their badges, each opening the decision's origin;
  dates and amounts carry the view's provenance, the others (authority, benefit, delivery, legal
  basis, appeal) follow `decision_provenance` (`queries/_items.py`): corrected is the user's, and
  marked "corrected by you". Null fields say "not in the document". Its deadlines are
  `DeadlineCard`s (Track, Dismiss). "Draft request" takes the catalog draft type whose
  `spec.sources` has `{decision, appeal.type}` and opens `/drafts/{id}` (that route comes with
  8.10); disabled while pending or after success, so a second click sends nothing. Every spec in
  the catalog is null until 7.9, so the button shows as unavailable on the stack today.
- `explanation.tsx`: headline, then the modes as a group of `aria-pressed` buttons (as the
  prototype's segmented control, no Tabs dependency), `removed_claims` as a note. `none` and
  `failed` offer `request_explanation` (disabled after success); `preparing` polls every 5 s; a
  501 is an empty area and isn't retried.
- `SectionVersionSheet` takes a section version id (the decision's citations have no label); the
  title comes from the fetched version and the text carries `lang` (`fin` → `fi`, `swe` → `sv`):
  the cited version's own language, which is the owner's reading of "the right language".
- Timeline (owner, at the plan): a list grouped by month, not the prototype's lanes (the view has
  no decisions or payments); the API sorts the entries. Links added for the story: Now's
  `deadline_found` card to its decision, the document detail's decisions to theirs.
- Not built: the prototype's "how the amount was calculated" and mismatch panels (phase 6 and
  Now), the scoped chat (8.13), `as_of` and `unresolved_legal_basis` of the explanation.
- Tests: `decision.test.tsx` (14: fields and badges with only the API's values, corrected fields,
  Track, the draft with one POST and one key, no matching type, a catalog error, the explanation's
  states and locale, the citation's sheet and `lang`, Finnish), `timeline.test.tsx` (5), the
  finding card's decision link; axe on each.
- Screenshots on `just demo-up` after `just seed aleksi --user aino.testi` (Finnish), by a scratch
  Playwright script that also followed Now's link to the decision, tracked the deadline and
  checked no horizontal scroll at 360 px: `docs/tasks/screenshots/8.9-decision-desktop.png`,
  `8.9-decision-mobile.png` (the mobile bar sits mid-page in a full-page capture),
  `8.9-timeline-desktop.png`, `8.9-timeline-mobile.png`. The owner's `just api` and Next dev were
  stopped for them (owner's go) and the demo stack stopped after; aino.testi holds Aleksi's
  seeded case file with the deadline tracked.
- Reviewer: nothing blocking. Fixed: no retries on the explanation's 501 (production retries 3
  times), the request button disabled after success, the draft's note also on a catalog error.
- `just lint test` green (5,759 backend, 241 frontend); after the review fixes the frontend's
  lint, typecheck, Prettier and Vitest again (242). Backend run with `NO_PROXY=127.0.0.1,localhost`.
- The fi and sv texts in `decision.json`, `timeline.json`, `provenance.section.loadingTitle` and
  `objects.finding.deadline_found.link` are the agent's drafts, for the owner's sign-off.

## 8.10 Drafts
Status: done
Depends on: 8.5
Suggested model: sonnet medium
Parallel: yes

- `GET /v1/drafts`: list by status, after `Drafts.dc.html` and `M_Drafts.dc.html`; new draft from
  the catalog's draft types.
- Draft detail (`GET /v1/drafts/{id}`, after `docs/api/examples/draft.json`): fields editor from
  the type's spec in `GET /v1/catalog` (`draft-spec.json`; `update_draft_fields`, the API's limits
  shown as messages), drafted fields with their claims (8.5), body and translation read-only when
  present, `text_status` while the drafter runs (`generate_draft_text`, a worker job), status
  steps from `next_statuses` (`advance_draft_status`), reply due date when awaiting a reply,
  discard (`discard_draft`), DOCX and PDF download (`GET /v1/drafts/{id}/export?format=`). The
  drafter and export answer 501 until tasks 7.14 and 7.15; the buttons show that as unavailable.
- "Submitted" asks for confirmation that the user sent it themselves (rAIndeer never sends).

Files: `frontend/src/app/(app)/drafts/`, `frontend/src/messages/*/drafts.json`, tests.

Done when:
- [x] A draft goes drafting → ready → submitted → awaiting reply → answered through the UI, and
  editing a ready draft returns it to drafting as the API does (tests)
- [x] Only the statuses the API lists are offered (test)
- [x] The fields follow the spec; `text_status` shows while drafting; a 501 from the drafter or the
  export shows as unavailable, not as an error page (tests on the examples)
- [x] axe clean; 360 px layout works

Notes:
- 2026-11-03, Opus 5.5, Parke. List and detail are two routes (owner, at the plan): `/drafts`
  groups `GET /v1/drafts` by status in lifecycle order (the API's order within a group) and
  starts a draft of a catalog type without a source (`create_draft`, disabled after success);
  `/drafts/[id]` is the detail, which 8.9's "Draft request" already opens.
- `drafts/[id]/fields.tsx`: the fields in `field_details`' order, typed by the catalog spec: a
  slot's value with its badge (read-only), a drafted field's claims (`Claims`, 8.5) with "Edit:
  <field>" switching to its text, `user_text` as a textarea with the spec's `max_length` (else the
  API's 10,000) and the limit as a hint, a choice from the spec's codes. Save sends only the changed
  fields; on a ready draft a note says saving returns it to drafting (the API does it). Required
  fields are marked, not blocked: the API decides (7.10). The detail waits for the catalog, since
  without the spec choices, limits and "required" would be wrong; a failed catalog is an alert.
  Field names and codes without a message show as the name (they're placeholders until 7.9).
- `drafts/[id]/draft.tsx`: the steps (`aria-current="step"`), one button per `next_statuses`
  entry; "Submitted" opens an inline confirmation that rAIndeer never sends (focus on its "yes",
  back to the opener on cancel, to the next step's button after a step). `submitted_at` with its
  badge, `reply_due` when the API gives one. `text_status`: `preparing` polls every 5 s; `none` or
  `failed` offers `generate_draft_text` for a type with drafted fields. Export downloads the blob
  under the Content-Disposition name. The drafter, export and `discard_draft` (7.7, shown for
  drafting and ready though the view lists no action for it) answer 501: "not available yet" and
  the button disabled, never an alert.
- `Section` moved from `decisions/[id]/` to `components/objects/section.tsx` (two screens use it).
- On the demo stack a reconsideration request gets no reply date (the deadline table has no reply
  period for it), and every catalog spec is null until 7.9, so a draft there has no fields to
  fill: the fields are tested on `draft.json` and `draft-spec.json`. The story's "fill a field"
  waits for 7.9.
- Not built (owner, at the plan): the prototype's copy button, "where to send"
  (`submit_to_codes`) and attachments; a free-form field editor for a type without a spec.
- Tests: `draft.test.tsx` (11: the fields per spec with only the API's values, the whole
  lifecycle with the command bodies and the focus, cancelling the submission, editing a ready
  draft sending only the changed field, a drafted field's edit, the drafter preparing and its 501,
  export and discard 501, the download's name, the catalog error, no spec, Finnish),
  `drafts.test.tsx` (4); axe on each state.
- Screenshots on `just demo-up` as aino.testi (Finnish), by a scratch Playwright script that
  started a reconsideration request, walked it to answered, clicked PDF (unavailable) and checked
  no horizontal scroll at 360 px: `docs/tasks/screenshots/8.10-draft-desktop.png` (the submit
  confirmation), `8.10-draft-mobile.png`, `8.10-drafts-desktop.png`, `8.10-drafts-mobile.png`. The
  live run found the submitted date missing (`{date}` instead of `<date></date>` for `t.rich`),
  fixed and now asserted. aino.testi holds two reconsideration requests (submitted, answered) from
  the runs; the demo stack was stopped after.
- Reviewer: the same date bug (blocking, fixed). Also fixed: the download URL revoked after the
  click's task, the catalog awaited, each "Edit" button named after its field, focus returned when
  a confirmation closes, the confirmation labelled by its question, `Section` shared. Not changed:
  `preparing`'s status region appears with its text (as the explanation's), a `create_draft`
  result without a draft leaves the button disabled.
- `just lint test` green (5,759 backend, 257 frontend). Backend run with
  `NO_PROXY=127.0.0.1,localhost`.
- The fi and sv texts in `drafts.json` are the agent's drafts, for the owner's sign-off.

## 8.11 Your file, provenance and account
Status: done (2026-11-03)
Depends on: 8.5
Suggested model: sonnet medium
Parallel: yes

- `GET /v1/file`: facts by category with validity and provenance; confirm, correct (typed input
  per value type) or dismiss where the actions allow; superseded values reachable from the
  current one.
- Settings: language, plain language, email reminders (`update_preferences`); switching the
  language re-renders without a reload.
- Export (`export_case_file`, downloaded as JSON) and account deletion (`delete_account` after a
  typed confirmation, then sign-out, ADR-0009), with a link to Keycloak's account console for
  the sign-in account itself.

Files: `frontend/src/app/(app)/your-file/` (the route 8.3's shell links), `frontend/src/app/(app)/settings/`,
`frontend/src/messages/*/file.json`, `…/settings.json`, tests.

Done when:
- [x] Correcting a fact shows the new value with "told by you" and the old one as superseded
  (test)
- [x] Export downloads a file; deletion signs the user out, and signing in again shows an empty
  case file (Playwright)
- [x] axe clean

Notes:
- API addition (owner, at the plan, option A): `ProvenanceStep.value`, the fact's value on each
  fact step (None otherwise), so a replaced value can be shown; `GET /v1/file` lists only open
  facts and the chain had no values. `backend/openapi.json` and `schema.d.ts` regenerated;
  `test_queries_provenance.py` asserts the values (onboarding answer, correction and the fact it
  replaced, confirmed agent proposal, `None` on a draft).
- Your file (`/your-file`): facts by category in the registry's order, each with its label, value,
  provenance badge, validity and "waiting for you to check it" when proposed; confirm and dismiss
  through `ActionButtons`, correct through a form with onboarding's `AnswerInput`, `answerOf` and
  `draftOf` (the catalog's question for the key; a key outside the catalog gets a question of its
  own type). A period, or a code outside the catalog, isn't correctable (shortcut comment: no
  document key is one today). The badge takes an optional value formatter, so the provenance
  drawer shows "Value: …" on each fact step, the replaced one included; the other call sites are
  unchanged.
- Labels: `file.factKey` names the onboarding keys and falls back to `documents.factKey` (one
  messages file per screen area, ADR-0026, instead of the plan's move to `objects`). Codes show
  their onboarding labels, a municipality its name in the locale, persons counted.
- Settings (`/settings`, a secondary nav entry under Your file): `PreferencesForm` has a
  `settings` mode with email reminders that sets the locale cookie and calls `router.refresh()`,
  so the root layout renders the new locale without a reload; "Saved." clears on the next change.
  Export: the bundle as `raindeer-case-file.json`. Deletion: the localized word (DELETE, POISTA,
  RADERA) typed, `delete_account`, then a hidden same-origin POST to `/auth/logout`; Keycloak's
  account console (`${issuer}/account`) linked for the sign-in account.
- `useCommand` no longer invalidates the views after `delete_account`: the refetch of `me` with
  the still-valid token registered the subject again before the sign-out (the tombstone keeps no
  `keycloak_sub`). Tested: the deletion makes no `/v1/me` request (fails without the fix).
- Tests: `your-file.test.tsx` (4: categories, values, badges and actions; a correction from a
  document's value to one told by you, the focus on the new row, the drawer's replaced value; an
  invalid value's message and the focus after cancel; the empty file in Finnish),
  `settings.test.tsx` (3: preferences saved and re-rendered in place, the download, the typed
  deletion and sign-out without a refetch); axe on each. `e2e/your-file.spec.ts`: a told value,
  axe (serious and critical) on Your file and Settings, the download's name and content, the
  deletion, Keycloak's logout confirmation, an empty file after signing in again; green with
  `sign-in.spec.ts`. `documents.spec.ts` needs `just demo-up` and wasn't run (a plain `just api`
  was up); its `api` helper moved to `e2e/support.ts`, and its `delete_account` call passed.
- Reviewer: the re-registration after deletion (blocking, fixed); the focus lost after a
  correction (the row remounts with the new fact's id; now the new row's "Correct" takes it,
  through `mutateAsync`), the "told by you" check that couldn't fail (the fixture now starts from
  a document), "Saved." kept after a change, the delete error linked to its input: fixed. Not
  changed: the object URL revoked on the next task (as in 8.10), `field` imported from Drafts.
- Not checked: screenshots and the 360 px width (8.14's pass); `<html lang>` after
  `router.refresh()` in a real browser.
- `just lint test` green (5,759 backend, 264 frontend). Backend run with
  `NO_PROXY=127.0.0.1,localhost`.
- The fi and sv texts in `file.json` and `settings.json` (and `shell.nav.settings`,
  `provenance.value`) are the agent's drafts, for the owner's sign-off.

## 8.12 Benefits, What if and the PWA
Status: done (2026-11-03)
Depends on: 8.5
Suggested model: sonnet medium
Parallel: yes

- Benefits (`GET /v1/benefits`): the list when rows exist (status, amount with provenance, latest
  decision), otherwise an empty state saying benefit status is calculated once the rules are in
  place; links to decisions under Documents.
- What if: the catalog's scenario types listed as coming, saved scenarios (`GET /v1/scenarios`)
  if any; no form, no numbers (phase 6).
- PWA with Serwist: manifest (name, icons, theme from the tokens), service worker caching the
  app shell only (no API responses: the case file stays off the device cache), offline page.

Files: `frontend/src/app/(app)/benefits/`, `frontend/src/app/(app)/what-if/`,
`frontend/src/app/manifest.ts`, `frontend/src/app/sw.ts`, `frontend/next.config.ts`,
`frontend/public/icons/`, tests.

Done when:
- [x] Neither page renders an amount or date that isn't an API field (reviewed; tests on empty
  and filled fixtures)
- [x] Chrome's installability check passes on `pnpm build && pnpm start` (screenshot or
  Lighthouse output in Notes); the service worker caches no `/api/` response (test)
- [x] axe clean

Notes:
- Serwist in configurator mode (owner, at the plan; ADR-0026 amendment 2026-11-03): Next 16
  builds with Turbopack, which the webpack plugin can't join, so `serwist.config.mjs` and
  `serwist build serwist.config.mjs` run after `next build` (the `build` script); `next.config.ts`
  is unchanged. Dev dependencies, pinned: `@serwist/next`, `@serwist/cli`, `serwist` 9.5.13 and
  `esbuild` 0.28.2 (`@serwist/cli`'s peer, approved by the owner mid-task; `allowBuilds:
  esbuild: false`).
- `src/app/sw.ts` precaches the app shell only: the build's static files, `public/` (icons) and
  `/offline` (36 URLs); `precachePrerendered: false`; no `defaultCache` (it caches API and page
  responses); one network-only route, so navigations that fail offline fall back to `/offline`.
  Registered in the root layout in production only (`ServiceWorker`).
- `/offline` sits outside `(app)`, excluded from the auth proxy's matcher (matcher test), and
  shows fi, sv and en at once, each with its `lang`: it is precached once, not per locale.
- Manifest (`src/app/manifest.ts`): name, description from `pwa.json`, `start_url` `/now`,
  `--primary` as theme and `--background` as background colour; icons 192, 512 and maskable 512,
  rendered once from `public/icons/icon.svg` with Playwright's Chromium (no image dependency).
- Benefits (`/benefits`): per row the benefit, its status, the monthly amount and period with
  their badges (the benefit's provenance), the latest decision linked to `/decisions/{id}` with
  its date and badge; a null field is left out; `rules_version` and `basis` not shown. Empty: the
  rules-in-place text and a link to Documents. No query writes benefits before phase 6.
- What if (`/what-if`): the API's four `ScenarioType`s as "Coming" (no catalog specs until phase
  6), saved scenarios by type, status and `created_at`; no form, no numbers.
- Tests: `benefits.test.tsx` (2: filled, with `expectOnlyValues` on the API's amount, period and
  date; empty in Finnish), `what-if.test.tsx` (2: no form and no digits; a saved scenario in
  Swedish), `offline.test.tsx`, four matcher cases in `proxy.test.ts`; axe on each.
  `e2e/pwa.spec.ts` with `playwright.pwa.config.ts` (`pnpm build` and `next start` on 3100;
  `pnpm exec playwright test -c playwright.pwa.config.ts`, local stack up): the worker controls
  the page; Chrome's `Page.getInstallabilityErrors` (CDP; Lighthouse 12 has no PWA audit)
  returns `[]`; after Now, Benefits, What if and Your file load their `/api/v1/*` data, Cache
  Storage holds only `/_next/static/`, `/icons/` and `/offline`; offline, `/timeline` shows the
  offline page; axe (serious, critical) on Benefits, What if and the offline page. Passed
  2026-11-03, again after the review's fixes, with `your-file.spec.ts` and `sign-in.spec.ts`. Checked that it can fail: with a `NetworkFirst` route for `/api/` the spec failed,
  listing `/api/v1/now`, `/benefits`, `/scenarios`, `/catalog`, `/file`.
- Reviewer (nothing blocking), all fixed: the API proxy now defaults to `Cache-Control:
  no-store` when the API sends none (only chat and the provenance query set it), so the browser's
  HTTP cache doesn't keep the case file either (`route.test.ts`); matcher cases `/offlinex` and
  `/offline/x` stay behind sign-in; `NO_UPDATE_NOTIFIER=1` for `serwist build` (its update check
  calls the npm registry); "Try again" reloads the URL that failed (a button, not a link to
  `/now`); a failed registration is caught; the note's status label comes from
  `objects.benefitStatus` as an argument; a decision without a date is tested; Finnish
  `comingTitle` "Pian tulossa", so it differs from the "Tulossa" badge. Not changed:
  `/// <reference lib="webworker" />` makes worker globals visible to the app's types (typecheck
  passes; a separate tsconfig for one file isn't worth it).
- `signInTo` and `expectNoSeriousViolations` moved from `your-file.spec.ts` to `e2e/support.ts`.
- Vitest gotcha: `beforeEach(() => fetchMock.mockReset())` returns the mock, which Vitest runs
  as a teardown (a fetch with no request); the new tests use a block body.
- `just lint test` green (5,759 backend, 278 frontend after the review), backend with `NO_PROXY=127.0.0.1,localhost`.
- Not checked: the 360 px width and screenshots (8.14's pass); installing on a phone.
- The fi and sv texts in `benefits.json`, `whatIf.json` and `pwa.json` are the agent's drafts,
  for the owner's sign-off.

## 8.13 Chat panel against phase 7's contract
Status: done (2026-11-04)
Depends on: 8.5, 8.3's stream confirmation (the contract is on `main` since M1, merged in
2026-11-02)
Suggested model: opus high

- Scoped chat panel (side panel on desktop, sheet on mobile, after `Decision.dc.html`): the
  object in view sent with the question; streamed text, citations, tool calls and object cards
  rendered with 8.5's components; proposals shown as findings to confirm, never as done.
- Streams through the 8.4 proxy unchanged; tested on `docs/api/examples/chat-{answer,referral,
  error}.sse` (ADR-0023 amendment); the thread from `data-user-message` used for the next question,
  earlier threads from `GET /v1/chat/threads?context_type=&context_id=`; a cut-off stream retried
  with the same `Idempotency-Key`; `POST /v1/chat` answers 501 until task 7.13. The AI disclosure
  line (AI Act Art. 50) visible in the panel.
- Wiring to the live agents and the Aleksi chat step belong to the alignment session.

Files: `frontend/src/components/chat/`, `frontend/src/messages/*/chat.json`, tests.

Done when:
- [x] A recorded stream renders text, a citation and an object card of each type phase 7's
  contract defines (tests)
- [x] The request carries the object in view (test)
- [x] An agent proposal renders as something to confirm and calls no command by itself (test)
- [x] Keyboard and screen-reader use of the panel: focus moves to new answers politely
  (`aria-live`), axe clean

Notes:
- `ChatPanel` (`src/components/chat/chat-panel.tsx`), mounted on the decision page only (the
  prototype's "Ask about this decision"); the title takes the context type, so a document or
  draft page needs one line each. From `xl` an `aside` beside the page; below it a sticky button
  above the bottom bar opening a bottom sheet. Both share one `useChat` under one
  `AssistantRuntimeProvider`. The decision page's wrapper is flex below `xl` (a sticky grid item
  only sticks within its own row) and a grid from `xl`.
- assistant-ui renders the messages (`useAISDKRuntime`, `MessagePrimitive.Parts` by name: `tool`
  as a line from `chat.tool`, `answer` with 8.5's `Claims`, the referral from `chat.referral`, the
  removed count and the object cards). The composer is a plain form calling
  `sendMessage(…, { body: { thread_id } })`: the thread goes in the body, which assistant-ui's
  composer can't pass. No suggested questions (nothing to source them from).
- Object cards from references only, no fetch: the type's label, a link to its page (decision,
  document, draft to their detail; deadline and obligation to Timeline; fact to Your file; benefit,
  scenario, finding to their lists; the other `ObjectType`s unlinked) and "Where this comes from"
  (`ProvenanceDrawer`). A `finding` is looked up in `/v1/now` (the Now page's query key) and
  rendered with `FindingCard`, so an agent's proposal shows Accept and Dismiss and runs nothing
  until clicked; a finding Now no longer lists is a plain card.
- History: the object's latest thread (`GET /v1/chat/threads?context_type=&context_id=`, sorted by
  `last_message_at` on the client, since the contract doesn't order it), then its detail, as the
  chat's first messages; only answered turns are kept (a failed one is left out). A refusal (501
  until 7.13) starts an empty chat. The history is read once: a later refetch (a command's
  invalidation, window focus) doesn't remount the chat mid-turn (test; the reviewer's blocking
  finding).
- Retries, as open in ADR-0023's 2026-11-03 amendment: a refused request (`APICallError`: 501,
  409, …) or a cut-off stream resends under the same key and body (`regenerate`); a stream `error`
  (`agent_failed`, `model_unavailable`, `budget_exceeded`) drops the failed turn and asks the
  question again under a new key, in the thread from `data-user-message`. Refusals show
  `errors.*` (`not_implemented`: "This is not available yet.").
- Accessibility: the thread is `role="log"` (polite); the verified answer arrives whole and is
  announced; progress in a `role="status"` line; focus stays on (and returns to) the question
  after Enter, Ask and Try again; AI disclosure line under the composer. axe clean on the aside,
  the cards and the sheet. `errorCode` exported from `use-command.ts` for the refusal's code.
- Tests (`chat-panel.test.tsx`, 12): the recorded answer (claims, the slot's date and badge, the
  `938/2014 34 §` citation, three tool lines, decision and deadline cards, the request body with
  the context, axe); a card per chat context type plus one unlinked type; a proposal with no
  command fetched; the referral in Finnish; a failed turn asked again under a new key in its
  thread (Swedish); a cut-off stream and a 501 resent under the same key and body; the keyboard;
  a refetch that finds the new thread; a failed turn left out of the history; the sheet. Checked
  that they can fail: swapping either retry path, or dropping the history latch, fails its test.
- Reviewer: one blocking (the remount above) and these, all fixed: threads sorted on the client;
  focus kept after Ask and Try again (Ask stays enabled, `submit` ignores an empty or busy
  question); no `aria-busy` on the log (it can suppress the answer's announcement); the sticky
  button in flex, not grid; the sheet without a description that repeated the intro; "The answer
  didn't come through" for both a cut-off and a failed fetch; the tests above for the keyboard, the
  failed turn in history, the refusal's retry and an unlinked type.
- For the alignment session (Tim, 7.13): the contract doesn't order `GET /v1/chat/threads` (the
  client sorts); an agent's proposal is expected among `data-answer`'s `objects` as a `finding`
  (a finding only in a `data-tool` part shows no card); command tools' names need `chat.tool`
  texts (they show "Looked something up" until then); an unknown stream error code is resent
  under its key. The catalog citation's own label (`claims.tsx` shortcut) waits for
  `docs/catalog/referrals.yaml`.
- `just lint test` green (5,759 backend, 290 frontend), backend with `NO_PROXY=127.0.0.1,localhost`;
  `pnpm build` passes.
- Not checked: the panel in a real browser (layout at 1280 and 360 px, the sticky button above the
  bottom bar) and with a screen reader (NVDA, VoiceOver); both for 8.14's pass.
- The fi and sv texts in `chat.json` are the agent's drafts, for the owner's sign-off.
- After the commit, looking for the panel on the stack (aino.testi seeded with `just seed aleksi
  --user aino.testi`, Playwright screenshots on the owner's Next dev): the history queries
  retried a 501 three times (the app's `QueryClient` defaults, about 7 s) behind "Loading earlier
  questions…", so they now fail fast on an HTTP status and retry a network error once (reviewer)
  (a failed history starts an empty chat; the tests turn
  retries off, so they didn't catch it); at 1280 px the decision page's two columns beside the
  aside cut the deadline card's buttons, so the page is one column from `xl` and two again from
  `2xl`. Checked at 360, 1100, 1280 and 1600 px: the aside from `xl`, the sticky button above
  the bottom bar below it, no horizontal scroll at 360 px. The decision page is hard to find (the
  finding card's "Open the decision" doesn't look like a link): noted under 8.14 (owner).

## 8.14 The Aleksi story end to end, accessibility pass and wrap-up
Status: implemented (2026-11-04); done once CI is green on the phase PR
Depends on: 8.6–8.13 (the live agents are the alignment session's)
Suggested model: opus high

- Playwright story on the demo stack (fixed clock, replayed worker) as in the phase criterion,
  as `aino.testi`, ending with account deletion so it can run again.
- axe on every page and dialog the story visits, at 1280 px and 360 px; fix what it finds.
- Swedish and Finnish strings collected for the owner's sign-off (list in Notes).
- Phase criteria ticked with evidence; `docs/implementation-plan.md` Phase 8 outcome line;
  hand-off notes for the alignment session (what the chat panel expects, open gaps).

Files: `frontend/e2e/aleksi.spec.ts`, fixes across `frontend/src/`, `docs/tasks/phase-8.md`,
`docs/implementation-plan.md`.

Done when:
- [x] `just e2e` passes the story twice in a row on one stack
- [x] axe reports no serious or critical violation (report in Notes)
- [x] Every phase criterion above ticked with evidence, or left open with the reason
- [ ] CI `frontend` and `backend` green on the phase branch; PR opened by the owner — open: the
  owner pushes `phase-8/frontend` and opens the PR

Notes:
- To fix here (owner, 2026-11-04, found looking for 8.13's chat panel): the links inside finding
  cards don't look clickable. `linkClass` in `frontend/src/components/objects/finding-card.tsx`
  is only `w-fit text-sm font-medium`: no colour, no underline, so "Open the decision" (Deadline
  found), "Review decision" (New decision) and "Review document" (document review) read as bold body
  text. A link must be told apart from text by more than weight (WCAG 1.4.1); give them the app's
  link style. To decide in this task too: a deadline on Timeline has no link to its decision, so
  Now's finding and the document's page are the only ways to the decision page and its chat.
- 2026-11-04, Opus 5.5, Parke. `frontend/e2e/aleksi.spec.ts` on `just demo-up` as aino.testi:
  it deletes what an earlier run left (`delete_account` through the proxy), then signs in to the
  deal screen, answers onboarding (each question: skip if offered, else the first choice, a
  municipality or a small number), uploads `aleksi-housing-allowance-revised.pdf`, waits for the
  replayed intake and sends the review, then Now, the decision and its chat sheet, tracking the
  deadline, Benefits, What if, Timeline, a draft through ready to submitted, Your file and a
  value's provenance, Settings in Finnish, the export (it holds `housing_allowance`), and the
  deletion in the UI with Keycloak's logout. About 12 s a run.
- Deviation from the phase criterion (owner, at the plan): the decision's own draft waits for
  tasks 7.5 (the letter names a reconsideration, not the `appeal` the act gives) and 7.9 (every
  catalog spec is null, so no type matches the appeal route and no field can be filled). The
  story checks "Draft request" is disabled with "Drafting this request isn't available yet."
  (`shortcut:` comment) and starts a reconsideration request from Drafts instead. Task 8.15
  starts it from the decision, fills a field, then marks it ready and submitted (7.5–7.10 reached
  `main` in PR #9, 2026-11-04).
- Now shows `deadline_found` but no `new_decision`: `review_document` adds one only when the
  letter revises an active decision of the same benefit (`_settle_revisions`), and Aleksi has
  only the revised letter. The one letter gives two decision rows (its two periods).
- Fixes from the pass: the links in finding cards and entry cards (owner's note above) share
  `linkClass` in `entry-cards.tsx`, the primary colour with an underline; Timeline and Now's
  "Coming up" link a deadline to its decision from `source_decision_id` (owner, at the plan;
  the existing "Open the decision" text, no new string), the decision page's own card doesn't;
  Drafts overflowed at 360 px (the type select's longest option widened the grid's implicit
  column): `grid-cols-[minmax(0,1fr)]` below `lg`.
- axe report (`@axe-core/playwright` 4.14.0, Chromium, `check()` at 1280×720 and 360×780): no
  serious or critical violation on the welcome screen, onboarding (the first question of each
  input kind: number, choice, municipality, date), the checklist, Documents, the document review, Now, the decision page (with the chat aside at
  1280 px), the chat sheet (360 px), Benefits, What if, Timeline, Drafts, the draft detail with
  the submit confirmation open, Your file, the provenance drawer and Settings in Finnish. The one
  violation found, `color-contrast` on the chat sheet's "Ask", was axe reading the sheet mid
  fade-in: `expectNoSeriousViolations` now waits for running animations and names the failing
  elements, with a 5 s limit (the app has no looping animation). No element extends past the
  viewport at 360 px on those screens, the chat sheet included. Minor and moderate results not
  collected. Not checked by axe: a reviewed document's detail, Keycloak's own pages.
- Phase criterion "no amount, date or deadline produced by the frontend", reviewed: `format.ts`
  formats API values only; `parseCents` and the review's date check parse what the user types
  (sent to a command, which validates); `Date.now()` only times the session refresh. Days
  remaining come from the API's `days_remaining`.
- For the owner's sign-off, fi and sv, all 17 files in `frontend/src/messages/{fi,sv}/` are the
  agent's drafts (578 strings each): `auth` 16, `benefits` 11, `chat` 22, `decision` 40,
  `documents` 95, `drafts` 50, `errors` 8, `file` 25, `now` 23, `objects` 85, `onboarding` 63,
  `provenance` 85, `pwa` 4, `settings` 17, `shell` 12, `timeline` 5, `whatIf` 17. Tasks 8.3–8.13
  name which they added; 8.14 added none.
- Hand-off for the alignment session (with 8.13's notes for Tim):
  - The chat panel expects phase 7's stream as recorded in `docs/api/examples/`; `GET
    /v1/chat/threads` and the agents answer 501 now, and the panel starts an empty chat.
  - An agent's proposal shows a card only as a `finding` in `data-answer`'s `objects`; command
    tools need `chat.tool` texts; the catalog citation label waits for
    `docs/catalog/referrals.yaml`.
  - The drafter and export (7.14, 7.15) and `discard_draft` (7.7) show "not available yet".
  - A `new_decision` step in the story needs a persona
    with an earlier letter.
  - Not checked: a screen reader (NVDA, VoiceOver) on any screen; installing on a phone.
- `just e2e` twice in a row on one stack (`just up`, `just demo-up`, Playwright's own `next dev`):
  4 passed each time (aleksi, documents, sign-in, your-file), about 19 s a run. The owner's
  `just api` and `next dev` on 8100 and 3100 were stopped for it (owner, 2026-11-04).
- Reviewer: nothing blocking. Fixed: the animation wait's limit, axe on each onboarding input
  kind, the overflow check on the chat sheet, SVG class names in the overflow report, a test for
  no decision link (the decision page's own card, a deadline without a source). Not changed: the
  upload's "Waiting to be read" check could miss a very fast replay (as in `documents.spec.ts`).
- `just lint test` green (5,759 backend, 291 frontend). Backend run with
  `NO_PROXY=127.0.0.1,localhost`.

## 8.15 Drafts on phase 7's draft API (7.7–7.10)
Status: done (split into 8.15a and 8.15b, owner, 2026-11-04; both done)
Depends on: 8.14; PR #9 on `main` (7.4–7.11, merged 2026-11-04)
Suggested model: opus high

Phase 7 changed the draft API after M1 (Tim's summary, 2026-11-04; `docs/api/examples/README.md`
"Changes since M1", ADR-0008 amendment 2026-11-04, ADR-0025). Planned 2026-11-04 (owner): the
drafts part was merged to `main` early (PR #9) so phase 8 adapts before its PR.

- Merge `main` into `phase-8/frontend`: `STATUS.md` and ADR-0023 conflict (both amendments
  kept); regenerate `schema.d.ts`; `just migrate` for migration 0008 (`drafts.language`; the agent
  runs it, owner, 2026-11-04). `just demo-up` replays the cassettes 7.5 recorded under
  `DEFAULT_EXTERNAL_ALIASES`: drop its `RAINDEER_LLM_EXTERNAL_ALIASES=raindeer-ocr` if the replay
  misses (check live).
- Texts in fi, sv and en: `draftType.appeal`, `draftStatus.discarded`, `action.discard_draft`,
  the draft's letter language, each 422 type of `create_draft` and `update_draft_fields`, and
  `proposal_outdated`. 422 bodies are `{"detail": [{"loc": [...], "type": ...}]}`: `errorCode`
  reads them by location and type instead of `invalid_input`.
- Decision page: offer the draft only when a catalog spec has a source with `object_type`
  `decision`, `appeal_type` null or the decision's `appeal.type`, the decision's benefit in
  `benefits`, and the decision `active` or `superseded`; `create_draft` without `type` (the
  server picks it from the appeal route) and without `language` (the server's default: the
  user's locale if fi or sv, else fi; owner, 2026-11-04: no language picker).
- Drafts: "Start a draft" lists only types with a spec and no sources (`data_request` today);
  each draft shows its letter language. Draft detail: limits from the spec, the 20,000-character
  total as a hint, a choice cleared with `""`, each `fields.<name>` 422 at its field and the
  others (`fields`, `draft_id`) above the form, `body` as the letter preview (never built on the
  client), `discard_draft` from the view's actions back to `/drafts`, `discarded` never offered as
  a step. Finding cards: a 409 `proposal_outdated` on Accept says so and leaves Dismiss.
- The story as the phase criterion says: the appeal started from Aleksi's decision, a field
  filled, ready, submitted (the Drafts detour and its `shortcut:` comment removed).

Files: `frontend/src/app/(app)/decisions/[id]/decision.tsx`, `frontend/src/app/(app)/drafts/`,
`frontend/src/components/objects/`, `frontend/src/lib/api/`, `frontend/src/messages/*/`,
`frontend/e2e/aleksi.spec.ts`, `justfile`, `docs/tasks/phase-8.md`, `docs/implementation-plan.md`.

Done when:
- [ ] `main` merged; `just lint test` green, `schema.d.ts` matching `backend/openapi.json`
- [ ] The decision page offers the draft exactly when a spec's source matches, and starts it
  without a type (tests on the served spec in `docs/api/examples/draft-spec.json`)
- [ ] Each 422 type of the two commands shows a readable message at its field or above the form,
  in fi, sv and en (tests); `proposal_outdated` and `discard_draft` work as above (tests)
- [ ] `just e2e` passes the story with the appeal from the decision twice in a row; the phase
  criterion's first item ticked with that evidence
- [ ] axe clean on the changed screens at 1280 and 360 px (the story's `check()`)

Notes:
- If it doesn't fit one session: 8.15a (merge, types, texts, starting drafts, demo stack, story)
  and 8.15b (field errors, discard, `proposal_outdated`).
- The fi and sv texts added here are for the owner's sign-off with the rest (8.14 Notes).

## 8.15a Drafts on phase 7's draft API: merge, starting drafts and the story
Status: done
Depends on: 8.14; PR #9 on `main`
Suggested model: opus high

8.15's merge, types, texts, starting drafts (decision page and Drafts), the letter language on
drafts, the demo stack and the story. Decisions at the plan (owner, 2026-11-04):
- The decision page offers the draft only for a spec source whose `appeal_type` equals the
  decision's `appeal.type` (not "null or equal"): `create_draft` without `type` gets the type from
  the appeal route, so a source without an appeal type (`change_report`) would offer a button the
  server then refuses (`benefit_not_covered`, say).
- Labels for every field and code of the four served specs, in fi, sv and en.
- 422s show the first problem's type as the form's message; at their fields in 8.15b.

Done when:
- [x] `main` merged; `just lint test` green, `schema.d.ts` matching `backend/openapi.json`
- [x] The decision page offers the draft exactly when a spec's source matches, and starts it
  without a type and language (tests on the served spec in `docs/api/examples/draft-spec.json`)
- [x] "Start a draft" lists only types with a spec and no sources; each draft shows its letter
  language (tests)
- [x] The texts of 8.15 in fi, sv and en; a 422 of `create_draft` or `update_draft_fields` shows
  its type's message (test)
- [x] `just e2e` passes the story with the appeal from the decision twice in a row; the phase
  criterion's first item ticked with that evidence
- [x] axe clean on the changed screens at 1280 and 360 px (the story's `check()`)

Notes:
- 2026-11-04, Opus 5.5, Parke. `main` (PR #9, 7.4–7.11) merged in `c606ad7`: `STATUS.md` and
  ADR-0023 kept both sides; `openapi.json` regenerated unchanged, `schema.d.ts` regenerated;
  migration 0008 run by the agent on the dev database.
- `errorCode` names a 422 `[{loc, type}]` by its first problem's type when `errors` has a message
  for it (17 new codes: the ADR-0008 amendment's 16 and `proposal_outdated`), else
  `invalid_input`. A Pydantic `missing` or `too_long` reads with the same generic wording.
- Decision page (`decision.tsx`): offered for an `active` or `superseded` decision when a spec's
  source takes decisions with its appeal type and its benefit; `create_draft` sends
  `source_object` alone. Drafts: "Start a draft" lists types with a spec and no sources
  (`data_request`); the list and the detail show the letter language (`letterLanguage`, with an
  `en` text since the type is `Locale`). The steps leave out `discarded` (the API never lists it;
  the type requires the filter, ahead of 8.15b).
- Found live: a new draft's `field_details` is empty and untyped (`load_draft` lists the stored
  fields with `kind` null; the spec-typed view is 7.14's, per 7.10's notes), so the appeal had
  nothing to fill. Owner, at the find: the editor (`fields.tsx`) lists the spec's fields in its
  order, typed by the spec, the view's entries merged by name, a slot without its value left out
  (`shortcut:` comment), only while the view has no `spec_version`: 7.14 sets it with the typed
  fields, which turns the merge off. Frontend only, so the phase 7
  merges don't touch it. For Tim (7.14): a user may have written `demand` or `grounds` before the
  drafter exists (`user_edited`).
- `just demo-up` sets `RAINDEER_LLM_EXTERNAL_ALIASES` to every alias instead of `raindeer-ocr`:
  7.5's cassettes were recorded under `DEFAULT_EXTERNAL_ALIASES` (every alias), and the old
  setting missed classify's (`llm.cassette_miss`), checked live. Set explicitly so a shell or
  `.env` with the local mapping's `raindeer-ocr` doesn't bring the miss back.
- Texts (fi, sv, en): the 17 error codes, `draftType.appeal`, `draftStatus.discarded`,
  `action.discard_draft`, `letterLanguage`, labels for every field and code of the four specs
  (the unused `income_basis` label removed). The fi and sv texts are the agent's drafts, for the
  owner's sign-off; the reviewer's point for it: fi "Hylätty" / "Hylkää luonnos" can read as
  "rejected" in a Kela context ("Poistettu" / "Poista luonnos"?), sv "Kastad" ("Borttagen"?).
- Signed off by the owner 2026-11-04 with the rest of phase 8's fi and sv texts; the discard words
  changed: fi "Poista luonnos" / "Poistettu" / "Kyllä, poista", sv "Ta bort utkastet" /
  "Borttagen" / "Ja, ta bort".
- Story (`aleksi.spec.ts`): "Draft request" on the decision opens the appeal ("Letter in
  Finnish": the locale is en, so the spec's first language), "In your own words" filled and saved
  (waiting for the command's response: an edit landing after "ready" would reopen it), ready,
  submitted, the field shown as saved; later the appeal under "Submitted" in Drafts. The Drafts
  detour and its `shortcut:` comment removed. `check()` (axe and no overflow at 1280 and 360 px
  where the story sets it) on the draft, its submit confirmation and Drafts.
- `just e2e` twice in a row on one stack (`just up`, `just demo-up`, Playwright's `next dev`): 4
  passed each time (aleksi about 14 s).
- Reviewer: nothing blocking. Fixed: the save wait above, fi and sv `proposal_outdated` matched to
  the dismiss button ("Ohita", "Avfärda"), two stale comments. Not changed: "Drafting this
  request isn't available yet." also for a decision no spec covers (8.15b may word it).
- Second review (the field merge and `demo-up`): nothing blocking; fixed: the merge gated on
  `spec_version` null, the aliases set explicitly (above); `just e2e` again after: 4 passed, no
  cassette miss. Not changed: on a submitted draft an empty optional field shows its label only.
- `just lint test` green (6,765 backend and 1 xfailed, 300 frontend). Backend run with
  `NO_PROXY=127.0.0.1,localhost`.

## 8.15b Drafts on phase 7's draft API: field errors, discard, outdated proposals
Status: done
Depends on: 8.15a
Suggested model: opus high

The rest of 8.15: the 20,000-character total as a hint, a choice cleared with `""`, each
`fields.<name>` 422 at its field and the others (`fields`, `draft_id`) above the form, `body` as
the letter preview, `discard_draft` from the view's actions back to `/drafts`, `discarded` never
offered as a step (8.15a filters it from the steps, as the types require), and a 409
`proposal_outdated` on a finding's Accept saying so and leaving Dismiss.

Done when:
- [x] Each 422 type of the two commands shows a readable message at its field or above the form,
  in fi, sv and en (tests); `proposal_outdated` and `discard_draft` work as in 8.15 (tests)
- [x] axe clean on the changed screens at 1280 and 360 px — in jsdom only; no browser run at
  either width (owner, 2026-11-04: no e2e, no screenshots; Notes)

Notes:
- 2026-11-04, Opus 5.5, Parke. Owner approved the plan, with a text for a decision no draft can
  start from ("No draft can be started from this decision."; "isn't available yet" stays for a
  catalog that fails to load) and without e2e or screenshots.
- `ApiError.problems`: a 422's `[{loc, type}]` (places and types only, never values);
  `problemKey` names one by its type, else `invalid_input`. `fields.tsx` shows each
  `["body", "fields", name]` problem at that field (the text under it, `aria-invalid` and
  `aria-describedby` on the input; under the value for a slot or claims), the others above the
  form in one `role="alert"`, which adds the `invalid_input` summary whenever a problem is at a
  field, so the announcement covers those too. A refusal without problems (a 409, say) shows its
  code's message there. The alert moved from below the Save button to above the fields.
- The 20,000-character total as a hint by Save (`fields.total`; the backend's `DRAFT_TEXT_LIMIT`,
  which the API doesn't serve). A choice clears with "" through "Choose", as it already did
  (test). `body` is the letter preview as served, re-rendered by the API on each save (test).
- Discard: shown when the view lists `discard_draft` (the API does for drafting and ready;
  `docs/api/examples/draft.json` predates 7.7 and lists none, for Tim). On success `useCommand`
  marks the views stale without refetching (`refetchType: "none"`: the discarded detail answers
  404), the page goes to `/drafts`, which loads fresh, and the draft's query is removed so Back
  shows its 404 instead of the cached draft. `discarded` is never a step (test).
- `proposal_outdated` on Accept: `ActionButtons` already showed its message since 8.15a's texts,
  and Dismiss is its own button; `action-buttons.test.tsx` runs both against the real command.
- axe: `violations()` (jsdom) clean on each new error state and the Accept refusal; no browser
  run at 1280 or 360 px (owner, at the plan). The changes add text lines inside the existing
  flex columns, no new widths.
- Texts (fi, sv, en): `drafts.fields.total`, `decision.appeal.noDraft`; fi and sv the agent's
  drafts, for the owner's sign-off.
- Reviewer: nothing blocking. Fixed: Back after a discard (the query removed), the summary for
  mixed problems, the slot test asserting the place, a 409 test. Not changed: the error under a
  drafted field's claims isn't tied to its "Edit" button; "All texts together" is loose (the
  backend counts slot and choice strings too).
- `just lint test` green (6,765 backend and 1 xfailed, 318 frontend). Backend run with
  `NO_PROXY=127.0.0.1,localhost`.
