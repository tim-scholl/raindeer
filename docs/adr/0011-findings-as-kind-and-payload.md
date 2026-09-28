# ADR-0011: Findings stored as kind and payload, rendered through i18n

- Status: Accepted
- Date: 2026-09-28

## Context

The plan's data model gives `findings` a `title` and an encrypted `body` as text. Most findings
are created by the system (new decision, income mismatch, deadline found, possible entitlement,
rule change, agent proposal), and every user-facing text must exist in Finnish, Swedish and
English, with plain-language variants (AGENTS.md). Text stored once, in one language, at creation
time can't follow a later language switch and bypasses the i18n files.

## Decision

- A finding is identified by `kind` (plaintext enum) and a typed `payload` (per kind, encrypted),
  holding parameters such as object references, dates and amounts from the engines.
- Titles and bodies of system findings are rendered from `kind` + `payload` through the i18n
  files (fi, sv, en) at display time; the API returns kind and payload, the frontend renders.
- `title` and `body` remain as optional encrypted columns, used only for model-written text
  (e.g. an explainer's summary), which is verified and cited like any other model text.
- Adding a finding kind means adding its payload model in `domain/` and its strings in all three
  i18n files.

## Consequences

Language switches apply to existing findings. Amounts and dates in findings come from the payload
(engine output) and are formatted by the frontend, never written as prose by a model. The API
contract has one payload type per kind, so the generated client gets a typed union. Model-written
finding text stays in the language it was generated in.

## Alternatives considered

- Plain `title`/`body` text as in the plan: simplest, but single-language and frozen at creation.
- Storing all three languages per finding: triples storage and still misses later text fixes.
