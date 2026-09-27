# ADR-0005: Postgres as the single store, with a Postgres-backed job queue

- Status: Accepted
- Date: 2026-09-25

## Context

The MVP needs a case-file database, a legal corpus with vectors and full-text search, and
background jobs (intake, recomputation, reminders). The corpus is small by search standards
(well under a million chunks). Fewer moving parts matter for a small team running on its own
hardware.

## Decision

- Postgres 16 with pgvector: case file, legal corpus, embeddings (HNSW) and full-text search
  (`finnish` configuration).
- Background jobs with Procrastinate (Postgres-backed, periodic tasks). No Redis for the app.
- Deadlines and obligations are rows in the database; a periodic job scans them. Timers are data,
  not long-running agents.
- Documents and raw corpus snapshots in S3-compatible object storage; sensitive columns encrypted
  per user (envelope encryption).

## Consequences

One transactional store, simple backups, jobs and data in the same transaction. If Finnish
keyword recall is weak, add Voikko lemmatization, ParadeDB or OpenSearch later. If workflows grow
complex, Temporal can replace Procrastinate for those flows.

## Alternatives considered

- Temporal from day one: more robust for long workflows, too heavy for the MVP.
- Separate vector database (Qdrant, Weaviate): unnecessary at this corpus size.
