# Showcase: the live stack

A second rAIndeer stack beside the replayed demo, so the showcase can show the solution with no
recording: live model calls for the agents and for reading documents. Planned and approved by the
owner on 2026-11-21. Committed on `phase-13/quick-wins`, so it reaches `main` with phase 13's
pull request (owner, 2026-11-21: the dev and test databases are at phase 13's migration 0014,
which a branch from `main` lacks).

Decisions (owner, 2026-11-21, all as recommended):
- A task file of its own (L.1); no ADR: a second database in the existing
  Postgres, not a new service.
- `RAINDEER_SYNTHETIC_DATA_ONLY=true` on the live stack, so scans and photos are read too; the
  rule is that only TEST letters are uploaded, by the presenter. Sign-up stays open, so a
  visitor's real photo would leave unredacted: the runbook says so. Corrected at review
  (2026-11-21): with `RAINDEER_INTAKE_IMAGE_PATH=ocr`, scans and photos go only to `raindeer-ocr`,
  approved for unredacted images (ADR-0017), so they are read with or without the flag; it
  matters only for the vision path, which this stack doesn't use. Kept as approved; the owner
  may drop it.
- The frontend as a production build (`next build`, `next start -p 3200`).
- The owner adds the three 3200 URIs to Keycloak's `raindeer-web` client in the admin console (no
  realm delete); the realm file gets the same URIs.
- No reset recipe: its accounts are real sign-ups; the database can be dropped after the event.

## L.1 Run a live stack beside the demo
Status: done (2026-11-21)
Depends on: owner: Keycloak's `raindeer-web` client accepts `http://localhost:3200`
Suggested model: opus medium

- `just live`: the API on 8200, the worker, and the frontend on 3200 (a production build), on the
  database `raindeer_live`, with no fixed clock, no cassettes and the replay mode `live`.
- In `live` itself: creates `raindeer_live` (with `vector`) if it's missing, as the `postgres` user in
  the container, then migrates it; on first use syncs the corpus from the recorded fixtures and
  seeds the parameters. The database URL is the configured one with the database name swapped.
- The readiness check (`raindeer.evals.demo ready`) takes the API's and the frontend's URLs, so
  both stacks use it.
- `init.sh` creates `raindeer_live` on a fresh volume; the realm file lists the 3200 URIs.
- The runbook's "The live stack", the ports in `docs/local-environment.md`, the owner's Keycloak
  step in `docs/owner-checklist.md`.

Files: `justfile`, `backend/src/raindeer/evals/demo.py`, its tests,
`infra/compose/postgres/init.sh`, `infra/keycloak/realm-raindeer.json`, `docs/showcase.md`,
`docs/local-environment.md`, `docs/owner-checklist.md`.

Done when:
- [x] `just lint test` passes; the readiness check's URL options are tested (the owner had the
  full suite green on the phase 13 branch; for this change Ruff, format and mypy on what it
  touched, `test_demo.py` and `test_realm_sign_in.py` 21 passed, ShellCheck on `init.sh` and on
  the rendered recipe)
- [x] `just live` starts beside `just demo`, and both answer: the demo on 3100 replayed, the live
  stack on 3200 (2026-11-21: `/health` and `/auth/error` 200 on all four ports; the demo's
  readiness check found exactly one worker in `raindeer`)
- [x] A new account signs up on 3200 and a TEST letter from `evals/fixtures` is read live; the
  spend is noted from the gateway's counter — signed up and read live 2026-11-21 (below); the
  counter read 26.6684 USD (owner, 2026-11-21), against 26.6581 at task 9.6, so the check cost
  at most 0.0103 USD (anything else since 9.6 included); 32.1692 USD left under the cap
- [x] The runbook says how to start it, which letters to use, what it costs, and to use one
  browser profile per stack (`docs/showcase.md`, "The live stack")

Notes:
- Committed on `phase-13/quick-wins` (owner, 2026-11-21) after a branch from `main` couldn't
  run `just demo` or the backend tests: the dev and test databases are at phase 13's 0014.
- First start: `raindeer_live` created, migrated, the corpus synced from the fixtures and 46
  parameters seeded, no model call; later starts skip them. The frontend build once failed on
  stale `.next/dev/types` left by a branch switch (removed; `next dev` writes them again).
