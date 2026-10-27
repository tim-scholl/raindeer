# Phase 2 — Model gateway

Goal: every model call goes through one typed client over the LiteLLM role aliases and is traced
with its alias and prompt version. A smoke suite shows, for each alias, what its model can do.
Tests and CI run on recorded fixtures and never call a model. The owner picks a model per alias
from the smoke report.
Spec: `docs/implementation-plan.md` → Model roles and local setup, Phase 2.
Decisions: ADR-0004, ADR-0006, ADR-0012 (with the 2026-10-02 amendment), ADR-0013 (client,
record-and-replay, OCR alias), ADR-0014 (tracing, prompt versions).
Environment: `docs/local-environment.md` (the owner's aliases on Ollama on Unraid, Mistral OCR).

Phase done when:
- [x] `just smoke-models` against the owner's gateway writes a report: every alias and check is marked pass, fail or skipped, with the reason. The live report is committed under `evals/reports/` — `evals/reports/smoke-models-2026-10-05.{md,json}` (task 2.8): 30 checks pass, rerank skipped as not mapped
- [x] `just test` runs every smoke case from recorded fixtures without network access. A test shows that any request not answered from a fixture fails under pytest — live cassettes from 2.8 replay in `tests/llm/test_smoke_replay.py`; `test_under_pytest_a_network_request_fails_even_when_a_server_answers` (`tests/llm/test_replay.py`, 2.3)
- [x] The client covers chat (with image input), structured output (Pydantic validation plus one retry), embeddings, rerank and OCR, through role aliases only. A test finds no alias string outside `llm/aliases.py` and no model or provider name in `backend/src` — 2.2 and 2.6; `tests/llm/test_no_model_names.py`. Live in 2.8: chat, image chat, structured, embeddings and OCR; rerank on a hand-written fixture until phase 5, live in 5.5 (2026-10-27)
- [x] A call through the client shows up in the local Langfuse with alias and prompt version (read back through its API). With content tracing off, neither Langfuse nor the app or LiteLLM logs contain the prompt text — replayed calls in 2.5; the live smoke run in 2.8 (Notes)
- [x] A synthetic page through LiteLLM's `/v1/ocr` returns its text, or the failure and its cause are recorded and ADR-0012's open question is updated — 2.1 by hand; 2.8 through `LlmClient.ocr`, PNG and PDF, word recall 1.00; ADR-0012 updated
- [x] The owner has picked a model per alias (rerank deferred to phase 5), recorded in `infra/litellm/config.dev.yaml`, `docs/local-environment.md` and the 2.8 Notes — 2026-10-05: the mapping stays
- [x] ADR-0013 and ADR-0014 accepted by the owner (2026-10-02)
- [ ] `just lint test` and CI green; mypy strict passes for `raindeer.llm` and `raindeer.prompts` — local part done in 2.8: `just lint test` green (2.8 Notes), `raindeer.llm.*` and `raindeer.prompts.*` in the strict overrides in `backend/pyproject.toml`. CI pending: it runs when the owner pushes the branch; tick then

Who runs what (ADR-0013): only the owner's machine reaches the models. 2.1 and 2.8 need the
owner's machine and the owner present for live calls. 2.2–2.7 need no models: the other
developers can take them, testing against fakes and recorded fixtures.

Not in this phase:
- the `OcrProvider` interface (it wraps `LlmClient.ocr` from 2.6 for the hosted provider), PII redaction and extraction prompts → phase 3;
- the reranker mapping and a live rerank check → phase 5;
- agents and Pydantic AI → phase 7;
- shared gateway and Langfuse → when the team switches to hosted providers (ADR-0012 amendment);
- per-developer alias configs → when a peer has models of their own (ADR-0013);
- the parked command-layer items (proposal dedupe, `accept_finding` 409 mapping) → phase 3, where proposals start arriving in bulk.

Order: 2.1, 2.2, 2.3 and 2.4 in parallel → 2.5 → 2.6 → 2.7 → 2.8.
2.2 and 2.3 both add settings to `config.py` and fixtures to `tests/conftest.py`. Expect trivial
merge conflicts there.

Renumbered 2026-10-04 (owner): planning the smoke suite showed the client takes text-only messages
and has no OCR call. 2.6 (image input and OCR in the client) was inserted; the smoke suite moved
from 2.6 to 2.7 and the live run from 2.7 to 2.8. References in the earlier tasks' Notes use the
new numbers.

---

## 2.1 LiteLLM dev mapping and reachability
Status: done
Depends on: phase 1 done; owner: `OLLAMA_API_BASE` and `MISTRAL_API_KEY` set in `infra/compose/.env`, owner present for live calls
Suggested model: sonnet high
Parallel: yes (with 2.2–2.4)

- `infra/litellm/config.dev.yaml`: replace the placeholders with the tags from `docs/local-environment.md`. Set `num_ctx` per alias, the same 32768 for the four aliases on the main model, so Ollama loads it once. Rerank stays a placeholder.
- Add the `raindeer-ocr` alias for Mistral OCR on `/v1/ocr` (ADR-0013). Take the model name from LiteLLM's docs for the pinned version, `v1.103.0`.
- Check whether the Qwen models answer with a thinking block that breaks JSON output or wastes the context. If they do, switch thinking off per alias in the config and record how.
- Create a synthetic test page image under `evals/fixtures/smoke/`, made from a fictional, TEST-marked text kept next to it. Use no new project dependency, and record how it was made. 2.1 uses it for the vision and OCR checks; 2.7 reuses it.
- Parked phase 2 items for `infra/litellm/open_webui_key.py`:
  - dedupe the alias list;
  - catch `URLError`;
  - add an `if __name__ == "__main__"` guard;
  - run mypy on it in `just lint-infra` (`types-pyyaml` is a dev dependency since 1.9).

Files: `infra/litellm/config.dev.yaml`, `infra/litellm/open_webui_key.py`, `infra/compose/.env.example` (comments only), `justfile` (`lint-infra`), `evals/fixtures/smoke/*`, `docs/local-environment.md`

Done when:
- [x] `/v1/models` lists the nine aliases. Through `localhost:4000` with synthetic prompts, one chat call to each of the six chat aliases, one image call to `raindeer-vision` and one embedding call succeed. Commands and the response shapes (not the texts) are in Notes
- [x] The LiteLLM container reaches the Ollama container at its VLAN address (recorded)
- [x] After calls to extract, vision, explain and draft, `ollama ps` shows the main model loaded once with context 32768. If not, the fallback (custom tags with `num_ctx` in the Modelfile) is in place and recorded
- [x] A call with a JSON-schema `response_format` to `raindeer-extract` returns schema-valid JSON
- [x] A `/v1/ocr` call with the test page returns its text, or the failure, its cause and the next step are recorded (and ADR-0012's open question updated)
- [x] `just lint` green, including mypy on `infra/litellm/*.py`
- [x] Owner checklist "one chat, one embedding and one rerank call succeed" updated (rerank: not mapped until phase 5)

Notes:
- Live checks 2026-10-02 from the dev machine against `http://localhost:4000`, master key, with a
  throwaway stdlib script (not committed; 2.7 builds the real smoke suite). Requests, all with
  synthetic TEST prompts:
  - `GET /v1/models` → 200, `data[].id` = the nine aliases (`raindeer-ocr` included).
  - `POST /v1/chat/completions` `{"model": "raindeer-<alias>", "messages": [{"role": "user", "content": "<one Finnish sentence>"}]}`
    for extract, vision, explain, draft, verify, small → 200 each; `choices[0].message` has `role`,
    `content`; `finish_reason` `stop`; `usage.prompt_tokens`/`completion_tokens` set. Latency with
    the model loaded 1.4–3 s on the main model, 12 s verify, 9 s small (first load longer).
  - Image: same route, `raindeer-vision`, `content` = `[{"type": "text", …}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,…"}}]`
    with `evals/fixtures/smoke/test-page.png` → 200, same shape, about 2100 prompt tokens; it read the
    page's first line correctly.
  - `POST /v1/embeddings` `{"model": "raindeer-embed", "input": ["…"]}` → 200; keys `data`, `model`,
    `object`, `usage`; one vector of 1024 dimensions.
  - JSON schema: `raindeer-extract` with `response_format: {"type": "json_schema", "json_schema": {"name": …, "schema": {…}, "strict": true}}`
    (four required fields, `additionalProperties: false`) and the test page text → 200; `content` is
    JSON with exactly the four fields and the right types (checked by the script). LiteLLM passes
    the schema on as Ollama's `format`.
  - `POST /v1/ocr` `{"model": "raindeer-ocr", "document": {"type": "image_url", "image_url": "data:image/png;base64,…"}}`
    → 200 in 5 s; keys `content`, `document_annotation`, `keyValuePairs`, `model`, `object`, `pages`,
    `tables`, `usage_info`; one page with `markdown` matching `test-page.txt` line for line;
    `usage_info.pages_processed` 1. ADR-0012's open question on local OCR is untouched (hosted works).
- Reachability: from inside the `litellm` container, `$OLLAMA_API_BASE/api/version` and `/api/tags`
  answered (`http://192.168.70.40:11434`, Ollama 0.33.3; all mapped tags installed).
- Context: `num_ctx` in `litellm_params` reaches Ollama's `options` (read in LiteLLM v1.103.0's
  `llms/ollama/chat/transformation.py` and `llms/ollama/completion/handler.py`). After extract,
  vision, explain and draft, `OLLAMA_HOST=http://192.168.70.40:11434 ollama ps` showed `qwen3.8:27b`
  once, context 32768, 100% GPU. No fallback tags needed.
- Thinking: with thinking on, every chat alias (the Qwen models and Gemma on verify) returned a
  separate `reasoning_content` block, outside `content`, so JSON was not broken but tokens and time
  were wasted (`raindeer-small`: 6449 completion tokens, 140 s for one sentence). `think: false` per
  chat alias in `config.dev.yaml` (LiteLLM's `ollama_chat` sends it as Ollama's top-level `think`)
  removed it on all six; small then took 9 s.
- Memory: after the verify and small calls, `ollama ps` no longer listed `gemma4:12b`, and during
  the first run `qwen3.5:4b` ran 33% on CPU. Confirmed 2026-10-03 with explain, verify, small and
  embed called in parallel while the owner watched VRAM and the Ollama processes: Ollama loaded them
  one after another, loading `gemma4:12b` unloaded `bge-m3`, and `qwen3.5:4b`, loaded last, ran
  33%/67% CPU/GPU; all four calls returned 200. The four don't fit on the 32 GB GPU together with
  their caches (recorded in `docs/local-environment.md`). Remark (owner, not decided): once testing
  with artificial documents needs app-level speed (user tests, demos), a low-cost hosted Mistral
  model for some aliases could take load off the GPU; synthetic data only under the interim policy.
- OCR model name: `mistral/mistral-ocr-latest`, from LiteLLM v1.103.0's model table (mode `ocr`,
  `/v1/ocr`). The proxy's JSON API takes `image_url`/`document_url` documents, including data URIs;
  `type: file` is refused there.
