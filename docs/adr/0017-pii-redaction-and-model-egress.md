# ADR-0017: PII redaction and model egress

- Status: Accepted
- Date: 2026-10-06 (accepted 2026-10-07 with the approved OCR route below)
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

**Approved external routes.** The owner may approve an external alias as data-safe for its
provider; it may then receive unredacted content, page images and documents included. Approved:
`raindeer-ocr` on Mistral OCR, which runs under a zero-data-retention agreement (owner,
2026-10-07). The approval names the provider, not only the alias: the approved set is a constant
in `llm/aliases.py`, changed only by a reviewed commit that cites this ADR, and a test fails when
an approved alias is mapped to another provider in `infra/litellm/config.*.yaml`. The rules below
apply to external aliases that aren't approved.

**Always redacted before a model call in intake.** Henkilötunnus (checksum, every century sign),
IBAN (mod 97), Finnish phone numbers and email addresses are replaced by typed placeholders
(`[HETU]`, `[IBAN]`, …) with deterministic recognizers. No extraction schema needs them.

**Also redacted before text goes to an external alias.** Person names and street addresses, found
with Presidio and a Finnish spaCy model. Postal code and municipality are kept: the rental
agreement's municipality is a fact. The `LlmClient` refuses (`EgressRefusedError`) to send message
text to an external alias unless it went through this redaction, marked by the content's type, not
by a flag the caller sets.

**Images.** Page images can't be redacted in this phase. The client refuses to send an image or a
document to an external alias that isn't approved unless the setting
`RAINDEER_SYNTHETIC_DATA_ONLY=true` declares that the instance holds only synthetic data (default
`false`). Hosted OCR (`RAINDEER_INTAKE_OCR=hosted`, ADR-0015) needs no such setting, as its route
is approved. Phase 3 runs on synthetic data anyway.

**Measured, not assumed.** The generator of the synthetic documents knows every name, address,
identity code and IBAN it placed. The extraction eval reports redaction recall per category; a
test fails if any recorded cassette contains a henkilötunnus or an IBAN.

**Unchanged.** Logs and traces carry no content (ADR-0014). Cassettes come from synthetic
documents only (ADR-0013).

## Consequences

Phase 3 sends nothing unredacted off the local environment except page images and documents to
the approved OCR route. Moving a text alias to a hosted provider is a configuration change plus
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

## Amendments

**2026-10-27 — the local allowlist checks the `api_base` (ADR-0021 amendment, task 5.5).** A
prefix on the local allowlist counts as local only with the `api_base` variable of its own server:
`ollama/` and `ollama_chat/` with `OLLAMA_API_BASE`, `hosted_vllm/` with `RERANK_API_BASE`.
Anything else under those prefixes is external (`backend/tests/llm/test_external_aliases_config.py`).

**2026-10-29 — public text, intake's external path and the default (accepted with ADR-0022,
task 5.16).**
- The guard also accepts `PublicText` (`raindeer.security.public`): statute text from the corpus,
  prompt text with no values filled in, and the smoke suite's committed inputs. A test limits
  where `public_text` is called.
- Intake redacts names and addresses for an external alias that isn't approved
  (`intake.egress.outbound`, `LlmClient.requires_redaction`), which phase 3 left to the guard:
  hosted, every classify and extract call would have been refused. Grounding is unchanged.
- `DEFAULT_EXTERNAL_ALIASES` is every alias; the committed phase 2–3 cassettes replay under
  `RECORDED_EXTERNAL_ALIASES` (`raindeer-ocr` only). `.env.example` sets
  `RAINDEER_SYNTHETIC_DATA_ONLY=true`; the `Settings` default stays `false`.
- Besides the local allowlist, the config test holds an allowlist of hosted providers, each
  with its key variable.

**2026-11-02 — statute and company names are kept (owner, task 7.3; ADR-0022 amendment
2026-10-30).** The Finnish NER model also tags names that aren't people's: on the hosted mapping
"Lagen om allmänt bostadsbidrag" and "Ravintola Kalliola Oy" reached the model as `[NAME]`.
`redact` now keeps two kinds of name inside a span the model tags as a person:
- what lies within the name of a corpus act, in Finnish or Swedish and in the forms the reference
  parser reads (`corpus.references.ACT_NAMES`, built from the titles in `corpus/statutes.py`);
- a line of the span that ends in a company form, or that a company form follows on the same
  line: Oy, Oyj, Ab, Abp, Ky, Kb, also inflected ("Oy:n") or in capitals. Tmi, Ay and Hb aren't
  on the list, since a sole trader's or partnership's name is often a person's. The list changes
  only by an owner decision.
