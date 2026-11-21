# rAIndeer — technical implementation plan

Sep 25, 2026 · @Imper Tubatus

## Purpose and scope

This plan turns the [product concept doc](https://claude.ai/code/artifact/1d35fec7-9dc6-4e28-85c8-c31d2a9fa8da) into a buildable system. It lists what you set up by hand and what a coding agent implements, phase by phase.

**Goal of this build:** a working MVP for one persona (unemployed renter) running on your own hardware with local models. It should support the full loop from the user flow: signup, onboarding, document intake, the Now view, decision explanation, deadlines, one scenario type and three draft types.

**In scope**

- Backend: FastAPI command layer, case-file database, document intake, deadline engine, rules engine v1, legal corpus for four acts, agents for extraction, explanation, verification and drafting.
- Frontend: Next.js PWA with the prototype's screens and a scoped chat panel.
- Local development stack with Docker Compose, local models via LiteLLM, tracing via Langfuse.
- Tests and evaluation sets for extraction, deadlines, rules and retrieval.

**Out of scope for now**

- Production hosting, the real FTN broker integration, native app store builds.
- Digipost, Kanta, PSD2 and EUDI wallet integrations.
- Real users or real third-party personal data. Only synthetic test documents and your own documents are used until a DPIA is done.

**Project context and revised scope (owner, 2026-10-28).** rAIndeer is a university project of three developers, not meant to be deployed now. It is tested with artificial data only, and no lawyer reviews its rules: the owner's sign-off is the review, and staging, production, the DPIA and the legal review are out of scope. Models move from the owner's Unraid to hosted providers once phase 5's search is in place (task 5.16), so every developer can make live calls. About 100 € has to cover development, testing by the three developers and the final showcase, which gets the fastest and most capable models the budget allows. The remaining order is: phase 5 (without 5.11 and 5.12) → phase 7 (the owner) alongside phase 8 (a co-developer) → an alignment session → phase 6 → phase 9 as showcase readiness. Details under "Implementation phases".

## Architecture overview

One Python codebase runs as two processes: the API and the worker. Both talk to Postgres, object storage and the LiteLLM gateway. The frontend talks only to the API.

```mermaid
flowchart LR
  W[Next.js PWA] -->|REST + SSE| API[FastAPI API<br/>commands, queries, chat]
  API --> DB[(Postgres 16<br/>pgvector, jobs)]
  API --> S3[(S3-compatible storage<br/>encrypted files)]
  API -->|enqueue| WK[Worker<br/>Procrastinate]
  WK --> DB
  WK --> S3
  API --> GW[LiteLLM proxy]
  WK --> GW
  GW --> OL[Local models<br/>e.g. Ollama, vLLM on Unraid]
  GW --> HP[Hosted model APIs<br/>e.g. Cerebras, Mistral]
  WK --> OCR[OCR engine<br/>local, or hosted via the gateway]
  API --> KC[Keycloak<br/>OIDC, passkeys]
  GW --> LF[Langfuse]
  WB[Open WebUI<br/>internal workbench] --> GW
```

### Three flows to keep in mind

1. **Document intake:** upload → encrypt and store → enqueue job → OCR/layout parsing → classify document type → extract to the type's schema → validate → create proposed facts, a Decision object and findings → run deadline and rules engines → user reviews on the Now view.
2. **Scoped chat:** the frontend sends the question plus the object in view → the chat agent gets read tools (case file, corpus) and command tools with a propose flag → the answer streams back over SSE with typed object cards and citations.
3. **Reminders:** a periodic worker job scans deadlines and obligations → creates notifications by lead time (14, 7, 3, 1 days) → sends in-app and email (push later).

## Stack decisions

These follow the frameworks table in the concept doc, narrowed to one choice per layer for the MVP.

| Area | Choice | Notes |
| --- | --- | --- |
| Python tooling | Python 3.12, uv, Ruff, mypy, pytest, Hypothesis | Strict typing in the domain package; property tests for engines |
| API | FastAPI, Pydantic v2 | OpenAPI schema generates the frontend's typed client |
| Database | Postgres 16 + pgvector, SQLAlchemy 2 (async), Alembic | One store for case file, corpus, vectors and jobs |
| Background jobs | Procrastinate | Postgres-backed queue with periodic tasks; no Redis needed |
| Object storage | S3-compatible: SeaweedFS locally (ADR-0007), managed storage in production | MinIO Community Edition is unmaintained upstream |
| Encryption | `cryptography` (AES-GCM), envelope encryption | `KeyProvider` interface: local key file in dev, cloud KMS in production |
| Identity | Keycloak (OIDC, passkeys) | FTN broker (Idura or Signicat) added later as an identity provider in Keycloak |
| Agents | Own tool loop over the LLM client (ADR-0023) | Not Pydantic AI (owner, 2026-11-02): keeps the egress guard, replay and tracing in one client |
| LLM gateway | LiteLLM proxy | Role aliases in `config.yaml`; its own Postgres database; local or shared instance (ADR-0012) |
| Document parsing | Docling + an OCR engine, PyMuPDF | `OcrProvider` interface: a local engine or hosted OCR through the gateway |
| PII | Microsoft Presidio | Custom Finnish recognizers: henkilötunnus with checksum, IBAN, phone, address |
| Rules engine | Plain Python over the sourced `parameters` table and generated reference tables (ADR-0028) | Decided without a spike in the phase 6 planning (owner, 2026-11-10) |
| Legal corpus | httpx, lxml (Akoma Ntoso), Trafilatura | Finlex API first, Kela pages later |
| Search | Postgres FTS (`finnish`) + pgvector HNSW | Voikko lemmatization later if keyword recall is weak |
| Frontend | Next.js (App Router), TypeScript, pnpm, Tailwind, shadcn/ui | Custom, following the prototype |
| Chat UI | assistant-ui + AI SDK | Tool results render as the dashboard's typed components |
| Frontend data | TanStack Query, openapi-typescript | Generated types from the API schema |
| PWA | Serwist | Service worker, installable app; Capacitor later |
| Tracing and logs | Langfuse (self-hosted), structlog | Every model call traced with role alias and prompt version |
| Dev email | Mailpit | Catches reminder emails locally |
| Tests (frontend) | Vitest, Playwright, axe-core | End-to-end flows plus accessibility checks |
| CI | GitHub Actions | Lint, types, tests, eval smoke with recorded model responses |

## Model roles and local setup

Code never names a model. It calls a role alias on LiteLLM, and the alias maps to a model per environment. Each alias can map to a local model or a hosted API; the mapping is chosen per alias at the end of phase 2 (ADR-0012).

| Alias | Used for | Candidates (local or hosted) | Needs |
| --- | --- | --- | --- |
| `raindeer-extract` | Parsed text → JSON in a document type's schema | Qwen 3.8 27B (Ollama, or hosted e.g. on Cerebras) | JSON-schema output, 32k+ context, temperature 0 |
| `raindeer-vision` | Page images: classification, layout-dependent fields, fallback when OCR is poor | A local or hosted vision-capable model | Image input over the OpenAI-compatible API |
| `raindeer-explain` | Plain-language and selkokieli explanations, chat answers | Qwen 3.8 27B, a Gemma model, or a Mistral model | Good Finnish, reliable tool calling |
| `raindeer-draft` | Finnish draft text inside draft templates | Same as explain | Formal Finnish register |
| `raindeer-verify` | Checking claims against cited passages | A different model family from the drafter (the showcase mapping is the exception: ADR-0022 amendment 2026-11-14) | Independence reduces shared blind spots |
| `raindeer-small` | Routing, classification, PII assistance | A small Gemma model or a small hosted model | Fast, cheap |
| `raindeer-embed` | Embeddings for corpus and user documents | A local embedding model (e.g. BGE-M3) or a hosted embedding API | Fixed dimension; store model name with every vector; switching means re-embedding |
| `raindeer-rerank` | Reranking search results | A vLLM reranker or a hosted rerank API | Rerank or score endpoint |
| `raindeer-scenario` | The What if assistant: a described change turned into engine inputs, and AI estimates where no engine covers the amount (phase 11, ADR-0033) | Qwen 3.8 27B; a frontier model for the showcase | Reliable tool calling over many steps, careful reading of statute text |
| `raindeer-ocr` | OCR through LiteLLM's `/v1/ocr` route, called by the `OcrProvider` (ADR-0013) | A hosted OCR model, e.g. Mistral OCR | Page images or PDFs in, text out |

OCR is not a chat call. It runs behind an `OcrProvider` interface: a local OCR engine over HTTP, or a hosted OCR model through LiteLLM's `/v1/ocr` route (ADR-0012).

Remapping an alias is a config change, but it needs the phase 2 smoke suite and the affected evals to pass. Hosted providers also fall under the data policy that ADR-0012 leaves open.

**Hosted switch (owner, 2026-10-28; task 5.16, ADR-0022).** Every alias moves to a hosted provider after phase 5's search is built, embed and rerank before the retrieval eval is recorded (5.13), so it measures the models that stay. Two mappings: a cheap development one, and a showcase one with the strongest models the budget allows; switching between them is a config change. Budget: about 100 € in all, capped at the gateway, with tests and CI on cassettes only and each prompt version recorded once. Data: artificial only (`synthetic_data_only`); the redaction stays in place.

### If models run on Unraid

- When the gateway runs on Unraid, Ollama and vLLM stay on its Docker network and are not published; only the gateway is reachable (ADR-0012). While the gateway runs in your local compose stack, Ollama may listen on your LAN, but never where peers or the internet can reach it.
- Set context length explicitly (`OLLAMA_CONTEXT_LENGTH` or `num_ctx` per request). Ollama's default is small and truncates long documents silently.
- Set `OLLAMA_KEEP_ALIVE` and `OLLAMA_MAX_LOADED_MODELS` so the models you use together fit in VRAM without constant reloading.
- Tool calling and JSON-schema support differ between models. Phase 2 tests each alias before anything depends on it.

### LiteLLM configuration sketch

Replace the model tags and hosts with your exact ones. Verify LiteLLM's rerank support for your vLLM setup; if it doesn't fit, the code calls vLLM's rerank endpoint directly behind the same interface.

```yaml
model_list:
  - model_name: raindeer-extract
    litellm_params:
      model: ollama_chat/<qwen-27b-tag>
      api_base: http://<unraid-host>:11434
  - model_name: raindeer-vision
    litellm_params:
      model: ollama_chat/<vision-model-tag>
      api_base: http://<unraid-host>:11434
  - model_name: raindeer-explain
    litellm_params:
      model: ollama_chat/<qwen-27b-tag>
      api_base: http://<unraid-host>:11434
  - model_name: raindeer-verify
    litellm_params:
      model: ollama_chat/<gemma-tag>
      api_base: http://<unraid-host>:11434
  - model_name: raindeer-embed
    litellm_params:
      model: ollama/<embedding-tag>
      api_base: http://<unraid-host>:11434
  - model_name: raindeer-rerank
    litellm_params:
      model: hosted_vllm/<reranker-name>
      api_base: http://<unraid-host>:8000
litellm_settings:
  success_callback: ["langfuse"]
  failure_callback: ["langfuse"]
general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
  database_url: os.environ/LITELLM_DATABASE_URL
```

A hosted provider is the same kind of entry, with that provider's `model` prefix and `api_key: os.environ/<PROVIDER>_API_KEY`. Provider keys live only in the gateway's environment.

The production path is a second config file with the same aliases pointing at an EU-region cloud model for explain and draft, chosen after the Finnish quality comparison.

## Environments and hosting

For the MVP build the services run in one Docker Compose stack on your own hardware. Models run on Unraid, on hosted APIs, or a mix, per alias. Run the stack on your dev machine, or move the always-on data services to Unraid if the dev machine is short on memory.

### Local stack (Docker Compose)

| Service | Purpose | Port (suggested) |
| --- | --- | --- |
| Postgres 16 + pgvector | Databases `raindeer`, `litellm`, `keycloak`, `langfuse` | 5432 |
| S3-compatible storage | Encrypted documents, raw corpus snapshots | 9000 |
| LiteLLM proxy | Role aliases → local models and hosted APIs | 4000 |
| Keycloak (dev mode) | Login, passkeys, test users | 8080 |
| Langfuse (web, worker, ClickHouse, Redis) | Traces of every model call | 3000 |
| Mailpit | Catches reminder emails | 8025 |
| Open WebUI | Internal workbench against LiteLLM and the chat endpoint | 3001 |
| API (FastAPI) | Commands, queries, chat stream | 8100 |
| Worker (Procrastinate) | Intake, engines, reminders | — |
| Web (Next.js dev server) | Frontend | 3100 |

Langfuse is the heaviest service because it needs ClickHouse and Redis. It is the first candidate to move to a server.

### Shared gateway and tracing (later)

LiteLLM and Langfuse start in each developer's compose stack, and stay there through phase 2: it runs on local models, the owner's on Unraid (ADR-0012, amended 2026-10-02). When the team switches to hosted providers, they may move to one shared server:

- The app reaches the gateway through `RAINDEER_LLM_BASE_URL` and `RAINDEER_LLM_API_KEY`, and Langfuse through its host and key variables. Moving to the shared instances changes these values, not code.
- Peers can reach the LiteLLM port and nothing else on that host. The exposure (Tailscale sidecar, Tailscale on the host with tight access rules, or a Cloudflare Tunnel) is chosen at setup. ADR-0012 lists the trade-offs.
- Each developer gets a virtual key limited to the `raindeer-*` aliases. The master key and provider keys stay on the server.
- The shared instance deploys `infra/litellm/config.*.yaml` from the repository.

### Environment ladder

1. **Local** — now. Synthetic test documents and your own documents only.
2. **Staging** — after phase 9. EU cloud, synthetic data, invited testers under a test agreement.
3. **Production** — after the DPIA, legal review and security review.

For the university project (2026-10-28) only the local stage applies, with hosted models; staging and production are out of scope, and phase 9 prepares the showcase instead.

### Later production hosting

- UpCloud (Helsinki) or AWS eu-north-1 (Stockholm), decided on price and managed-service coverage.
- Managed Postgres with point-in-time recovery, managed object storage, cloud KMS for the master key.
- Containers on a small managed platform; Kubernetes is not needed at this scale.
- Models: an EU-region frontier model for explain and draft; open models for extraction, embeddings and PII on a rented EU GPU if local quality holds up.

## Repository structure

A single monorepo. The dependency direction is strict: domain ← engines ← commands ← agents and API. Agents never touch the database directly; they go through commands and queries.

```text
raindeer/
  AGENTS.md                  rules for coding agents (see below)
  README.md
  docs/
    adr/                     architecture decision records
    catalog/                 document, scenario and draft type specs
  infra/
    compose/                 docker-compose.yml, .env.example
    litellm/                 config.dev.yaml, config.showcase.yaml, config.local.yaml
    keycloak/                realm export with test users
  backend/
    pyproject.toml
    src/raindeer/
      domain/                Pydantic object models, enums, invariants; no I/O
      commands/              one module per command: schema, handler, permissions
      queries/               read models for views: now, benefits, timeline
      db/                    SQLAlchemy models, repositories, Alembic migrations
      api/                   routers: commands, queries, uploads, chat (SSE)
      worker/                Procrastinate app and tasks
      intake/                parsing, OcrProvider, classification, extraction per type
      engines/
        deadlines/           delivery rules, appeal windows, obligations
        rules/               benefit calculations, versioned parameters
        scenarios/           scenario types over the rules engine
      corpus/                Finlex ingestion, chunking, search, get_section, expand
      agents/                explainer, cross-checker, chat, verifier, drafter
      prompts/               versioned prompt files
      drafts/                draft type templates, DOCX and PDF rendering
      llm/                   client over LiteLLM aliases, tracing
      security/              auth, envelope encryption, PII redaction
      notifications/         reminder scheduling, email
    tests/
  evals/
    fixtures/                synthetic documents, all marked TEST
    golden/                  expected extractions, answers, retrieval targets
    runners/                 eval scripts and reports
  frontend/
    src/app/                 onboarding, now, benefits, timeline, documents,
                             what-if, drafts, file
    src/components/          object cards, provenance badge, chat panel
    src/lib/api/             generated API client
```

Engines are pure functions over domain objects, so they can be tested with tables of cases and no database or model.

## Data model v1

The tables map one-to-one to the object model in the concept doc. Every user-owned row has `id` (UUIDv7), `user_id`, `status`, `created_at`, `updated_at` and an `origin` pointing to the event that created it.

### Case file

| Table | Key columns | Notes |
| --- | --- | --- |
| `users` | keycloak\_sub, locale, plain\_language, deleted\_at | No personal identity code stored |
| `user_keys` | wrapped\_dek, key\_version | Per-user data key, wrapped by the master key |
| `documents` | type, status, storage\_key, sha256, mime, pages, received\_via, received\_at | Status: received → parsing → extracted → reviewed, or failed |
| `extractions` | document\_id, schema\_type, schema\_version, payload†, model\_alias, prompt\_version, validation\_errors | Raw structured output, kept for audit and evals |
| `facts` | key, value†, valid\_from, valid\_to, status, source\_type, source\_id, supersedes\_id | Keys like `housing.rent_monthly`; status proposed → confirmed, dismissed or superseded; `supersedes_id` points to the fact this one replaced |
| `decisions` | document\_id, authority, benefit, decision\_date, sent\_date, delivery\_method, period, amount†, legal\_basis, appeal | Appeal holds type, recipient and period in days |
| `benefits` | benefit\_code, status, amount\_monthly†, period, basis, rules\_version | Recomputed when facts or decisions change |
| `deadlines` | kind, due\_date, rule\_id, rule\_inputs, source\_decision\_id | Status proposed → tracked, dismissed, done or missed |
| `obligations` | kind, recurrence, next\_due, source | Recurrence as an RRULE string |
| `findings` | kind, title, body†, severity, payload, related\_objects | Status new → accepted or dismissed |
| `scenarios` | type, inputs†, results†, rules\_version | Status saved → confirmed |
| `drafts` | type, fields†, body†, translation†, source\_object, submitted\_at, reply\_due | Status drafting → ready → submitted → awaiting → answered; drafting or ready → discarded (ADR-0025) |
| `citations` | owner\_type, owner\_id, section\_version\_id, claim†, verified, verifier\_alias | Links claims to exact corpus versions |
| `events` | command, actor, payload\_hash, correlation\_id | Append-only; actor is user, agent name or system |
| `notifications` | object\_ref, channel, send\_at, sent\_at | Created by the reminder job |
| `chat_messages` | thread\_id, context\_object, role, content†, tool\_calls | Chat is kept but never the only record of a result |

† Encrypted with the user's data key. Dates, statuses and kinds stay in plaintext so views can query them.

### Legal corpus (shared, no personal data)

Section versions are the unit of law (ADR-0020): one wording of one section in one language,
stored once, with its own validity `[valid_from, valid_to)`. Corpus tables are written only by
the corpus commands; section versions are never deleted, since citations point into them.

| Table | Key columns | Notes |
| --- | --- | --- |
| `legal_documents` | statute\_id, type, title\_fin, title\_swe, benefit\_tags | One row per statute, from the registry `corpus/statutes.py` |
| `legal_versions` | document\_id, language, version\_number, date\_consolidated, source\_hash, snapshot\_key, fetched\_at | One row per fetched consolidated version and language; `version_number` names the amending act (`20240836` = after 836/2024) |
| `legal_sections` | document\_id, section\_key, label | A section's stable identity: `38`, `8a`, or `3:12` in an act that restarts numbering per chapter |
| `section_versions` | section\_id, language, original\_version, heading, chapter\_heading, subsections, content\_hash, valid\_from, valid\_to, validity\_uncertain, temporary, repealed, superseded\_at | Text never changes; validity and flags may when later versions arrive |
| `section_version_sources` | section\_version\_id, legal\_version\_id, eid | Which fetched versions contain a wording, and its anchor there |
| `section_refs` | from\_section\_version\_id, target\_statute\_id, target\_section\_key, target\_subsection, kind, in\_corpus | Targets resolved at query time, as of the caller's date (ADR-0021) |
| `chunks` | section\_version\_id, ordinal, language, text, tsv (generated), content\_hash, chunk\_format, embedding (vector 1024), embed\_model | `tsv` uses `finnish` or `swedish` by language; GIN on `tsv`, HNSW cosine on `embedding` |
| `parameters` | name, value, unit, valid\_from, valid\_to, source\_section\_version\_id, source\_quote, reviewed\_by, reviewed\_on, notes | Served only once reviewed |
| `corpus_events` | command, actor\_kind, actor\_id, input\_hash, result, correlation\_id | Append-only audit log of the corpus commands (ADR-0020) |

Account deletion removes the user's rows and destroys their data key, so any leftover copies in backups become unreadable.

## Command layer and API

All writes go through commands; all reads go through query endpoints shaped for the views. The UI and the agents use the same commands.

### Command contract

- Each command has a Pydantic input model, a handler, a permission rule and an idempotency key.
- Each command runs in one transaction and writes one `events` row with the actor: user, agent (acting in a user's chat session) or system (worker).
- **Propose semantics:** when an agent calls a command that changes what the system believes, the result is created with status `proposed` plus a finding. Only a user command confirms it.
- Reversible, low-risk commands (save scenario, create draft) execute directly for agents too, and the UI shows them with undo.

### MVP commands

| Command | Called by | Effect |
| --- | --- | --- |
| `register_document` | User, system | Stores the file encrypted, enqueues intake |
| `record_extraction` | System | Saves extraction; creates proposed facts, a decision and findings |
| `answer_onboarding` | User (agent may propose) | Creates confirmed facts marked as told by the user; repeated answers supersede earlier ones |
| `confirm_fact`, `correct_fact`, `dismiss_fact` | User | Resolves proposed facts; triggers recomputation |
| `track_deadline`, `dismiss_deadline` | User (agent may propose) | Turns a proposed deadline into a tracked one |
| `accept_finding`, `dismiss_finding` | User | Clears the findings inbox |
| `save_scenario` | User, agent | Stores inputs and computed results |
| `confirm_life_event` | User | Turns a scenario into facts and obligations |
| `create_draft`, `update_draft_fields` | User, agent | Starts a draft of a catalog type, fills fields |
| `generate_draft_text` | User, agent | Drafter writes the body; verifier checks citations |
| `advance_draft_status` | User only | Ready, submitted, awaiting reply, answered |
| `export_case_file`, `delete_account` | User only | Full export; deletion with key destruction |

### Endpoints

- `POST /v1/commands/{name}` — uniform write endpoint.
- `GET /v1/now`, `/v1/benefits`, `/v1/timeline`, `/v1/documents/{id}`, `/v1/decisions/{id}`, `/v1/scenarios`, `/v1/drafts`, `/v1/file` — view-shaped queries.
- `GET /v1/catalog` — document, scenario and draft types. Forms and chat tools are both generated from it.
- `GET /v1/provenance/{type}/{id}` — the origin chain behind any value.
- `POST /v1/uploads` — multipart upload.
- `POST /v1/chat` — SSE stream with events for text, tool calls, object cards, citations and completion. Check whether Pydantic AI's built-in UI stream adapters (AI SDK or AG-UI) fit assistant-ui before writing a custom adapter.

### Catalog specs

Each draft and scenario type is a YAML spec in `docs/catalog/`: fields, required facts, recipient, where to submit, template, required citations and golden test cases. Adding a type means adding a spec and tests, not changing the agents.

## Manual setup checklist

These are the steps a coding agent can't or shouldn't do for you: accounts, hardware, secrets and test data. Do the first two groups before phase 0.

### Repository and dev machine

- [ ] Create a private Git repository, protect `main`, enable CI.
- [ ] Install Docker with Compose, Git, uv, Python 3.12, Node 22 LTS and pnpm.
- [ ] Install your coding agent and decide its permissions: file edits and test runs allowed; dependency installs and network calls with approval.

### Model providers

- [x] Interim data policy for phase 2 (2026-10-02, ADR-0012 amendment): only synthetic test data goes to hosted providers or shared services.
- [ ] Full data policy for hosted providers (ADR-0012's open question) before any real person's data goes to one.
- [ ] For each role alias, choose a provider (local or hosted) and write down the model or tag, context length and notes.
- [ ] Local models on Unraid: configure Ollama (`OLLAMA_CONTEXT_LENGTH`, e.g. 32768, `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`); note the reranker's and OCR engine's model, port and endpoint; give Unraid a stable hostname.
- [ ] Hosted providers: create the accounts; keep API keys in `.env` only; note each provider's region, retention and training terms.
- [ ] From the dev machine, through LiteLLM: one chat call, one embedding call and one rerank call succeed.

### Secrets (after phase 0 creates `.env.example`)

- [ ] Create `.env`: database passwords, `LITELLM_MASTER_KEY`, Keycloak admin password, Langfuse secrets, and a 32-byte app master key.
- [ ] Store them in a password manager. `.env` is never committed.

### First start of the stack (end of phase 0)

- [ ] Run `docker compose up`; open Keycloak, Langfuse and the LiteLLM admin UI.
- [ ] Create the Langfuse project and API keys; add them to `.env`.
- [ ] Import the Keycloak realm; log in with a test user.
- [ ] Connect Open WebUI to LiteLLM.

### Test data (before phase 3)

- [ ] Build 15–20 synthetic documents covering catalog v1: Kela decisions, an Incomes Register extract, payslips, a rental agreement, an employment services letter, an invoice. Mark each clearly as TEST, use fictional names and identity codes from the test range (individual number 900–999). Done in tasks 3.3–3.3d: 28 documents for five personas, each as a born-digital PDF and a scan, the register extracts also in a second design (`evals/fixtures/documents/`). Left open for the owner's comparison with real documents (owner checklist).
- [x] For each, write the expected extraction by hand. These become the golden set. Derived by the generator from the same YAML sources in `evals/documents/sources/`, not written by hand (owner, 2026-10-06; `evals/golden/extraction/`, task 3.3).
- [ ] Optionally add your own real documents, kept only on your machine and never in the repository.
- [ ] Collect 10–15 reference calculations from Kela's online calculators (inputs, outputs, date) for rules tests.

### Decisions you make along the way

- [x] End of phase 2: model per alias, based on the smoke and quality tests. Decided 2026-10-05: the dev mapping in `docs/local-environment.md` stays (task 2.8), as an MVP choice that can move to stronger models later.
- [x] End of phase 3: the default path for scanned and photographed documents, from the extraction eval. Decided 2026-10-16: hosted OCR + text (ADR-0015 amendment, task 3.14).
- [ ] End of phase 6 spike: OpenFisca or plain Python rules.
- [ ] Before staging: cloud provider, FTN broker test account, domain, DPIA and legal review. Not applicable to the university project (2026-10-28).
- [ ] Task 5.16: hosted provider per alias, the development and showcase mappings, and the budget caps (ADR-0022).

## Implementation phases

The coding agent works through these in order, in small pull requests. Each phase ends with a short demo, green CI and updated docs. Engines and the command layer come before agents, so the agents fill a structure that already works.

**Revised order (owner, 2026-10-28).** To reach an MVP early and let the three developers work in parallel:

1. Phase 5 finishes without 5.11 (moved to phase 6) and 5.12 (deferred): 5.15 and 5.10, then the hosted switch (5.16), then 5.13 recorded on the hosted models, then 5.14. Phase 5 merges to `main`.
2. Phase 7 (the owner) and phase 8 (a co-developer) run in parallel on their own branches from `main`. Phase 7's first task fixes the API contract for explanations and chat and merges to `main` early; the frontend builds against it with mocks and regenerates its client from `main`. Backend API changes reach `main` in small merges, not at the end. A seed command for a synthetic case file lets the frontend work without paying for intake calls.
3. An alignment session after both: the frontend against the agents' API, the chat panel, the Aleksi story end to end. That is the MVP checkpoint. Planned 2026-11-08 as five tasks in `docs/tasks/alignment.md` (branch `alignment/mvp`), with an ADR-0027 amendment (accepted 2026-11-09): the demo records its own agent cassettes on its own story, since the agents' requests depend on the day. Reached 2026-11-09 on `alignment/mvp` (A.1–A.6, closed 2026-11-10 with CI green; A.6 after the owner's own try of the chat: its object cards only what the answer cites, each named): on `just demo-up` the Aleksi story reads his decision's explanation in each mode and opens a citation, asks the chat, accepts the agent's proposal to track the appeal deadline, has the appeal drafted, downloads it as DOCX and PDF and marks it submitted, twice in a row with every model answer replayed; axe clean at 1280 and 360 px on each new state; the demo's recording cost about 0.08 USD. A.3's fi and sv texts signed off 2026-11-10 (owner). Seen in the session, for the "agent quality" task: answers that leave claims out (in the demo, "2 statements were left out"); on the dev stack (A.3), no catalog citation served (no agent passes `catalog` to the verifier) and the chat sometimes answering without its proposal.
4. Phase 6 (rules and scenarios), with 5.11's parameter seed; any developer can take it, since it needs no models. Next after the alignment session (owner, 2026-11-10), before the "agent quality" task, and the first phase run as one orchestrated session: planned with `/plan-phase 6 orchestrated`, its decisions settled up front, then implemented by `/run-phase 6`, which hands each task to an implementer subagent on the model its plan names (`docs/tasks/README.md`, "Orchestrated phases").
5. Phase 10, the UI redesign (added by the owner, 2026-11-11, after a review of the running app): one design system in the brand's colours with a light and a dark theme, the main screens reorganised, a landing page, and sign-in and sign-up in the brand design. Not in the original phase list; it comes before phase 9 because the showcase shows it. Planned in `docs/tasks/phase-10.md`, one task per session.
6. Phase 9 as showcase readiness.

Added (owner, 2026-11-09; moved after phase 6 on 2026-11-10): an "agent quality" task after the alignment session's demo testing (7.16b's rating follow-ups, the redaction misses of 7.3b, the verifier's repeatability), and an "export fonts" task before phase 9 (the PDF's glyphs, the DOCX's language); both described in `STATUS.md` under "Later / parked ideas".

Added (owner, 2026-11-14): phase 11, the What if assistant, after phases 6 and 10 merged (PR #14) and before the "agent quality" task, which then records phase 11's cassettes again with the rest. The second orchestrated phase, and the first whose run calls models.

Planned (2026-11-17): the "agent quality" task as `docs/tasks/agent-quality.md`, attended, in the core scope the owner chose: the What if side (est-04's cut-off, the judges reading an estimate's labels, `what_if_answer` v4, one recording), in-10 and the assistant in the demo story; about 7.3 USD live, the development gateway's cap at 27 USD. The follow-ups of 7.16b, 7.11, 7.3b and the alignment session are a second part, not planned (`STATUS.md`, "Later / parked ideas").

Outcome (task Q.7, 2026-11-18): the core of "agent quality" is done, Q.1 to Q.7, for 4.42 USD of the 7.3 planned. `what_if_answer` v5 with `find_municipality` by number, both judges reading an estimate's labels (`verify_estimate` v2), the What if cassettes recorded again: the What if eval holds every invariant and gate, engine cases 18/18, no failed turn, and the owner rated all 77 claims of its 20 sampled answers supported (`evals/reports/eval-what-if-2026-11-18.md`), none of the four kinds of wording flaw in the old sheet's 15 notes left. in-10 recorded again, so `just eval agents` replays to its end, its rating gate at 0.954. The Aleksi demo story asks the What if assistant one question, replayed. The second part stays unplanned.

### Phase 0 — Foundations

- Scaffold the monorepo as in Repository structure; uv project, Next.js app, `AGENTS.md`, first ADR.
- Docker Compose with all local services, `.env.example`, and task commands (`up`, `down`, `migrate`, `test`, `lint`, `eval`).
- CI: lint, type-check, tests for backend and frontend.

**Done when:** one command starts the stack, health endpoints answer, CI is green.

### Phase 1 — Domain core and command layer

- Pydantic domain models for every object; SQLAlchemy models and the first migration.
- Command framework: registry, permissions, idempotency, event log, propose semantics.
- All MVP commands that need no model; view-shaped query endpoints.
- Keycloak JWT validation; envelope encryption for the † columns; export and deletion.

**Done when:** integration tests run onboarding → confirm facts → create draft → advance status, every step leaves an event, encrypted columns are unreadable in a database dump, and deletion destroys the key.

### Phase 2 — Model gateway

- LiteLLM dev config with the role aliases; a client for chat (with image input), structured output (Pydantic validation plus one retry), embeddings, rerank and OCR calls (ADR-0013 amendment 2026-10-04).
- Langfuse tracing with alias and prompt version on every call.
- A smoke suite per alias: JSON-schema adherence, tool calling, a Finnish sample, a long-context check.
- Record-and-replay fixtures so CI never calls live models.

**Done when:** the smoke report shows each alias passing or failing clearly, and you pick models per alias.

### Phase 3 — Document intake

- Upload, encrypted storage, intake job; text-layer parsing (pypdfium2) plus `OcrProvider` (ADR-0015; Docling only by a new ADR if the eval shows layout or table errors).
- PII redaction before any text leaves the local environment.
- Document classifier; extraction schemas for documents v1; validation rules (plausible dates, consistent amounts).
- `record_extraction` creates proposed facts, the decision and findings; the income cross-check.
- Eval runner: field-level accuracy on the golden set, comparing the OCR + text path with the vision path.

**Done when:** critical fields (dates, amounts, appeal instructions) reach the agreed accuracy on the golden set, and uncertain extractions become "needs review" instead of wrong facts.

Outcome (task 3.15, 2026-10-16): critical fields 0.980 correct on the born-digital PDFs and on the scans via hosted OCR, none proposed wrong (`evals/reports/eval-extraction-2026-10-16.md`); the phase criteria with their evidence are in `docs/tasks/phase-3.md`.

### Phase 4 — Deadline engine

- Delivery rules per channel in a table with sources (for example, a letter is deemed received on the 7th day).
- Appeal windows per decision type; if the last day is a weekend or public holiday, the deadline moves to the next working day.
- Finnish public holiday calendar; recurring obligations; the reminder job and email via Mailpit.

**Done when:** at least 40 table-driven cases pass, including holidays and year boundaries, and reminders arrive at 14, 7, 3 and 1 days.

Outcome (task 4.12, 2026-10-17): 45 table-driven cases pass; each golden Kela decision gets its deadline from review, and a tracked deadline and a monthly obligation get their reminders at 14, 7, 3 and 1 days, at 09:00 Helsinki in the app and by email through Mailpit (`backend/tests/integration/test_phase4_flow.py`). The owner signed off the rules table and the email texts (2026-10-17); CI green (run 39053968395), merged in PR #6; the phase criteria with their evidence are in `docs/tasks/phase-4.md`.

### Phase 5 — Legal corpus

- Finlex client; ingest the Administrative Procedure Act (434/2003), the Housing Allowance Act (938/2014), the Social Assistance Act (1412/1997) and the general social security benefit act.
- Versions, sections and reference edges; full-text index and embeddings.
- `get_section`, `search_corpus` (hybrid plus rerank) and `expand`; the parameter table, seeded by hand and marked reviewed.
- Retrieval eval: 30 questions mapped to the correct sections.
- Add the foreign key from `citations.section_version_id` to the corpus version table (task 1.3 left it out because the corpus tables didn't exist yet).

**Done when:** recall@5 is at least 0.9, and `get_section` returns the right version for past dates.

Re-planned (owner, 2026-10-28): task 5.11 (parameter seed, `get_parameter`) moves to phase 6; task 5.12 (deadline sources linked to the corpus) is deferred, since it only improves provenance; task 5.16 switches the models to hosted providers before 5.13 records the eval.

Outcome (task 5.14, 2026-10-30): the seven acts in Finnish and Swedish, with every consolidated version Finlex lists, sync from the recorded fixtures through the corpus commands, and a second sync writes nothing. `get_section` passes 30 table-driven cases, including 938/2014 § 38 on both sides of 1.1.2027. Recall@5 is 0.967 on the 30 Finnish questions with the reranked pipeline on Voyage (`evals/reports/eval-retrieval-2026-10-29.md`), and every alias runs on a hosted provider (ADR-0022). The end-to-end test is `backend/tests/integration/test_phase5_flow.py`. The owner signed off the history, the flags and the reference rules. Merged to `main` as PR #7 (2026-10-31); the phase criteria with their evidence are in `docs/tasks/phase-5.md`.

Planned (2026-10-24): `docs/tasks/phase-5.md`, ADR-0020 and ADR-0021 (proposed). Owner: seven acts (the four above plus 150/1930, 13/2003 and 731/2001, which the deadline table cites), in Finnish and Swedish; a local reranker; a small parameter seed, the full set in phase 6.

### Phase 6 — Rules and scenarios

- A one- to two-day spike comparing OpenFisca with plain Python rules; record the choice in an ADR.
- Housing allowance, yleistuki adjustment and basic toimeentulotuki v1, with documented simplifications.
- Benefit status computation; scenario types "take a job" and "rent changes".
- Every result returns a trace: inputs → rule → result, with citations.

**Done when:** your reference calculations match within 1 €, and traces render in the API.

Re-planned (owner, 2026-10-28): after phases 7 and 8 and their alignment, not before; it takes 5.11's parameter seed and `get_parameter` along, and may take 5.12's deadline-source links. Until then the Benefits and What if screens show what exists without the engine.

Planned (2026-11-10, orchestrated): `docs/tasks/phase-6.md`, 14 tasks for one `/run-phase 6`, ADR-0028 (rules engine, parameters, traces, benefit status) and ADR-0029 (scenarios and life events), with an ADR-0021 amendment, all accepted 2026-11-10. Owner: plain Python without the spike; parameters may cite committed external sources (the acts carry base-year amounts, the amounts in force are index-reviewed, the toimeentulotuki housing norms are in decree 144/2024 and yleistuki's amount in the Unemployment Security Act, none in the corpus); the parameter values researched and signed off in the planning session; 14 reference cases run in Kela's own calculators, all reproduced by the sourced formulas; all four scenario types; the frontend's Benefits trace and What if included; 5.11 and 5.12 taken in (6.1, 6.3). The synthetic Kela letters' amounts can't come out of the law (Aleksi's 412 EUR on 1 650 EUR of income is below the act's minimum), so the engine flags them (`calculation_differs`) and the "agent quality" task corrects the letters and re-records once. No model call and no agent change in the phase.

Outcome (task 6.14, 2026-11-11): the engine reproduces all 14 Kela calculator cases to the cent and each seeded persona's benefits as expected (`evals/reports/eval-rules-2026-11-11.md`). Every benefit row and scenario result carries a trace with its parameters' sources; on Aleksi's file, housing allowance and yleistuki are `paid` from their decisions and the housing allowance decision is flagged `calculation_differs`. A `take_job` and a `household_change` are previewed, saved and confirmed over HTTP into facts, and the benefits are recomputed (`backend/tests/integration/test_phase6_flow.py`). The What if story runs in Playwright on the demo stack with axe clean at 1280 and 360 px (`frontend/e2e/what-if.spec.ts`). The agent replay and the A.4 demo story are unchanged. The owner chose the 48/2026 § 17 means test during the run (ADR-0028 amendment). Open: the owner's sign-off of the new texts and the run's decisions, and the pull request. The phase criteria with their evidence are in `docs/tasks/phase-6.md`.

### Phase 7 — Agents

- Explainer: headline, plain language, selkokieli and legal detail, all with citations.
- Verifier: splits answers into claims and checks each; unsupported claims are removed or marked.
- Chat agent: read tools plus commands with the propose flag; scoped to the object in view.
- Drafter: reconsideration request, change report and data request, with DOCX and PDF export.
- Evals: faithfulness, citation validity, no model-generated numbers, referral for out-of-catalog requests.

**Done when:** the eval shows no unverified numeric claims and every out-of-scope prompt gets a referral.

Re-planned (owner, 2026-10-28): runs alongside phase 8, on hosted models (5.16). Its first task fixes the API contract for explanations and chat and merges to `main` early, so the frontend can build against it. Explanations of rules results wait for phase 6.

Planned (2026-10-31): `docs/tasks/phase-7.md`, ADR-0023, ADR-0024 and ADR-0025 (proposed). Owner: an own tool loop over the LLM client instead of Pydantic AI (ADR-0023, accepted 2026-11-02 with ADR-0024 and ADR-0025; the stack table's "Agents" row updated), chat answers shown whole after verification; values in model text as slots the system fills; explanations stored and produced on demand; a fourth draft type, `appeal` (valitus), with the synthetic Kela letters corrected; the seed command for synthetic case files built here and merged to `main` with the contract.

Outcome (task 7.17, 2026-11-07): the Aleksi story runs over HTTP on replayed cassettes, from the seed through the explanation of his September housing allowance decision, a chat question answered with verified claims and the agent's proposal to track the appeal deadline, accepted, to an `appeal` drafted and verified, exported as DOCX and PDF and marked submitted (`backend/tests/integration/test_phase7_flow.py`). Every golden Kela decision has a `ready` explanation with a verified citation of its legal basis. On the recorded agent eval every gate passes but the owner's rating, 0.938 against 0.95, a miss the owner accepted with its causes (`evals/reports/eval-agents-2026-11-07.md`). Open: CI on the M3 pull request; the phase criteria with their evidence are in `docs/tasks/phase-7.md`.

### Phase 8 — Frontend

- Generated API client; login with Keycloak (OIDC with PKCE).
- Onboarding, upload and fact review, Now, Benefits, Timeline, decision detail, What if, Drafts, Your file with provenance.
- Chat panel with assistant-ui rendering the typed object cards; PWA; mobile layouts following the prototype.
- i18n files (fi, sv, en) with the strings of every finding kind, `document_review` included (ADR-0011; deferred from task 3.1, where no i18n files existed yet).
- Playwright end-to-end test of the Aleksi story; axe accessibility checks.

**Done when:** the Aleksi story passes end to end on synthetic documents with no serious accessibility violations.

Re-planned (owner, 2026-10-28): starts right after phase 5, alongside phase 7, by a co-developer. A seed command for a synthetic case file comes first, so most screens are built and tested without model calls. The chat panel builds against phase 7's API contract and is completed in the alignment session after both phases, which is the MVP checkpoint.

Planned (2026-10-30): `docs/tasks/phase-8.md`, ADR-0026 (session, proxy, client, i18n) and ADR-0027 (demo clock, replayed intake, seed), both proposed. Owner of phase 8: Parke. A fixed demo clock (2026-10-05) keeps the Aleksi story's dates valid; Benefits and What if show the existing views with empty states until phase 6.

Outcome (task 8.14, 2026-11-04): the Aleksi story runs in Playwright on the demo stack, from sign-in through onboarding, upload and review, Now, the decision, Timeline, a draft to submitted, provenance, Finnish, export and deletion, with axe clean at 1280 and 360 px on every page and dialog it visits (`frontend/e2e/aleksi.spec.ts`). Open: the decision's own appeal draft and its fields, now on `main` (PR #9), for task 8.15, the owner's sign-off of the fi and sv texts, and CI on the phase PR; the phase criteria with their evidence are in `docs/tasks/phase-8.md`.

Merged (2026-11-04): phase 8 to `main` as PR #10, after 8.15a and 8.15b took the draft API of PR #9; `main` merged into `phase-7/agents` the same day. Wiring the chat panel, the explanation modes and the drafter to the live agents is the alignment session's.

### Phase 9 — Hardening

- Security review against OWASP ASVS level 2; rate limits; malware scanning of uploads.
- Backup and restore test; retention jobs; full eval suite in CI.
- Inputs for the DPIA; staging deployment scripts.

**Done when:** the checklist is complete and a restore from backup has been tested.

Re-planned (owner, 2026-10-28): the university project isn't deployed, so phase 9 becomes showcase readiness: demo data, the showcase model mapping, a budget check, and a reliable way to run the demo. The ASVS review, malware scanning, backup and restore, retention jobs, the DPIA inputs and staging are out of scope.

Planned (2026-11-18): `docs/tasks/phase-9.md`, six attended tasks on `phase-9/showcase-readiness`, stacked on `agent-quality/recording`. 9.1 is the showcase smoke run. 9.2 measures the verifier and runs eval subsets on the showcase mapping. 9.3 fixes the demo's data. 9.4 records the Aleksi story once on the showcase models and adds one command, a reset and a runbook. 9.5 is core hardening: `_to_model` without decrypted values in errors, the `users.origin_event_id` index and a read-only audit. 9.6 is two dress rehearsals and the sign-off. Owner's decisions D1 to D12: the showcase replays a recording made on Sonnet 5.5 and Haiku 5.5, with a live run as the rehearsed fallback. The showcase cap is the spend at the switch plus 35 USD, behind a 20 USD Anthropic balance. Haiku stays the verifier only at a precision of at least 0.95 on three runs. Live ceilings total about 7.5 USD. Rate limits, row-level security and a cloud KMS stay out. ADR-0022 and ADR-0027 have proposed amendments.

Outcome (2026-11-20, task 9.6): the showcase runs from one command. The showcase mapping's
Anthropic aliases answered live (9.1). Haiku 5.5 stays the verifier at 0.968, 0.971 and 1.000
precision (9.2), with a gateway hook for Anthropic's refusals of the schemas. The Aleksi story is
recorded once on Sonnet 5.5 and Haiku 5.5 and replays free; `just demo` brings it up from a
stopped stack in about 40 seconds and `just demo-reset` resets it, with the runbook
`docs/showcase.md` (9.3, 9.4). Two seeded accounts show a file after months of use and social
assistance paid (9.8). The PDF export shows Sámi and Polish letters (9.7). `_to_model` keeps
decrypted values out of errors, and `users.origin_event_id` is indexed (9.5). One dress rehearsal
passed by the runbook, which it corrected; the owner waived the second and the live fallback's
rehearsal. The section sheet now links to the statute's page on finlex.fi. Spend: 2.8205 USD of
the 35 USD showcase share (7.50 of ceilings), 32.1795 USD left under the cap; a live run of the
story costs about 0.3 USD. Two tasks were added during the phase: 9.7, export fonts, and 9.8, the
late-stage accounts.

### Phase 10 — UI redesign

Added 2026-11-11 (owner), after phase 6 and before phase 9. No new product feature.

- A design system v2: the brand purple `#9284D9` and the progress-review deck's palette, a light and a dark theme, tabular figures only in columns, shared components, short CSS motion (ADR-0031).
- The main screens reorganised for overview: Now as a dashboard with the first steps for a new file, Documents in groups, the decision's explanation without a pill after every value, Your file by category, a Timeline with an axis and past events (`GET /v1/timeline` gains decisions and received documents; a query, no command).
- A public landing page at `/`; Keycloak stays the identity provider with a custom login theme; self-registration on for the local demo (ADR-0030).
- The other screens (Benefits, What if, Drafts, onboarding, settings, chat) on the same components.
- Added 2026-11-11 (owner, after tasks 10.1 to 10.3): a design refresh before the remaining screens: a modern sans typeface in place of the serif for headings and figures, card heads and depth, page transitions and entrances, with reduced motion still leaving only opacity (ADR-0032, task 10.14).

**Done when:** the Aleksi story and a sign-up story pass from the landing page on, with no serious accessibility violation at 1280 and 360 px in both themes, and the owner has signed off the texts and the screenshots.

Planned (2026-11-11): `docs/tasks/phase-10.md`, 13 tasks, branch `phase-10/ui-redesign`; ADR-0030 and ADR-0031 proposed. Task 10.14 added the same day, run after 10.3; ADR-0032 proposed.

Outcome (2026-11-13, task 10.13b): every screen task done (10.1 to 10.16, with 10.11 to 10.13 split in two and 10.16, the original shown in the app, added by the owner); ADR-0030, ADR-0031 and ADR-0032 accepted. The Aleksi story and the sign-up story pass from the landing page on `just demo-up`, twice in a row, with and without reduced motion, every page and dialog they visit checked with axe in both themes at 1280 and 360 px; tests hold the token contrast, the colour literals, the type scale and keyframes, and reduced motion. The last pass over all screens put the remaining hand-built chips, count pills and cards on the shared components. The owner signed off each task's texts and screenshots, 10.13b's last; phase 10 done.

### Phase 11 — The What if assistant

Added 2026-11-14 (owner), after phases 6 and 10. What if opens to a change described in the person's own words.

- A second chat agent on the existing stream, with its own alias (`raindeer-scenario`), prompts and tool list; a chat thread keeps its agent.
- Engine first: a catalog type's preview, or any combination of the eight facts the scenario engine applies, through a new pure entry point; amounts and traces as in the form.
- Where no engine covers an amount, an AI estimate: structured, a source for every input, its working recomputed by code and by a second model, labelled, with a notice that it is AI output and not legal advice, stored only in the chat message. The one exception to "engines compute" (ADR-0033).
- Saving and confirming stay on the form, which a catalog-type answer opens prefilled.
- An eval of about 30 cases, recorded as a baseline without a quality gate; gated since task 11.10b (ADR-0033 amendment 2026-11-16).

**Done when:** a described change of each catalog type and a combined change are answered with the engine's amounts, an estimate is shown only after its checks, nothing recorded before the phase changes, and the owner has signed off the texts.

Planned (2026-11-14, orchestrated): `docs/tasks/phase-11.md`, nine tasks for one `/run-phase 11` and one attended task after it (prompt tuning and the owner's rating), branch `phase-11/what-if-assistant`; ADR-0033 accepted 2026-11-14. Owner (2026-11-14): the assistant is its own agent with its own alias, on Sonnet 5.5 for the showcase; code computes wherever an engine covers the amount, a model may compute otherwise and says so; amounts only, no dates or deadlines; no demo recording in the phase.

Outcome (task 11.9, 2026-11-15): the What if page has the assistant, a second agent on the chat stream (`agent: "what_if"`, a thread keeps its agent, migration 0012, export bundle schema 8) on its own alias and prompts. On Aleksi's seeded file a take-a-job question is answered with the engine's simulation, equal month by month to `POST /v1/scenarios/preview` on the inputs the form opens with; a job and a move together go through `simulate_changes`, the scenario engine's new pure entry point (`run_changes` equals `run` on every golden case); a subtenant's rent is shown as an AI estimate after its code checks and two of three `verify_estimate` runs; the tax on pay is referred; the decision chat still answers; and no turn writes a fact, benefit, deadline, scenario or finding (`backend/tests/integration/test_phase11_flow.py`, on 11.6's cassettes). The eval's baseline has its four invariants at 1.0 and its quality figures without a gate (`evals/reports/eval-what-if-2026-11-15.md`). The run's decisions are logged as L1 to L11 in `docs/tasks/phase-11.md`, those for the owner among them: a statute's amount badged "From a document" (L6), code refusing an estimate that names one of the three benefits and the judge the rest (L7), the relabelled estimate case (L8), in-10's agent cassette missing since phase 10 (L9), the municipality code from the model (L10) and the child's-share estimate cases (L11). Open: migration 0012 on the dev database, the owner's sign-off of the texts, prompts, estimate cases and logged decisions; task 11.10 (tuning against the eval and the owner's rating, attended); and the "agent quality" task's one re-recording, which records this phase's cassettes again and in-10's. The phase criteria with their evidence are in `docs/tasks/phase-11.md`.

### Phase 12 — Student pack: the study grant's income limit

Added 2026-11-21 (owner), after phase 9. The student pack is the product concept's second vertical; this phase covers its most common money problem.

- A pure engine for the study grant's annual income limit on Kela's published rules: the limit for the year's aid months, income counted per payment month, the projection to December, what Kela would recover with its 7,5 % surcharge, and the fewest months to cancel or return (ADR-0034).
- The aid months as the student's own entry (a new periodic fact and command); views computed on read, a preview, a Now finding with the 30 April return date as a proposed deadline; a Benefits card, a Now card and a block in the What if result.
- A fifth demo account, `iida.testi`, with Iida's file in English.
- No model call, no recorded request changed, no migration; opintotukilaki stays out of the corpus (Kela's pages are the sources).

**Done when:** the engine reproduces Kela's tables and worked examples, Iida's seeded file gives the planned numbers, finding and deadline over the API, the new screens pass in three languages with no serious axe violation, and no cassette changed.

Planned (2026-11-21, orchestrated, `Run mode: fast`): `docs/tasks/phase-12.md`, five tasks and two checkpoints, branch `phase-12/student-pack` from `phase-9/showcase-readiness` at `e1f3836`; ADR-0034 accepted 2026-11-21. The run-phase skill gained the fast mode the owner asked for: each task runs its own checks, the full suite and the review run at checkpoints. Phase 13, the zero-model quick wins (calendar export, a data-request pack, the lineage graph, the law-change diff, the monthly money flow), is planned after it if time allows.

## Agent working rules (AGENTS.md)

Put this file at the repository root. Coding agents read it at the start of every session, so it carries the rules that must never be broken.

```markdown
# AGENTS.md — rAIndeer

rAIndeer is a personal case file for Finnish residents: it reads their
documents, explains decisions, tracks deadlines, simulates changes and
prepares drafts they submit themselves. It never acts on their behalf.
Finnish tagline: "Tiedä, mihin sinulla on oikeus."

Specs: product concept doc and technical implementation plan (linked in README).

## Non-negotiable rules
1. Models never produce an amount, date or deadline that is stored or shown.
   Engines compute; models extract, explain and draft.
   One exception (ADR-0033): in a What if assistant's answer a model may compute an amount
   no engine covers; it is shown as an AI estimate with its working and sources, checked by
   the verifier, and never stored as a fact, benefit or deadline.
2. Every write goes through a command in backend/src/raindeer/commands.
   No direct database writes from routers, tasks or agents.
3. Agent-initiated state changes use propose semantics; only users confirm.
4. Code uses LiteLLM role aliases (raindeer-*) only. No model names or provider
   URLs outside infra/litellm.
5. No real personal data in the repo, fixtures, logs or traces.
   Test documents live in evals/fixtures and are marked TEST.
6. Never log decrypted payloads. Redact PII before any text leaves the
   local environment.
7. Every factual claim shown to users cites a corpus section version and
   passes the verifier.
8. domain/ and engines/ are pure: no I/O, no model calls.

## Workflow
- Work one phase at a time from the implementation plan.
- Small pull requests with tests; write tests first for engines and commands.
- Run `just lint test` before every commit. Touching intake, agents or
  retrieval also means running and updating `just eval`.
- Record significant choices as ADRs in docs/adr.
- When a spec is ambiguous, stop and ask. List assumptions in the PR.
- New document, scenario or draft types start as a spec in docs/catalog.

## Commands
just up | down | migrate | test | lint | eval | smoke-models

## Conventions
- Python 3.12, Ruff, mypy strict for domain, engines and commands.
- Pydantic v2, async SQLAlchemy 2, UUIDv7 ids.
- Deadlines are dates, computed in Europe/Helsinki.
- Prompts live in backend/src/raindeer/prompts, versioned; changes need an eval run.
- Frontend: TypeScript strict, generated API client only, shadcn/ui,
  all user-facing text in i18n files (fi, sv, en), WCAG 2.1 AA.
```

## Kickoff prompt for the coding agent

Use this for the first session, after the repository exists and both docs are exported as Markdown into `docs/`. For later phases, swap the phase name and keep the rest.

```text
You are implementing rAIndeer. Read these first:
- docs/product-concept.md (what the product is, user flow, object model)
- docs/implementation-plan.md (stack, data model, commands, phases)
- AGENTS.md (rules you must follow)

Task: implement Phase 0 — Foundations, exactly as described in the plan.

Before writing code:
1. Summarise the phase in your own words and list the files you will create.
2. List any ambiguities or decisions you need from me. Wait for my answers.

While working:
- Small, reviewable commits; tests alongside code.
- Do not start the next phase.
- Do not add services or dependencies that are not in the plan without asking.

When done:
- Show how to run it, what you tested, and what remains open.
- Check each "Done when" criterion explicitly and state pass or fail.
```

Export both docs as Markdown (Claude can do the export for you), then commit them to `docs/`.

## Risks and open decisions

| Risk or decision | Why it matters | Mitigation |
| --- | --- | --- |
| Finnish quality of local models | Explanations and drafts must read as natural, correct Finnish | Phase 2 smoke tests, then a side-by-side comparison with a cloud model on the golden set |
| Extraction accuracy on real layouts | Kela and Incomes Register PDFs vary; errors become wrong facts | Golden set, vision vs. OCR comparison, "needs review" instead of guessing |
| Rules engine choice | OpenFisca adds structure but also learning cost | Time-boxed spike in phase 6, decided in an ADR |
| Delivery rules per channel | Deemed-receipt rules differ for letters, e-services and Suomi.fi Messages | A sourced rules table, signed off by the owner (no lawyer review in the university project, 2026-10-28) |
| Home-server availability | Unraid restarts or VRAM limits stall intake | Retries and a visible "processing delayed" state; record-and-replay in CI |
| Hosted model providers | Document text leaves your hardware; region, retention and training terms differ per provider | Synthetic data only to hosted providers and shared services until the full data policy per alias is decided (ADR-0012, interim rule 2026-10-02); PII redaction |
| Scope creep | New benefits and draft types dilute quality | Catalog specs are the only way in; each needs tests before it ships |
| Legal and privacy | Special-category data, AI Act transparency | Artificial data only and no real users in the university project (2026-10-28); a DPIA and legal review would come before any deployment |
| Model budget (2026-10-28) | About 100 € must last through development, testing and the showcase | Gateway budget caps, cheap development models, cassettes for tests and CI, each prompt version recorded once; the showcase mapping kept funded (task 5.16) |