- Test page: the first render with `sips` had a transparent background, which the vision model saw
  as black ("the image is empty"). Rendered again with Quick Look (`qlmanage`), which gives an opaque
  white page; how is in `evals/fixtures/smoke/README.md`.
- `open_webui_key.py`: the environment is read in `main()`, so the module imports without it;
  an unreachable gateway, timeout or dropped connection (`OSError`) exits with the cause. mypy runs with `--strict` on `infra/litellm`.
- Owner checklist item left unticked with a note: chat and embedding succeeded, rerank is not mapped
  until phase 5.

---

## 2.2 LLM client
Status: done (2026-10-03)
Depends on: phase 1 done; owner: ADR-0013 accepted, `openai` dependency approved (done in planning, 2026-10-02)
Suggested model: opus high
Parallel: yes (with 2.1, 2.3, 2.4)

- Settings: `llm_base_url`, `llm_api_key` (`SecretStr`, empty means unset, like the master key) and timeouts, read from the existing `RAINDEER_LLM_*` variables. Add the `openai` dependency with the version pinned and recorded.
- `llm/aliases.py`: the `Alias` enum, the only place in code that holds `raindeer-*` names.
- `llm/client.py`: `LlmClient` over the async `openai` client, which takes an injected `httpx2` transport (ADR-0013 amendment 2026-10-03) and has the SDK's own retries off. Methods:
  - `chat`: messages, optional tools; returns text or tool calls;
  - `structured`: an output model; JSON-schema `response_format`, Pydantic validation, one retry carrying the validation errors;
  - `embed`: vectors plus the reported model;
  - `rerank`: LiteLLM's rerank route.

  Every method takes a `CallContext` (prompt name and version, optional correlation id), which 2.5 traces. Results carry alias, reported model, usage and latency.
- Errors (ADR-0013): `ModelUnavailableError`, retried with bounded backoff; `ModelRequestError`; `StructuredOutputError`. No prompt or response text in messages, reprs or logs.
- Unit tests on `httpx2.MockTransport` fakes. Rerank's fixture is written by hand from LiteLLM's documented response, which is not verified live (recorded in Notes). Add `raindeer.llm.*` to the mypy strict overrides.

Files: `backend/src/raindeer/llm/**`, `backend/src/raindeer/config.py`, `backend/pyproject.toml`, `backend/uv.lock`, `backend/tests/llm/**`

Done when:
- [x] Test: no `raindeer-` alias string in `backend/src` outside `llm/aliases.py`, and no model or provider name (a list kept in the test) anywhere in `backend/src` — `tests/llm/test_no_model_names.py` (it caught a provider name in a draft comment)
- [x] Structured output tests (`tests/llm/test_structured.py`):
  - valid first answer → one request;
  - invalid, then valid → two requests, the second carrying the validation errors;
  - invalid twice → `StructuredOutputError`, whose message and repr contain no model text
- [x] Connection errors, timeouts and 5xx raise `ModelUnavailableError` after the configured retries, and a 4xx raises `ModelRequestError` at once (tests) — `tests/llm/test_errors_and_retries.py`; 408 and 429 count as unavailable (Notes)
- [x] `chat` with tools returns typed tool calls, `embed` returns one vector per input in order, and `rerank` returns scores mapped back to the input indices (tests) — `tests/llm/test_chat_embed_rerank.py`
- [x] A test captures the client's log output while calls with a sentinel prompt succeed, fail and retry, and finds no sentinel — `tests/llm/test_no_text_in_logs.py` (the app's JSON logging at DEBUG)
- [x] `uv run mypy src` passes with `raindeer.llm.*` under the strict overrides; `just lint test` green — 2026-10-03: mypy "no issues found in 106 source files", `just lint test` exit 0, 1255 passed

