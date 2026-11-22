# rAIndeer

A personal case file for Finnish residents: it reads the user's own documents, explains
decisions, tracks deadlines, simulates changes and prepares drafts the user submits
themselves. It never acts on the user's behalf.

_Tiedä, mihin sinulla on oikeus._

## Documentation

| File | What it is |
| --- | --- |
| `docs/product-concept.md` | Product concept, user flow, object model, feasibility |
| `docs/implementation-plan.md` | Stack, architecture, data model, commands, phases |
| `docs/tasks/` | Session-sized tasks per phase |
| `docs/adr/` | Architecture decision records |
| `docs/design/prototype/` | Clickable prototype screens (reference for the frontend) |
| `docs/owner-checklist.md` | Manual setup steps |
| `docs/local-environment.md` | Hosts, ports, gateway and model providers per alias |
| `docs/showcase.md` | Showcase runbook: `just live` and the `just demo` standby, the script, the reset, a phone |
| `STATUS.md` | Where the work stands right now |

## Working with Claude Code

Work happens in short sessions, one task each. The repository is the shared memory:
`STATUS.md` says what's next, `docs/tasks/` says what "done" means, commits record what happened.

1. `claude` in the repository root, then `/start-session`.
2. Approve the plan; the agent implements with tests.
3. `/end-session` — checks, independent review, status update, commit.
4. Review the commit or pull request yourself, answer anything under "Decisions needed".

Plan each phase with `/plan-phase N` (runs on Opus) before starting its tasks.

## Quick start

Everything runs on your machine; all ports are bound to `127.0.0.1`. The model aliases map to the
owner's local models and hosted Mistral OCR (`docs/local-environment.md`), which only the owner's
machine reaches; other developers replay recorded fixtures or map the aliases to models of their own.

### 1. Prerequisites

| Tool | Tested with | Notes |
| --- | --- | --- |
| Docker with Compose | Docker 29.8, Compose 5.5 | The daemon must be running, also for `just lint` (ShellCheck runs in a container) |
| Git | 2.50 | |
| uv | 0.12.19 | Finds or downloads Python 3.12 |
| Python | 3.12 | Optional; uv fetches it if missing |
| Node | 22 LTS | |
| pnpm | 12.6.0 | Pinned in `frontend/package.json` (`packageManager`) |
| just | 1.58.0 | Older versions may lack the `[working-directory]` attribute |
| openssl | any | Only to generate secrets |

### 2. Configure

```sh
cp infra/compose/.env.example infra/compose/.env
```

Fill in every empty value in `infra/compose/.env`, except the ones listed below as staying empty;
Compose refuses to start while any required one is missing (optional services included). Keep the values in a password manager; never commit the file.

- Secrets: `openssl rand -hex 32` (64 hex characters; nothing Compose, connection URLs or command
  lines trip over).
- Fixed formats, as the comments in the file say: `LITELLM_MASTER_KEY` and `OPEN_WEBUI_LITELLM_KEY`
  start with `sk-`; `LANGFUSE_ENCRYPTION_KEY` is `openssl rand -hex 32`; `RAINDEER_MASTER_KEY` is
  `openssl rand -base64 32`; `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` start with `pk-lf-` /
  `sk-lf-` (leave both empty to switch tracing off).
- `RAINDEER_DATABASE_URL` and `RAINDEER_TEST_DATABASE_URL`: replace `<password>` with
  `RAINDEER_DB_PASSWORD`. `RAINDEER_LLM_API_KEY`: the LiteLLM master key.