The rest of the span, line by line, is still replaced when it holds a letter, so a person named
beside an act or on the line before a company stays redacted. A span with nothing kept is
replaced whole, as before. Accepted with the rule: a company named after a person ("Jari Salonen
Oy", "Salonen Ky") reaches the model as written, since the form makes it a company's name. A
company name with the form in front ("Asunto Oy Kalliolan Helmi") isn't covered. Measured in the extraction eval (`--live`, task 7.3): redaction recall per
category no lower than on 2026-10-29.

**2026-11-05 — an ISO date is never a name (owner, task 7.12).** The decision data the agents
read is JSON with dates written `YYYY-MM-DD`, and the Finnish NER model tags some of them as a
person when they stand alone as a value: `{"start": "2026-09-01"}` reached the explain and verify
models as `{"start": "[NAME]"}`, and the judge removed every claim that named that period (two of
the six golden decisions lost their headline). `redact` now skips a span the model tags as a
person when it is exactly an ISO date. A date is not an identifier here: the redactor never
removed dates on purpose. Other letterless spans (a date written "22.9.2026" in a letter) are
unchanged, so the recorded intake requests stay as they were; only the explainer's cassettes were
recorded after the change.

**2026-11-06 — Swedish text, two street endings and JSON keys (owner, task 7.3b).** On Swedish
text the Finnish NER model takes ordinary words for names: "Ändring i ett beslut …" reached the
verifier as "[NAME] ett beslut …", and the Swedish decision's "Folkpensionsanstalten",
"Boendestöd" and "Som inkomst" reached intake's model as `[NAME]` (3 of the agent eval's 126
texts, 13 spans in the decision). `redact` keeps its signature and works out the language itself:
- **Swedish text** is text with more Swedish than Finnish function words (och, att, som, ska,
  jag, … against ja, on, että, ei, …), words inside a corpus act's name not counted: Finnish text
  and the case file's JSON cite "Lagen om allmänt bostadsbidrag" too. "en" isn't counted (Finnish
  "I don't"). A tie, or text with neither (English, most JSON), stays on the Finnish path as
  before. Callers don't pass a language: intake knows none before classification, and a user may
  write Swedish under the Finnish locale.
- **Name spans in Swedish text** are the persons the Swedish pipeline `sv_core_news_lg` finds,
  and the Finnish model's spans where the Swedish tagger reads one of the words as a proper noun
  (`PROPN` or `X`), in the sentence or on its own. The Swedish model reads the text with only
  words of four capitals or more title-cased, so "FPA" stays an abbreviation. What follows is
  unchanged (the adjacent name word, act names, company forms, the ISO date, the street pattern).
  The pipeline is a new dependency (`sv-core-news-lg` 3.8.0, pinned by URL and hash like the
  Finnish one; a 229 MB wheel, about 280 MB more memory once loaded); `md` missed more names.
  It loads on the first Swedish text, under a lock, so a deployment without it fails there
  (`RedactionModelMissingError`) while Finnish text goes on; accepted, as `uv sync` installs it.
- **Street endings** `esplanadi` and `esplanaden` join the pattern: the synthetic decision's
  "Handelsesplanaden 18 B 9" was never matched, and was replaced only where the Finnish model
  happened to tag it as a name.
- **A JSON key is never a name**: a span within an object key (`"amount":`) is skipped, like the
  ISO date. A key counts only after `{` or `,` and in the field names' shape (snake_case, as
  every key in the recorded agent requests), so a quoted name before a colon in prose
  (`Hakija "Mikael Lindqvist": …`) is still redacted. The keys are the case file's field names,
  never user data. Once a decision's JSON
  held Swedish text the Swedish model tagged `amount`, and the judge, reading `"[NAME]": {…}`,
  removed the explanation's headline; the Finnish model had sent a key of Aleksi's document as
  `[NAME]` in a recorded chat turn.

Measured (task 7.3b notes): no eval text changed (3 before). Ten persona names in eight Swedish
sentence shapes (80 sentences): 7 missed, all missed by the Finnish model alone too (it missed
23); 5 are Finnish names neither model finds, 2 sentences hold no function word and stay
Finnish. Over the 168 recorded intake messages: no golden name newly kept, the 6 Swedish ones
changed, `[NAME]` placeholders 433 to 371. Rejected: a rule keeping spans with no capital (fixed 2
of the 3 texts, and lets a name written in lower case through); the Swedish model alone (missed 16
of 80 names, some the Finnish model finds); both models' spans unfiltered (kept every false
positive). The Swedish decision's intake cassettes and the agent cassettes whose requests changed
were recorded again.
