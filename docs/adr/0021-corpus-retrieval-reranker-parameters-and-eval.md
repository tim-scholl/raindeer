# ADR-0021: Corpus retrieval — chunks, hybrid search, the reranker, parameters and the retrieval eval

- Status: Accepted
- Date: 2026-10-24 (accepted 2026-10-24)
- Builds on: ADR-0020 (section versions); amends ADR-0013 (compressed cassettes), ADR-0017
  (local allowlist for the reranker's provider prefix)

## Context

Phase 5's tools are `get_section(statute, section, as_of)`, `search_corpus(query, …, as_of)`
(metadata filters, then hybrid BM25 and dense search, then a reranker), `expand(chunk)` and
`get_parameter(name, as_of)` (product concept, "Retrieval tools for agents"). The gate is recall@5
of at least 0.9 on 30 questions mapped to their sections (plan, phase 5). Postgres FTS with the
`finnish` configuration and pgvector HNSW are decided (ADR-0005). `raindeer-embed` is `bge-m3` on
the owner's Ollama (1024 dimensions); `raindeer-rerank` is unmapped, and the client's rerank call
was built on a hand-written fixture (ADR-0013). The owner's GPU is full when the main, verify,
small and embed models load together (`docs/local-environment.md`).

Owner decisions (2026-10-24, phase 5 planning): the reranker runs locally on a small server
(`bge-reranker-v2-m3` in a TEI or Infinity container on Unraid); the parameter table gets a small
sourced seed in phase 5 and its full set in phase 6, after the rules-engine spike; Swedish
questions are reported next to the 30 Finnish ones.

## Decision

**Chunks.** One chunk per section version (ADR-0020), its text prefixed with the statute's title,
the chapter heading and the section's number and heading, in the section's language. A section
longer than a budget (set from `bge-m3`'s context and the reranker's, about 1,500 tokens) is
split at subsection boundaries; every chunk of a section version cites that section version. The
chunk text format is versioned like a prompt (`corpus_chunk` v1: in the prompt registry with its
lock file if the prompt file format fits a template without a system text, else in its own
module under the same lock-file test), and its name and version are the `CallContext` of the
embedding calls; queries use `corpus_query` v1. A new format version, or a new `raindeer-embed` model, re-embeds everything;
otherwise only chunks with a new content hash are embedded.

`chunks`: `section_version_id`, `ordinal`, `language`, `text`, `tsv` (generated,
`to_tsvector` with `finnish` or `swedish` from the language), `embedding vector(1024)`,
`embed_model` (as the gateway reports it), `chunk_format` (`corpus_chunk/v1`). GIN index on `tsv`,
HNSW (cosine) on `embedding`; filtered vector queries use pgvector 0.8's iterative index scans.
The `pgvector` Python package supplies the SQLAlchemy type.

**References.** `section_refs`: from a section version to a target statute and, when known, a
`section_key` (and subsection), with `kind` (`same_act`, `other_act`) and whether the target is
in the corpus. Targets are resolved at query time, as of the caller's date, so a reference
follows the target's wording in force then. `corpus/references.py` is a pure parser of Finnish and
Swedish legal references ("7 §:n 2 momentissa", "hallintolain (434/2003) 50 §:ssä", "tämän lain
12 §", "3 luvussa"); `<ref>` hrefs give the other act. The same parser resolves a decision's
`legal_basis` strings to sections ("decisions tell you what to retrieve"); its use in
explanations is phase 7's.

**Tools.** `corpus/tools.py`: async, read-only, plain Python over repositories, no framework
(exposed to agents in phase 7, MCP possibly later). `as_of` is always an argument (no clock).
- `get_section(statute_id, section, as_of, language)` → the section version in force, or
  `NotCovered` (before the section's earliest known wording) or `NotFound`. A repealed section
  answers with the repeal.
- `search_corpus(query, as_of, language, *, benefit=None, statutes=None, k=5)`: filters
  (language, in force on `as_of`, statute or benefit tag) → FTS top 50
  (`websearch_to_tsquery`, `ts_rank_cd`) and vector top 50 → reciprocal rank fusion (k = 60) →
  top 20 reranked on `raindeer-rerank` → top `k`. Each hit carries the section version, the
  chunk, and its rank at every stage. When the reranker is unavailable
  (`ModelUnavailableError`) the fused order is returned with `reranked: false` and a warning
  log, not an error; the eval gates the reranked pipeline.
- `expand(section_version_id, as_of)`: the section versions it references and those that
  reference it, in force on `as_of`. HE rationale and Kela guidelines come later.
- `get_parameter(name, as_of)`: below.
- `GET /v1/corpus/section-versions/{id}`: the text, validity and Finlex link of one section
  version, for any authenticated user (public data); the decision view's citation ids resolve
  through it.

**Reranker.** `raindeer-rerank` maps to `bge-reranker-v2-m3` (multilingual, about 0.6 B
parameters) in a TEI or Infinity container on Unraid, on CPU or a small slice of the GPU; the
owner picks the server in the task that maps it. Its LiteLLM provider prefix joins ADR-0017's
local allowlist only together with an `api_base` from a local environment variable
(`RERANK_API_BASE`); the config test checks both, so a hosted endpoint under the same prefix
fails. The smoke suite's rerank checks become required and are recorded live. Corpus text and
queries stay on local aliases: no egress change. If `raindeer-embed` or `raindeer-rerank` ever
moves to a hosted provider, corpus text is public but queries are user text: queries then go
through `redact`, and corpus text needs a type the egress check accepts as public (a new ADR).

**Parameters.** `parameters`: `name`, `value` (numeric), `unit`, `valid_from`, `valid_to`,
`source_section_version_id` (foreign key), `source_quote`, `reviewed_by`, `reviewed_on`, `notes`.
Seeded from `backend/src/raindeer/corpus/parameters.yaml` by the corpus command
`seed_parameters`, which resolves each source (statute, section, Finnish) as of `valid_from`,
refuses an entry whose quote isn't in that section version's text or whose value isn't in the
quote, and stores unreviewed entries without serving them: `get_parameter` returns only
reviewed rows. Phase 5 seeds three to five parameters written in the ingested acts, signed off by
the owner; phase 6 adds the set its rules need (owner, 2026-10-24), including decree and
notice amounts, after its engine spike.

**Retrieval eval.** `evals/golden/retrieval/questions.yaml`: 30 Finnish questions in everyday
language (not the statute's wording), at least five Swedish ones, each with `as_of`, language and
the accepted sections (statute and section key; any one is a hit), some with a past `as_of`
where the wording differs. The agent drafts them from the fixtures; the owner signs them off
before the search is tuned, and they are not changed to fit results afterwards. `just eval
retrieval` ingests the fixtures into a fresh database, replays the query-embedding and rerank
cassettes, and reports recall@1, @5 and @10 and MRR per stage (FTS, vector, fused, reranked) and
per language. Gate: recall@5 ≥ 0.9 on the 30 Finnish questions, reranked. `get_section`'s past
dates are table-driven cases with derivations (ADR-0020).

**Fixtures.** The corpus's embedding cassettes are large (about 1,500 vectors of 1,024 floats), so
the replay transport also reads gzip-compressed cassettes (`.json.gz`); embedding batches go in
a fixed order (by content hash) so request bodies match. Unit and integration tests use a
deterministic fake embedder and reranker; the eval uses the recorded cassettes.

## Consequences

Retrieval is reproducible from committed fixtures and cassettes, without models or Finlex. A
citation is always a section version, so a claim stays tied to the wording it was checked
against. The `finnish` snowball stemmer handles inflection only in part and compound words not at
all; the per-stage figures show how much the vector stage and the reranker carry, and Voikko or
ParadeDB stay the upgrade path (ADR-0005). The reranker is one more service on Unraid that can
be down; search then degrades to the fused order and says so. The parameter table exists before
the rules engine, so phase 6 may restructure it, at the cost of one migration.

## Alternatives considered

- Fixed-size chunks: cut sections apart and lose the citation anchor.
- Vector search only: misses exact terms and section numbers the user types.
- A score threshold instead of rank fusion: FTS and cosine scores aren't comparable.
- A hosted reranker: no VRAM, but queries become user text in phase 7 (owner chose local).
- vLLM for the reranker: its prefix is already allowed, but it reserves a fixed share of VRAM next
  to Ollama.
- Storing vectors as a fixture file instead of cassettes: smaller, but outside the
  record-and-replay discipline every other model output follows.
- No parameter seed until phase 6: departs from the plan and leaves `get_parameter` untested on
  real sources.

## Amendments

**2026-10-27 — Xinference, and the local allowlist checks the `api_base` (owner, task 5.5).**
- The reranker runs on the owner's existing Xinference on Unraid, not a TEI or Infinity
  container. LiteLLM v1.103.0 has no Xinference rerank provider; its `hosted_vllm/` rerank route
  posts `{model, query, documents, top_n}` to `<api_base>/rerank`, which Xinference's `/v1`
  answers in the shape LiteLLM reads. `raindeer-rerank` maps to `hosted_vllm/<model UID>` with
  `api_base: os.environ/RERANK_API_BASE`. Checked live through the gateway: route `/v1/rerank`,
  `results[].index` and `relevance_score`, `top_n` honoured, no model reported.
- The instance is the GPU one (`bge-reranker-v2-m3` on GPU 0): with it loaded, Ollama's main,
  small and embed models stay fully on the GPU, and 20 sections rerank in 0.2–0.4 s; the CPU
  instance takes about 13 s with the same scores (`docs/local-environment.md`). Chat in phase 7
  keeps the GPU instance or needs a new decision.
- ADR-0017's local allowlist now pairs each prefix with the variable that holds its local host:
  `ollama/` and `ollama_chat/` with `OLLAMA_API_BASE`, `hosted_vllm/` with `RERANK_API_BASE`. A
  local prefix with any other `api_base`, or none, counts as external, so a hosted endpoint under
  a local prefix fails the config test. The unused `VLLM_API_BASE` is removed.

**2026-10-28 — Chunk format files, the reported embedding model, the recording and the sync's
exit code (owner, task 5.9).**
- The prompt file format needs a system text, so `corpus_chunk` v1 and `corpus_query` v1 are a
  second kind of file in the prompt registry: `role` and a `template`, rendered to one string
  (`load_format`, `TextFormat`); a template line whose placeholders are all empty is left out.
  They sit next to the prompts and are locked in `versions.lock` like them.
- LiteLLM reports the alias (`raindeer-embed`) as the model of an embedding, not the model behind
  it, so `embed_model` (stored as reported) can't tell a model swap. A swap is re-embedded on
  purpose: `embed_chunks` with `reembed` (`just corpus-sync --reembed`) embeds every chunk of the
  current format again; one cut short needs another `reembed`, since every chunk still has a
  vector. A new chunk format needs its rows written for the stored section versions (the stage
  sees new wordings only; the backfill, task 5.15, per format); those rows start without
  vectors and are embedded like new ones.
- `embed_chunks` embeds each distinct text once and copies a stored vector to a chunk with the
  same content hash and format; a chunk budget of 4,500 characters stands for about 1,500 tokens
  (an assumed 3 characters per token).
- The corpus embedding cassette is recorded from the fixtures without a database
  (`just corpus-sync --fixtures --record`): the same texts in the same batches a fresh sync's
  `embed_chunks` sends, checked by a replay test over a fresh sync. `--fixtures` replays it, so it
  answers a fresh sync of the whole fixture set only: a database holding part of it makes other
  batches, a miss.
- `just corpus-sync` exits with 3 when the statutes are written but the embedding model was
  unavailable (the next run fills the vectors), and with 4 when the fixture cassette has no
  answer.

**2026-10-29 — The FTS query, the vector scan and the tools' shapes (owner, task 5.10).**
- The FTS stage ORs the query's lexemes instead of `websearch_to_tsquery`, which ANDs every
  word. On the dev database, the 37 eval questions (`evals/golden/retrieval/questions.yaml`)
  were run in their own language: with `websearch_to_tsquery`, 1 of 37 matches any chunk; with
  the lexemes OR-ed, 37 of 37 do. The lexemes come from `to_tsvector` with the language's
  configuration, so stop words are dropped. They are joined with `|` and cast to `tsquery`, so
  nothing is stemmed twice. `ts_rank_cd` still ranks chunks with more of the words higher. A
  query of stop words only skips the stage.
- Each stage ranks section versions, not chunks: a section split into several chunks counts
  once, at its best chunk. The vector stage is an exact cosine scan with the filters, not the
  HNSW index with iterative scans: the corpus is about 1,200 chunks, and an exact scan gives
  ranks that replay identically. Ties go to the lower id at every stage.
- `search_corpus` takes `k` up to the rerank window (20). The query goes through `corpus_query`
  v1, and that format's context is the context of both the embedding and the rerank call. An
  unavailable embedder raises; only the reranker degrades to the fused order. The warning log
  carries no query text. `reranked` is also false when nothing matched, since there was nothing
  to rerank.
- A temporary wording overlays the permanent one in every read: `section_version_in_force`, the
  search's filters and `expand`. Two overlapping permanent wordings, or two overlapping temporary
  ones, still raise `MultipleResultsFound`.
- `get_section` answers `not_found` for an unknown statute or section, or a section without a
  wording in that language. It answers `not_covered` for a section with no wording served that
  day: before its earliest known wording, or after its last one ended. It takes a key (`8a`) or
  a label (`8 a §`).
- `expand` follows only references to a section of a corpus act. Incoming references are those
  of wordings served on the date, in the same language. A reference to a whole act is left out.
- The section endpoint's Finlex link is the open data API URL of the newest consolidated version
  showing the wording, with its `eId`. The ELI is in the XML (`FRBRalias`) but isn't stored.
  Superseded wordings are served too, since citations point at them.
- The parameters stay untuned (k = 60, 50 and 50 candidates, rerank of the top 20). They are
  tuned in task 5.13, on the measured run's stage figures in replay, after the owner signs off
  5.6's questions (re-plan 2026-10-28: 5.13 runs on the hosted models of 5.16).

**2026-10-29 — a hosted embedder and reranker (accepted with ADR-0022, task 5.16).**
- `raindeer-embed` moves to Voyage `voyage-4` (1,024 dimensions, so `chunks.embedding` keeps its
  size) and `raindeer-rerank` to Voyage `rerank-2.5`, on the development and showcase mappings;
  the corpus is re-embedded and 5.9's cassette recorded again (task 5.16b). The local reranker on
  Xinference stays in `config.local.yaml`. Whether reranking is worth its calls is task 5.13's
  call.
- What "queries become user text" asked for: `search_corpus` redacts the rendered query, always,
  before the embed and rerank calls; the FTS stage reads it whole. Chunk texts and rerank
  passages go out as `PublicText`.
- A reranker's 4xx (`ModelRequestError`) still fails the search; only `ModelUnavailableError`
  degrades to the fused order.

**2026-10-29 — The tuned parameters and the reranker's worth (owner, task 5.13b).**
- Measured on 5.6's signed-off questions (version 2026-10-29) with Voyage `voyage-4` and
  `rerank-2.5`. The committed report `evals/reports/eval-retrieval-2026-10-29.md` is the tuned
  run; the baseline and the live tuning runs below weren't committed (their figures are in task
  5.13's Notes). The untuned parameters
  (k = 60, FTS and vector top 50, rerank of the fused top 20) failed the gate: recall@5 0.833 on
  the Finnish questions, reranked. Every miss (5 Finnish, 3 Swedish) had the same cause: the
  vector stage ranked the accepted wording 1–16, the OR-ed FTS query didn't find it, and the
  fusion put it at 21–40, outside the rerank window. FTS alone ranks an accepted wording in its
  top 10 for 14 of 30 Finnish questions; its ranks 11–50 mostly add sections that outrank
  vector-only hits.
- Tuned: **FTS top 10** (from 50) and **k = 5** (from 60); vector top 50 and the rerank window
  of 20 stay. Recorded: recall@5 0.967 Finnish reranked (MRR 0.892), 1.000 Swedish; the fused
  order, which is served when the reranker is unavailable, 0.767 Finnish (0.667 before). Also
  run live and not taken: FTS top 10 at k = 60 (0.967, fused 0.533) and a rerank window of 40
  at the old values (0.967, fused 0.667, twice the reranked text per search, and `k` would
  have needed separating from the window). A sweep of k (1–60) and the FTS count (10–50) on the
  replayed stages, with no rerank call, picked the candidates; k = 1 orders the fused list a
  little better still (0.833) but merely interleaves the stages, so 5 was taken.
- The one remaining miss, fi-02 (938/2014 § 4), is in the window and reranked at 18: the
  reranker's judgement, not the window.
- Reranking is worth its calls: against the vector stage alone (recall@5 0.933, recall@1 0.700,
  MRR 0.795 Finnish; recall@1 0.429 Swedish) it lifts recall@1 to 0.833 and MRR to 0.892, and
  Swedish recall@1 to 0.714, for about 0.0003 USD per search (estimated from the chunk
  lengths, not measured).
- The eval's query cassette is gzip-compressed (`evals/fixtures/llm/retrieval/queries.json.gz`).
  A recording also writes `outcomes.json` next to it, each question's ranks by stage and by
  accepted section; a replay that ranks differently exits 1, as the extraction eval does.

**2026-10-30 — The vector order when the reranker is unavailable (owner, task 5.17).**
- When the rerank call fails as unavailable (`ModelUnavailableError`: a connection error, a
  timeout, 408, 429 or 5xx after the retries), `search_corpus` serves the vector stage's order,
  not the fused order: the candidates the vector stage found by vector rank, then the FTS-only
  ones in fused order (`vector_order`). The order is built from the whole fused list, not only
  the rerank window, so a vector hit fused below the window is served; the first 20 make up
  `ordered`, since `k` is at most 20. Each hit keeps its rank at every stage and `reranked`
  stays false. A hit keeps the chunk the fusion chose (the FTS stage's when it ranked the
  section as high or higher), so the text shown may not be the chunk that earned the vector
  rank; the order and the eval count sections, not chunks. The statements of the fallback
  above (Decision, Consequences, the amendments of task 5.10 and 5.16) read as this order; the
  5.13b amendment's "fused order, which is served when the reranker is unavailable, 0.767" is
  the fused order's figure from before this change.
- Why: on the recorded run (`evals/reports/eval-retrieval-2026-10-29.md`) the vector stage alone
  ranks better than the fusion: recall@5 0.933 against 0.767 Finnish, 1.000 against 0.714
  Swedish. The tuned fusion (k = 5, FTS top 10) serves the rerank window, which the reranker
  orders well; without the reranker the FTS stage's noise costs more than it adds.
- Unchanged: a reranker answering keeps the reranked path, a `ModelRequestError` still fails
  the search, and an unavailable embedder still fails it (the embed call goes first, so a capped
  gateway fails the whole search; this covers rerank-only failures). The retrieval eval still
  fails a run with an unreranked question; its vector stage already measures this order.

**2026-11-10 — Parameters from sources outside the corpus (owner, phase 6 planning; accepted
2026-11-10 with ADR-0028).**
- Most amounts the rules need are not in the seven acts: the acts carry base-year figures that a
  yearly decree, notice or Kela's index review updates (938/2014 § 51, 1412/1997 § 9 a), the
  toimeentulotuki housing norms are in a Government decree (144/2024 and its yearly annex), and
  yleistuki's amount and earnings adjustment are in the Unemployment Security Act (1290/2002),
  which isn't in the corpus registry.
- A parameter now cites either a corpus section version (as before) or an **external source**:
  `source_kind` (`corpus` or `external`), and for an external source `source_title`,
  `source_url`, `source_published` (the date the source states, e.g. "Sivu päivitetty
  26.9.2026"), `source_read_on` and `source_snapshot` (a path under
  `evals/fixtures/reference/`). `source_section_version_id` becomes nullable; a check constraint
  requires exactly one of the two kinds' fields. Migration 0011 (task 6.1).
- `seed_parameters` refuses an external entry whose quote isn't in its snapshot (whitespace
  normalised) or whose value isn't in the quote, as it already does for the corpus. The
  snapshots are committed excerpts fetched once (`evals/fixtures/reference/README.md`); a newer
  source is a new snapshot and a new parameter period, never an edit.
- Served only once reviewed, unchanged. The phase 6 seed was reviewed by the owner in the
  planning session (2026-11-10, `docs/tasks/phase-6.md`, decision D12), so it is written with
  `reviewed_by` and `reviewed_on` set.
- Tables (municipality groups, the decree's housing norms per municipality) are not parameters:
  they are generated reference data in `engines/rules` (ADR-0028).