- The two login e-mail addresses (Langfuse, Open WebUI) can be anything; no mail is sent.
- Postgres, Keycloak, Langfuse and Open WebUI read their passwords and accounts on the **first
  start only**. Changing them later means their admin UI or an empty data directory under `data/`
  (Keycloak's state lives in `data/postgres`). Never change `LITELLM_SALT_KEY`, `LANGFUSE_SALT` or
  `LANGFUSE_ENCRYPTION_KEY` after the first start: stored data can't be read any more.
- Stay empty: the provider variables (`OLLAMA_API_BASE`, `MISTRAL_API_KEY`, …) until phase 2, and
  `LITELLM_LANGFUSE_HOST` (LiteLLM then traces to the local Langfuse).

### 3. Install dependencies

```sh
cd backend && uv sync && cd ..
cd frontend && pnpm install && cd ..
```

### 4. Start the stack

```sh
just up
just migrate
```

`just up` starts Postgres, SeaweedFS, LiteLLM, Keycloak and Mailpit and returns once all are
healthy; the first start pulls images and initialises the databases, which takes a few minutes.
`just migrate` applies the app's and Procrastinate's schema and is safe to run again.
Use `just up-full` instead to add Langfuse and Open WebUI.

Then, each in its own terminal:

```sh
just api
just worker
cd frontend && pnpm dev
```

Check: `curl http://127.0.0.1:8100/health` returns `{"status":"ok","database":"ok"}`, and the worker
logs a `worker_heartbeat` line once a minute.

`just down` stops every service, including the optional ones. Data stays in `data/`
(git-ignored); delete a service's subdirectory there to start it from scratch.

**Demo mode** (ADR-0027), for the frontend without model costs: instead of `just api` and
`just worker`,

```sh
just seed aleksi --user eero.testi   # Aleksi's case file ("A seeded case file" below)
just demo-up                         # API and worker on the clock 2026-10-05 09:00, intake and agents from the cassettes
cd frontend && pnpm dev
```

On the demo clock Aleksi's appeal deadline (2026-10-23) is still ahead and left proposed. Only on synthetic data: the fixed clock (`RAINDEER_FIXED_NOW`) is refused without
`RAINDEER_SYNTHETIC_DATA_ONLY=true`. An upload in demo mode is answered from
`evals/fixtures/llm/intake/`; a file nobody recorded fails with `models_unavailable` after the
worker's retries. The agents (explanation, chat, drafter, What if) answer from
`evals/fixtures/llm/demo/`, recorded on the Aleksi story on the showcase models with
`just demo-record` (see the README there). For a showcase, `just demo` brings all of it up with
the frontend from a stopped stack: `docs/showcase.md`.

### 5. Services

| Service | URL | Login |
| --- | --- | --- |
| Web (Next.js) | http://localhost:3100 | — |
| API | http://127.0.0.1:8100/health | — |
| Keycloak | http://localhost:8080/admin | `admin` / `KEYCLOAK_ADMIN_PASSWORD` |
| Keycloak realm `raindeer` | http://localhost:8080/realms/raindeer/account | test users `aino.testi`, `eero.testi` / `KEYCLOAK_TEST_USER_PASSWORD` |
| LiteLLM | http://localhost:4000 (admin UI at `/ui`) | `admin` / `LITELLM_MASTER_KEY` |
| Mailpit | http://localhost:8025 (SMTP on port 1025) | — |
| Object storage (SeaweedFS S3) | http://localhost:9000 | `RAINDEER_S3_ACCESS_KEY` / `RAINDEER_S3_SECRET_KEY` |
| Postgres | `localhost:5432`, database `raindeer` | `raindeer` / `RAINDEER_DB_PASSWORD` |
| Langfuse (`just up-full`) | http://localhost:3000 | `LANGFUSE_INIT_USER_EMAIL` / `LANGFUSE_INIT_USER_PASSWORD` |
| Open WebUI (`just up-full`) | http://localhost:3001 | `OPEN_WEBUI_ADMIN_EMAIL` / `OPEN_WEBUI_ADMIN_PASSWORD` |

The full port list is in `docs/local-environment.md`. `just` with no arguments lists every command;
`just lint test` runs all checks.

### 6. Calling the API

Every route except `/health` needs a Keycloak access token. `just token <user>` prints one for a
test user of the local realm (password grant of the dev-only `raindeer-dev` client); it lasts five
minutes. The first call with a new user registers it.

```sh
TOKEN=$(just token aino.testi)
curl http://127.0.0.1:8100/v1/now -H "Authorization: Bearer $TOKEN"
```

Writes go through `POST /v1/commands/<name>` and need an `Idempotency-Key` header with a new UUID
per action; sending the same key again replays the stored result instead of running it twice.

```sh
curl -X POST http://127.0.0.1:8100/v1/commands/update_preferences \
  -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" -d '{"locale": "en"}'
```

Every route with its typed input and response is in `backend/openapi.json`, or interactively at
http://127.0.0.1:8100/docs while `just api` runs. After changing a route or model, run
`just openapi`: the tests fail while the committed file is stale.

#### A seeded case file

`just seed <persona> --user <test user>` replaces a realm test user's case file with a synthetic
persona's (`aleksi`, `sanna`, `jari`, `mikael`, `iida`; `evals/personas/`): onboarding answers,
the persona's golden documents read as intake would and reviewed, the income cross-check and
the found deadlines. It runs through the commands, on the persona's dates, with no model call
and no worker job. It needs `just up` and `just migrate`. Stop `just worker` while it runs: the
documents carry their past receipt dates, so the intake sweeper could take one before the seed
does and call the models. Tracked deadlines already past today become missed at the worker's next
daily run. One persona at a time per test user:

```sh
just seed aleksi --user aino.testi
just seed mikael --user eero.testi
```

### 7. Model smoke suite

`just smoke-models` checks what each role alias's model can do (JSON schema, tool calling,
Finnish, long context, vision, embeddings, OCR) through the LiteLLM gateway at
`RAINDEER_LLM_BASE_URL`, with synthetic TEST inputs only. Only the owner's machine reaches the
models (ADR-0012). The report goes to `evals/reports/smoke-models-<date>.{md,json}` (a run limited
with `--alias` adds the roles to the name; a later run on the same day replaces the file); the exit
code is 1 when a required check failed or errored. The suite, its prompts and which checks are
required per alias are in `evals/smoke/`. Every case retries like any model call, so against an
unreachable gateway a full run takes about 1.5 minutes before it reports every case as an error.

