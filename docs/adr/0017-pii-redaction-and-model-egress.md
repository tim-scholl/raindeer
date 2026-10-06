# ADR-0017: PII redaction and model egress

- Status: Proposed
- Date: 2026-10-06
- Refines: AGENTS.md rule 6 for phase 3; ADR-0012 (interim data policy)

## Context

AGENTS.md rule 6: redact PII before any text leaves the local environment. The plan puts PII
redaction in phase 3, with Microsoft Presidio and Finnish recognizers (henkilötunnus with
checksum, IBAN, phone, address). The interim data policy (ADR-0012 amendment 2026-10-02) sends
only synthetic test data to hosted providers or shared services; the full policy is open.

The dev mapping (task 2.8) has every chat and embedding alias on the owner's Unraid server, which
is local. Only `raindeer-ocr` is hosted, and it takes page images, which text redaction can't touch.
The owner has mentioned moving some aliases to hosted models for speed. Nothing in the app knows
today which aliases leave the local environment.

## Decision

**Local and external.** Local means the developer's machine and model servers the developer runs
on their own network. External means any hosted provider or shared service. The setting
`RAINDEER_LLM_EXTERNAL_ALIASES` lists the aliases whose provider is external; the default in
`.env.example` is `raindeer-ocr`. A test reads `infra/litellm/config.*.yaml` and fails when an
alias whose provider isn't on a local allowlist (`ollama/`, `ollama_chat/`, `hosted_vllm/`) is
missing from that default.

**Always redacted before a model call in intake.** Henkilötunnus (checksum, every century sign),
IBAN (mod 97), Finnish phone numbers and email addresses are replaced by typed placeholders
(`[HETU]`, `[IBAN]`, …) with deterministic recognizers. No extraction schema needs them.

**Also redacted before text goes to an external alias.** Person names and street addresses, found
with Presidio and a Finnish spaCy model. Postal code and municipality are kept: the rental
agreement's municipality is a fact. The `LlmClient` refuses (`EgressRefusedError`) to send message
text to an external alias unless it went through this redaction, marked by the content's type, not
by a flag the caller sets.

**Images.** Page images can't be redacted in this phase. The client refuses to send an image or a
document to an external alias unless the setting `RAINDEER_SYNTHETIC_DATA_ONLY=true` declares that
the instance holds only synthetic data (default `false`). `RAINDEER_INTAKE_OCR=hosted` (ADR-0015)
is refused at startup without it. The eval runner sets both; the owner's own documents never run
with it.

**Measured, not assumed.** The generator of the synthetic documents knows every name, address,
identity code and IBAN it placed. The extraction eval reports redaction recall per category; a
test fails if any recorded cassette contains a henkilötunnus or an IBAN.

**Unchanged.** Logs and traces carry no content (ADR-0014). Cassettes come from synthetic
documents only (ADR-0013).

## Consequences

Phase 3 runs entirely locally for real documents, and hosted OCR stays available for synthetic
runs and the eval. Moving a text alias to a hosted provider is a configuration change plus
listing it as external; names and addresses are then redacted on the way out, which may cost
extraction accuracy (landlord names, for example), so the eval runs again. Presidio and a spaCy
model add install weight, used only on the external path in this phase.

The full data policy (ADR-0012) still decides which providers may receive what; this ADR only makes
the app enforce the line between local and external.

## Alternatives considered

- Redact names and addresses always: simpler rule, but it costs extraction accuracy on local
  models where nothing leaves.
- Redact nothing while every text alias is local: true today, but nothing would stop a remapped
  alias from receiving raw text.
- Redact page images by blacking out recognised regions: needs reliable local OCR boxes first.
- A per-call `redacted=True` flag: one forgotten argument away from a leak; a type is checked.
