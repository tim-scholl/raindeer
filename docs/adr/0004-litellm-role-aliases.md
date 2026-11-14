# ADR-0004: Model access through LiteLLM role aliases

- Status: Accepted
- Date: 2026-09-25

## Context

Development runs on the owner's local models (Ollama and vLLM on an Unraid server). Production
will likely use an EU-region frontier model for explanation and drafting, and open models for
extraction, embeddings and PII. Model choices will change as quality tests come in.

## Decision

- All model calls go through a LiteLLM proxy. Code uses role aliases only:
  `raindeer-extract`, `-vision`, `-explain`, `-draft`, `-verify`, `-small`, `-embed`, `-rerank`.
- Alias-to-model mapping lives in `infra/litellm/config.*.yaml`, one file per environment.
- The verifier uses a different model family from the drafter.
- Agents use Pydantic AI with an OpenAI-compatible provider pointed at LiteLLM.
- Every call is traced in Langfuse with alias and prompt version.
- OCR is not an LLM call; it sits behind an `OcrProvider` interface.

## Consequences

Switching a model is a config change plus an eval run, not a code change. The smoke suite
(phase 2) must confirm tool calling and JSON-schema output per alias, since support differs
between models.

## Alternatives considered

- Calling providers directly from code: simpler at first, but model names spread through the
  codebase and switching becomes a refactor.
- Portkey: comparable features, but LiteLLM is self-hostable and widely used with Ollama and vLLM.

## Amendments

**2026-11-14 — The showcase mapping's verifier is of the drafter's family (owner).** An exception
to "the verifier uses a different model family from the drafter", on the showcase mapping only:
ADR-0022's amendment of 2026-11-14. The development and local mappings keep the rule.

**2026-11-14 — A tenth alias, `raindeer-scenario` (owner).** The What if assistant's own alias,
so its model can change without moving `raindeer-explain`: ADR-0033.
