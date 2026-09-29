# Status

_Last updated: 2026-09-29 (task 1.2)_

**Phase:** 1 — Domain core and command layer (in progress)
**Next:** task 1.3 — Case-file schema and first migration (`docs/tasks/phase-1.md`)
**Then:** 1.4 command framework, then 1.5 to 1.10 in parallel
**Branch:** `phase-1/domain-core`

## Owner actions needed

- [X] Export the two Claude Docs as Markdown into `docs/product-concept.md` and `docs/implementation-plan.md`
- [X] Install Docker (with Compose), Git, uv, Python 3.12, Node 22 LTS, pnpm, just — before task 0.1
- [x] Create `.env` from `infra/compose/.env.example` — mid-task 0.3 (the agent stops and asks)
- [x] Store the `.env` values in a password manager (rotated in task 0.4, including the new Langfuse, Open WebUI and `OPEN_WEBUI_LITELLM_KEY` values)
- [x] Log in once to Langfuse (http://localhost:3000) and Open WebUI (http://localhost:3001) in a browser with the accounts from `.env`
- [x] Review and accept or amend ADR-0008, ADR-0009, ADR-0010 — before task 1.1
- [x] Review and accept or amend ADR-0012 (model gateway: swappable providers, relocatable instance) — accepted 2026-09-29
- [ ] Before the two other developers join: shared LiteLLM (and Langfuse) set up per ADR-0012 with one virtual key each (owner checklist, "Shared gateway"); `/end-session` adjusted to the multi-developer workflow (`docs/workflow-README.md`)
- [ ] Fill in `docs/local-environment.md` — before phase 2 (provider and model per alias, gateway URL)
- [x] Require the CI checks `backend` and `frontend` in `main`'s branch protection (task 0.6) — set up 2026-09-29; the first pull request shows whether they're enforced

Full list: `docs/owner-checklist.md`

## Decisions needed

- Data policy for hosted model providers (ADR-0012, open question; owner decides with the other two developers): which aliases may send which data to which provider (region, retention, training terms); how AGENTS.md rule 6 reads when the gateway or a provider is off the dev machine; whether a shared gateway or Langfuse may store prompt content; whether third-party TLS termination (Cloudflare Tunnel) is acceptable. Before phase 2 planning. Until then both Langfuse hosts stay local: traces hold raw prompts (`.env.example`, task 0.4).

## Needs owner review

- Fact key registry v1 (`backend/src/raindeer/domain/fact_keys.py`, task 1.1): 15 keys for the unemployed-renter persona, drafted by the agent, not derived from law or Kela guidance. Check that the keys, value types and code lists are what the rules engine (phase 6) and onboarding (1.6) need — e.g. whether household needs more than adults/children (ruokakunta vs. flatmates), whether `housing.utilities_monthly` should split water and heating, and whether `situation.main` codes fit yleistuki. Task 1.6 adds the onboarding questions.
- Status transitions the plan leaves open (task 1.1 notes): confirmed facts can only be superseded; tracked deadlines can be dismissed; failed documents can be retried; drafts only move one step at a time.

## Later / parked ideas

- Backups vs. key destruction: a backup still holds the wrapped data key, so it can decrypt deleted users' data. Pick a separate key store or post-restore deletion replay before staging (ADR-0009, phase 9).
- Worker has no key provider yet; add `EnvKeyProvider.from_settings()` at worker startup when jobs touch the case file (phase 3, task 1.2 notes). `KeyProvider` is synchronous; a cloud KMS (phase 9) may want an async interface.
- Transactional job enqueue (Procrastinate in the command transaction) or an outbox over `events` — decide before phase 3 relies on after-commit effects (ADR-0008).
- System commands for engines and jobs: recompute benefits (6), propose deadlines (4), create notifications (4), document status changes (3).
- Undo for agent actions that execute directly (e.g. a `discard_draft` command) — phase 7 or 8.
- Deleting the Keycloak account together with `delete_account` — phase 8 or 9.
- Postgres row-level security as a second layer under the repositories' user scoping — phase 9.
- Shared LiteLLM and Langfuse on a server, peers limited to the gateway port, one virtual key per developer (ADR-0012) — needed soon: two more developers join once the basis is in place. A shared Langfuse stores prompts, so until the data policy is decided it stays local or only placeholder calls go through the shared one.
- Local OCR engine behind LiteLLM's `/v1/ocr` route: not verified; pass-through works but doesn't track cost (ADR-0012) — check in phase 2 or 3.
- LiteLLM: switch prompt/response logging off explicitly (e.g. `turn_off_message_logging`) before real payloads flow through it (AGENTS rule 6) — phase 2. Its health check uses `/health/liveliness`, which doesn't check the database.
- Keycloak issuer `http://localhost:8080` isn't reachable from inside containers: an API or worker in a container needs a separate internal JWKS URL — 1.5 (0.5 runs both on the host).
- Transactional enqueue (ADR-0008): Procrastinate's async `PsycopgConnector` takes an external pool but not a connection; sharing the command transaction needs a custom connector (task 0.5 notes) — decide before phase 3.
- Heartbeat jobs accumulate in `procrastinate_jobs` (one row a minute); schedule Procrastinate's `remove_old_jobs` or drop the heartbeat — phase 1 or 3.
- From the 0.5 review: `configure_logging` in `create_app` replaces pytest's capture handlers, so `caplog` won't see records in API tests; Alembic can't be pointed at `RAINDEER_TEST_DATABASE_URL` (tests needing the schema, phase 1); `tests/test_worker.py` reads Procrastinate's internal `periodic_registry`.
- Postgres `max_connections` is pinned to 100 (task 0.4: initdb once fell back to 20, cause unknown). Langfuse web and worker, Keycloak, LiteLLM and later the API and worker all pool connections; check the peak in phase 1 and raise the limit or cap pools if needed.
- Langfuse traces hold raw prompts; `infra/litellm/entrypoint.sh` could refuse a non-local `LANGFUSE_HOST` unless explicitly allowed — decide with the data policy (phase 2). The app should trace with Langfuse Python SDK >= 4.7 or OTLP: v4 rejects the legacy ingestion API.
- On Linux hosts `data/clickhouse` is created as root and ClickHouse (uid 101) can't write; the README troubleshooting gives a `chown` hint, untested — check when a peer on Linux first runs `just up-full`.
- `infra/litellm/open_webui_key.py` (0.4 end-of-session review): rotating `OPEN_WEBUI_LITELLM_KEY` leaves the old key valid, and `/key/generate` may fail on the duplicate alias `open-webui` (not checked); fix by deleting other keys with that alias before generating. Manual procedure is in `.env.example`. Nits: dedupe the alias list (phase 2 load balancing repeats `model_name`), catch `URLError`, `if __name__ == "__main__"`. Since 0.6, `just lint-infra` runs Ruff on it (and ShellCheck on the shell scripts), but not mypy: it imports `yaml`, which only the LiteLLM image has — phase 2.
- From the 0.6 review: `cancel-in-progress` also applies to `main`, so two quick merges cancel the first run (use `${{ github.ref != 'refs/heads/main' }}`); PR branches run CI twice (push and pull request) — revisit when runner minutes matter; `cache-dependency-glob: uv.lock` may resolve from the repo root and match nothing (then `**/uv.lock`) — check setup-uv's cache log line on the next phase-branch run, along with the pnpm cache hit. No Dependabot, so the SHA-pinned actions are only upgraded by hand.

## Session log

Newest first, 3–6 lines each: date, task, model and effort, what was done, anything left open.

- 2026-09-29 — Task 1.2 follow-up, Opus 5.5. Owner approved deriving the field key from the DEK. `FieldCipher` now uses HKDF-SHA256 (info `raindeer/field/v1`), so the DEK only feeds HKDF, never a cipher or MAC directly. Recorded as a dated amendment of ADR-0009 (no new ADR). New test that a ciphertext made with the raw DEK doesn't decrypt, and the reverse; 326 tests. Byte format, associated data and DEK wrapping unchanged; no data existed yet.

- 2026-09-29 — Task 1.2 envelope encryption, Opus 5.5. `security/keys.py`: `DataKey` (redacted repr, no pickle or copy, constant-time equality), `KeyProvider` protocol, `EnvKeyProvider` (AES-256-GCM wrap bound to the user id, key version 1), `decode_master_key`. `security/crypto.py`: `FieldCipher` (ADR-0009 byte format and associated data, strict table/column names, UUID ids) and `event_payload_hash` (HKDF, then HMAC-SHA256). `master_key` is optional in settings but validated; the API refuses to start without it. `cryptography` added, `security` under mypy strict. 325 tests; checked by hand: API starts with the owner's key, and both a missing and a bad key stop it without echoing the value. Review: no blockers; pickle leak fixed. Open: field key separation (owner review, before 1.3).

- 2026-09-29 — Task 1.1 domain model and lifecycles, Opus 5.5. Pure `domain/`: 15 frozen object models with invariants, status enums and transition tables (exhaustive pair tests), UUIDv7 (RFC 9562, monotonic, no new dependency), `Money` in integer cents, tagged `FactValue`, fact key registry v1 (15 keys), finding kinds with typed payloads incl. `agent_proposal`, six draft type codes; import allowlist plus fresh-interpreter purity test. 271 tests, mypy `--strict` clean. Review blocker fixed: commands must change objects with `evolve()` (re-validates), not `model_copy`. Also fixed: base64 JSON for the event HMAC, tombstone clears preferences. Open: owner review of fact keys and transitions; follow-ups for 1.3 and 1.4 in the task notes.

- 2026-09-29 — Task 0.7 quick start and phase wrap-up, Opus 5.5. README quick start (prerequisites, `.env` rules, install, `just up`/`migrate`/`api`/`worker`, `pnpm dev`, service table with logins, troubleshooting); port table in `docs/local-environment.md`; `pnpm dev` on 3100. Fresh-clone check from an empty `data/` with a generated throwaway `.env` (owner's stack stopped and restarted): the first clone failed `just up-full`, because the URL-safe base64 recipe can produce a value starting with `-`, which ClickHouse's entrypoint read as an option. Owner chose `openssl rand -hex 32`; the second clone passed everything (core and full stack healthy, migrate idempotent, `/health` 200, heartbeats, web on 3100, all UI logins, `langfuse` bucket on empty SeaweedFS data). Phase 0 criteria all ticked. Review: no blockers; README fixed (`LITELLM_LANGFUSE_HOST` stays empty, never-change keys). Open: first run without cached images, Linux host.

- 2026-09-29 — Task 0.6 continuous integration, Opus 5.5. `.github/workflows/ci.yml`: jobs `backend` (Ruff, mypy, `just lint-infra`, migrations applied twice on a fresh pgvector service, pytest against it) and `frontend` (ESLint, typecheck, Prettier, Vitest, build), both through the justfile; uv and pnpm caches; actions pinned by commit SHA (owner's choice). New `just lint-infra` in `just lint`: Ruff on `infra/` Python, ShellCheck (Docker image) on tracked shell scripts, all passed unchanged. Owner allowed non-force pushes for this session only and read the runs (no `gh`, private repo): `e9c2d29` green (25 backend tests incl. the DB test); throwaway branch red on a failing test (`1 failed, 25 passed`), then deleted. Review: no blockers; nits parked above. Open: cache hits and a pull request run not yet observed.

- 2026-09-29 — ADR-0012 accepted, Opus 5.5. Owner amended the context ("without large code changes"; other developers will join: two more developers join soon) and accepted it. Aligned the ADR's timing sentence, the implementation plan, owner checklist and workflow README with that; new owner action for the shared gateway and the multi-developer `/end-session` before they join. Open: data policy for hosted providers, to be decided with the peers.

- 2026-09-29 — Task 0.5 API and worker skeletons, Opus 5.5. FastAPI factory with `GET /health` (200/503, bounded by connect timeout plus an outer `asyncio.timeout`), pydantic-settings (`SecretStr` URL, input hidden in errors), structlog JSON for app and stdlib loggers, async SQLAlchemy on psycopg 3, Alembic baseline with a frozen Procrastinate 3.10.0 schema (`procrastinate<3.11`), Procrastinate worker with a per-minute heartbeat; `just migrate | api | worker`, env file passed only when present. Verified against the stack: health up/down/back (cold and warm pool), two heartbeats, migrate idempotent, fresh-DB schema identical. Review: blocker (password echoed in validation errors) and four should-fix items fixed; nits parked above.

- 2026-09-29 — Task 0.4 optional services, Opus 5.5. Profiles `observability` (Langfuse 4.46.0 web and worker, ClickHouse, Redis) and `workbench` (Open WebUI 0.11.4); `just up-full`, `just down` covers all profiles. Headless setup from `.env`: Langfuse org, project, API keys and login; Open WebUI admin. LiteLLM traces via `langfuse_otel` (v4 rejects the legacy API), added by an entrypoint only when keys are set (otherwise spans with prompts go to the log). SeaweedFS: bucket-scoped `langfuse` identity, buckets created at start. Postgres connection limit pinned (initdb fell back to 20). Review fixes: Langfuse hosts must stay local until the data policy; Open WebUI uses a LiteLLM virtual key limited to the aliases, registered by a one-shot service. Owner rotated all secrets and the master key; `data/postgres` and `data/open-webui` reset. Owner logged in to both UIs in a browser. Follow-ups: Langfuse with empty key variables checked (restart and first start), entrypoint handles a string `callbacks:`. End-of-session review: no blockers; Open WebUI key rotation isn't automated (parked). Open: see parked items above.

- 2026-09-28 — Task 0.3 core services, Opus 5.5 (same session as 0.2, owner's exception). Compose stack: Postgres 16 + pgvector, SeaweedFS (ADR-0007, Accepted), LiteLLM with the 8 placeholder aliases, Keycloak 26.7.4 with the `raindeer` realm, `raindeer-web` confidential PKCE client and two test users, Mailpit; ports on 127.0.0.1, data under `data/`. `.env.example` holds the variables through phase 1. Reviewer blockers fixed: SeaweedFS internals bound to loopback and SeaweedFS isolated on a `storage` network (unauthenticated filer and S3 gRPC IAM API); Postgres health check over TCP. Verified from an empty `data/` with a scripted check (aliases, S3 auth, both logins, PKCE, negative cases, SMTP) and a restart. Open: one unexplained fresh-start failure that didn't reproduce; no real browser login yet.

- 2026-09-28 — Planning follow-up (model gateway), Opus 5.5. Owner wants swappable providers (local Unraid or hosted APIs such as Cerebras or Mistral) and a later shared LiteLLM and Langfuse for peers. Proposed ADR-0012; updated the implementation plan (model roles, Unraid section, shared gateway, checklist, risks), owner checklist, `local-environment.md`, and tasks 0.3 and 0.4. MinIO ruled out for 0.3: upstream archived. Open: data policy for hosted providers, ADR-0012 acceptance.

- 2026-09-28 — Task 0.2 task runner, Opus 5.5. Root `justfile`: `lint` (Ruff, Ruff format, mypy, ESLint, typecheck, Prettier) and `test` (pytest, Vitest) via public backend/frontend helper recipes; `up`/`down` call the 0.3 compose file (fail until then); `migrate`, `eval`, `smoke-models` print placeholders. Checked that injected pytest, Vitest, Ruff and ESLint failures each make the recipe exit 1.
- 2026-09-28 — Task 0.1 scaffold, Opus 5.5. uv backend with the 18 planned packages, Ruff, mypy (strict flags for domain/engines/commands via overrides), pytest + layout test. Next.js 16.3.6 frontend (App Router, TS strict, Tailwind 4, ESLint + Prettier, Vitest), shadcn/ui on Radix (owner's choice). All checks green; reviewer's blocker fixed (`typecheck` runs `next typegen` first so it passes on a fresh clone). Versions and gotchas in the task notes; pnpm 12 rejects `-s`.

- 2026-09-28 — Phase 1 planning follow-up, Opus high. Owner accepted ADR-0008–0010 and decided findings are stored as kind + payload and rendered through i18n; recorded as ADR-0011 (Accepted), referenced from task 1.1. Nothing open for phase 1 planning.
- 2026-09-28 — Phase 1 planning (`/plan-phase 1`), Opus high. Wrote `docs/tasks/phase-1.md` (11 tasks) and Proposed ADR-0008 (commands), ADR-0009 (encryption, deletion), ADR-0010 (auth); ADR-0007 stays reserved for 0.3's object storage choice. Owner decided: document upload stays in phase 3, scenario commands move to phase 6, deleted accounts keep only a tombstone event, PyJWT[crypto] approved. Phase 0 fixes: confidential Keycloak client and two test users, `raindeer_test` database, `.env` as the 0.3 prerequisite instead of hosts, Procrastinate schema via `just migrate`. Open: finding-text decision above.
- 2026-09-27 — Repository bootstrapped: CLAUDE.md, AGENTS.md, STATUS.md, ADRs 0001–0006, phase 0 tasks, Claude Code skills, subagents and hooks, prototype screens. No application code yet.