- Live check (2026-11-21): a throwaway account `live.testi.3b4ace@example.com` signed up on
  3200 in the in-app browser and reached the welcome page; `aleksi-payslip-2026-09.scan.pdf`
  uploaded for it through the API (`POST /v1/uploads` on 8200): one `/v1/ocr` and two
  `/v1/chat/completions` calls on the gateway, all 200, no cassette miss or refusal, read as a
  payslip on `ocr_hosted` with 0 issues. The account stays in the shared realm; delete it in the
  admin console when no longer needed.
- Review (`reviewer`): nothing blocking. Applied: the cookie reason (signing in on one stack
  signs the other in as the same account), the privacy wording (scans go to the approved OCR
  alias whatever the flag), the clock and cassettes emptied over `.env`, each psql result
  assigned before its test, `CREATE EXTENSION` on every start, `next start` on the loopback, the
  port message, a runbook line for an interrupted first start.
- Not verified: an upload through the UI's file picker on 3200 (the in-app browser can't attach
  files); a live answer from the chat or What if on this stack.

## L.2 The live stack leads the showcase
Status: awaiting the owner's look at the name on 3200 (criterion 3); the rest done (2026-11-22)
Depends on: L.1
Suggested model: opus medium

Decisions (owner, 2026-11-22, all as recommended): the live stack is the showcase's default and
the replay its standby, for when the spend should stop (ADR-0027, amendment 2026-11-22); the live
stack takes the demo's fixed clock instead of today (changes L.1's decision), so the story's
deadline and the seeded files read as in the runbook; one `just demo-reset` resets every running
stack; the runbook drops its "live fallback" section, the `demo-live` recipe stays. Added by the
owner to the same task: the signed-in name in the account menu and in Settings, and the runbook's
steps for an Android phone.

- `just live` seeds `eero.testi`, `anna.testi` and `iida.testi` into `raindeer_live`, with the
  fixed clock `2026-10-05T09:00+03:00` (shared with `just demo` as `demo_now`).
- `just demo-reset` resets the live stack when its API answers on 8200 (the seed on
  `raindeer_live`) and the replay when 8100 answers; it fails when neither runs.
  `raindeer.evals.demo reset` takes `--api-url` and `--web-url`, as `ready` does.
- The account menu's button shows the signed-in first name, and the menu, the "More" sheet and
  Settings' account card the full name and email, read on the server from the session's access
  token (Keycloak's `profile` and `email` claims); `GET /v1/me` and the API are unchanged.
- `docs/showcase.md`: the live stack first, "Switching to the replay", "On an Android phone".

Files: `justfile`, `backend/src/raindeer/evals/demo.py`, its tests,
`frontend/src/lib/session/account.ts`, `account-provider.tsx`, their test,
`frontend/src/app/(app)/layout.tsx`, `frontend/src/components/shell/user-menu.tsx`,
`frontend/src/app/(app)/settings/account.tsx`, their tests, the `shell` and `settings` texts (fi,
sv, en), `docs/showcase.md`, ADR-0027.

Done when:
- [x] Ruff, format and mypy on what it touched; `test_demo.py`; the frontend's lint and typecheck;
  the touched Vitest files; ShellCheck on the rendered recipes (2026-11-22: `test_demo.py`'s reset
  and ready tests 9 passed, `just lint-frontend` green, Vitest 52 passed in the shell, Settings,
  session and messages files, ShellCheck clean on `live` and `demo-reset`)
- [x] `just live` seeds the three users; `just demo-reset` resets both running stacks (2026-11-22:
  `just live` printed `demo seeded: …` and `fixed_clock` 2026-10-05T09:00+03:00; with `just demo`
  beside it, `just demo-reset` exited 0 and printed a reset for 3200 and for 3100, each API logged
  `delete_account` 200)
- [ ] The signed-in name shows in the account menu and Settings on 3200: covered by the Vitest
  tests; not seen in a browser (no test account's password at hand). A dev token for `aino.testi`
  carries `given_name` "Aino", `name` and `email`, through the realm's default scopes, which
  `raindeer-web` gets the same way (inference until seen)
- [x] The runbook leads with the live stack and has the phone's steps (`docs/showcase.md`, the
  table at the top, setup, "Switching to the replay", "The live stack", "On an Android phone")

Notes:
- Review (`reviewer`): nothing blocking. Applied: the button's name as an `aria-label` ("Account,
  Aino") with only the first name visible, the email not shown twice when it stands in for the
  name, ADR-0026's note on the claims, the stale "today's date" and "live fallback" comments, the
  warm-up's step number, a line on Android's missing PDF viewer.
- The texts "Signed in as" in fi and sv drafted for the owner's sign-off ("Needs owner review").
