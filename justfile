# rAIndeer task runner. `just` with no arguments lists the commands.

compose := "docker compose -f infra/compose/docker-compose.yml"

# Backend recipes read infra/compose/.env when it exists; CI sets the variables directly.
# (`uv run --env-file` exits 2 if the file is missing, so it is added only when present.)
env_path := justfile_directory() / "infra/compose/.env"
uv_run := if path_exists(env_path) == "true" { "uv run --env-file " + quote(env_path) } else { "uv run" }

# The demo's instant (ADR-0027), on the live stack too (task L.2): the story's letters and the
# seeded files are dated around it.
demo_now := "2026-10-05T09:00+03:00"

# The configured database URL with the live stack's database name (task L.1); never printed, only
# captured into RAINDEER_DATABASE_URL.
live_database_url := uv_run + " python -c 'import os, urllib.parse as p; u = p.urlsplit(os.environ[\"RAINDEER_DATABASE_URL\"]); print(p.urlunsplit(u._replace(path=\"/raindeer_live\")))'"

# ShellCheck runs from its image, so it needs Docker but no local install.
shellcheck_image := "koalaman/shellcheck:v0.11.0@sha256:61862eba1fcf09a484ebcc6feea46f1782532571a34ed51fedf90dd25f925a8d"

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

# Apply database migrations (app schema and Procrastinate's schema)
[working-directory('backend')]
migrate:
    {{ uv_run }} alembic upgrade head

# Run the API on http://127.0.0.1:8100 with auto-reload
[working-directory('backend')]
api:
    {{ uv_run }} uvicorn --factory raindeer.api.app:create_app --host 127.0.0.1 --port 8100 --reload

# Write the API schema to backend/openapi.json (the tests fail while it is stale)
[working-directory('backend')]
openapi:
    uv run python -m raindeer.api.openapi

# Record new prompt versions in versions.lock; refuses while a recorded version changed or is gone
[working-directory('backend')]
prompts-lock:
    uv run python -m raindeer.prompts.lock

# Print a dev access token for a test user of the local realm, e.g. `just token aino.testi`
[working-directory('backend')]
token user:
    @{{ uv_run }} python ../infra/keycloak/dev_token.py {{ quote(user) }}

# Replace a test user's case file with a persona's (no model call): `just seed aleksi --user aino.testi`
[working-directory('backend')]
seed persona *args:
    {{ uv_run }} python -m raindeer.evals.seed {{ quote(persona) }} {{ args }}

# Run the background worker (Procrastinate)
[working-directory('backend')]
worker:
    {{ uv_run }} python -m raindeer.worker

# The showcase from a stopped stack: services, migrations, the realm check, the other demo
# users' files seeded, then the API, the worker and the frontend in replay, and the readiness
# check (docs/showcase.md)
# Bring the whole demo up from a stopped stack, replayed, at http://localhost:3100
demo: _demo-data up migrate _demo-realm _demo-seed (_demo "replay" "frontend")

# Compose binds data/ beside the compose file, so `just up` from another checkout (a worktree)
# would recreate Postgres and SeaweedFS on that checkout's empty data/ (task 9.4)
_demo-data ports="8100 3100":
    #!/usr/bin/env bash
    set -euo pipefail
    cd {{ quote(justfile_directory()) }}
    if [ "$(cd "$(git rev-parse --absolute-git-dir)" && pwd -P)" != "$(cd "$(git rev-parse --git-common-dir)" && pwd -P)" ]; then
        echo "demo: this is a git worktree; run \`just demo\` from the main checkout, whose data/ the stack uses" >&2
        exit 1
    fi
    bound=$(docker inspect raindeer-postgres-1 --format '{{{{range .Mounts}}{{{{if eq .Destination "/var/lib/postgresql/data"}}{{{{.Source}}{{{{end}}{{{{end}}' 2>/dev/null || true)
    if [ -n "$bound" ] && [ "$bound" != {{ quote(justfile_directory() / "data/postgres") }} ]; then
        echo "demo: Postgres runs on $bound, not this checkout's data/; run \`just demo\` from the checkout that started it" >&2
        exit 1
    fi
    # Another server on the demo's ports would answer the readiness check in its place.
    for port in {{ ports }}; do
        if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
            echo "demo: port $port is taken; stop what runs there first (\`just api\`, \`pnpm dev\`, an earlier demo or live stack)" >&2
            exit 1
        fi
    done

