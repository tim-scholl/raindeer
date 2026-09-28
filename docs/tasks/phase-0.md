# Phase 0 — Foundations

Goal: one command starts the local stack, health endpoints answer, CI is green.
No domain logic yet. Spec: `docs/implementation-plan.md` → Environments and hosting, Repository structure, Stack decisions.

Phase done when:
- [ ] `just up` starts all default services; `just down` stops them
- [ ] API `GET /health` and the worker both report healthy against Postgres
- [ ] CI is green on the phase branch
- [ ] README quick start lets a fresh clone reach a running stack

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
Status: todo
Depends on: 0.3
Suggested model: sonnet medium

- Langfuse (web, worker, ClickHouse, Redis, using the object storage) under a compose profile `observability`.
- Open WebUI pointed at LiteLLM under a compose profile `workbench`.
- `just up-full` starts everything; `just up` stays light.
- Langfuse host and keys come from environment variables, for the LiteLLM callback and the app alike, so a shared Langfuse or Langfuse Cloud EU is a config change (ADR-0012).

Files: `infra/compose/docker-compose.yml`, `justfile`

Done when:
- [ ] `just up-full` starts Langfuse and Open WebUI; both UIs load
- [ ] LiteLLM is configured to send traces to Langfuse when its keys are set

## 0.5 API and worker skeletons
Status: todo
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
- [ ] `GET /health` returns 200 with database status, 503 when Postgres is down
- [ ] Worker starts, registers its periodic task, and logs a heartbeat
- [ ] `just migrate` applies the baseline migration and Procrastinate's schema
- [ ] Tests cover the health endpoint (both states)

## 0.6 Continuous integration
Status: todo
Depends on: 0.5
Suggested model: sonnet medium

- GitHub Actions: backend (Ruff, mypy, pytest with a Postgres + pgvector service), frontend (lint, typecheck, build).
- Cache uv and pnpm; run on pushes and pull requests.

Files: `.github/workflows/ci.yml`

Done when:
- [ ] CI passes on the phase branch
- [ ] A deliberately failing test makes CI fail (checked once, then reverted)

## 0.7 Quick start and phase wrap-up
Status: todo
Depends on: 0.6
Suggested model: haiku low or sonnet low

- README quick start: prerequisites, `.env` from `.env.example`, `just up`, URLs of each service.
- Update `docs/local-environment.md` with the port list actually used.
- Check every phase criterion above; update `STATUS.md`.

Done when:
- [ ] Following the README from a fresh clone reaches a running stack
- [ ] All phase criteria ticked with evidence