Notes:
- Dependencies (2026-10-03): `openai>=3.24.0,<3.25` (3.24.0 locked) and `httpx2>=2.13.1,<3` (2.13.1 locked; imported directly by the client). `openai` 3.x is built on `httpx2`, not `httpx`: the owner chose 3.x with `httpx2` over staying on 2.54 with `httpx` (ADR-0013 amendment 2026-10-03; 2.3's contract updated). `httpx` stays a dev dependency.
- 408 and 429 count as `ModelUnavailableError` and are retried, like connection errors, timeouts and 5xx (owner, 2026-10-03). Reading of ADR-0013: 408 is a timeout; 429 is a temporary limit, mostly from hosted providers. Every other 4xx is a `ModelRequestError` at once.
- The client needs `RAINDEER_LLM_BASE_URL` (without `/v1`; the client appends it) and `RAINDEER_LLM_API_KEY`: `LlmClient.from_settings` raises `LlmConfigMissingError` without them. `openai` 3 refuses an empty key ("Missing credentials"), so replay runs (2.3, 2.7) pass a dummy key; 2.3's cassettes never store it. New settings with defaults: `llm_connect_timeout_seconds` 5, `llm_timeout_seconds` 120, `llm_max_retries` 2, `llm_retry_backoff_seconds` 1 (doubling).
- Rerank calls `/v1/rerank` through the SDK's generic `post`. Its fixture (`backend/tests/llm/fixtures/rerank_response.json`) is hand-written from LiteLLM's documented response and not verified live; that LiteLLM serves the route under `/v1` and whether it reports a model are unverified too (phase 5). `RerankResult.model` and `usage` are `None` unless the gateway reports them. Closed in task 5.5 (2026-10-27): live through the gateway, `/v1/rerank` answers with `results[].index` and `relevance_score` and no model, so `model` stays `None`; the fixture now has the recorded shape.
- Structured output sends `response_format` `json_schema` without `strict`, so the smoke suite sees what each model does. The retry sends the invalid answer back with a fixed correction message (a constant in `client.py`, not a versioned prompt) listing Pydantic's errors without input values. `StructuredOutputError` holds the output model's name, the answer count and the error types only.
- Errors are raised outside the SDK's exception handlers, so neither `__cause__` nor `__context__` carries the SDK's exception, whose message quotes the response body. Results and messages leave text fields out of their reprs.
- `openai` 3 logs no request or response bodies (its debug lines name the method only), so `log.py` needed no change. The log test runs the app's JSON logging at DEBUG and checks that the client, the SDK and `httpx2` all logged.
- Embeddings are requested with `encoding_format: "float"`; the SDK otherwise asks for base64.
- Latency is wall-clock time for the whole call, including retries and backoff; `attempts` counts HTTP requests (2.5 traces each one).
- Review (reviewer subagent, 2026-10-03): nothing blocking. Fixed: a malformed 200 answer (HTML or other non-JSON, invalid JSON, a choice without a message) escaped as a raw `AttributeError` or `JSONDecodeError`, whose `.doc` holds the body. `_send` now checks the result type and raises `ModelRequestError` outside the handler. Embed and rerank also reject duplicate indices, a missing embedding `usage` gives `usage=None`, and `llm_max_retries` must be >= 0.
- Follow-ups from the review, not done here:
  - 2.5: `ModelRequestError` doesn't carry `attempts`, so a 503 then a 400 loses the retry count that tracing needs.
  - Later, when hosted providers come: the backoff doubles with no cap and ignores a 429's `Retry-After`. Harmless at the defaults (2 retries: 1 s, then 2 s).
  - `httpcore2` logs full response headers at DEBUG on live calls; `MockTransport` bypasses it, so the log test doesn't cover it. They are headers, not bodies, so no rule 6 breach. Consider capping the `httpcore2` logger at INFO in `log.py` (2.5 or 2.8).
  - The structured-output correction message: owner accepted the wording and keeping it a constant in `client.py`, outside the prompt registry (2026-10-03, during 2.4). 2.5 adds a `_CORRECTION_VERSION` next to it and records it on the retry generation.

## 2.3 Record-and-replay transport
Status: done (2026-10-03)
Depends on: phase 1 done; owner: ADR-0013 accepted
Suggested model: sonnet high
Parallel: yes (with 2.1, 2.2, 2.4)

- `llm/replay.py`: an `httpx2` async transport (ADR-0013 amendment 2026-10-03) with the modes `live`, `record` and `replay` (ADR-0013). Requests match on method, path and canonical JSON body, ignoring headers. Cassettes are JSON files of request hash, request body (or only its hash above a size limit) and response. They never store `Authorization` or other auth headers.
- `CassetteMissError` names the cassette and the request hash, and gives the re-record command.
- A settings value or a factory picks the mode. Default `live`, so a forgotten setting can't fake answers in the running app.
- `tests/conftest.py`: every test gets replay mode, and any request not answered from a cassette fails the test, so no test reaches the network.
- Contract with 2.2: the client accepts any `httpx2.AsyncBaseTransport` (`openai` 3.x is built on `httpx2`; ADR-0013 amendment 2026-10-03). 2.3 doesn't import the client; its tests drive the transport with plain `httpx2`. A transport passed to the client explicitly (2.2's tests) is left alone by the replay fixture.

Files: `backend/src/raindeer/llm/replay.py`, `backend/src/raindeer/config.py`, `backend/tests/conftest.py`, `backend/tests/llm/test_replay.py`

Done when:
- [x] Record against an in-process fake server, then replay with the server stopped, gives identical responses (test) — `test_record_then_replay_with_the_server_stopped_gives_identical_responses` (a 503-then-200 sequence included)
- [x] A changed body raises `CassetteMissError` naming the cassette. Changed headers (user agent, retry count) still match (tests) — key order in the JSON body doesn't matter either
- [x] A recorded cassette contains no `Authorization` header and no API key value (test with a sentinel key) — the sentinel is also sent as `x-api-key` and echoed in a response header
- [x] Under pytest, a request without a cassette fails the test, even when a server would answer it (test) — a real loopback server, sync and async `httpx2` clients, no request reaches it; replay mode never asks its inner transport
- [x] Cassette files are deterministic: recording the same calls twice gives byte-identical files (test) — also in reverse call order
- [x] `just lint test` green — 2026-10-03: exit 0, 1274 passed, mypy "no issues found in 107 source files"

Notes:
- API: `ReplayTransport(mode, cassette, *, inner=None, rerecord_hint=...)` and `transport_from_settings(settings, cassette)` in `llm/replay.py`; mode from `RAINDEER_LLM_REPLAY_MODE` (`live`, `record`, `replay`; default `live`). The client is unchanged: 2.7's runner builds its transport with `transport_from_settings` and passes it to `LlmClient`, with its own `rerecord_hint` (e.g. the `just smoke-models --record` command).
- `CassetteMissError` subclasses `Exception` only. `openai` 3 wraps only `httpx2.RequestError`, `ssl.SSLError` and `anyio.EndOfStream` into `APIConnectionError` (`openai/_httpx2.py`), and the client catches `ValueError`; either base would hide the cassette name behind `ModelUnavailableError` or `ModelRequestError`. The reviewer confirmed a miss passes through `LlmClient.embed` unchanged, without retries. An unreadable cassette (invalid JSON, merge markers, unknown format, an entry without responses) is a miss with reason "unreadable cassette" for the same reason (review finding, fixed).
- Cassette format 1: `{"format": 1, "interactions": [...]}`, sorted by request hash; each has `hash`, `method`, `path`, `body` (or `body_sha256` above 64 KiB of canonical JSON, or for a non-JSON body) and `responses` (status, `content_type`, `json` or `text`). No headers are stored apart from the response content type. Hash: SHA-256 of method, path and canonical JSON body (sorted keys, compact). The host and query string aren't matched (the client's routes have none).
- A request recorded more than once (retries) replays its answers in order, then repeats the last one. Record mode starts an empty cassette, rewrites it whole after each answer (temp file and rename) and answers from the stored form, so a recording run sees what a replay will. One transport records one cassette at a time.
- `tests/conftest.py`: an autouse fixture sets replay mode, clears the `get_settings` cache and patches `httpx2.HTTPTransport` and `httpx2.AsyncHTTPTransport` to `pytest.fail` (a `BaseException`, so neither the SDK nor the client can swallow it). Explicit transports (`MockTransport`, a replay transport) aren't patched, so 2.2's tests run unchanged.
- Embedding vectors take one line per float in a cassette (`indent=2`). Readable and diffable, but large for 1024-dim vectors; revisit in 2.7 if the files get unwieldy.

## 2.4 Prompt registry
Status: done (2026-10-03)
Depends on: phase 1 done; owner: ADR-0014 accepted
Suggested model: sonnet medium
Parallel: yes (with 2.1–2.3)

