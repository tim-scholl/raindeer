# Local environment

Filled in by the owner; read by agents. **No secrets here** — passwords and keys belong in `.env`.
Replace every `<…>` placeholder. Leave a row as `<…>` if it isn't set up yet; agents treat that as unavailable.

## Hosts

| What | Value |
| --- | --- |
| Unraid hostname (if it hosts models) | `<unraid-host>` |
| Dev machine runs the compose stack? | `<yes / no — if no, which host>` |

## Gateway and tracing (ADR-0012)

| What | Value |
| --- | --- |
| LiteLLM gateway the app uses | `http://localhost:4000` (local compose) or `<shared gateway URL>` |
| Langfuse host | `<local compose, shared URL, or Langfuse Cloud EU>` |

## Models (per alias)

| LiteLLM alias | Provider (local / hosted) | Model or tag | Context length | Notes (speed, cost, tool calling, JSON schema) |
| --- | --- | --- | --- | --- |
| `raindeer-extract` | `<provider>` | `<model>` | `<32768>` | |
| `raindeer-vision` | `<provider>` | `<model>` | | |
| `raindeer-explain` | `<provider>` | `<model>` | | |
| `raindeer-draft` | `<provider>` | `<model>` | | |
| `raindeer-verify` | `<provider>` | `<model, different family from explain/draft>` | | |
| `raindeer-small` | `<provider>` | `<model>` | | |
| `raindeer-embed` | `<provider>` | `<model>` | dimension: `<1024>` | switching means re-embedding |
| `raindeer-rerank` | `<provider>` | `<model>` | | |

## OCR

| Provider (local / hosted) | Endpoint or gateway route | Model / engine | Notes |
| --- | --- | --- | --- |
| `<provider>` | `http://<unraid-host>:<port>/<path>` or LiteLLM `/v1/ocr` | `<engine>` | input: `<PDF / image>`, output: `<text / JSON / Markdown>` |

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
