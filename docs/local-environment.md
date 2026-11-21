# Local environment

Filled in by the owner; read by agents. **No secrets here** — passwords and keys belong in `.env`.
Replace every `<…>` placeholder. Leave a row as `<…>` if it isn't set up yet; agents treat that as unavailable.

## Hosts

| What | Value |
| --- | --- |
| Unraid hostname (if it hosts models) | not recorded: the app never talks to the Unraid host itself, only to the Ollama container below |
| Dev machine runs the compose stack? | `yes` |
| Ollama container on Unraid (own IP address in a VLAN the Unraid host is connected to, not the host's address) | native API `http://192.168.70.40:11434` (LiteLLM `ollama_chat/`, which can send a context per request); OpenAI-compatible `http://192.168.70.40:11434/v1`. Reachable from the owner's dev machine only, no peer access (ADR-0012 amendment 2026-10-02). Reached from the LiteLLM container at this address (task 2.1, 2026-10-02: `/api/version` answered 0.33.3). |

## Gateway and tracing (ADR-0012)

| What | Value |
| --- | --- |
| LiteLLM gateway the app uses | `http://localhost:4000` (local compose) or `<shared gateway URL>` |
| Langfuse host | local compose (`http://localhost:3000`); traces hold raw prompts, so it stays local until the full data policy |

## Models (per alias)

Three mappings under `infra/litellm/`, picked by `LITELLM_MAPPING` in `infra/compose/.env`
(ADR-0022, task 5.16): `dev` (hosted, the default), `showcase` (hosted, for the demo) and `local`
(the owner's Unraid models, below).

### Hosted mappings (ADR-0022)

Development mapping live since 2026-10-29 (task 5.16b): every smoke check passed through the
gateway and the smoke cassettes were recorded on it (`evals/reports/smoke-models-2026-10-29.md`).
Showcase mapping live since 2026-11-18 (task 9.1): the smoke checks of explain, draft, verify
and scenario passed through the gateway, no cassettes written
(`evals/reports/smoke-models-2026-11-18-explain-draft-verify-scenario.md`); extract, vision and
small stay on Qwen and weren't called on it. Gemma 4 31B, the first choice for the chat
aliases, is on Cerebras only as dedicated capacity, so Qwen 3.8 27B and GPT-OSS 120B carry them
(ADR-0022 amendment 2026-10-29). Qwen keeps its default reasoning: about 700-1,100 output tokens
for a 40-word answer; `raindeer-scenario` alone sends `reasoning_effort: medium` (ADR-0022
amendment 2026-11-16). Prices below are LiteLLM v1.103.0's model table, in USD per million tokens
(input / output); the two Anthropic models aren't in v1.103.0's bundled table but in the
current one the gateway downloads from LiteLLM's GitHub at startup, with the same prices as
Claude Code's Claude API reference (ADR-0022 amendment 2026-11-18, task 9.1). Not checked on
Anthropic's own page.

| LiteLLM alias | Development (`config.dev.yaml`) | Showcase (`config.showcase.yaml`) |
| --- | --- | --- |
| `raindeer-extract` | Cerebras `qwen-3.8-27b` (0.99 / 1.49; window 65,536) | as development |
| `raindeer-vision` | Cerebras `qwen-3.8-27b` | as development |
| `raindeer-explain` | Cerebras `qwen-3.8-27b` | Anthropic `claude-sonnet-5-5` (2 / 10; owner, 2026-11-14) |
| `raindeer-scenario` | Cerebras `qwen-3.8-27b` | Anthropic `claude-sonnet-5-5` (the What if assistant, ADR-0033; owner, 2026-11-14) |
| `raindeer-draft` | Cerebras `qwen-3.8-27b` | Anthropic `claude-sonnet-5-5` |
| `raindeer-verify` | Cerebras `gpt-oss-120b` (0.35 / 0.75; window 131,072) | Anthropic `claude-haiku-5-5` (0.10 / 0.50, 0.50 / 2.50 above 100,000 prompt tokens; the writers' family, ADR-0022 amendment 2026-11-14) |
| `raindeer-small` | Cerebras `qwen-3.8-27b` | as development |
| `raindeer-embed` | Voyage `voyage-4` (0.06; 1,024 dimensions) | as development |
| `raindeer-rerank` | Voyage `rerank-2.5` (0.05) | as development |
| `raindeer-ocr` | Mistral `mistral-ocr-latest` (0.004 per page) | as development |

Budget (owner, 2026-10-29, ADR-0022): about 100 €, 40 € development and testing, 30 € showcase,
30 € reserve. Each developer's gateway on the development mapping stops at `max_budget` 15 USD
(raised to 23 USD for phase 11's recordings, owner, 2026-11-14, and to 27 USD for the agent
quality task's, owner, 2026-11-17);
the showcase mapping at 58.8376 USD, the shared counter's 23.8376 USD at the switch plus the
35 USD share (one counter serves both mappings, task 9.1); both with `budget_duration: 365d`
(LiteLLM needs one; the window outlasts the project). The Anthropic aliases on the showcase
mapping cap output at 32,000 tokens (Sonnet 5.5) and 16,000 (Haiku 5.5) and drop `temperature`.
After editing a mapping, `docker restart raindeer-litellm-1`: the file is mounted, so `just up`
doesn't recreate the container. Switching the mapping (`LITELLM_MAPPING`) or adding a key needs
the container recreated, since both are resolved at creation: `docker compose -f
infra/compose/docker-compose.yml up -d --no-deps litellm` (from a worktree, add `--env-file` with
the main checkout's `.env`; the worktree's `infra/litellm` is then the one mounted). On the
showcase mapping, check after each start that `/model/info` shows costs and
`supports_native_structured_output` for the four Anthropic aliases: without LiteLLM's downloaded
price list they'd count as free and `response_format` would go out as a forced tool (ADR-0022
amendment 2026-11-18). The showcase mapping also registers the gateway's own hook
(`raindeer_hooks.anthropic_schema_hook`, `infra/litellm/hooks/`, task 9.2), which compose mounts
at `/raindeer/hooks` and puts on `PYTHONPATH`: it adapts the answers' structured-output requests
so Anthropic takes them. A gateway created from a compose file without that mount can't load it,
so recreate it from a checkout that has it; an edit to the hook needs a restart.
Past the cap the gateway answers 429 with
the error type `budget_exceeded` (tasks 5.16b, 7.4), which the client raises at once as
`ModelRequestError` (`reason` `budget_exceeded`); other 429s are retried as transient.
Providers' pages on 2026-10-29 match the table: Cerebras' Developer tier (pay as you go, "not
intended for production use") lists only Qwen 3.8 27B and GPT-OSS 120B; Voyage gives
`voyage-4` 200 M free tokens. Cerebras refuses a direct-vision request of five page images with
413 (payload too large); three pass (task 5.16b, extraction eval). Providers' own limits
(owner, 2026-10-29): prepaid balances with auto-recharge off, Voyage 5 USD and Cerebras 10 USD;
Anthropic before the showcase.
Providers' terms (checked 2026-10-29, owner and task 5.16b; what each page says, not an
agreement):
- Cerebras (US): its privacy FAQ (policy updated 2024-08-27, cerebras.ai/policies) says it does
  "not store, leverage, or share any inputs or outputs" of its AI services, that they aren't used
  for training, and that data is deleted once no longer needed for the service; no zero data
  retention agreement (owner). Processing in the US or other countries, under Standard
  Contractual Clauses.
- Voyage (US): its terms and privacy policy (2025-02-20) license API inputs for training by
  default, unless the organisation opts out (dashboard, Organization, Terms of Service, the
  "Opted In" switch; an admin with a payment method; not reversible in the dashboard; free
  tokens may be voided). After the opt-out, inputs are deleted once processed ("zero-day
  retention", its FAQ); before it, no retention period is stated. Processing in the US. What
  went out before it: statute text (public), redacted queries and the synthetic smoke inputs.
  Opted out by the owner 2026-10-29.
- Mistral OCR: unchanged (zero data retention, ADR-0012 amendment 2026-10-07).
- Anthropic (showcase mapping only; account with a 20 USD prepaid balance, auto-reload off,
  owner, 2026-11-18): the workspace geo, where Anthropic stores the workspace's data and runs
  processing such as code execution, is the United States, with no option to change it (the
  Console's data controls, read by the owner, 2026-11-18). Inference geo, where API requests are
  processed: allowed "Unrestricted", default "Global routing" (same page); a restricted geo
  (US is the only one, no EU option) is billed at 1.1 times the global rate, which LiteLLM's
  prices leave out. The app sends no `inference_geo`, so requests run under global routing at
  the global rate, the one LiteLLM counts. EU processing would need Claude on Vertex AI or
  Bedrock, a provider ADR-0022 doesn't allow. API inputs and outputs are kept
  30 days; no zero data retention agreement (owner, 2026-11-18). Training on API inputs is off
  (owner, 2026-11-18).
Open WebUI
(`just up-full`) reaches every alias of the mounted mapping with its own key, unredacted and
against the same cap: artificial data only there too (ADR-0022).

### Local mapping (`config.local.yaml`)

Dev and test phase until task 5.16 (decided 2026-10-02): local models on the owner's Unraid
server, one 32 GB GPU. Chosen for fit and speed. Other developers replay recorded fixtures; they map the aliases to
models of their own once they have some (ADR-0013).

**Picked at the end of phase 2 (owner, 2026-10-05, task 2.8):** every tag below stays as it is,
from the live smoke report `evals/reports/smoke-models-2026-10-05.md` (every check passed; rerank
not mapped until phase 5, mapped and recorded in task 5.5 on 2026-10-27). The owner's Finnish
ratings: explain, draft and verify 9/10, small 8/10, extract and vision 7/10 (they added facts that
aren't in the document). This is an MVP mapping to save cost and let the developers test through
real use; any alias may move to a stronger model later, especially for Finnish. A changed tag means
a smoke run and a re-record of that alias.

| LiteLLM alias | Provider (local / hosted) | Model or tag | Context length | Notes (speed, cost, tool calling, JSON schema) |
| --- | --- | --- | --- | --- |
| `raindeer-extract` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model, shared by extract, vision, explain, scenario and draft so Ollama loads it once. All five must request the same context, or Ollama reloads it. |
| `raindeer-vision` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Same tag as extract; Ollama ships it with vision (owner, 2026-10-02). Fallback: `qwen3-vl:8b-instruct` (not installed). |
| `raindeer-explain` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model. Finnish quality to be checked in the phase 2 smoke suite. |
| `raindeer-scenario` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model, for the What if assistant (ADR-0033); same `num_ctx` and `think: false` as the others, or Ollama reloads it. |
| `raindeer-draft` | local, Ollama on Unraid | `qwen3.8:27b` | 32768 | Main model. |
| `raindeer-verify` | local, Ollama on Unraid | `gemma4:12b` | 16384 | Different family from explain and draft, as the plan requires. Main, verify, small and embed don't fit on the GPU together (task 2.1, confirmed 2026-10-03 with four parallel calls while the owner watched VRAM and the Ollama processes live): Ollama loads them one after another, loading verify unloaded bge-m3, and small, loaded last, ran 33%/67% CPU/GPU. All calls still succeeded. Remark (owner, not decided): once testing with artificial documents needs app-level speed (user tests, demos), a low-cost hosted Mistral model for one or more aliases could take load off the GPU; synthetic data only under the interim policy. |
| `raindeer-small` | local, Ollama on Unraid | `qwen3.5:4b` | 8192 | Stays loaded next to the main model. |
| `raindeer-embed` | local, Ollama on Unraid | `bge-m3` | 8192; dimension: `1024` | switching means re-embedding. LiteLLM drops the client's `encoding_format` for this alias (`additional_drop_params`): v1.103.0 answers it with a 400 for `ollama/` (task 2.8) |
| `raindeer-rerank` | local, Xinference on Unraid (`http://192.168.70.60:9997`; `RERANK_API_BASE` is its `/v1`) | `bge-reranker-v2-m3` (Xinference model UID, GPU instance) | | LiteLLM `hosted_vllm/bge-reranker-v2-m3` (v1.103.0 has no Xinference rerank provider; the `hosted_vllm/` route posts to `<api_base>/rerank`). Checked live through the gateway in task 5.5 (2026-10-27): `/v1/rerank` answers `results[].index` and `relevance_score` (no `document`), honours `top_n`, reports no model; smoke report `evals/reports/smoke-models-2026-10-27-rerank.md`. Runs on GPU 0 and stays loaded. Load test (task 5.5): with it loaded, `qwen3.8:27b` (16.2 GiB), `qwen3.5:4b` (3.0 GiB) and `bge-m3` (0.6 GiB) all stayed 100% on the GPU in Ollama's `/api/ps`, as before; loading `gemma4:12b` still evicts the others (task 2.1). 20 sections of 938/2014 (746 characters on average) reranked in 0.2–0.4 s, also during a chat on the main model. CPU instance on the same Xinference (UID changes on each launch, `bge-reranker-v2-m3-wj9ai47q` on 2026-10-27): about 13 s for the same 20 sections, the same scores; kept as a fallback, not mapped. Xinference doesn't relaunch its models after a restart: on 2026-10-27 its model list was empty until the owner relaunched both. |

Ollama settings on Unraid (owner, 2026-10-02): `OLLAMA_CONTEXT_LENGTH=262144`, kept for the
owner's other tools. A request that sets no context gets it, which for the main model would not
fit with the others, so the LiteLLM config sets `num_ctx` per alias over the native API (expected
verified in task 2.1: after calls to extract, vision, explain and draft, `ollama ps` showed
`qwen3.8:27b` loaded once with context 32768; no custom tags needed),
`OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_NUM_PARALLEL=1`, keep-alive 15
minutes. The same Ollama also serves the owner's Open WebUI: a load there with another context
reloads the model for rAIndeer. Weights loaded together: intake (main, small, embed) about 21.6 GB,
agents (main, verify, small, embed) about 29.2 GB, plus the context caches; Ollama unloads idle
models when a load doesn't fit.

Thinking is off for every chat alias (`think: false` in `infra/litellm/config.local.yaml`, sent as
Ollama's `think` field; task 2.1). With it on, all six chat aliases answered with a separate thinking
block (`reasoning_content`, not inside `content`, so JSON output stayed intact), which cost tokens
and time: `raindeer-small` spent 6449 tokens and 140 s on a one-sentence answer, 9 s without.

## OCR

| Provider (local / hosted) | Endpoint or gateway route | Model / engine | Notes |
| --- | --- | --- | --- |
| hosted, Mistral OCR API | LiteLLM `/v1/ocr`, alias `raindeer-ocr` (verified in task 2.1 with the synthetic test page) | `mistral/mistral-ocr-latest` (LiteLLM v1.103.0's model table) | Approved for any data (owner 2026-10-07; ADR-0012 amendment, ADR-0017): zero-data-retention agreement with Mistral; about $4 per 1000 pages; API key in `.env` only. Local alternative: `glm-ocr` on Ollama (not installed). |
| local, vision transcription | LiteLLM chat route, alias `raindeer-vision`, prompt `transcribe_page` | the vision alias's tag (above) | ADR-0015. Pages go as greyscale PNGs at 200 DPI, longest edge at most 2400 px. |

`RAINDEER_INTAKE_OCR` picks the provider for image pages: `hosted` (default) or `vision`
(ADR-0015). `RAINDEER_INTAKE_IMAGE_PATH` picks
how a document with image pages is extracted: `ocr` (default) from the OCR text on
`raindeer-extract`, or `vision` from the page images on `raindeer-vision`, grounded on the OCR
text (ADR-0015 amendment 2026-10-15). Default image path: hosted OCR + text (both defaults),
chosen by the owner from the extraction eval on 2026-10-16 (ADR-0015 amendment 2026-10-16).
Median per golden scan end to end: 9 s on hosted OCR + text, 27 s on vision transcription + text
(its OCR stage alone 23 s). A golden scan page costs the vision alias about 4,200
prompt tokens (task 3.9).

## Legal corpus (ADR-0020, ADR-0021)

| What | Value |
| --- | --- |
| Finlex open data API | `https://opendata.finlex.fi/finlex/avoindata/v1`, public, no key; needs `RAINDEER_FINLEX_USER_AGENT` (set in `.env`, 2026-10-26) |
| Raw XML snapshots | SeaweedFS bucket `corpus` (`RAINDEER_S3_CORPUS_BUCKET`), created by the entrypoint after a restart (2026-10-26) |
| Dev database | the seven acts in both languages, synced from the recorded fixtures (migration 0007; last run `evals/reports/corpus-sync-2026-10-28.md`: its sync wrote nothing new, its backfill added 1,777 refs and 1,188 chunks (5.15)); 1,188 chunks re-embedded on Voyage `voyage-4` from the cassette in 5.16b (2026-10-29) |
| Recorded inputs | Finlex fixtures `evals/fixtures/corpus/finlex/`; embedding cassette `evals/fixtures/llm/corpus/embeddings.json.gz`; retrieval query cassette `evals/fixtures/llm/retrieval/queries.json.gz` |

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
| Live stack's API (database `raindeer_live`) | 8200 | `just live` |
| Live stack's web (Next.js production build) | 3200 | `just live` |