# Empty the demo user's case file and seed the others again (eero.testi, anna.testi, iida.testi), on each stack that runs
[working-directory('backend')]
demo-reset:
    #!/usr/bin/env bash
    set -euo pipefail
    running() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
    reset=0
    # The live stack (task L.2): its API, and its own database for the seed.
    if running 8200; then
        live_url=$({{ live_database_url }})
        RAINDEER_DATABASE_URL="$live_url" {{ uv_run }} python -m raindeer.evals.demo reset \
            --api-url http://127.0.0.1:8200 --web-url http://localhost:3200
        reset=1
    fi
    if running 8100; then
        {{ uv_run }} python -m raindeer.evals.demo reset
        reset=1
    fi
    if [ "$reset" = 0 ]; then
        echo "demo-reset: neither stack runs (no API on 8200 or 8100); start \`just live\` or \`just demo\` first" >&2
        exit 1
    fi

# The demo users beside aino.testi (task 9.8): eero.testi with Aleksi's file after months of use,
# anna.testi with Jari's (social assistance), iida.testi with Iida's and her study grant (task 12.5),
# through the commands, with no model call
[working-directory('backend')]
_demo-seed:
    {{ uv_run }} python -m raindeer.evals.demo seed

# The realm and its test user: a token for aino.testi proves both (the realm import is the owner's)
[working-directory('backend')]
_demo-realm:
    @{{ uv_run }} python ../infra/keycloak/dev_token.py aino.testi > /dev/null || { echo "demo: no token for aino.testi; the raindeer realm or its test user is missing (docs/owner-checklist.md)" >&2; exit 1; }

# Run the API and the worker in demo mode: fixed clock, intake and the agents replayed from cassettes (ADR-0027)
demo-up: (_demo "replay")

# Each process records its agents' calls to evals/fixtures/llm/demo/ while intake replays;
# `just e2e aleksi` against it records the story (evals/fixtures/llm/demo/README.md).
# Run the demo stack with the agents live, recording their answers (ADR-0027)
demo-record: (_demo "record")

# Replayed intake with live agents (ADR-0027; the live stack replaced it in the runbook, task L.2): as
# `just demo`, but the agents call the showcase
# models, recorded to a temporary folder so the committed cassettes stay as they are. Costs money.
# Run the demo with the agents live on the gateway's mapping, at http://localhost:3100
demo-live: _demo-data _demo-realm _demo-seed (_demo "record" "frontend" "scratch")