- Prompt file format (ADR-0014): one file per name and version, holding the alias, the system text and a user template with named placeholders, rendered without a template engine. The loader takes a root directory, so smoke and test prompts reuse it.
- `prompts/` loader: `load(name, version)` returns a `Prompt` with name, version, alias and `render(**values)`. Missing or unknown placeholders raise.
- `prompts/versions.lock` with name, version and SHA-256 per file. `just prompts-lock` adds new versions and never rewrites a recorded hash. A test fails when a recorded file changes, or a file isn't locked.
- No product prompts yet; tests use their own prompt directory. Add `raindeer.prompts.*` to the mypy strict overrides.

Files: `backend/src/raindeer/prompts/**`, `backend/tests/prompts/**`, `justfile`, `backend/pyproject.toml` (mypy overrides)

Done when:
- [x] Tests: load and render; missing placeholder; unknown placeholder; unknown name or version; values containing braces render literally — `tests/prompts/test_prompts_registry.py`
- [x] Lock test fails for a changed file, an unlocked file and a locked file that's gone; `just prompts-lock` adds a new version and refuses to rewrite a changed one (tests) — `tests/prompts/test_prompts_lock.py`; also checked by hand with a throwaway prompt in the real directory (locked, then changed: exit 1, nothing written; removed afterwards)
- [x] The prompt's alias is an `Alias` value (2.2's enum, or a string checked against it if 2.2 isn't merged yet; reconciled in 2.5) — 2.2 was merged, so the loader maps the file's role to `Alias` directly; nothing to reconcile in 2.5
- [x] `uv run mypy src` passes with `raindeer.prompts.*` strict; `just lint test` green — 2026-10-03, after the review fixes: exit 0, mypy "no issues found in 109 source files", 1340 passed

Notes:
- API (`prompts/registry.py`): `load(name, version, *, root=PROMPTS_DIR) -> Prompt`; `Prompt` has `name`, `version`, `alias`, `placeholders`, `render(**values: str) -> [system Message, user Message]` and `context(correlation_id=None) -> CallContext`. Errors: `PromptNotFoundError`, `PromptFormatError`, `PromptRenderError` (names placeholders, never values), all under `PromptError`. The text fields are left out of the repr.
- File format: `<root>/<name>/<version>.yaml` with `role`, `system` and `user`, and no other keys. Name `[a-z][a-z0-9_]*` and version `v1`, `v2`, … (owner, 2026-10-03) come from the path and are checked before it is built. `{snake_case}` is a placeholder; `{{` and `}}` are literal braces; any other brace is a format error at load time. The system text takes no placeholders. Values must be strings, so callers format numbers themselves (engines compute, AGENTS rule 1). Rendering is one regex pass, so braces inside a value stay as they are.
- The file names the role (`role: extract`), not the alias string (owner, 2026-10-03). `tests/llm/test_no_model_names.py` scans every file under `backend/src` for `raindeer-*` strings, so a product prompt naming the alias would fail it; alias strings stay in `llm/aliases.py`. The role is the lower-case `Alias` member name; ADR-0014's "holds the alias" is read as met by the role.
- Lock (`prompts/lock.py`, `versions.lock`): sorted `<name> <version> <sha256>` lines with a header. The hash is over the file bytes with CRLF normalised to LF, so a Windows checkout with `autocrlf` still matches. `check_lock` reports changed, unlocked and gone versions, YAML files not at `<name>/<version>.yaml`, and files that don't load. `update_lock` (`just prompts-lock`) writes nothing while any problem other than "not in the lock file" stands, never drops or rewrites a recorded line, and doesn't touch the file when nothing is new. A file that doesn't load can't be locked.
- `versions.lock` holds only its header: there are no product prompts yet. `tests/prompts/test_prompts_lock.py::test_product_prompts_are_locked` guards the real directory.
- Not done (owner, 2026-10-03): `load` doesn't check the hash against the lock at runtime; the test is the guard. Whether `uv_build` packages the YAML files into a wheel is unverified; the API runs from the source tree for now.
- Owner review of the 2.2 correction message, settled during this session: wording accepted; it stays a constant in `client.py`, not a registry prompt (the registry imports `Alias` and `Message` from `llm`, so the client loading a prompt would point `llm` and `prompts` at each other). 2.5 adds a version tag for it (2.5 bullets).
- Review (reviewer subagent, 2026-10-03): nothing blocking. Fixed, with tests: a file that isn't UTF-8 or a directory named `v1.yaml` crashed `load` and `check_lock` with a raw traceback (now `PromptFormatError` or `PromptNotFoundError`; `check_lock` skips directories); a placeholder named `self` couldn't be rendered (`render(self, /, **values)`); load errors quoted the file's text (YAML errors now give the line and problem, Pydantic errors leave out input values); a duplicate YAML key silently kept the last value (a `SafeLoader` subclass rejects it); the lock is written through a temp file and rename. Left as is: `update_lock` rewrites the file from its header, so a hand-written comment is lost when a version is added (the header says the file is written by `just prompts-lock`).

## 2.5 Model call tracing
Status: done (2026-10-03)
Depends on: 2.2, 2.4; owner: ADR-0014 accepted, `langfuse` dependency approved (done in planning, 2026-10-02)
Suggested model: opus high
Parallel: yes (with 2.7, the smoke suite)

- Add the `langfuse` dependency (>= 4.7, pinned and recorded). The `llm` client creates one observation per call: alias, reported model, prompt name and version, usage, latency, retry count, outcome and correlation id. A structured-output retry is a second generation under the same parent.
- `RAINDEER_LLM_TRACE_CONTENT` (default off) adds input and output. The app refuses to start with it on when `LANGFUSE_HOST` isn't local; define "local" (loopback or the compose service name) and test it. With empty keys, nothing is sent or printed.
- Check that only the client's spans are exported: no stray OpenTelemetry instrumentation of `httpx`, `httpx2` or the database, and nothing printed to stdout.
- `infra/litellm/config.dev.yaml`: `turn_off_message_logging` for LiteLLM's callback. Also check whether LiteLLM stores prompts anywhere else (spend logs) and record it.
- Tests use an in-memory exporter. The live check runs against `just up-full`; replayed calls are enough, so no models are needed.
- The structured-output correction text stays a constant in `client.py` (owner, 2026-10-03). Add `_CORRECTION_VERSION = "c1"` next to it and record it on the retry generation, so a trace shows which correction text a retry used.

Files: `backend/src/raindeer/llm/tracing.py`, `backend/src/raindeer/llm/client.py`, `backend/src/raindeer/config.py`, `backend/pyproject.toml`, `backend/uv.lock`, `infra/litellm/config.dev.yaml`, `infra/compose/.env.example`, `backend/tests/llm/**`

Done when:
- [x] Tests with an in-memory exporter (`tests/llm/test_tracing.py`):
  - each client method creates one observation with alias, prompt name, prompt version and outcome;
  - a structured retry gives two generations under one parent;
  - a failed call is recorded with its error class and no text
- [x] With content off, no sentinel prompt or response text appears in any exported span (test). With content on, it does — `test_content_off_keeps_text_out_of_every_span`, `test_content_on_records_input_and_output`
- [x] Settings refuse content tracing with a non-local Langfuse host (test). Empty keys: no export and nothing on stdout (test) — `tests/llm/test_tracing_settings.py`
- [x] Live, against the local Langfuse: one replayed call per method is readable through `/api/public/v2/observations` with alias and prompt version and without content — `infra/langfuse/trace_check.py`, passed 2026-10-03 (6 observations: chat, structured parent with two answers, the second with `c1`, embed, rerank). LiteLLM's trace of a live call has no message text: checked 2026-10-03 with one synthetic call (Notes), owner looked in both UIs
- [x] `just lint test` green — 2026-10-03: exit 0, mypy "no issues found in 110 source files", 1390 passed

