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
Status: todo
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
- [ ] `just up` starts the services and all report healthy
- [ ] LiteLLM lists the `raindeer-*` aliases at its models endpoint (models may be unreachable; that's phase 2)
- [ ] Logging in to Keycloak with each test user works
- [ ] No secret values in any committed file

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
