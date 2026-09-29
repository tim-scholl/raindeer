# Phase 0 — Foundations

Goal: one command starts the local stack, health endpoints answer, CI is green.
No domain logic yet. Spec: `docs/implementation-plan.md` → Environments and hosting, Repository structure, Stack decisions.

Phase done when:
- [x] `just up` starts all default services; `just down` stops them (task 0.7, fresh clone: 5 services healthy, 0 containers after `down`, profiles included)
- [x] API `GET /health` and the worker both report healthy against Postgres (0.5; again on the 0.7 fresh clone)
- [x] CI is green on the phase branch (task 0.6, run for `e9c2d29`)
- [x] README quick start lets a fresh clone reach a running stack (task 0.7)

---

## 0.1 Scaffold backend and frontend projects
Status: done
Depends on: owner: tools installed
Suggested model: sonnet medium

- Backend: uv project in `backend/` with `src/raindeer/` and the empty packages from the repository structure (each with `__init__.py` and a one-line module docstring).
- Tooling config: Ruff (lint + format), mypy (strict for `domain`, `engines`, `commands`), pytest with pytest-asyncio.
- Frontend: Next.js (App Router, TypeScript strict, Tailwind) in `frontend/` with pnpm; ESLint and Prettier; shadcn/ui initialised.
- One trivial test on each side.

Files: `backend/pyproject.toml`, `backend/src/raindeer/**`, `backend/tests/`, `frontend/**`

Done when:
- [x] `uv run pytest` and `uv run ruff check` and `uv run mypy src` pass in `backend/`
- [x] `pnpm lint`, `pnpm typecheck` and `pnpm build` pass in `frontend/` (typecheck also from a clean tree without `.next/`)
- [x] Package layout matches the plan's repository structure (`backend/tests/test_layout.py` imports all 18 packages)

