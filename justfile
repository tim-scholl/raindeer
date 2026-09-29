# rAIndeer task runner. `just` with no arguments lists the commands.

compose := "docker compose -f infra/compose/docker-compose.yml"

# List all commands
default:
    @just --list

# Start the core services and wait until they are healthy
up:
    {{ compose }} up -d --wait

# Start the core services plus Langfuse and Open WebUI, and wait until all are healthy
up-full:
    {{ compose }} --profile observability --profile workbench up -d --wait

# Stop the local stack, including services from every profile
down:
    {{ compose }} --profile '*' down

# Apply database migrations
migrate:
    @echo "migrate: not available until task 0.5"

# Run backend and frontend linters, format checks and type checks
lint: lint-backend lint-frontend

# Run Ruff, the Ruff format check and mypy in backend/
[working-directory('backend')]
lint-backend:
    uv run ruff check
    uv run ruff format --check
    uv run mypy src

# Run ESLint, the TypeScript check and the Prettier check in frontend/
[working-directory('frontend')]
lint-frontend:
    pnpm lint
    pnpm typecheck
    pnpm format:check

# Run backend and frontend tests
test: test-backend test-frontend

# Run pytest in backend/
[working-directory('backend')]
test-backend:
    uv run pytest

# Run Vitest in frontend/
[working-directory('frontend')]
test-frontend:
    pnpm test

# Run the evaluation suites
eval:
    @echo "eval: not available until phase 3"

# Run the smoke suite against each model alias
smoke-models:
    @echo "smoke-models: not available until phase 2"