# The showcase's live stack beside the demo (task L.1, docs/showcase.md): its own database
# (raindeer_live), the API on 8200, the worker and a production build of the frontend on 3200,
# with every model call live (reading documents too), the demo's fixed clock and nothing recorded.
# Costs money.
# Run a second stack with live models and live document reading at http://localhost:3200
[working-directory('backend')]
live: (_demo-data "8200 3200") up _demo-realm
    #!/usr/bin/env bash
    set -euo pipefail
    TMPDIR=${TMPDIR:-/tmp}
    psql() {
        docker compose -f {{ quote(justfile_directory() / "infra/compose/docker-compose.yml") }} \
            exec -T postgres psql -U postgres -v ON_ERROR_STOP=1 -qtA "$@"
    }
    # Its own database: the worker's queue lives in the app database, and a second worker there
    # would take the demo's jobs. init.sh creates it on a fresh volume; this, on an existing one.
    # Each query assigned first, so a failing psql stops the recipe (set -e skips `[ "$(…)" ]`).
    found=$(psql -d postgres -c "SELECT 1 FROM pg_database WHERE datname = 'raindeer_live'")
    if [ -z "$found" ]; then
        echo "live: creating the database raindeer_live"
        psql -d postgres -c "CREATE DATABASE raindeer_live OWNER raindeer" \
            -c "REVOKE CONNECT ON DATABASE raindeer_live FROM PUBLIC"
    fi
    psql -d raindeer_live -c "CREATE EXTENSION IF NOT EXISTS vector"
    # The configured URL with the database swapped, never printed; the shell's value wins over
    # the .env file in every `uv run` below.
    RAINDEER_DATABASE_URL=$({{ live_database_url }})
    export RAINDEER_DATABASE_URL
    {{ uv_run }} alembic upgrade head
    # On first use: the corpus from the recorded fixtures (its embeddings replayed, no model call),
    # then its parameters.
    sections=$(psql -d raindeer_live -c 'SELECT count(*) FROM section_versions')
    if [ "$sections" = 0 ]; then
        {{ uv_run }} python -m raindeer.corpus --fixtures
    fi
    parameters=$(psql -d raindeer_live -c 'SELECT count(*) FROM parameters')
    if [ "$parameters" = 0 ]; then
        {{ uv_run }} python -m raindeer.corpus --parameters
    fi
    # The demo users' files, as `just demo` seeds them (task L.2; no model call).
    {{ uv_run }} python -m raindeer.evals.demo seed
    # Live over any .env: the cassettes emptied (an empty value is unset), the demo's clock, so the
    # story's deadlines and the seeded files read as in the runbook (task L.2). Every alias
    # external, as the demo's, so text to the hosted models is redacted; scans and photos go
    # unredacted to raindeer-ocr only, approved for it (ADR-0017). The runbook: TEST letters only,
    # uploaded by the presenter.
    export RAINDEER_FIXED_NOW={{ demo_now }} RAINDEER_LLM_CASSETTES='' RAINDEER_LLM_AGENT_CASSETTES='' \
        RAINDEER_LLM_REPLAY_MODE=live RAINDEER_SYNTHETIC_DATA_ONLY=true \
        RAINDEER_LLM_EXTERNAL_ALIASES=raindeer-extract,raindeer-vision,raindeer-explain,raindeer-draft,raindeer-verify,raindeer-small,raindeer-embed,raindeer-rerank,raindeer-ocr,raindeer-scenario \
        RAINDEER_INTAKE_OCR=hosted RAINDEER_INTAKE_IMAGE_PATH=ocr \
        RAINDEER_APP_URL=http://localhost:3200
    # Next reads these over the frontend's .env files.
    export RAINDEER_WEB_ORIGIN=http://localhost:3200 RAINDEER_API_URL=http://127.0.0.1:8200
    log="${TMPDIR%/}/raindeer-live-next.log"
    echo "live: building the frontend; it logs to $log"
    (cd ../frontend && pnpm build > "$log" 2>&1) || { echo "live: the frontend build failed; see $log" >&2; exit 1; }
    trap 'kill $(jobs -p) 2>/dev/null' EXIT
    {{ uv_run }} python -m raindeer.worker &
    worker=$!
    {{ uv_run }} uvicorn --factory raindeer.api.app:create_app --host 127.0.0.1 --port 8200 &
    api=$!
    # On the loopback only, as the API: the paid stack stays off the venue's network.
    (cd ../frontend && exec node_modules/.bin/next start -H 127.0.0.1 -p 3200 >> "$log" 2>&1) &
    web=$!
    {{ uv_run }} python -m raindeer.evals.demo ready --api-url http://127.0.0.1:8200 --web-url http://localhost:3200
    while kill -0 "$worker" 2>/dev/null && kill -0 "$api" 2>/dev/null && kill -0 "$web" 2>/dev/null; do sleep 1; done
    echo "live: a process stopped; the live stack is down" >&2
    exit 1

