# ADR-0014: Model call tracing in the app, content opt-in, and versioned prompts

- Status: Accepted
- Date: 2026-10-02

## Context

The plan asks for every model call to be traced in Langfuse with its role alias and prompt
version (ADR-0004). LiteLLM already sends a trace for each call it proxies (`langfuse_otel`, task
0.4), but it doesn't know which prompt, which version or which job a call came from. Traces hold
raw prompt and response text. AGENTS.md rule 6 forbids logging decrypted payloads. The interim
data policy (ADR-0012 amendment 2026-10-02) keeps Langfuse local and sends only synthetic data to
shared services. There is no notion of a prompt version yet, but phase 3 stores one with every
extraction (`extractions.prompt_version`).

## Decision

- **The app traces.** The `llm` client creates one Langfuse observation per call, through the
  Langfuse Python SDK (v4.7 or later; v4 rejects the legacy ingestion API, task 0.4). A
  structured-output retry shows up as a second generation under the same parent. Each observation
  records:
  - the alias and the model name the gateway reports;
  - the prompt name and version;
  - token usage, latency, the retry count and the outcome (ok, invalid output, unavailable);
  - the correlation id when a command or job supplies one.

  Pydantic AI's spans (phase 7) go to the same tracer.
- **Content is opt-in.** Prompt and response text is recorded only when
  `RAINDEER_LLM_TRACE_CONTENT=true` (default off), and the app refuses to start with it on when
  the Langfuse host isn't local. LiteLLM's callback runs with `turn_off_message_logging`, so its
  traces keep metadata and cost but no text.
- **No keys, no tracing.** With empty Langfuse keys the app sends no traces and prints no spans.
  Tests use an in-memory exporter, never the network.
- **Prompts are versioned files.** Prompts live in `backend/src/raindeer/prompts/` as one file per
  name and version. Each file holds the alias, the system text and a user template with named
  placeholders, rendered without a template engine. A lock file records each version's hash, and a
  test fails when a released version changes: a change means a new version, and per AGENTS.md an
  eval run. Every client call takes the prompt name and version, so no call goes untraced. Test
  and smoke prompts use the same loader from their own directories.

## Consequences

Traces show which prompt version produced which output, which phase 3's evals and the extraction
audit rely on. By default traces hold no personal text, so tracing can stay on once real documents
arrive. Debugging a prompt means turning content on locally with synthetic data, or reading the
replay fixtures (ADR-0013). Phase 2 adds the `langfuse` dependency. The full data policy (ADR-0012)
still decides whether a shared or cloud Langfuse may ever hold content. The parked entrypoint guard
for a non-local `LANGFUSE_HOST` isn't needed while LiteLLM's traces carry no text.

## Alternatives considered

- Gateway-only tracing, with the prompt version sent as request metadata: no new dependency, but
  it's unverified that `langfuse_otel` carries metadata. It also can't group a retry or tie a call
  to the job that made it.
- App spans that never hold content: the safest default, but debugging prompts on synthetic data
  then needs the fixtures for everything.
- Prompts managed in Langfuse: versions would live outside git, outside review and the lock-file
  test.

## Amendments

**2026-10-15 — Temperature in the prompt file (owner, task 3.8).** ADR-0016 asks for temperature 0
on classification and extraction, and nothing sent one. A prompt file may set `temperature`
(0 to 2); `LlmClient.chat` and `structured` send it when given and leave it out otherwise, so
requests recorded before this, and prompts that don't set it, keep their bodies and cassettes.
It is part of the file, so the lock covers it: another temperature is a new version. The
alternative, a temperature per alias in the LiteLLM config, would also apply to explain and
draft, which share the extract model.
