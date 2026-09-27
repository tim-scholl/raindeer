# ADR-0002: Python and FastAPI backend with a command layer

- Status: Accepted
- Date: 2026-09-25

## Context

The product is a case file of typed objects (facts, decisions, deadlines, drafts…) that are
created by document intake, by user actions and by agents in chat. All three paths must produce
the same objects with the same validation and audit trail. The owner prefers Python, and the ML,
document-parsing and legal-text tooling is strongest in Python.

## Decision

- Python 3.12 with FastAPI and Pydantic v2; one codebase run as two processes (API and worker).
- All writes go through typed commands: input schema, handler, permission rule, idempotency key,
  one transaction, one row in the append-only `events` table.
- The UI calls commands directly; agents get the same commands as tools. Agent-initiated changes
  to what the system believes use propose semantics (status `proposed` plus a finding); only a
  user command confirms.
- Reads go through view-shaped query endpoints (`/v1/now`, `/v1/timeline`, …).

## Consequences

One place to enforce validation, permissions and audit. Chat can never create objects the UI
couldn't. Adding a capability means adding a command and its tests first.

## Alternatives considered

- TypeScript backend: one language across the stack, but weaker document/ML tooling.
- Agents writing to the database directly: faster to prototype, but no single audit trail and
  no guarantee that chat and UI produce the same objects.
