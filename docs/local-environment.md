# Local environment

Filled in by the owner; read by agents. **No secrets here** — passwords and keys belong in `.env`.
Replace every `<…>` placeholder. Leave a row as `<…>` if it isn't set up yet; agents treat that as unavailable.

## Hosts

| What | Value |
| --- | --- |
| Unraid hostname (if it hosts models) | not recorded: the app never talks to the Unraid host itself, only to the Ollama container below |
| Dev machine runs the compose stack? | `yes` |
| Ollama container on Unraid (own IP address in a VLAN the Unraid host is connected to, not the host's address) | native API `http://192.168.70.40:11434` (LiteLLM `ollama_chat/`, which can send a context per request); OpenAI-compatible `http://192.168.70.40:11434/v1`. Reachable from the owner's dev machine only, no peer access (ADR-0012 amendment 2026-10-02). Reaching it from the LiteLLM container is checked in phase 2. |

## Gateway and tracing (ADR-0012)

| What | Value |
| --- | --- |
| LiteLLM gateway the app uses | `http://localhost:4000` (local compose) or `<shared gateway URL>` |
| Langfuse host | local compose (`http://localhost:3000`); traces hold raw prompts, so it stays local until the full data policy |

## Models (per alias)

Dev and test phase only (decided 2026-10-02): local models on the owner's Unraid server, one 32 GB
GPU. Chosen for fit and speed, not as the final mapping; the end of phase 2 picks per alias from
the smoke report. Other developers map the aliases to models they can reach themselves (open for
phase 2 planning).

| LiteLLM alias | Provider (local / hosted) | Model or tag | Context length | Notes (speed, cost, tool calling, JSON schema) |
| --- | --- | --- | --- | --- |
| `raindeer-extract` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model, shared by extract, vision, explain and draft so Ollama loads it once. All four must request the same context, or Ollama reloads it. |
| `raindeer-vision` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Same tag as extract; Ollama ships it with vision (owner, 2026-10-02). Fallback: `qwen3-vl:8b-instruct` (not installed). |
| `raindeer-explain` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model. Finnish quality to be checked in the phase 2 smoke suite. |
| `raindeer-draft` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model. |
| `raindeer-verify` | local, Ollama on Unraid | `gemma4:12b` | 16384 | Different family from explain and draft, as the plan requires; fits next to the main model. |
| `raindeer-small` | local, Ollama on Unraid | `qwen3.5:4b` | 8192 | Stays loaded next to the main model. |
| `raindeer-embed` | local, Ollama on Unraid | `bge-m3` | 8192; dimension: `1024` | switching means re-embedding |
| `raindeer-rerank` | `<not mapped>` | `<none>` | | Not needed before phase 5 (corpus search). Then possibly `bge-reranker-v2-m3` on xinference, which doesn't free VRAM on its own. |

Ollama settings on Unraid (owner, 2026-10-02): `OLLAMA_CONTEXT_LENGTH=262144`, kept for the
owner's other tools. A request that sets no context gets it, which for the main model would not
fit with the others, so the LiteLLM config sets `num_ctx` per alias over the native API (expected
to work, not verified: check with `ollama ps` in phase 2; fallback: custom tags with `num_ctx` in
the Modelfile),
`OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_NUM_PARALLEL=1`, keep-alive 15
minutes. The same Ollama also serves the owner's Open WebUI: a load there with another context
reloads the model for rAIndeer. Weights loaded together: intake (main, small, embed) about 21.6 GB,
agents (main, verify, small, embed) about 29.2 GB, plus the context caches; Ollama unloads idle
models when a load doesn't fit.

## OCR

| Provider (local / hosted) | Endpoint or gateway route | Model / engine | Notes |
| --- | --- | --- | --- |
| hosted, Mistral OCR API | LiteLLM `/v1/ocr` (to verify in phase 2) | Mistral OCR (exact model name to confirm in phase 2) | Synthetic documents only (interim data policy); owner has a zero-data-retention agreement; about $4 per 1000 pages; API key in `.env` only. Local alternative: `glm-ocr` on Ollama (not installed). |

## Compose stack ports

All published on `127.0.0.1` only (`infra/compose/docker-compose.yml`); API and web run on the host.
Nothing else is published: ClickHouse, Redis and SeaweedFS's master, volume and filer ports stay inside Docker.

| Service | Host port | Started by |
| --- | --- | --- |
| Postgres | 5432 | `just up` |
| Object storage (SeaweedFS S3 gateway; container port 8333) | 9000 | `just up` |
| LiteLLM (API and admin UI `/ui`) | 4000 | `just up` |
| Keycloak (dev mode; issuer `http://localhost:8080/realms/raindeer`) | 8080 | `just up` |
| Mailpit web UI | 8025 | `just up` |
| Mailpit SMTP | 1025 | `just up` |
| Langfuse web | 3000 | `just up-full` (profile `observability`) |
| Open WebUI (container port 8080) | 3001 | `just up-full` (profile `workbench`) |
| API (FastAPI, uvicorn) | 8100 | `just api` |
| Web (Next.js dev server) | 3100 | `pnpm dev` in `frontend/` |
