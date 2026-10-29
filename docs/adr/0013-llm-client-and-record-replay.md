# ADR-0013: LLM client over LiteLLM, record-and-replay fixtures and the OCR alias

- Status: Accepted
- Date: 2026-10-02
- Amends: ADR-0004 (alias list)

## Context

Phase 2 builds the one client the app uses for model calls (chat, structured output, embeddings,
rerank) and a smoke suite per alias. ADR-0004 puts every call behind LiteLLM role aliases;
ADR-0012 makes the provider and the gateway's location configuration. Phase 7's agents use
Pydantic AI with an OpenAI-compatible provider.

Constraints:
- CI and tests must never call a live model (plan, phase 2). Phase 2 runs on the owner's local
  models, which the other developers can't reach (ADR-0012 amendment 2026-10-02).
- Tool calling and JSON-schema output differ between models. The smoke suite has to see what the
  model does, not what a framework's fallbacks make of it.
- Model servers on Unraid restart or run out of VRAM (plan, risks). Phase 3 needs to tell
  "model unavailable" from "model answered wrongly".
- Hosted OCR goes through LiteLLM's `/v1/ocr` route (ADR-0012), which needs a model name.

## Decision

- **Client library.** `raindeer.llm` wraps the `openai` SDK's async client, pointed at
  `RAINDEER_LLM_BASE_URL` with `RAINDEER_LLM_API_KEY`. All calls share one `httpx` client and
  transport. The SDK's own retries are switched off, so the client decides when to retry.
  Pydantic AI comes in phase 7 and gets the same transport, so the replay fixtures and tracing work
  for agents too.
- **Aliases in one place.** The `raindeer-*` names appear in code only in `llm/aliases.py`, as an
  enum. No model or provider name appears anywhere in `backend/src`; a test checks both.
- **Structured output.** A call sends `response_format` with the output model's JSON schema, then
  validates the answer with Pydantic. On failure it retries once, sending the validation errors
  back. A second failure raises `StructuredOutputError`. Whether a model needs tool-based output
  instead is a smoke-suite finding, not a client default.
- **Errors.** `ModelUnavailableError` covers connection errors, timeouts and 5xx; it is retried
  a bounded number of times with backoff. `ModelRequestError` covers other 4xx. Then
  `StructuredOutputError`. No exception message or log line contains prompt or response text.
  Each result carries the alias, the model name the gateway reports, token usage and latency.
- **Record and replay at the HTTP layer.** A custom `httpx` transport has three modes:
  - `live` passes requests through.
  - `record` passes them through and writes each request and response pair to a cassette.
  - `replay` answers only from cassettes.

  Requests are matched on method, path and the canonical JSON body, ignoring headers. Cassettes
  never store the `Authorization` header. A request with no recorded answer raises
  `CassetteMissError`, naming the cassette and the request hash. Under pytest the client is always
  in replay mode, and any request not answered from a cassette fails the test.
- **Fixtures are synthetic.** Cassettes hold prompt and response text. They are recorded only from
  synthetic inputs marked TEST (AGENTS.md rule 5), live under `evals/fixtures/`, and are committed.
- **Who calls live models.** In phase 2 only the owner's machine runs live calls: the smoke
  suite, and recording fixtures with `config.dev.yaml`. The other developers run tests, the smoke
  suite and CI from the fixtures. A developer who later has models of their own adds a committed
  `infra/litellm/config.dev.<name>.yaml`, selected by an environment variable in compose.
- **OCR alias.** A ninth alias, `raindeer-ocr`, names the OCR model behind LiteLLM's `/v1/ocr`
  route. The `OcrProvider` interface (phase 3) calls it, or a local engine directly.
- **Rerank.** The client calls LiteLLM's rerank route. It is built and tested against hand-written
  fixtures in phase 2. It isn't verified against a live reranker until one is mapped in phase 5.

## Consequences

Tests and CI need neither models nor network, and every developer can run the full smoke suite
offline. Changing a prompt, schema or request shape invalidates its cassettes, and someone with
live models re-records them. The miss error says which cassette, so a stale fixture shows up as a
named failure, never a silent pass. Phase 2 adds the `openai` dependency; it's also what Pydantic
AI's OpenAI provider uses. Rerank stays unverified until phase 5, and the smoke report lists it
as not mapped. The plan's model-role table gains `raindeer-ocr`; ADR-0004 stays as written and is
amended by this ADR, as with ADR-0012.

## Alternatives considered

- Pydantic AI for phase 2's calls: its output retries and tool-output fallback can hide what a
  model can't do, which the smoke suite exists to find out.
- `httpx` without an SDK: no new dependency, but we'd hand-write request and response models that
  the SDK already types and maintains.
- vcrpy or pytest-recording: another dependency, and it matches on headers the SDK varies per call
  (user agent, retry count) unless configured around it. A transport is small and also covers the
  live smoke runs outside pytest.
- Per-developer configs now: no peer has reachable models in phase 2, so the files would be untested.

## Amendments

**2026-10-03 — `httpx2` instead of `httpx` (owner, task 2.2).** `openai` 3.x, the current major
version (3.24), is built on `httpx2`, pydantic's successor to `httpx`, and its `http_client` takes
an `httpx2.AsyncClient`. An `httpx` transport doesn't fit it. Where this ADR says `httpx` for the
client and the record-and-replay transport, read `httpx2`: the client takes an
`httpx2.AsyncBaseTransport`, and task 2.3's transport is one. Pydantic AI's OpenAI provider
(phase 7) resolves to `openai` 3.24 and `httpx2` too, so it can share the transport as decided.
Langfuse 4.16 still uses `httpx`, which stays a dependency for it and for the API's tests.
Staying on `openai` 2.x with `httpx` was the alternative; phase 7 would then have ported both.

**2026-10-04 — Image input and an OCR call in the client (owner, task 2.6).** Planning the smoke
suite showed that the client takes text-only messages and has no OCR call, so the vision and OCR
checks would have bypassed it, untraced, and phase 3 would have replaced their requests. The client
gains image parts on messages (sent as `image_url` data URIs) and `LlmClient.ocr`, which calls
`raindeer-ocr` on `/v1/ocr` with the same retries, errors and tracing as the other methods. The
`OcrProvider` interface stays in phase 3: it wraps `LlmClient.ocr` for the hosted provider and
calls a local engine directly. Its open points (splitting PDFs into pages, a local engine, the
fallback to vision, sending page images under the data policy) stay with phase 3. Image and
document bytes are never written to traces, with content tracing on or off; ADR-0014's content
opt-in covers text only.

**2026-10-29 — who calls live models, from task 5.16 (proposed with ADR-0022).** The aliases are
hosted: any developer with the project's provider keys makes live calls and records, within
their gateway's spend cap. The mappings are `config.dev.yaml` (hosted), `config.showcase.yaml`
and `config.local.yaml` (the owner's Unraid models), picked by `LITELLM_MAPPING` in compose;
per-developer `config.dev.<name>.yaml` files are no longer foreseen. A cassette's requests
depend on the external aliases it was recorded under: the phase 2–3 cassettes replay under
`RECORDED_EXTERNAL_ALIASES` (ADR-0022).