Notes:
- Versions: Python 3.12 (`requires-python >=3.12,<3.13`), ruff 0.16.9, mypy 2.3.1, pytest 9.1.1, pytest-asyncio 1.4.0 (`asyncio_mode = "auto"`); Next.js 16.3.6, React 19.2.8, Tailwind 4.3.3, TypeScript 5.9.3, ESLint 9.39.5 (pnpm reports it deprecated; kept at what create-next-app pins), Prettier 3.9.9, Vitest 5.0.2, shadcn 4.21.0, pnpm 12.6.0 pinned via `packageManager`.
- mypy `strict` is global-only, so `[[tool.mypy.overrides]]` for domain, engines and commands sets the flags `--strict` expands to. Checked: an untyped function fails in `domain`, passes in `db`.
- shadcn: Radix primitives (owner's choice), preset Nova as a placeholder until phase 8 styles to the prototype. `src/lib/utils.ts` re-exports `cn` from the `cn` package (shadcn-ui/cn), not local clsx + tailwind-merge. `shadcn` is a runtime dependency because `globals.css` imports `shadcn/tailwind.css`.
- `@types/node` raised to ^22 to match the Node 22 runtime and Vitest 5's peer range.
- `typecheck` runs `next typegen` first: `LayoutProps` comes from generated `.next/types`, so bare `tsc` fails on a fresh clone.
- `next/font/google` (Geist) fetches the font at build time, so builds need network; runtime is self-hosted.
- pnpm 12 rejects `-s`; don't use it in the justfile (0.2).
- Vitest is the frontend test runner (plan: Tests (frontend)); `pnpm test` runs it. `pnpm format:check` runs Prettier.

## 0.2 Task runner
Status: done
Depends on: 0.1
Suggested model: haiku low or sonnet low

- `justfile` at the root with `up`, `down`, `migrate`, `test`, `lint`, `eval`, `smoke-models`.
- Commands not implementable yet (`migrate`, `eval`, `smoke-models`) print "not available until phase N" and exit 0.
- `lint` and `test` run backend and frontend checks.

Files: `justfile`

Done when:
- [x] `just lint` and `just test` run the backend and frontend checks and fail if either fails
- [x] `just --list` shows every command with a one-line description

Notes:
- `lint` = Ruff check, Ruff format check, mypy (backend) + ESLint, `pnpm typecheck`, Prettier check (frontend). `test` = pytest + Vitest. `pnpm build` is in neither (needs network for fonts); CI runs it in 0.6.
- Public helpers `lint-backend`, `lint-frontend`, `test-backend`, `test-frontend`; `lint`/`test` depend on them, so a backend failure stops before the frontend runs.
- `up`/`down` already call `docker compose -f infra/compose/docker-compose.yml`; they fail until 0.3 adds that file. `up` uses `--wait` so it returns once health checks pass. Compose reads `infra/compose/.env` from the compose file's directory.
- Placeholders: `migrate` until task 0.5, `smoke-models` until phase 2, `eval` until phase 3.
- The `[working-directory]` recipe attribute needs a recent `just` (1.58.0 used here; oldest supported version not checked). State a minimum version in the 0.7 quick start and CI.
- Verified: temporary failing pytest, Vitest, Ruff and ESLint files each made `just test`/`just lint` exit 1.

## 0.3 Core services in Docker Compose
Status: done
Depends on: 0.2, owner: `.env` created from `.env.example` (mid-task: the agent writes `.env.example`, then stops and asks). The Unraid host isn't needed yet; model reachability is phase 2.
Suggested model: sonnet medium

- `infra/compose/docker-compose.yml` with Postgres 16 + pgvector, S3-compatible object storage, LiteLLM proxy, Keycloak (dev mode, realm import, hostname set explicitly so the token issuer is the same from browser, containers and tests), Mailpit.
- Postgres init script: databases `raindeer`, `raindeer_test`, `litellm`, `keycloak`, `langfuse`; `vector` extension in `raindeer` and `raindeer_test`.
- Object storage: compare maintained images (Garage, SeaweedFS, MinIO), pick one, write an ADR. Langfuse also needs S3 storage, so the choice should serve both.
- `infra/litellm/config.dev.yaml` with all eight role aliases (ADR-0004); hosts and provider API keys read from environment variables, so an alias can point to a local model or a hosted API (ADR-0012).
- `infra/keycloak/realm-raindeer.json`: realm, one confidential client for the Next.js backend-for-frontend (authorization code + PKCE, per ADR-0003), two fictional test users (phase 1 tests that one user can't reach another's data). Audience mapper and dev token client follow in task 1.5.
- `infra/compose/.env.example` with every variable, no real values, including `RAINDEER_LLM_BASE_URL` and `RAINDEER_LLM_API_KEY` for the app, so a shared gateway later is a config change (ADR-0012).
- Health checks for every service; named volumes under `data/`.

Files: `infra/compose/*`, `infra/litellm/config.dev.yaml`, `infra/keycloak/*`, `docs/adr/0007-*.md`

Done when:
- [x] `just up` starts the services and all report healthy
- [x] LiteLLM lists the `raindeer-*` aliases at its models endpoint (models may be unreachable; that's phase 2)
- [x] Logging in to Keycloak with each test user works
- [x] No secret values in any committed file

Notes:
- Images: `pgvector/pgvector:0.8.6-pg16-trixie`, `chrislusf/seaweedfs:4.47` (4.48 released 2026-09-28 without an image yet), `ghcr.io/berriai/litellm-database:v1.103.0` (LiteLLM tags have no `-stable` suffix), `quay.io/keycloak/keycloak:26.7.4`, `axllent/mailpit:v1.31.3`.
- Object storage: SeaweedFS (ADR-0007). S3 on host port 9000 → container 8333. The entrypoint writes `s3.json` from `RAINDEER_S3_*` and refuses to start without them; without `-s3.config` the gateway accepts any credentials.
- SeaweedFS hardening (from review): master, volume and filer are unauthenticated and bypass S3 auth, so they bind to loopback (`-ip=127.0.0.1 -ip.bind=127.0.0.1 -s3.ip.bind=0.0.0.0`); Iceberg and Lance are off. The S3 gRPC port 18333 serves an unauthenticated IAM API and can't be disabled, so SeaweedFS sits alone on the `storage` network; 0.4 adds Langfuse to it with its own bucket-scoped identity, not the `Admin` one.
- All ports are published on `127.0.0.1` only. Data is bind-mounted to `data/{postgres,seaweedfs,mailpit}` (the task says named volumes; bind mounts approved by the owner). Keycloak and LiteLLM keep their state in Postgres.
- Postgres `init.sh` runs only on an empty `data/postgres`: changing a DB password in `.env` later needs `ALTER ROLE` or a fresh data directory. It creates one role per service; `raindeer` owns `raindeer` and `raindeer_test`; `CONNECT` is revoked from `PUBLIC`, so each role reaches only its own databases.
- Postgres health check uses `-h 127.0.0.1`: during first-start init the temporary server listens on the socket only, so a socket check would report healthy too early. No `restart:` policies; they would also start the stack whenever Docker starts.
- Keycloak: `KC_HOSTNAME=http://localhost:8080`, so the issuer is `http://localhost:8080/realms/raindeer`. The issuer claim is the same everywhere, but `localhost:8080` doesn't reach Keycloak from inside another container: if the API or worker ever runs in a container, it needs a separate internal JWKS URL (0.5 or 1.5). The health check accepts only an HTTP 200 status line. The client secret and test-user password are `${…}` placeholders resolved from the environment on import; the import is skipped once the realm exists, so realm file changes need `data/postgres` reset or the admin UI. The health check reads the management port 9000 inside the container (not published) over bash `/dev/tcp`; the image has no curl.
- Test users: `aino.testi`, `eero.testi` (`@example.com`), same password `KEYCLOAK_TEST_USER_PASSWORD`. Access token lifetime 300 s.
- LiteLLM: all eight aliases map to `PLACEHOLDER` models until phase 2. It starts fine with empty provider variables. The master key must start with `sk-`; the salt key must never change after the first start.
- `.env.example` already contains the variables for 0.4, 0.5 and phase 1, grouped by task (owner's choice).
- Verified after the review fixes, from an empty `data/` (fresh-clone path) and after `just down`/`just up`: all five services healthy; five databases with the right owners and `CONNECT` limited to owners; `vector` 0.8.6 in both app databases; `/v1/models` lists the 8 aliases and a wrong key gets 401; S3 works with the keys and rejects wrong ones (`InvalidAccessKeyId`); only S3 (8333, 18333) listens on SeaweedFS's network interface, and from `litellm` the `seaweedfs` host doesn't resolve; both users log in through `raindeer-web` (authorization code + PKCE S256 + client secret) and get 300 s tokens with the expected issuer; a wrong password fails at the form, a wrong client secret at the token step; PKCE is enforced (no challenge → `Missing parameter: code_challenge_method`, `plain` rejected); Mailpit receives SMTP mail; no `.env` value appears in any committable file; `just lint test` green.
- One fresh start failed within a second with an unknown error (output was cut by `tail -1`); two identical wipe-and-start runs afterwards passed. If `just up` fails on a fresh clone, rerun it and capture the full output.
- Scripted Keycloak logins must forward the login cookies by hand: Keycloak sets them `Secure`, which browsers send to `http://localhost` but httpx's cookie jar doesn't (`cookie_not_found`).
- Not verified: a login in a real browser.

## 0.4 Optional services: observability and workbench
Status: done
Depends on: 0.3
Suggested model: sonnet medium

- Langfuse (web, worker, ClickHouse, Redis, using the object storage) under a compose profile `observability`.
- Open WebUI pointed at LiteLLM under a compose profile `workbench`.
- `just up-full` starts everything; `just up` stays light.
- Langfuse host and keys come from environment variables, for the LiteLLM callback and the app alike, so a shared Langfuse or Langfuse Cloud EU is a config change (ADR-0012).

Files: `infra/compose/docker-compose.yml`, `justfile` (planned); also changed: `infra/compose/.env.example`, `infra/compose/seaweedfs/entrypoint.sh`, `infra/litellm/entrypoint.sh`, `infra/litellm/open_webui_key.py`, `infra/litellm/config.dev.yaml` (comment), `docs/owner-checklist.md`

Done when:
- [x] `just up-full` starts Langfuse and Open WebUI; both UIs load
- [x] LiteLLM is configured to send traces to Langfuse when its keys are set

Notes:
- Images: `langfuse/langfuse:4.46.0` and `langfuse/langfuse-worker:4.46.0` (v4 is the current major), `clickhouse/clickhouse-server:25.12.11.4` (the minor Langfuse's reference compose uses), `redis:7.4.11-alpine` (reference uses Redis 7), `ghcr.io/open-webui/open-webui:v0.11.4`.
- Profiles: `observability` = clickhouse, redis, langfuse-worker, langfuse-web; `workbench` = open-webui-key (one-shot), open-webui. `just up-full` enables both. `just down` runs with `--profile '*'`: without it, Compose leaves profile containers running (checked).
- Compose resolves `${VAR:?}` for every service, including inactive profiles; one missing value fails every command, `down` included (checked). So all Langfuse and Open WebUI values are required in `.env`, even for `just up`. Only `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LITELLM_LANGFUSE_HOST` may be empty.
- Secrets: `.env.example` now recommends URL-safe base64 (`openssl rand -base64 32 | tr '+/' '-_' | tr -d '='`) instead of hex (superseded in 0.7: back to hex, see 0.7 notes). `$ # " ' \` and spaces break Compose, connection URLs or the JSON files the entrypoints write. Fixed formats: `LANGFUSE_ENCRYPTION_KEY` (64 hex), `RAINDEER_MASTER_KEY` (base64 of 32 bytes), `sk-` / `pk-lf-` / `sk-lf-` prefixes. The owner rotated the 0.3 secrets and reset `data/postgres` at the start of this task.
- Headless setup, first start only: Langfuse creates org `raindeer`, project `raindeer-dev`, its API keys (`LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`, base64 suffix accepted) and the `LANGFUSE_INIT_USER_*` login; sign-up is off (`AUTH_DISABLE_SIGNUP`, API returns 422). Open WebUI creates the `OPEN_WEBUI_ADMIN_*` admin when it has no users and turns sign-up off; `ENABLE_SIGNUP=false` is set as well. Changing these values later needs the UI or a fresh data directory.
- Langfuse v4 rejects the legacy ingestion API that LiteLLM's `langfuse` callback (Python SDK 2.57) uses, so LiteLLM uses `langfuse_otel`: OTLP to `<host>/api/public/otel` with the `x-langfuse-ingestion-version: 4` header. The app should use Python SDK >= 4.7 or OTLP in phase 2. The legacy `GET /api/public/traces` returns 404; read with `/api/public/v2/observations`.
- `infra/litellm/entrypoint.sh` adds `langfuse_otel` to a copy of `config.dev.yaml` only when both keys are set. With empty keys the callback falls back to the console exporter and prints every span, prompt text included, to the log (seen in a test container), which AGENTS rule 6 forbids. LiteLLM's config `include` replaces top-level sections instead of merging them, so it can't add the callback safely next to phase 2's `litellm_settings`.
- LiteLLM defaults `LANGFUSE_HOST` to Langfuse Cloud US, so compose always sets it: `LITELLM_LANGFUSE_HOST`, default `http://langfuse-web:3000`. The app's `LANGFUSE_HOST` stays `http://localhost:3000`. With keys set but the `observability` profile down, LiteLLM's exporter can't reach Langfuse and drops spans.
- Traces hold raw, unredacted prompts. `.env.example` says both Langfuse hosts must stay local until the ADR-0012 data policy is decided (review finding; AGENTS rule 6). Only documented, not enforced: the entrypoint doesn't refuse a non-local host.
- SeaweedFS: second S3 identity `langfuse` with `Read:langfuse`, `Write:langfuse`, `List:langfuse`. Non-admin identities can only use buckets they own, so the entrypoint creates missing buckets with `s3.bucket.create -owner` via `weed shell`; the health check waits for a marker file written after that. `weed server` now runs in the background with TERM/INT forwarded (`just down` of the full stack took 6 s). Checked: the langfuse identity can put, get, list and delete in `langfuse`; it is denied on another bucket, can't create buckets, and lists only its own.
- Langfuse uses one bucket with the prefixes `events/` and `media/`. Media uploads go from the browser to `http://localhost:9000` (presigned URLs); configured, not exercised. Batch export stays off.
- Networks: ClickHouse and Redis sit on a `langfuse` network with only the two Langfuse services; those also join `storage` (S3) and `default` (Postgres, and LiteLLM reaching `langfuse-web`). Only Langfuse (3000) and Open WebUI (3001) are published, on 127.0.0.1.
- Langfuse binds to the container hostname's address unless `HOSTNAME=0.0.0.0`; without it the loopback health check fails.
- Postgres: `max_connections=100` and `shared_buffers=128MB` are now set on the command line. On this task's fresh start, initdb's probe had fallen back to 20 connections and 400kB, and Langfuse web failed with "remaining connection slots are reserved". The cause wasn't found: a fresh probe with the same image and a bind mount picked 100/128MB; image pulls were running in parallel at the time. Peak pools (Langfuse web and worker, Keycloak, LiteLLM, later API and worker) could approach 100; watch for it in phase 1.
- Open WebUI's LiteLLM key (review finding): Open WebUI stores its connection key in its database, so it gets a virtual key (`OPEN_WEBUI_LITELLM_KEY`), not the master key. The one-shot service `open-webui-key` (`infra/litellm/open_webui_key.py`, LiteLLM image) registers it via `/key/generate` with the master key, or refreshes its model list via `/key/update`; `open-webui` waits for it (`service_completed_successfully`, which `up --wait` accepts). The model list is read from `config.dev.yaml` and names every alias explicitly: a key limited to `raindeer-*` can call the aliases, but its `/v1/models` is empty, so Open WebUI would show no models. Existence is tested with the key itself, because `/key/info` still answers for deleted keys. The first Open WebUI start had stored the master key, so `data/open-webui` was reset and the owner rotated `LITELLM_MASTER_KEY`.
- Open WebUI: only the OpenAI-compatible connection to `http://litellm:4000/v1` with that virtual key (Ollama off); document embeddings via `raindeer-embed`; `OFFLINE_MODE` (no model downloads or update checks), community sharing off. It lists the eight aliases plus its built-in `arena-model`. `ENABLE_PERSISTENT_CONFIG` stays default: most settings are read from the environment on the first start only, later changes need the admin UI or a fresh `data/open-webui`.
- Data: `data/{clickhouse,redis,open-webui}`. Redis and ClickHouse passwords appear in `docker inspect` (command line and environment); acceptable locally.
- Verified: `just up` starts only the core services; `just up-full` brings all 10 to healthy, also after `just down`; both UIs return 200; scripted logins work for the Langfuse init user (member of org `rAIndeer`) and the Open WebUI admin, wrong passwords and sign-ups are refused; the Langfuse API accepts the configured keys and rejects wrong ones; a (failing) LiteLLM call with a synthetic prompt shows up in Langfuse as an ERROR generation with the prompt as input, and Langfuse's event file lands in `langfuse/events/`; the project and the observation survive a restart; with empty keys LiteLLM logs "tracing off" and neither the prompt nor any span appears in its log; only the Langfuse services resolve `clickhouse`, `redis` and `seaweedfs`; no `.env` value in any committable file; `just lint test` green. Virtual key: created on the first run, updated on the second, a key without `sk-` is refused; the key sees exactly the eight aliases, gets 403 for another model and 401/403 on `/key/generate` and `/key/list`; after the reset Open WebUI lists the eight aliases, and a scan of `data/open-webui` finds the virtual key but not the master key. The throwaway test keys were deleted (`LiteLLM_VerificationToken` empty before the real key).
- The owner logged in to both UIs in a browser.
- Not verified: a trace from a successful model call (models are placeholders until phase 2); bucket creation on an empty `data/seaweedfs` (the bucket was created on the existing 0.3 data); shellcheck on the entrypoints (not installed).
- Review follow-ups, done after the owner's browser login: (1) Langfuse with `LANGFUSE_INIT_PROJECT_*_KEY` set to empty strings (shell override, `.env` untouched): a restart on existing data is healthy and leaves the one API key alone; a first start on a throwaway database (`langfuse_initcheck`, dropped afterwards) is healthy and creates org, project and login but no API key, as the compose comment says. (2) `infra/litellm/entrypoint.sh` now turns a string-valued `callbacks:` into a list and doesn't add `langfuse_otel` twice; checked with five sample configs (none, string with other settings kept, list, duplicate, keys empty), and a synthetic call still reaches Langfuse afterwards.
- End-of-session review (no blockers): rotating `OPEN_WEBUI_LITELLM_KEY` isn't automated (old key stays valid; Open WebUI keeps its stored key); manual procedure documented in `.env.example`, script fix and nits parked in STATUS.md. `open_webui_key.py` and `infra/litellm/entrypoint.sh` aren't covered by `just lint`.
- Open review item: on a Linux host Docker creates `data/clickhouse` as root and ClickHouse (uid 101) can't write to it; fine on macOS, to note for peers (ADR-0012).

## 0.5 API and worker skeletons
Status: done
Depends on: 0.3
Suggested model: sonnet medium

- FastAPI app factory, settings with pydantic-settings, structlog JSON logging, `GET /health` checking the database.
- Async SQLAlchemy engine and session setup; Alembic initialised with an empty baseline migration.
- Procrastinate app and worker entry point with one periodic no-op task that logs a heartbeat.
- Procrastinate's schema is applied by `just migrate` (e.g. inside an Alembic migration), not by a separate manual step.
- Pick the Postgres driver so SQLAlchemy and Procrastinate can use the same one (check whether psycopg 3 serves both); record the choice in Notes. ADR-0008 may later need both in one transaction.
- `just api` and `just worker` run them locally against the compose services.

Files: `backend/src/raindeer/api/`, `backend/src/raindeer/db/`, `backend/src/raindeer/worker/`, `backend/src/raindeer/config.py`

Done when:
- [x] `GET /health` returns 200 with database status, 503 when Postgres is down
- [x] Worker starts, registers its periodic task, and logs a heartbeat
- [x] `just migrate` applies the baseline migration and Procrastinate's schema
- [x] Tests cover the health endpoint (both states)

Notes:
- Dependencies (owner-approved): fastapi 0.141.1, uvicorn[standard] 0.54.0, pydantic-settings 2.15.0, structlog 26.1.0, sqlalchemy[asyncio] 2.1.1, alembic 1.20, procrastinate 3.10.0 (bounded `<3.11`, see below), psycopg[binary,pool] 3.3.6; dev: httpx 0.28.1.
- Driver: psycopg 3 for both. SQLAlchemy uses `postgresql+psycopg` (async), Procrastinate its `PsycopgConnector` (async pool). `RAINDEER_DATABASE_URL` stays driverless; `Settings` derives both forms. For ADR-0008: the async `PsycopgConnector` accepts an external `psycopg_pool.AsyncConnectionPool` (`open_async(pool)`) but not a single connection, and `procrastinate.contrib.sqlalchemy` is sync psycopg2 only. Enqueueing inside the command transaction would need a custom connector; not tried.
- Settings: `database_url` is a `SecretStr` and `hide_input_in_errors` is on (review blocker: a malformed URL printed the password in the validation error; checked it no longer does).
- `/health`: `{"status":"ok","database":"ok"}` or 503 `{"status":"degraded","database":"unavailable"}`; logs `database_unreachable` with the exception type only. Bounded twice: `connect_timeout` (default 2 s) and `asyncio.timeout(connect_timeout + 1)` around the whole check (review finding). Against a server that accepts but never answers, psycopg's `connect_timeout=1` did not fire; the outer timeout returned 503 after 2.07 s. The abandoned connect leaves its socket open (the test closes the server side itself).
- Migrations: `backend/alembic.ini`, `src/raindeer/db/migrations/` (async `env.py`, URL from `Settings`, offline mode refused, `target_metadata = None` until phase 1). Revision `0001` runs a frozen copy of Procrastinate 3.10.0's `schema.sql` (`migrations/sql/`) with `%` escaped, as Procrastinate's `apply_schema` does: SQLAlchemy passes an empty parameter set, so psycopg parses `%` (`only '%s', '%b', '%t' are allowed as placeholders`). Downgrade raises. Upgrading Procrastinate means a new revision with its `sql/migrations` files, then raising the `<3.11` bound (review finding: re-running a newer full schema would break fresh databases).
- Worker: `create_worker_app(settings)`; tasks are registered per app by `tasks.register(app)`, because `add_tasks_from` mutates a Blueprint and it can't serve two apps. Heartbeat `raindeer.worker.heartbeat`, cron `* * * * *`, with a queueing lock. `python -m raindeer.worker`; Procrastinate handles SIGINT/SIGTERM.
- Logging (`raindeer/log.py`): structlog JSON on stdout; stdlib loggers (uvicorn, alembic, procrastinate) go through the same renderer; uvicorn loggers follow the root level. Procrastinate is set to WARNING: its INFO lines contain job arguments. Failed jobs still log arguments at ERROR, so job arguments and results are ids only (docstring in `worker/tasks.py`, AGENTS rule 6). Stdlib `extra` fields are not rendered, deliberately (Procrastinate puts job kwargs there). The `--reload` supervisor process logs three plain-text lines.
- justfile: `migrate`, `api` (127.0.0.1:8100, `--reload`), `worker`; `test-backend` too uses `uv_run`, which adds `--env-file infra/compose/.env` only if the file exists: `uv run --env-file` exits 2 on a missing file (checked, also for `UV_ENV_FILE`). Without the file the DB test skips (checked with `just --set env_path`).
- The API runs on the host, so the Keycloak internal JWKS URL is still not needed (stays parked for 1.5).
- Verified: `just lint test` green (25 backend tests; the healthy test ran against `raindeer_test`); `just migrate` creates `alembic_version` (0001) and the four `procrastinate_*` tables, a second run is a no-op; a throwaway database (`raindeer_migratecheck`, dropped) migrated from the vendored file has the same schema as `raindeer` apart from the `vector` extension from `init.sh`; `just api`: `/health` 200, 503 in ~30 ms with Postgres stopped (cold start and with a warm pool), 200 after restart; `just worker` logged heartbeats at start and at the next minute, and stopped cleanly on SIGINT; after the logging change no Procrastinate job lines appear.
- End-of-session review: blocker (password in validation errors) and should-fix items (frozen baseline, health timeout, job arguments in logs, this note) fixed. Open nits, parked in STATUS.md: `configure_logging` in `create_app` replaces pytest's capture handlers (`caplog`); Alembic can't target `RAINDEER_TEST_DATABASE_URL`; `test_worker.py` uses Procrastinate's internal `periodic_registry`.
- Not verified: the heartbeat in an automated test (manual runs only); a hung server after a successful connect (only the connect phase is tested).

## 0.6 Continuous integration
Status: done
Depends on: 0.5
Suggested model: sonnet medium

- GitHub Actions: backend (Ruff, mypy, pytest with a Postgres + pgvector service), frontend (lint, typecheck, build).
- Cache uv and pnpm; run on pushes and pull requests.

Files: `.github/workflows/ci.yml` (planned); also changed: `justfile` (`lint-infra`), `docs/owner-checklist.md`

Done when:
- [x] CI passes on the phase branch
- [x] A deliberately failing test makes CI fail (checked once, then reverted)

Notes:
- Triggers: push to any branch, pull requests to `main`; `contents: read`; a newer push cancels the running workflow on the same ref; 15-minute job timeouts. Jobs `backend` and `frontend` (the check names for branch protection) call the justfile recipes, so CI and `just lint test` stay the same.
- Backend job: `just lint-backend`, `just lint-infra`, `just migrate` twice (a fresh database must migrate and the second run be a no-op), `just test-backend`. Postgres service is the compose image `pgvector/pgvector:0.8.6-pg16-trixie` with a throwaway `raindeer_test` database (password `ci-only`, not a secret); `RAINDEER_TEST_DATABASE_URL` and `RAINDEER_DATABASE_URL` both point at it, so the database health test runs instead of skipping. No `.env` in CI, so the justfile uses plain `uv run`. `UV_LOCKED=1` fails on a stale `uv.lock`. The `vector` extension isn't created: nothing uses it yet; add it when phase 1's schema does.
- Frontend job: `pnpm install --frozen-lockfile`, `just lint-frontend`, `just test-frontend`, `pnpm build` (needs network for `next/font/google`); `NEXT_TELEMETRY_DISABLED=1`.
- Actions, pinned by commit SHA with the tag in a comment (owner's choice): `actions/checkout` v7.0.1, `actions/setup-node` v7.0.0 (Node 22, its own package-manager cache off), `astral-sh/setup-uv` v10.2.0 (uv 0.12.19 as locally, cache keyed on `backend/uv.lock`), `pnpm/action-setup` v6.1.0 (pnpm from `frontend/package.json`'s `packageManager`, store cached, keyed on `frontend/pnpm-lock.yaml`), `extractions/setup-just` v4.0.0 (just 1.58.0). SHAs looked up with `git ls-remote`; `pnpm/action-setup`'s tag is annotated, so the pin is the commit `ea17c68…`, not the tag object. Nothing updates the pins automatically (no Dependabot).
- `just lint-infra` (new, part of `just lint`; closes the parked 0.4 item): Ruff check and format with `backend/pyproject.toml`'s config on `infra/`'s Python (`open_webui_key.py`), and ShellCheck 0.11.0 from `koalaman/shellcheck` (pinned by digest) on every tracked `*.sh`, so it needs Docker but no local install. All five scripts passed unchanged. No mypy for `open_webui_key.py`: it imports `yaml`, which only the LiteLLM image has. ShellCheck skips code after `exit`, so an issue injected at the end of a script isn't reported (seen while checking the recipe).
- The runner uses its system Python 3.12.3; uv found it, so no Python download.
- Push exception: the owner allowed non-force pushes for this task's CI checks in this session only; the rules in CLAUDE.md and `.claude/settings.json` are unchanged. `gh` isn't installed and the repository is private, so the owner read the run results. Because the workflow had to be pushed before it could be checked, the task has two commits (workflow, then notes).
- Verified on GitHub: run for `e9c2d29` green on both jobs (backend `25 passed`, the database test included; Vitest `1 passed`; build passed). Throwaway branch `ci-check/failing-test`: the first commit went red at `just lint-backend` (E501 in the throwaway test's own docstring, so this only proved a lint failure fails CI); the second went red at `just test-backend` with `1 failed, 25 passed`, frontend green. The branch is deleted on the remote and locally. Locally: the backend steps against a throwaway pgvector container with no `.env` and `UV_LOCKED=1` (migration 0001 plus four Procrastinate tables, second run a no-op, 25 passed); `just lint-infra` failed on an injected Python and an injected shell issue; `just lint test` green.
- Not verified: cache hits. GitHub scopes caches to the branch, with fallback to `main` only, so the throwaway branch's first run downloaded everything; a second run on the phase branch should restore them. A pull request run (no PR opened yet). `actionlint` isn't installed, so the workflow was checked only by running it.

## 0.7 Quick start and phase wrap-up
Status: done
Depends on: 0.6
Suggested model: haiku low or sonnet low

- README quick start: prerequisites, `.env` from `.env.example`, `just up`, URLs of each service.
- Update `docs/local-environment.md` with the port list actually used.
- Check every phase criterion above; update `STATUS.md`.

Files: `README.md`, `docs/local-environment.md` (planned); also changed: `frontend/package.json` (`dev` on port 3100), `infra/compose/.env.example` (secret recipe)

Done when:
- [x] Following the README from a fresh clone reaches a running stack
- [x] All phase criteria ticked with evidence

Notes:
- README quick start: prerequisites with the versions tested (Docker 29.8 / Compose 5.5, Git 2.50, uv 0.12.19, Python 3.12, Node 22, pnpm 12.6.0, just 1.58.0; no minimum versions checked), `.env` rules (secret recipe, fixed formats, first-start-only values), `uv sync` / `pnpm install`, `just up` + `just migrate`, `just api` / `just worker` / `pnpm dev`, service table with URLs and which `.env` values log in, troubleshooting (ports, Linux `data/clickhouse` ownership, rerun on a failed first start). Covers the parked notes that `just lint` needs a running Docker daemon and the `just` version.
- `frontend` `pnpm dev` now runs on 3100 (`next dev -p 3100`), matching the realm's redirect URI and the port list; 3000 is Langfuse. `pnpm start` still defaults to 3000 (not used yet).
- Secret recipe changed to `openssl rand -hex 32` (owner's choice, 64 characters) in `.env.example` and the README. Found by the fresh-clone check: URL-safe base64 can start with `-` (1 in 64 per value), and ClickHouse's entrypoint read such a `LANGFUSE_CLICKHOUSE_PASSWORD` as an option (`Code: 552 … Unrecognized option '-…'`, exit 40), so `just up-full` failed. Redis accepts a password starting with `-` (checked with a throwaway container). Existing `.env` files stay valid as long as no value starts with `-` (the owner's stack runs, so its `LANGFUSE_CLICKHOUSE_PASSWORD` doesn't); fixed formats (`RAINDEER_MASTER_KEY` base64, `sk-` / `pk-lf-` / `sk-lf-` prefixes) are unchanged.
- `docs/local-environment.md`: port table with host port, container port where different, and which command starts each service; Mailpit SMTP 1025 added; unpublished ports listed as such.
- Fresh-clone check: `git clone` of HEAD into the session scratchpad with this task's diff applied; a throwaway `.env` generated by a script from `.env.example` following the README's rules (the owner's `.env` was not copied or read); the owner's stack was stopped for it (compose pins `name: raindeer` and the ports) and started again with `just up-full` afterwards from its own `data/`. The first clone found the ClickHouse issue; the second clone, with the hex recipe, passed from an empty `data/`:
  - `uv sync`, `pnpm install`; `just up`: 5 core services healthy (images already pulled locally, so the time says nothing about a first pull); containers mount the clone's `data/`.
  - `just migrate`: revision 0001 applied, second run a no-op.
  - `just api`: `/health` 200 `{"status":"ok","database":"ok"}`; `just worker`: `worker_starting` and two `worker_heartbeat` a minute apart; `pnpm dev`: 200 on 3100.
  - Service table (first clone): Keycloak `/admin` and the realm account page 200, admin token for `admin` 200; LiteLLM `/ui` 200, UI login `admin` + master key 303, wrong password 401; `/v1/models` lists 8 aliases; Mailpit 200, SMTP 1025 open; S3 unsigned 403, signed with the raindeer keys 200.
  - `just down`: 0 containers. `just up-full`: all 10 services healthy plus `open-webui-key` exited 0; Langfuse and Open WebUI UIs 200; Langfuse API keys 200, credentials login gives a session; Open WebUI sign-in 200, wrong password 400; the `langfuse` bucket, created on an empty `data/seaweedfs`, lists with the langfuse identity (closes the parked 0.4 item).
- `just lint test` green in the repository (25 backend tests incl. the DB test, 1 Vitest).
- End-of-session review: no blockers. Fixed: README said to fill in every empty value, but `LITELLM_LANGFUSE_HOST` must stay empty; also added the never-change keys, marked Python optional (uv fetches it), qualified "existing `.env` files stay valid", marked the 0.4 recipe note superseded. Factual checks of ports, recipes, `/health` body, worker events and the hex recipe against fixed formats all passed.
- Not verified: a first run with no images pulled; a Linux host (the ClickHouse `chown` hint is untested); a browser login to the Keycloak test users on the clone (0.3 did this by script against the same realm file); `pnpm build` on the clone.