Notes:
- Dependencies (2026-10-03): `langfuse>=4.16.0,<4.17` (4.16.0 locked) and `opentelemetry-sdk>=1.45.0,<1.46` (1.45.0 locked; imported directly for the tracer provider and the tests' in-memory exporter; owner, 2026-10-03). They also bring the OTLP HTTP exporter (on urllib3) and `httpx` as runtime dependencies (`httpx` was dev-only).
- API (`llm/tracing.py`): `ModelTracer.from_settings(settings)`, `ModelTracer.create(host=, public_key=, secret_key=, content=, span_exporter=None)`, `ModelTracer.disabled()`; `observe(name, kind, alias, ctx, *, parent=, input=, metadata=)` is a context manager that records any exception escaping it, then re-raises. `LlmClient(..., tracer=None)` means tracing off; `LlmClient.from_settings` builds the tracer from settings. The client doesn't flush or shut the tracer down: the SDK's atexit hook does, and scripts call `tracer.shutdown()` (review note; revisit when the worker builds a client).
- Observations: `llm.chat` (generation), `llm.embed` (embedding), `llm.rerank` (span), `llm.structured` (span) with one `llm.structured.answer` generation per answer; the retry's carries `correction_version` `c1`. Metadata: `alias`, `prompt_name`, `prompt_version` (also the observation's `version`), `correlation_id`, `outcome`, `attempts` and `retries` (= attempts − 1), `reported_model` (spans drop `model`, so rerank needs it), plus `tools`, `output_model`, `answers`, `repaired`, `input_count`, `document_count`, `error_types`. Usage as `input`/`output` tokens. Outcomes: `ok`, `invalid_output` (level WARNING on an answer, ERROR on the parent), `unavailable`, `request_error`, `error` (any other exception). ADR-0014 lists ok, invalid output and unavailable; `request_error` and `error` are added (owner accepted, 2026-10-03).
- No text with content off: text reaches a span only through `input`/`output`, both dropped unless content is on. Status messages hold the error class plus its fixed `reason` (`status 400`, `ConnectError`, Pydantic error codes), never `str(error)`; an unexpected exception is recorded by class name only. Exceptions aren't recorded as OTel events.
- `ModelRequestError` now carries `attempts` (2.2 follow-up), so a 503 then a 400 records 2. A failed structured parent records the total attempts only when both answers were invalid; when a request fails mid-way, the counts are on the answer generations.
- Settings: `RAINDEER_LLM_TRACE_CONTENT` (default false); `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` read without the `RAINDEER_` prefix (shared with LiteLLM). Refused at startup: one key without the other; keys without a host (owner, 2026-10-03: the SDK's fallback is Langfuse Cloud); a host that isn't an http(s) URL with a host name (review: `/` became empty and slipped through); content on with a non-local host. "Local" (`is_local_langfuse_host`): `localhost`, a loopback IP (127.0.0.0/8, `::1`) or the compose service `langfuse-web`; `0.0.0.0`, LAN addresses, `localhost.example.com` and `127.0.0.1.nip.io` are not. The owner's `.env` passes (checked as booleans only).
- SDK facts (langfuse 4.16.0 source): it sets the global OpenTelemetry tracer provider unless given one, and its default filter also exports any span with `gen_ai.*` attributes. The tracer passes its own `TracerProvider` and `should_export_span=is_langfuse_span`; tests show the global provider untouched and a foreign `gen_ai` span not exported, and no `opentelemetry-instrumentation-*` package is installed. `LANGFUSE_BASE_URL` overrides `LANGFUSE_HOST` unless `base_url` is passed, so the host is always passed. One resource manager per public key per process (first exporter wins): test tracers use unique keys. `LANGFUSE_DEBUG=true` sets the `langfuse` logger to DEBUG in `Langfuse.__init__`, which logs whole spans; the tracer puts it back to WARNING (test with content on).
- `log.py`: `httpcore2` capped at INFO (2.2 follow-up) and `langfuse` at WARNING, its own default.
- `tests/conftest.py`: `just test` loads `infra/compose/.env`, which holds the real Langfuse keys, so the autouse fixture removes every `LANGFUSE_*` variable and `RAINDEER_LLM_TRACE_CONTENT`.
- LiteLLM (v1.103.0 source, checked in the image): `litellm_settings.turn_off_message_logging: true` forces the `langfuse_otel` callback (a subclass of its OpenTelemetry logger) to capture mode "no content"; a request's `turn_off_message_logging: false` is stripped unless the key's or team's metadata has `allow_client_message_redaction_opt_out`. Spend logs hold request and response bodies only with `general_settings.store_prompts_in_spend_logs` or the env variable `STORE_PROMPTS_IN_SPEND_LOGS`; false is the default and is now stated in `config.dev.yaml`. The general settings can also come from LiteLLM's database (admin UI); not checked. LiteLLM restarted with the new config: healthy, merged config shows the setting next to the callback.
- LiteLLM live check (2026-10-03, owner present): one synthetic `chat` to `raindeer-small` through `LlmClient.from_settings`, content tracing off, with a random marker in the prompt that the model repeated in its answer. Marker found in: none of the LiteLLM container's log lines (276 in the last 10 min); not in its spend log row (`messages`, `response`, `proxy_server_request` all `{}`; the LiteLLM UI shows "Request/Response Data Not Available"); not in LiteLLM's Langfuse generation `litellm_request` (input and output `redacted-by-litellm`, owner checked in the Langfuse UI); in the app's `llm.chat` only as `correlation_id`, which the check had set to the marker. Metadata seen there: `default_user_id` is LiteLLM's built-in name for the proxy admin (`_types.py`), and `user_api_key: "litellm_proxy_master_key"` is a fixed label (`LITELLM_PROXY_MASTER_KEY_ALIAS` in `constants.py`), not the key.
- The correlation id is always traced, content on or off: callers must pass ids only, never personal text.
- LiteLLM reports the alias as the model (`raindeer-small`), so the app's traces carry the alias twice and not the Ollama tag. The tag is in LiteLLM's spend log (`ollama_chat/qwen3.5:4b`) and its UI. For 2.7: the smoke report can't take the model from the response.
- Live check: `cd backend && uv run --env-file ../infra/compose/.env python ../infra/langfuse/trace_check.py` (needs `just up-full`; content off; local host only). It uses a `MockTransport` fake gateway rather than a cassette, so it needs neither models nor 2.7's fixtures. Not under mypy: the `raindeer` package has no `py.typed`, so `mypy --strict` can't follow its imports; Ruff covers it.
- Review (reviewer subagent, 2026-10-03): nothing blocking. Fixed, with tests: rerank traces lacked the reported model (`reported_model`); the global-provider test couldn't fail (now checked by mutation); `LANGFUSE_HOST=/` passed validation; the failed structured parent lacked total attempts; `is_local_langfuse_host` raised on an unclosed IPv6 bracket; the conftest now clears all `LANGFUSE_*` variables; stdout checked with tracing on.

## 2.6 Image input and OCR in the client
Status: done (2026-10-04)
Depends on: 2.2, 2.5
Suggested model: opus high
Parallel: no (2.7 builds on it)

- Added 2026-10-04 (owner): planning the smoke suite showed that `Message` takes text only and the client has no OCR call, so the vision and OCR checks would have bypassed the client, untraced, and phase 3 would have replaced their requests. The `OcrProvider` interface stays in phase 3 and wraps `LlmClient.ocr` for the hosted provider (ADR-0013 amendment 2026-10-04).
- Image input: a user message can carry image parts (PNG or JPEG bytes), sent as `image_url` data URIs next to the text, the shape verified live in 2.1. `chat` and `structured` accept them. A text-only message is sent exactly as before.
- `LlmClient.ocr(alias, document, ctx)`: one page image or PDF to LiteLLM's `/v1/ocr` as an `image_url` or `document_url` data URI (shapes verified in 2.1). Returns an `OcrResult`: the page texts (Markdown) in page order and the pages processed, plus the alias, reported model, usage, latency and attempts every result carries. Same retries and errors as the other methods.
- Tracing: one `llm.ocr` observation per call with outcome, attempts and page count. Image and document bytes are never traced, with content tracing on or off; the trace input records count, media type and byte size instead. With content on, the OCR text is traced like chat output.
- Unit tests on `httpx2.MockTransport` fakes, written first, as in 2.2.

Files: `backend/src/raindeer/llm/types.py`, `backend/src/raindeer/llm/client.py`, `backend/src/raindeer/llm/tracing.py`, `backend/tests/llm/**`

Done when:
- [x] `chat` and `structured` with an image part send the text and one `image_url` data URI part with the right media type; a text-only request body is unchanged (tests) — `tests/llm/test_images.py`
- [x] `ocr` returns the page texts in order and the pages processed. Connection errors, timeouts and 5xx raise `ModelUnavailableError` after the retries, a 4xx raises `ModelRequestError` at once, and a malformed 200 answer raises `ModelRequestError` without its body (tests) — `tests/llm/test_ocr.py`
- [x] An image `chat` and an `ocr` call each create one observation. No image bytes or base64 appear in any exported span, with content on or off; the OCR text appears only with content on (tests) — `tests/llm/test_tracing.py`, including image `structured` (parent and answer)
- [x] The log test covers an image `chat` and `ocr` with a sentinel and finds none — `test_no_image_document_or_ocr_text_in_logs`
- [x] `uv run mypy src` passes; `just lint test` green — 2026-10-04: exit 0, mypy "no issues found in 110 source files", 1416 passed

Notes:
- API: `ImagePart(media_type, data)` (`image/png`, `image/jpeg`) and `PdfDocument(data)` in `llm/types.py`; `Message(..., images=(ImagePart, ...))`, allowed on user messages only (`ValueError` otherwise, as the chat format takes images there only). `LlmClient.ocr(alias, document, ctx) -> OcrResult` with `pages: tuple[OcrPage(index, markdown), ...]` in page order and `pages_processed`; `usage` is `None` (OCR reports pages, not tokens). Bytes and page text are left out of the reprs.
- Request shapes, checked in LiteLLM v1.103.0's source in the pinned image: an image message sends `content` as `[text part, image_url part per image]`, the order verified live in 2.1; a text-only message still sends `content` as a string (test pins the body). OCR posts `{"model", "document", "include_image_base64": false}` to `/v1/ocr`; the document is `{"type": "image_url", "image_url": "data:image/…;base64,…"}` or `{"type": "document_url", "document_url": "data:application/pdf;base64,…"}`, the same shape LiteLLM builds itself from a file upload (`ocr/main.py`). `include_image_base64` is optional and LiteLLM sets no default; sent as false so a page's embedded images never come back in the answer or into cassettes. The answer is parsed with the fields of LiteLLM's `OCRResponse` (`pages[].index`, `pages[].markdown`, `model`, `usage_info.pages_processed`); a non-JSON answer, no `pages`, a page without `markdown` or a duplicate index is a `ModelRequestError` ("unexpected OCR response"). The fixture `tests/llm/fixtures/ocr_response.json` is hand-written from that type and 2.1's live keys.
- Tracing: `llm.ocr` is a generation (so Langfuse keeps `model`) with `media_type`, `document_bytes`, `page_count` and `pages_processed`; with content on, input is `{"document": {"media_type", "bytes"}}` and output the page texts. An image chat records `image_count`; with content on, each image appears in the traced input as `{"media_type", "bytes"}`. `tracing.py` needed no change.
- Found (Langfuse 4.16 source, `_task_manager/media_manager.py`): the SDK replaces any base64 data URI in an observation's input or output with a `@@@langfuseMedia:…@@@` reference and uploads the bytes through Langfuse's media API. Keeping bytes out of traces is therefore also what keeps them from being uploaded; the tracing tests check for the reference too. A hand mutation that put the data URI into the traced input first hung the test run: 2.5's fixture refused Langfuse requests with `pytest.fail`, a `BaseException` that kills the SDK's upload thread without marking its job done, so `flush` and `shutdown` waited forever. The fixture now answers such a request with a 403 (the SDK gives up at once) and fails the test in its teardown, naming the request.
- Mutations, each run by hand and reverted, each failed a test: data URI in the traced chat input, data URI in the traced OCR input, `include_image_base64` dropped, duplicate page check dropped.
- 2.7 gets an informational OCR check on the test page as a PDF (owner, 2026-10-04): the PDF data URI path is covered by fakes only.
- `image_count` is recorded on the `llm.structured` parent, not on its answer generations; with content on, each answer's traced input describes the images like the parent's.
- Review (reviewer subagent, 2026-10-04): nothing blocking. Fixed, with tests: an answer with an empty page list passed as an `OcrResult` without pages (a blank page still comes back as a page, so it is now a `ModelRequestError`); image `structured` had no content-on tracing test (added to the every-method run, which now checks parent and answer inputs describe the images). Not verified live: whether LiteLLM passes `include_image_base64` on to the provider; only `pages[].markdown` is read either way, and 2.8 checks the recorded cassettes for `image_base64`.

## 2.7 Smoke suite and replay tests
Status: done (2026-10-05)
Depends on: 2.2, 2.3, 2.4, 2.6
Suggested model: sonnet high
Parallel: no

- Cases per alias, from the plan's "Needs" column. Each case is marked required for its alias's role or informational:
  - chat aliases: JSON-schema adherence (synthetic Kela-style text → small nested schema, first try and after the retry), tool calling (one typed tool, exactly one valid call), a Finnish sample (answer in Finnish by a stopword check; output kept for owner rating), long context (a needle in synthetic filler at about 75% of the alias's context);
  - `raindeer-vision`: reads a code printed on the test page, through `chat` with an image part (2.6);
  - `raindeer-embed`: dimension equals the configured one; same input twice gives the same vector; a Finnish paraphrase scores closer than an unrelated sentence;
  - `raindeer-ocr`: the test page's text comes back with its code, through `LlmClient.ocr` (2.6); informational: the same page as a PDF (`PdfDocument`, made with the `cupsfilter` step in `evals/fixtures/smoke/README.md`), because 2.6 covers the PDF path with fakes only;
  - `raindeer-rerank`: skipped as "not mapped" until phase 5.
- Suite config (expected context, embedding dimension, mapped or not per alias) and the smoke prompts live under `evals/smoke/`, loaded with 2.4's loader. Inputs are synthetic and marked TEST.
- `just smoke-models [--record] [--alias <name>]` runs live against `RAINDEER_LLM_BASE_URL`. The report goes to `evals/reports/smoke-models-<date>.{md,json}`: alias × check, pass/fail/skip with reason, latency, retry count, error class kept separate from wrong answers, and the Finnish outputs for owner rating. The JSON report never holds secrets.
- Pytest replays every case from cassettes under `evals/fixtures/llm/smoke/`. Until 2.8 records real ones, the replay tests run on cassettes written by hand from the fakes. Mark them clearly; 2.8 replaces them.
- `just lint` covers the runner wherever it lives (`evals/runners/` per the plan's layout, or a backend module); the choice goes in Notes.

Files: `evals/smoke/**`, `evals/runners/**` (or `backend/src/raindeer/llm/smoke/`), `evals/fixtures/llm/smoke/**`, `evals/fixtures/smoke/*` (code line), `backend/tests/llm/test_smoke_*.py`, `justfile`, `README.md` (how to run and re-record)

Done when:
- [x] Every alias has its cases. Required and informational checks are listed per alias in the suite config and the report — `evals/smoke/suite.yaml`; `test_every_alias_has_the_owners_required_and_informational_checks` pins the owner's table; the report has a Level column and a per-level summary
- [x] `just smoke-models` replaces the placeholder recipe. Against an unreachable gateway it reports every case as an error (unavailable), not a failure, and exits non-zero — run 2026-10-05 against `http://127.0.0.1:9` without `.env`: 30 × `error (ModelUnavailableError)`, rerank skipped, exit 1, about 91 s; also `test_an_unreachable_gateway_makes_every_case_an_error_and_the_run_fail`
- [x] With the gateway stopped, `just test` passes every smoke case from cassettes. Deleting one cassette makes its case fail with the re-record hint (checked once, reverted) — the conftest refuses every real transport, so no smoke test can reach the gateway either way (LiteLLM was running; nothing was sent). Checked 2026-10-05: with `explain/finnish.json` deleted, `explain-finnish` failed with `CassetteMissError: …/explain/finnish.json: cassette file not found … To re-record: just smoke-models --record --alias explain`; restored. Each case must reproduce its recorded outcome (Notes)
- [x] The report renders pass, fail, skip and error rows from a fixture run (test on the report builder) — `tests/llm/test_smoke_report.py`
- [x] `just lint test` green — 2026-10-05: exit 0, mypy "no issues found in 117 source files", 1517 passed

Notes:
- Planning decisions (owner, 2026-10-04, while planning this task as 2.6):
  - The test page gets a code line, `Tarkistuskoodi: TEST-…` with a code a model can't guess from context, and is rendered again with the steps in `evals/fixtures/smoke/README.md`. No recorded fixture contains the image yet.
  - Required and informational checks per alias:

    | Alias | Required | Informational |
    | --- | --- | --- |
    | extract | JSON schema, long context | tool calling, Finnish |
    | vision | reads the code on the test page | the four chat checks |
    | explain | Finnish, tool calling | JSON schema, long context |
    | draft | Finnish | JSON schema, tool calling, long context |
    | verify | JSON schema (it returns a verdict) | the rest; "a different family" isn't a smoke check |
    | small | JSON schema (routing, classification) | the rest; latency shown |
    | embed | dimension, same vector twice, paraphrase closer | — |
    | ocr | text and code (page image) | the same page as a PDF (added 2026-10-04 in 2.6) |
    | rerank | skipped as "not mapped" until phase 5 | — |
- Runner location: `backend/src/raindeer/llm/smoke/` (`suite`, `checks`, `runner`, `report`, `cli`; `python -m raindeer.llm.smoke`), not `evals/runners/`. `lint-backend` covers it with Ruff and mypy strict (`raindeer.llm.*`); from `evals/` mypy couldn't follow the `raindeer` imports (no `py.typed`, 2.5 Notes). Config, prompts and fixtures stay under `evals/`. Phase 3's `just eval` runners face the same choice.
- Suite (`evals/smoke/suite.yaml`): roles, not alias strings, as in the prompt files. `context` per chat alias must equal `num_ctx` in `infra/litellm/config.dev.yaml` (test). The test page's code is read from `test-page.txt` (`TEST-Z8JF-JZ33`); the long-context needle (`TEST-NH6M-R4UC`) and the embedding sentences are in the suite. The smoke prompts (`evals/smoke/prompts/smoke_*/v1.yaml`) load with 2.4's loader; their `role` is nominal, as the runner passes the alias per call (owner, 2026-10-05). No `versions.lock` for them: a changed prompt changes its request bodies, so its cassettes miss until re-recorded (owner, 2026-10-05).
- Checks (`checks.py`), each a pass or fail on the answer; model call errors become error rows with their class:
  - `json_schema`: `structured` into a small nested model (decision, amount, period, household size, appeal days); pass on the first answer or after the retry (the reason says which); still invalid after the retry is a fail, not an error.
  - `tool_call`: exactly one call to `record_appeal_facts` with arguments valid for its model.
  - `finnish`: at least 3 Finnish stopwords and at least twice as many as English ones (`on` counts as neither); the answer is kept in the report for rating either way. One Finnish explanation prompt for every chat alias, draft included.
  - `long_context`: deterministic numbered Finnish filler sized to `fill` 0.75 × context × `chars_per_token`, the needle at 10% of it, the question after it. `chars_per_token` is 2.5, a cautious estimate (review: Finnish compounds and numbers likely take more tokens than 1 per 3 chars; too high overflows the context and cuts off the needle). The reason shows the prompt tokens the gateway counted against the context and adds "likely overflowed" at 95% or more, so 2.8 can correct the estimate. Inference, not verified: the server cuts an over-long prompt at its start, which is why the needle sits early.
  - `vision_code`: `chat` with the PNG as an image part; `ocr_image` and `ocr_pdf`: the code plus at least 90% of the page's distinct words. Codes match ignoring case, whitespace and the kind of dash.
  - Embeddings: dimension 1024; the same input twice differs by at most 1e-6 per value; cosine to the paraphrase above cosine to the unrelated sentence.
- Pydantic puts a model's docstring into its JSON schema, which the model sees; the schema and tool models carry comments instead.
- Runner: a fresh client and cassette per case (`<role>/<check>.json`), cases in sequence (GPU, 2.1 Notes). `CassetteMissError` isn't an `LlmError`, so it propagates and fails a test with its hint rather than becoming a row. Attempts are the HTTP requests; retries are the requests beyond those the case meant to send (a repaired structured answer means two). Known gap (review nit, left): when a structured correction request itself fails, the first answer's attempt isn't counted. Exit code 1 when a required check failed or errored; informational ones don't count; 2 for bad usage or a missing `RAINDEER_LLM_BASE_URL`/`RAINDEER_LLM_API_KEY`.
- Report: `evals/reports/smoke-models-<Helsinki date>[-<roles>].{md,json}`; a second run the same day replaces it. The JSON has the gateway's host and port only (`gateway_label` drops credentials, path and query), no key; answers only for the Finnish check and for failed checks (cut to 500 chars). `LlmClient.from_settings` gained an optional `tracer`, so the CLI shares one tracer across the per-case clients and shuts it down at the end.
- Recorded outcomes (owner, 2026-10-05, from the review): record mode also writes `evals/fixtures/llm/smoke/outcomes.json` (role/check → pass, fail or error; `--alias` merges). The replay test asserts each case reproduces its recorded outcome, and the CLI test derives the expected exit code from it, so 2.8's real recordings, informational fails included, replay green without editing tests. Checked by hand: flipping one entry to `fail` failed that case and the CLI test.
- Placeholder cassettes: written through the real runner in record mode from a fake gateway (`backend/tests/llm/smoke_fake_gateway.py`, run from `backend/` with `uv run python tests/llm/smoke_fake_gateway.py`) whose answers pass every check and name the model `TEST-placeholder-not-a-live-recording`. Recorded with an `sk-` key, which the key test looks for. 30 cassettes, 376 KB, mostly embedding vectors at one value per line; recording twice gives identical bytes. README in `evals/fixtures/llm/smoke/`.
- For 2.8: the OCR cassettes contain `include_image_base64` as the request's own `false`; the `image_base64` check must look at the recorded responses. Re-rendering the test page or the PDF changes their bytes and needs a re-record of `vision` and `ocr` (`evals/fixtures/smoke/README.md`). The fake's `prompt_tokens` is characters / 3, so the placeholders' long-context share (63%) says nothing about the real tokenizer.
- Test page: `Tarkistuskoodi: TEST-Z8JF-JZ33` added; PNG and PDF rendered again with the steps in the fixtures README (2026-10-05); the PDF is committed for `ocr_pdf`, and its metadata holds only creation time and the macOS version.
- Review (reviewer subagent, 2026-10-05): nothing blocking. Done: recorded outcomes instead of "every case passes" (owner decision above); the overflow note and `chars_per_token` 2.5; an `sk-` key for the placeholders; `CassetteMissError` imported in the replay test; README lines on the slow unreachable run and same-day overwrite. Left: the structured attempt count above.

## 2.8 Live smoke run, model choice and phase wrap-up
Status: done locally (2026-10-05); CI pending the owner's push
Depends on: 2.1, 2.5, 2.7; owner: present for the live run, `just up-full` running
Suggested model: sonnet medium

- Run `just smoke-models --record` on the owner's machine. Commit the report and the recorded cassettes, which replace 2.7's hand-written ones. Check the cassettes hold only the synthetic inputs and no keys, and that the OCR cassettes hold no `image_base64` (2.6 sends `include_image_base64: false`; whether LiteLLM passes it on is unverified).
- The owner rates the Finnish samples and picks a model per alias from the report. Rerank waits for phase 5; changed tags mean a re-run of the affected aliases. Record the choice in `config.dev.yaml`, `docs/local-environment.md` and the plan's "Decisions you make along the way".
- Read one live call's trace in the local Langfuse back through the API. Check that the app log, the LiteLLM log and LiteLLM's trace hold no prompt text with content tracing off.
- README: running the smoke suite, re-recording fixtures, turning content tracing on locally. Tick the phase criteria with evidence; update `STATUS.md`, the owner checklist and ADR-0012's open questions (OCR).

Files: `evals/reports/smoke-models-*`, `evals/fixtures/llm/smoke/**`, `infra/litellm/config.dev.yaml`, `docs/local-environment.md`, `docs/implementation-plan.md` (decision ticked), `docs/owner-checklist.md`, `README.md`, `STATUS.md`

Done when:
- [x] Live report committed; every alias and check is pass, fail, skip or error, with a reason — `evals/reports/smoke-models-2026-10-05.{md,json}`: 30 pass, rerank skipped ("not mapped until phase 5"), exit 0
- [ ] Recorded cassettes committed; `just test` and CI pass on them with no network — 30 live cassettes and `outcomes.json`; `just test` green locally (Notes). CI pending the owner's push; tick then
- [x] Model per alias recorded in the three places above, with the owner's Finnish ratings in Notes
- [x] Live trace check and log check recorded in Notes
- [ ] Every phase criterion ticked with evidence — all but the CI part of the last one, pending the owner's push

Notes:
- From 2.7 (2026-10-05): `--record` also rewrites `evals/fixtures/llm/smoke/outcomes.json`; commit it with the cassettes, as the replay test checks every case against it. Check `image_base64` in the OCR cassettes' recorded responses only (the request carries `include_image_base64: false`). The long-context reasons give the real prompt tokens: adjust `chars_per_token` in `evals/smoke/suite.yaml` if the share is far from 75% or "likely overflowed" appears, then re-record those cases.
- Live runs (2026-10-05, owner present, `just up-full`, Open WebUI left idle and no other Ollama loads). Run 1 (`--record`, 08:53 UTC): every chat and OCR check passed; the three embed cases errored with `ModelRequestError` (status 400). LiteLLM's log gave the cause: `UnsupportedParamsError: Setting {'encoding_format': 'float'} is not supported by ollama`. The client sends `encoding_format: "float"` on purpose (2.2: the openai SDK otherwise asks for base64); 2.1's live embed check hadn't sent it. In LiteLLM v1.103.0's source (in the image), the `ollama` embedding branch raises on any parameter left after `additional_drop_params` has filtered them. Fix in `config.dev.yaml` only: `additional_drop_params: ["encoding_format"]` on `raindeer-embed`, narrower than `drop_params: true`, which would drop any unsupported parameter silently. Checked live with `--alias embed` (no record), then run 2 (`--record`, all aliases, 08:57:43–08:58:48 UTC) on the final config: 30 pass, rerank skipped, exit 0, 65 s. The committed report and cassettes are run 2's.
- Long context: 68% of the context for every chat alias (22263 of 32768, 11143 of 16384, 5584 of 8192 prompt tokens), no overflow. That puts Finnish filler at about 2.76 characters per token; `chars_per_token` stays 2.5, the cautious side.
- Latency (run 2): chat checks 0.6–4.4 s; `json_schema` took 14.1 s on verify and 9.7 s on small, likely the model load (inference: it is each alias's first check, and those two models aren't the main one). Every check passed on its first answer, no retries.
- Cassettes: 30 files, 660 KB, `outcomes.json` unchanged (every case `pass`). None of `LITELLM_MASTER_KEY`, `MISTRAL_API_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY` or `OPEN_WEBUI_LITELLM_KEY` occurs in the cassettes or reports (searched by value, counts only); no `sk-`, `Bearer` or `Authorization`. Inputs are the suite's synthetic TEST texts. The answers name the alias as the model, as 2.5 found. OCR: neither recorded response contains `image_base64`; each page has `images: []`. The test page has no embedded images, so whether LiteLLM forwards `include_image_base64: false` is still not verified.
- Owner's Finnish ratings (2026-10-05, of the run 2 samples in the report): explain, draft and verify 9/10; small 8/10; extract and vision 7/10. Owner's reasons: extract and vision stated facts that aren't in the document (both said "kymmenen vuoden", ten years); a few language mistakes are expected from models not focused on Finnish; Finnish is required only for explain and draft, which did very well despite minor issues. Agent's reading, given to the owner beforehand: small gave a wrong end date ("30. heinäkuuta" for 30.09.2027).
- Model choice (owner, 2026-10-05): every tag stays (`qwen3.8:27b` for extract, vision, explain and draft; `gemma4:12b` verify; `qwen3.5:4b` small; `bge-m3` embed; Mistral OCR; rerank deferred to phase 5). An MVP mapping, to save cost at the start and let the developers test through real use; any alias may move to a more capable model later, especially for Finnish. Recorded in `config.dev.yaml`, `docs/local-environment.md`, the plan's decisions and the owner checklist.
- Trace check (live, run 2): the app's and LiteLLM's observations since 08:57:40 UTC read back through `/api/public/v2/observations` with a one-off script (session scratchpad, not committed; same API call as `infra/langfuse/trace_check.py`): 68 observations, 19 `llm.chat`, 6 `llm.structured` with 6 `llm.structured.answer`, 4 `llm.embed`, 2 `llm.ocr` and 31 `litellm_request`, one per HTTP request. The app's carry alias and prompt version, e.g. `llm.chat alias=raindeer-small prompt=smoke_long_context/v1 version=v1 outcome=ok attempts=1`. No app observation has input or output. LiteLLM's 31 have `redacted-by-litellm` input and output, except the 6 tool-call answers, whose output holds only the tool name `record_appeal_facts`, call ids and `arguments: {}`.
- Log check (content tracing off): 10 markers from the run's prompts, inputs and answers (`TESTIASIAKIRJA`, `TEST DOCUMENT`, the needle `TEST-NH6M-R4UC`, the page code `TEST-Z8JF-JZ33`, `Tarkistuskoodi`, both embedding sentences, the Finnish system prompt, `asumistu`, `base64,`) found 0 times in the 68 observations, the LiteLLM container log for the run (38 lines, all access-log lines) and the smoke run's own output (stdout and stderr; the app logs JSON there). Spend logs: unchanged since 2.5's check (`store_prompts_in_spend_logs: false`), not checked again.
- `just lint test` (2026-10-05, after every edit): exit 0, mypy "no issues found in 117 source files", 1517 passed; the smoke cases replay from the live cassettes. The conftest refuses every real transport (2.7), so the replay reached no gateway.
- README: section 7 says the cassettes are live; a new section 8 covers tracing and turning content tracing on locally. The fixtures README, `test_smoke_replay.py` and `smoke_fake_gateway.py` docstrings say the placeholders are replaced. The fake gateway script was then deleted (owner, 2026-10-05): nothing imported it, and running it would have overwritten the live recordings with placeholders.
- Review (reviewer subagent, 2026-10-05): nothing blocking; no secrets or personal data in the cassettes or reports, no request hash changed, `outcomes.json` unchanged. Done: the CI parts of two criteria (and "every phase criterion ticked") left unticked until CI runs on the owner's push; README's "models are placeholders until phase 2" line and `local-environment.md`'s "open for phase 2 planning" replaced; README section 8 notes that LiteLLM keeps tool names and words the host rule as the code does; owner checklist points to the embed fix. Left: the config comment's "any `encoding_format`" stays, from the source (the `ollama` branch raises on any parameter left over).