[working-directory('backend')]
_demo mode frontend="" agents="committed":
    #!/usr/bin/env bash
    set -euo pipefail
    TMPDIR=${TMPDIR:-/tmp}
    cassettes={{ quote(justfile_directory() / "evals/fixtures/llm/demo") }}
    if [ "{{ agents }}" = scratch ]; then
        cassettes=$(mktemp -d "${TMPDIR%/}/raindeer-demo-live.XXXXXX")
        echo "demo: the agents are live; their calls are recorded to $cassettes, not committed"
    fi
    # The cassettes were recorded with every alias external (task 7.5, DEFAULT_EXTERNAL_ALIASES),
    # set here over any .env: other settings would redact differently and miss them (ADR-0022).
    # Nothing leaves the machine in replay; in record mode only the agents' calls do.
    export RAINDEER_FIXED_NOW={{ demo_now }} RAINDEER_SYNTHETIC_DATA_ONLY=true \
        RAINDEER_LLM_REPLAY_MODE={{ mode }} \
        RAINDEER_LLM_EXTERNAL_ALIASES=raindeer-extract,raindeer-vision,raindeer-explain,raindeer-draft,raindeer-verify,raindeer-small,raindeer-embed,raindeer-rerank,raindeer-ocr,raindeer-scenario \
        RAINDEER_LLM_CASSETTES={{ quote(justfile_directory() / "evals/fixtures/llm/intake") }} \
        RAINDEER_LLM_AGENT_CASSETTES="$cassettes" \
        RAINDEER_INTAKE_OCR=hosted RAINDEER_INTAKE_IMAGE_PATH=ocr
    trap 'kill $(jobs -p) 2>/dev/null' EXIT
    {{ uv_run }} python -m raindeer.worker &
    worker=$!
    {{ uv_run }} uvicorn --factory raindeer.api.app:create_app --host 127.0.0.1 --port 8100 &
    api=$!
    web=$api
    if [ -n "{{ frontend }}" ]; then
        # As Playwright starts it (`exec`, so the trap reaches Next itself), logged to a file outside
        # frontend/test-results, which every Playwright run empties.
        log="${TMPDIR%/}/raindeer-demo-next.log"
        echo "demo: the frontend logs to $log"
        (cd ../frontend && exec node_modules/.bin/next dev -p 3100 > "$log" 2>&1) &
        web=$!
        {{ uv_run }} python -m raindeer.evals.demo ready
    fi
    # Any one stopping (the worker refusing to start, say) stops all; macOS bash has no `wait -n`.
    while kill -0 "$worker" 2>/dev/null && kill -0 "$api" 2>/dev/null && kill -0 "$web" 2>/dev/null; do sleep 1; done
    echo "demo: a process stopped; the demo is down" >&2
    exit 1

# Run backend, frontend and infra script linters, format checks and type checks
lint: lint-backend lint-frontend lint-infra

# Run Ruff, the Ruff format check and mypy in backend/
[working-directory('backend')]
lint-backend:
    uv run ruff check
    uv run ruff format --check
    uv run mypy src

# Run ESLint, the TypeScript check, the Prettier check and the generated API types' drift check in frontend/
[working-directory('frontend')]
lint-frontend:
    pnpm lint
    pnpm typecheck
    pnpm format:check
    pnpm --silent exec openapi-typescript ../backend/openapi.json 2>/dev/null | diff -q src/lib/api/schema.d.ts - >/dev/null || { echo "src/lib/api/schema.d.ts is stale: run pnpm gen:api" >&2; exit 1; }

# Run Ruff and mypy on the Python scripts in infra/ and ShellCheck on every tracked shell script
[working-directory('backend')]
lint-infra:
    uv run ruff check --config pyproject.toml ../infra
    uv run ruff format --check --config pyproject.toml ../infra
    uv run mypy --strict ../infra/litellm
    docker run --rm -v {{ quote(justfile_directory()) }}:/mnt:ro -w /mnt {{ shellcheck_image }} $(git -C .. ls-files '*.sh')

# Run backend and frontend tests
test: test-backend test-frontend

# Run pytest in backend/
[working-directory('backend')]
test-backend:
    {{ uv_run }} pytest

# Run Vitest in frontend/
[working-directory('frontend')]
test-frontend:
    pnpm test

# Run the Playwright end-to-end tests against the local stack (`just up` and `just api` first; not in CI)
[working-directory('frontend')]
e2e *args:
    pnpm exec playwright test {{ args }}

# Regenerate the synthetic test documents (PDF and scan) and golden files from evals/documents/sources
[working-directory('backend')]
documents:
    uv run python -m raindeer.evals.documents

# Record the OCR cassettes on the golden scans against the gateway (owner's machine);
# `--provider vision`, `--document ID` and `--missing` limit the run
[working-directory('backend')]
record-ocr *args:
    {{ uv_run }} python -m raindeer.evals.ocr {{ args }}

# Record classification and text-path extraction cassettes on the golden PDFs (owner's machine);
# `--live` runs without writing cassettes; `--stage`, `--document ID`, `--type` and `--missing` limit it
[working-directory('backend')]
record-text-path *args:
    {{ uv_run }} python -m raindeer.evals.text_path {{ args }}

# Record the verifier's cassettes on a few labelled claims of the agent eval (task 7.11);
# `--live` runs without writing cassettes, `--case ID` limits it
[working-directory('backend')]
record-verify *args:
    {{ uv_run }} python -m raindeer.evals.agents.verify_cases {{ args }}

# Record the explainer's cassettes: every golden Kela decision of the seeded personas, on the
# test database in a transaction that is rolled back (task 7.12); `--live` runs without writing
# cassettes, `--case NAME` records only that case and replays the others
[working-directory('backend')]
record-explain *args:
    {{ uv_run }} python -m raindeer.evals.agents.explain_cases {{ args }}