```sh
just smoke-models                          # every alias, live
just smoke-models --alias explain          # one alias (repeatable)
just smoke-models --record --alias vision  # live, and re-record that alias's cassettes
```

`just test` replays every smoke case from the cassettes in `evals/fixtures/llm/smoke/` without
network access and checks it gives the outcome recorded with it. A case without a cassette fails
and prints the `--record` command for its alias; re-record after changing a smoke prompt, the
suite inputs or the test page. The cassettes are live recordings from the owner's models (task
2.8); `--record` also rewrites `outcomes.json` next to them, so commit both together. Only the
owner's machine can re-record (README in that directory).

### 8. Model call tracing

With `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` set and `just up-full` running, every model
call through the client shows up in the local Langfuse (http://localhost:3000) with its alias,
prompt name and version, usage, latency and outcome, but without prompt or answer text. LiteLLM's
own traces there show `redacted-by-litellm`; tool calls keep only the tool name (ADR-0014).

To see the text while debugging locally, set `RAINDEER_LLM_TRACE_CONTENT=true` in
`infra/compose/.env` and restart the API or script. The app refuses to start with it on and a
non-local `LANGFUSE_HOST` (local means `localhost`, a loopback address or `langfuse-web`). Synthetic data only;
switch it back off afterwards. Image and document bytes are never traced. This changes only the
app's traces: LiteLLM keeps its traces and logs free of text either way
(`turn_off_message_logging` in every mapping under `infra/litellm/`).

### 9. Uploading a document

`POST /v1/uploads` takes one file as `multipart/form-data` in the field `file`: a PDF (up to 30
pages), JPEG or PNG, up to 20 MB. The API encrypts it with the user's key, stores it in object
storage under ids only, and registers it with `register_document`; the same file again returns the
first document with `"duplicate": true` (ADR-0015). Synthetic TEST documents are in
`evals/fixtures/documents/`.

```sh
curl -X POST http://127.0.0.1:8100/v1/uploads \
  -H "Authorization: Bearer $TOKEN" -F "file=@evals/fixtures/documents/aleksi-payslip-2026-09.pdf"
```

`just worker` then runs the intake job: parse, OCR for image pages (`RAINDEER_INTAKE_OCR`, default
hosted Mistral OCR), classify, extract (`RAINDEER_INTAKE_IMAGE_PATH`, default `ocr`), validate. The
document ends `extracted`, with proposed facts or decisions and a review card in `/v1/now`, or
`failed` with a reason code (`/v1/documents`). Nothing read from a document counts until the user
answers it with `review_document`; `GET /v1/documents/{id}` lists what the review must answer.
The worker needs the gateway: with the models unreachable, a document stays `parsing` and fails
with `models_unavailable` after about an hour of retries; `retry_document` queues it again.

### 10. Evaluations

`just eval [suite]` runs an evaluation suite (`extraction`, or `all`, the default) and exits 1 when
a threshold in the suite's config fails, or when a replay doesn't reproduce the recorded
outcomes. `just eval extraction` runs every golden rendering through intake's stages on each path
(text layer, hosted OCR, vision transcription, direct vision) and scores the fields against the
golden files; its thresholds are in `evals/extraction/suite.yaml`.

```sh
just eval extraction                            # replay the recorded run, any machine
just eval extraction --document aleksi-yleistuki --path ocr_hosted
just eval extraction --record                   # live, re-records the cassettes (owner's machine)
just eval extraction --live                     # live, without writing cassettes
```

Replay needs neither the gateway nor `.env`, and `just test` checks that it reproduces the recorded
outcomes (`evals/fixtures/llm/intake/outcomes.json`). Only a full `--record` run writes the
committed report `evals/reports/eval-extraction-<date>.{md,json}`; replay, live and partial runs
write `.local.` reports, which git ignores. A prompt change needs a new prompt version and a
`--record` run with the owner.

`just eval retrieval` asks the 30 Finnish and the Swedish questions of
`evals/golden/retrieval/questions.yaml` against the corpus fixtures and reports recall and MRR per
stage (FTS, vector, fused, reranked) and language; the gate is recall@5 on the Finnish questions,
reranked (`evals/retrieval/suite.yaml`). It syncs the fixtures into the test database
(`RAINDEER_TEST_DATABASE_URL`) inside a transaction it rolls back, so the database must hold no
corpus acts.

### 11. Legal corpus

Seven acts, in Finnish and Swedish, with every consolidated version Finlex lists (ADR-0020). The
raw XML of each version is stored once in the `corpus` bucket; each section's wordings become
section versions with their own validity, plus references, chunks and embeddings.

```sh
just corpus-sync --fixtures --report            # from the recorded fixtures, replays the embeddings
just corpus-sync --statute 938/2014             # from Finlex (live, public data), embeds live
just corpus-fixtures --statute 938/2014         # re-record the Finlex fixtures (live)
```

A sync from Finlex needs `RAINDEER_FINLEX_USER_AGENT` and the gateway settings; `--fixtures` needs
no network. Running a sync again writes nothing unless Finlex changed. Exit codes: 0 synced and
embedded, 1 Finlex didn't serve a listed version, 2 a missing setting, 3 the embedding model was
unavailable (run it again to fill the vectors), 4 the fixture cassette has no answer.

The corpus is public data for any signed-in user: `GET /v1/corpus/section-versions/{id}` returns
one wording with its validity and Finlex link. `get_section`, `search_corpus` and `expand`
(`raindeer.corpus.tools`) are the retrieval tools phase 7's agents use.

### Troubleshooting

- A port is already taken: another local service uses it. Stop it; the ports are fixed in
  `infra/compose/docker-compose.yml`.
- Linux: Docker creates missing `data/` subdirectories as root, and ClickHouse (uid 101) can't write
  to `data/clickhouse`. Create it first and hand it over: `mkdir -p data/clickhouse && sudo chown 101:101 data/clickhouse`
  (not verified; the stack has only run on macOS so far).
- `just up` fails on a first start: run it again, and keep the full output if it fails twice.
