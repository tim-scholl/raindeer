# Local environment

Filled in by the owner; read by agents. **No secrets here** — passwords and keys belong in `.env`.
Replace every `<…>` placeholder. Leave a row as `<…>` if it isn't set up yet; agents treat that as unavailable.

## Hosts

| What | Value |
| --- | --- |
| Unraid hostname (LAN or tailnet) | `<unraid-host>` |
| Dev machine runs the compose stack? | `<yes / no — if no, which host>` |

## Models (Ollama on Unraid, port `<11434>`)

| LiteLLM alias | Ollama tag | Context length | Notes (VRAM, speed, tool calling, JSON schema) |
| --- | --- | --- | --- |
| `raindeer-extract` | `<qwen tag>` | `<32768>` | |
| `raindeer-vision` | `<vision model tag>` | | |
| `raindeer-explain` | `<tag>` | | |
| `raindeer-draft` | `<tag>` | | |
| `raindeer-verify` | `<tag, different family from explain/draft>` | | |
| `raindeer-small` | `<small gemma tag>` | | |
| `raindeer-embed` | `<embedding tag>` | dimension: `<1024>` | |

## Other model services

| Service | Endpoint | Model / engine | Notes |
| --- | --- | --- | --- |
| Reranker (vLLM) | `http://<unraid-host>:<8000>/<rerank path>` | `<model name>` | |
| OCR engine | `http://<unraid-host>:<port>/<path>` | `<engine>` | input: `<PDF / image>`, output: `<text / JSON / hOCR>` |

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