# Record the drafter's cassettes: the golden cases of the draft specs with drafted fields, each
# persona seeded afresh on the test database in a transaction that is rolled back (task 7.14);
# `--live` runs without writing cassettes, `--case NAME` records only that case, `--story` only
# the Aleksi story's appeal after tracking its deadline (task 7.17)
[working-directory('backend')]
record-draft *args:
    {{ uv_run }} python -m raindeer.evals.agents.draft_cases {{ args }}

# Record the chat agent's cassettes: a few golden questions per context type and two out-of-scope
# prompts, each persona seeded afresh on the test database in a transaction that is rolled back
# (task 7.13); `--live` runs without writing cassettes, `--case NAME` records only that case
[working-directory('backend')]
record-chat *args:
    {{ uv_run }} python -m raindeer.evals.agents.chat_cases {{ args }}

# Record the estimate judge's cassettes: the labelled AI estimates of evals/golden/what_if/,
# each judged three times by verify_estimate, with their outcomes (task 11.5); `--live` runs
# without writing cassettes, `--case ID` records only that case
[working-directory('backend')]
record-estimates *args:
    {{ uv_run }} python -m raindeer.evals.what_if.estimate_cases {{ args }}

# Record the What if assistant's cassettes: a change of each catalog type, a combined change, an
# AI estimate and a referral, each persona seeded afresh on the test database in a transaction
# that is rolled back, with their outcomes (task 11.6); `--live` runs without writing cassettes,
# `--case NAME` records only that case
[working-directory('backend')]
record-what-if *args:
    {{ uv_run }} python -m raindeer.evals.what_if.chat_cases {{ args }}

# Record classification and extraction cassettes on the golden scans, on each image path (owner's
# machine; OCR replays from record-ocr's cassettes); `--live`, `--stage`, `--path`, `--document`,
# `--type` and `--missing` limit it
[working-directory('backend')]
record-image-path *args:
    {{ uv_run }} python -m raindeer.evals.image_path {{ args }}

# Fetch every consolidated version of the corpus acts from Finlex (live, public data) into
# evals/fixtures/corpus/finlex/ with a manifest; `--statute 938/2014` limits it (repeatable)
[working-directory('backend')]
corpus-fixtures *args:
    {{ uv_run }} python -m raindeer.evals.corpus_fixtures {{ args }}

# Regenerate the rules engine's reference tables (backend/src/raindeer/engines/rules/reference/)
# from evals/fixtures/reference/ and the corpus fixtures; offline; `--check` only compares
[working-directory('backend')]
rules-tables *args:
    uv run python -m raindeer.evals.rules_tables {{ args }}

# Sync the corpus acts into the database and the `corpus` bucket, from Finlex (live, public data)
# or with `--fixtures` from the recorded fixtures, then embed the new chunks (`--fixtures` replays the
# embedding cassette); `--statute 938/2014` (repeatable), `--language fin`, `--reembed` (a new model behind
# the embed alias), `--backfill` (references and chunks for stored section versions that lack them),
# `--fixtures --record` (records the cassette live; no database writes) and `--report`
# (writes evals/reports/corpus-sync-<date>.md)
[working-directory('backend')]
corpus-sync *args:
    {{ uv_run }} python -m raindeer.corpus {{ args }}

# Run an evaluation suite (`extraction`, `retrieval`, `agents`, `rules`, `what_if`; default: all)
# and write its report under evals/reports/; replays the cassettes unless `--record` (rewrites
# them) or `--live` (writes none) calls the gateway (`rules` calls no model). `agents --record
# --only answer/` records only the chat answers; `what_if --record --only cat-01` only that case
[working-directory('backend')]
eval suite="all" *args:
    {{ uv_run }} python -m raindeer.evals {{ suite }} {{ args }}

# Run the smoke suite against the gateway and write evals/reports/smoke-models-<date>.{md,json};
# `--record` re-records the cassettes, `--alias extract` limits the run (repeatable)
[working-directory('backend')]
smoke-models *args:
    {{ uv_run }} python -m raindeer.llm.smoke {{ args }}

# Run the event stand's paper toss leaderboard on http://127.0.0.1:8200 (not part of the product; leaderboard/README.md)
leaderboard *args:
    python3 leaderboard/server.py {{ args }}
