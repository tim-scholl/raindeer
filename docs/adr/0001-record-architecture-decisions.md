# ADR-0001: Record architecture decisions

- Status: Accepted
- Date: 2026-09-27

## Context

The project is built across many short agent sessions. Decisions made in one session must be
visible in the next, and reasons must survive longer than a chat history.

## Decision

Significant decisions are recorded as numbered ADRs in `docs/adr/`, using `0000-template.md`.
An accepted ADR is changed only by a new ADR that supersedes it. Agents propose ADRs with status
"Proposed"; the owner accepts them.

## Consequences

Agents read the relevant ADRs before changing architecture. Decisions ADR-0002 to ADR-0006 were
made during the concept phase (September 2026) and are recorded here retroactively.
