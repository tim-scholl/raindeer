# AGENTS.md — rAIndeer

rAIndeer is a personal case file for Finnish residents: it reads their documents,
explains decisions, tracks deadlines, simulates changes and prepares drafts they
submit themselves. It never acts on their behalf.
Finnish tagline: "Tiedä, mihin sinulla on oikeus."

Specs: `docs/product-concept.md` and `docs/implementation-plan.md`.
Progress and next steps: `STATUS.md` and `docs/tasks/`.

## Non-negotiable rules

1. Models never produce an amount, date or deadline that is stored or shown.
   Engines compute; models extract, explain and draft.
   One exception (ADR-0033): in a What if assistant's answer a model may compute an amount
   no engine covers; it is shown as an AI estimate with its working and sources, checked by
   the verifier, and never stored as a fact, benefit or deadline.
2. Every write goes through a command in `backend/src/raindeer/commands`.
   No direct database writes from routers, tasks or agents.
3. Agent-initiated state changes use propose semantics; only users confirm.
4. Code uses LiteLLM role aliases (`raindeer-*`) only. No model names or provider
   URLs outside `infra/litellm`.
5. No real personal data in the repo, fixtures, logs or traces.
   Test documents live in `evals/fixtures` and are marked TEST.
6. Never log decrypted payloads. Redact PII before any text leaves the local environment.
7. Every factual claim shown to users cites a corpus section version and passes the verifier.
8. `domain/` and `engines/` are pure: no I/O, no model calls.

## Workflow

- Work one task at a time from `docs/tasks/phase-N.md`.
- Small commits with tests; tests first for engines and commands.
- Run `just lint test` before every commit. Touching intake, agents or retrieval
  also means running and updating `just eval`.
- Record significant choices as ADRs in `docs/adr`.
- When a spec is ambiguous, stop and ask. List assumptions in the commit or PR.
- New document, scenario or draft types start as a spec in `docs/catalog`.

## Commands (available after task 0.2)

`just up | down | migrate | test | lint | eval | smoke-models`

## Conventions

- Python 3.12, uv, Ruff, mypy strict for `domain`, `engines` and `commands`.
- Pydantic v2, async SQLAlchemy 2, Alembic, UUIDv7 ids.
- Deadlines are dates, computed in Europe/Helsinki.
- Prompts live in `backend/src/raindeer/prompts`, versioned; changes need an eval run.
- Frontend: Next.js, TypeScript strict, pnpm, generated API client only, shadcn/ui,
  all user-facing text in i18n files (fi, sv, en), WCAG 2.1 AA.
