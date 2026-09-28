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

## Compose stack ports (filled in during phase 0)

| Service | Port |
| --- | --- |
| Postgres | 5432 |
| Object storage | 9000 |
| LiteLLM | 4000 |
| Keycloak | 8080 |
| Langfuse | 3000 |
| Mailpit | 8025 |
| Open WebUI | 3001 |
| API | 8100 |
| Web | 3100 |
