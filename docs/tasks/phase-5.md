# Phase 5 — Legal corpus

Goal: seven Finnish acts, in Finnish and Swedish, ingested from the Finlex open data API with
every consolidated version Finlex lists, stored as section versions with their own validity, so
`get_section` answers "what did this section say on this date" deterministically; hybrid search
(Postgres FTS and pgvector, rank fusion, a local reranker) finds the right sections for everyday
questions; references between sections, a small sourced parameter table and the deadline table's
sources are linked to the corpus. Nothing is shown to users yet (phase 7 cites, phase 8 shows).
Spec: `docs/implementation-plan.md` → Phase 5, Data model v1 (legal corpus), Model roles
(`raindeer-embed`, `raindeer-rerank`); `docs/product-concept.md` → Legal knowledge pipeline (RAG):
what makes legal RAG different, corpus layers, ingestion, retrieval tools, storage, build order.
Decisions: ADR-0005, ADR-0006, ADR-0007, ADR-0008, ADR-0012, ADR-0013, ADR-0014, ADR-0017,
ADR-0018 (sources as text until this phase), ADR-0020 (corpus model, Finlex ingestion, section
versions, corpus write path), ADR-0021 (chunks, hybrid search, reranker, parameters, eval).
Branch: `phase-5/legal-corpus`, from `main` after the phase 4 merge (PR #6). Assumed as in
phase 4: one developer, one branch, `STATUS.md` updated on it (owner to say otherwise).

Acts (owner, 2026-10-24): hallintolaki 434/2003, laki yleisestä asumistuesta 938/2014, laki
toimeentulotuesta 1412/1997, yleistukilaki 48/2026 (the plan's four), and the deadline table's
laki säädettyjen määräaikain laskemisesta 150/1930, laki sähköisestä asioinnista
viranomaistoiminnassa 13/2003, laki Kansaneläkelaitoksesta 731/2001. Languages `fin` and `swe`.

Phase done when:
- [x] The seven acts in both languages, with every consolidated version the Finlex API lists, are
  ingested through the corpus commands from the recorded fixtures, each raw XML stored once in
  the `corpus` bucket; a second sync writes nothing, and a fixture with one changed section adds
  only that section version (tests) (task 5.14: `test_phase5_flow.py` and 5.7's
  `test_every_fixture_syncs_once_and_a_second_run_writes_only_events`,
  `test_a_changed_section_text_adds_one_wording_and_supersedes_one`; the tests store the XML under
  the bucket's keys in memory, the S3 store has its `seaweedfs` tests, the dev bucket was filled by
  the owner's syncs of 2026-10-27/28)
- [x] `get_section` returns the right wording for past dates: at least 15 table-driven cases
  with derivations from Finlex's amendment data, including 938/2014 § 38 on 31.12.2026 and on
  1.1.2027, a section unchanged since enactment, a section amended more than once, a repealed
  section, a Swedish case and a date before the section's earliest known wording (`not_covered`);
  the consistency check against every consolidated version passes, or each disagreement is listed
  and signed off by the owner (task 5.14: 30 cases in `tests/corpus/cases/*.yaml`, checked by
  `test_the_cases_cover_the_phase_criterion` and on the database by
  `test_the_table_cases_pass_through_get_section_on_the_database`; § 38 on both dates also in
  `test_phase5_flow.py`; the 42 disagreements signed off 2026-10-27 (5.4), the 24 flags of rules
  (A) and (B) on 2026-10-30 (5.7))
- [x] Retrieval eval: recall@5 ≥ 0.9 on the 30 Finnish questions with the reranked pipeline,
  report committed (`evals/reports/eval-retrieval-<date>.md`) with recall and MRR per stage and
  language, the Swedish questions reported; the questions were signed off before the search was
  tuned (task 5.13b, 2026-10-29: 0.967 on Voyage, `evals/reports/eval-retrieval-2026-10-29.md`;
  questions signed off the same day before the tuning)
- [x] `raindeer-rerank` is mapped to a local reranker; the smoke suite's rerank checks pass live
  and are recorded; the client's rerank call is verified against it (route, response shape,
  reported model) — from 5.16 a hosted reranker or none (re-plan 2026-10-28) (5.5: the local
  `bge-reranker-v2-m3`, `evals/reports/smoke-models-2026-10-27-rerank.md`; 5.16b: Voyage
  `rerank-2.5`, both rerank checks pass live in `evals/reports/smoke-models-2026-10-29.md`, cassettes
  recorded again; the search reranks on the replayed answers in `test_phase5_flow.py`)
- [x] `citations.section_version_id` has its foreign key to `section_versions` (migration 0007;
  task 5.1, applied to the dev database 2026-10-26)
- Deferred (re-plan 2026-10-28, task 5.12): every Finlex `LegalSource` of the deadline table
  resolves to a section version that was in force on its `checked_on` date and contains its
  quoted words; a deadline's provenance shows those section versions (tests)
- Moved to phase 6 (re-plan 2026-10-28, task 5.11): the parameter table holds three to five
  parameters from the ingested acts, each with its source section version and quote, signed off
  by the owner; `get_parameter` serves only reviewed rows (tests)
- [x] Every alias runs on a hosted provider within the budget caps, the retrieval eval recorded on
  the hosted embedding and rerank models (task 5.16, ADR-0022; re-plan 2026-10-28) (5.16b: every
  alias live on the development mapping, 1.61 of 15 USD; 5.13b: the retrieval eval recorded on
  `voyage-4` and `rerank-2.5`, 2026-10-29)
- [x] No model call in ingestion except embeddings; corpus tables are written only by the corpus
  commands (test); the pure modules (`corpus.akn`, `corpus.history`, `corpus.references`,
  `corpus.chunking`) pass a purity test; mypy strict covers `raindeer.corpus.*` and
  `raindeer.commands.corpus.*`; tests and CI never call Finlex or a model (task 5.14:
  `sync_statute` takes no model client, only `embed_chunks` an embedder; the sync modules
  (`corpus.ingest`, `ingest_refs`, `ingest_chunks`, `commands.corpus.ingest_statute`) import no
  `raindeer.llm`, checked by grep, not by a test; `test_corpus_write_path.py` for the write path,
  `test_corpus_pure.py` for the pure modules; the strict
  overrides in `backend/pyproject.toml` list `raindeer.corpus.*` and `raindeer.commands.*`;
  `tests/conftest.py` makes every real `httpx2` transport fail the test, and the Finlex client
  and the gateway both use `httpx2`)
- [x] ADR-0020 and ADR-0021 accepted by the owner; `just lint test` and CI green; owner ran
  `just migrate` (migration 0007) — both ADRs accepted 2026-10-24, migration 0007 run 2026-10-26,
  `just lint test` green locally (task 5.14, 2026-10-30: 5,543 backend tests); CI: merged as PR #7 (`cfb6aba`, 2026-10-31), which `main`'s branch protection allows only with `backend` and `frontend` green (the run itself not read by the agent: no `gh`); the backend job's timeout raised to 30 minutes first (`14e5501`)

Who runs what: Finlex is public and needs no key, so any developer can record the Finlex
fixtures (5.2; a network call with approval). Live model calls run on the owner's machine only
(ADR-0012 amendment): recording the corpus embeddings (5.9), the reranker's smoke run (5.5) and
the eval's recordings (5.13); everyone else replays the cassettes. The owner sets up the
reranker on Unraid (5.5), restarts SeaweedFS for the `corpus` bucket (5.2), runs `just migrate`
(5.1) and signs off the validity flags (5.4, 5.7), the eval questions (5.6), the reference rules
(5.8) and the parameter seed (5.11). A lawyer's review of the validity rules comes before
staging, as for the deadline table.

Re-plan (owner, 2026-10-28): rAIndeer is a university project, tested with artificial data and
not deployed, so there is no lawyer's review; the owner's sign-offs stay. From task 5.16 the
models are hosted, so any developer with the gateway key can record (within the budget caps);
5.11 moves to phase 6 and 5.12 is deferred.

Not in this phase:
- Kela etuusohjeet, government proposals (HE), case law, PTV and authority pages, with their
  licence checks → after phase 7, by the build order (concept); `expand` follows sections only;
- a daily Finlex poll with change alerts for rules and golden tests → phase 9 (ADR-0020); phase 5
  syncs by command;
- the verifier, citations created for claims, the explainer's use of `legal_basis` → phase 7;
  showing passages and the Finlex link in the UI → phase 8;
- the parameters phase 6's rules need (decrees, Kela's indexed amounts) → phase 6, after the
  rules-engine spike (owner, 2026-10-24);
- a hosted embedding or rerank provider, and a "public text" type for the egress check →
  a new ADR if ever needed (ADR-0021) — now task 5.16 and ADR-0022 (re-plan 2026-10-28);
- Voikko lemmatisation or ParadeDB → only if the eval shows FTS failing where the reranked
  pipeline can't make up for it (ADR-0005);
- recomputing stored deadlines or showing deadline sources to users → later (ADR-0018).

Order: 5.1 and 5.2 in parallel; 5.5 any time (owner present) → 5.3 (needs 5.2's fixtures) and
5.6 (needs the fixtures' texts) → 5.4 (needs 5.3) → 5.7 (needs 5.1, 5.2, 5.4) → 5.8, 5.9 and
5.11 in parallel (need 5.7) → 5.15 (needs 5.8, 5.9) → 5.10 (needs 5.5, 5.8, 5.9, 5.15) → 5.12
(needs 5.10) and 5.13 (needs 5.6, 5.10) → 5.14.
Re-plan (owner, 2026-10-28): 5.15 → 5.10 → 5.16 (hosted models; embed and rerank before the
eval is recorded) → 5.13 (needs 5.6, 5.10, 5.16) → 5.17 (owner 2026-10-30) → 5.14 → merge to
`main`. 5.11 moves to phase 6, 5.12 is deferred. Then phases 7 and 8 in parallel
(`docs/implementation-plan.md`).
5.6's questions are signed off before 5.13 tunes the search (moved from 5.10 on 2026-10-29: 5.13
now runs after 5.16, and the tuning needs its runner). "Parallel: yes" marks tasks whose
contracts are fixed and whose files are disjoint, if a second worktree is used.

---

## 5.1 Corpus domain, schema and migration 0007
Status: done (owner ran `just migrate`, 0006 and 0007, 2026-10-26)
Depends on: phase 4 merged (PR #6); owner: ADR-0020 and ADR-0021 accepted; `pgvector`
(runtime) approved
Suggested model: opus high
Parallel: yes (with 5.2 and 5.5)

- Tests first. `domain/corpus.py` (pure): `StatuteId` (`938/2014`), `SectionKey` (`38`, `8a`,
  chapter-prefixed where an act restarts numbering), `Language` (`fin`, `swe`), `LegalDocument`,
  `LegalVersion`, `LegalSection`, `SectionVersion` (validity, flags), `SectionRef`, `Chunk`,
  `Parameter`, `CorpusEvent`; the static statute registry `corpus/statutes.py` (the seven acts,
  titles in both languages, benefit tags: housing allowance, yleistuki, toimeentulotuki,
  procedure).
- Migration 0007: `CREATE EXTENSION vector`; the tables of ADR-0020 and ADR-0021
  (`legal_documents`, `legal_versions`, `legal_sections`, `section_versions`,
  `section_version_sources`, `section_refs`, `chunks` with the generated `tsv` and
  `vector(1024)`, `parameters`, `corpus_events` with an append-only trigger like `events`);
  indexes (GIN on `tsv`, HNSW cosine on `embedding`, validity lookups); the foreign key
  `citations.section_version_id` → `section_versions.id` (the migration refuses with a clear
  message if a citation row points nowhere, rather than deleting it).
- `db/repositories/corpus.py`: reads for the tools, writes used only by the corpus commands
  (5.7). `pgvector` added (runtime), capped at the minor version.
- Existing tests that store a `Citation` get a seeded section version. The plan's data model
  table (legal corpus) is updated to ADR-0020's tables.

Files: `backend/src/raindeer/domain/corpus.py`, `backend/src/raindeer/corpus/statutes.py`,
`backend/src/raindeer/db/models/corpus.py`, `backend/src/raindeer/db/repositories/corpus.py`,
`backend/src/raindeer/db/migrations/versions/0007_legal_corpus.py`, `backend/pyproject.toml`,
`backend/uv.lock`, `docs/implementation-plan.md`, tests

Done when:
- [x] Domain tests: key normalisation (`8 a §` → `8a`, `49 c §` → `49c`), statute id parsing,
  validity invariants (`valid_from` < `valid_to`), a parameter without a reviewer can't be served
  (`tests/domain/test_domain_corpus.py`, 2026-10-26)
- [x] Migration 0007 upgrades and downgrades on the test database; a raw insert outside a
  generated `tsv` gets one; `UPDATE` and `DELETE` on `corpus_events` are refused
  (`tests/db/test_db_corpus.py`: `test_corpus_migration_down_and_up`,
  `test_a_raw_chunk_insert_gets_its_tsv`, `test_corpus_events_are_append_only`; the existing
  `test_migration_matches_the_models` and the downgrade to 0001 pass)
- [x] A citation can't point at a missing section version (test); the phase 1–4 tests pass
  with the seeded section version (`test_a_citation_cant_point_at_a_missing_section_version`,
  `test_the_migration_refuses_a_citation_that_points_nowhere`; full suite below)
- [x] mypy strict lists `raindeer.corpus.*`; `just lint test` green; owner ran `just migrate`
  — mypy and `just lint test` done (3940 passed, 9 skipped; frontend green, 2026-10-26); the
  owner ran `just migrate` 2026-10-26 (0005 → 0006 → 0007; the dev database checked at 0007 with
  the nine corpus tables, the citation foreign key and the `corpus_events` trigger)

Notes:
- Owner at the plan (2026-10-26): chapter-prefixed keys `3:12a` (`3 a luku`, `12 a §`); titles
  copied from Finlex's `docTitle` of the 14 `latest` versions (read 2026-10-26; 150/1930 in
  Swedish is "Lag om beräknande av laga tid", yleistukilaki "Lag om allmänt stöd"); 434/2003,
  150/1930, 13/2003 and 731/2001 tagged `procedure`; additions beyond the ADR text:
  `chunks.content_hash`, a `valid_period` CHECK on `section_versions` and `parameters`,
  TRUNCATE refused on `corpus_events` too, the downgrade keeps the `vector` extension (owned by
  the superuser on dev, from `init.sh`), `legal_versions` unique on `source_hash`.
- Validity is half-open, `[valid_from, valid_to)`: `valid_to` is the next wording's
  `valid_from` (ADR-0020), so `in_force_on(valid_to)` is false and `valid_from < valid_to` holds.
- Key and id normalisation collapse any Unicode whitespace (U+2009, U+00A0, U+202F) to one
  space, then allow at most one space between the parts and none inside a number (`2 3 §` and
  `93 8/2014` are refused); a section or chapter number has at most two letters.
  `version_number_of`/`statute_of_version` map `836/2024` ↔ `20240836` (every version seen on
  Finlex has 8 digits).
- `legal_documents` stores the titles as `title_fin` and `title_swe`; `subsections` as JSONB.
  pgvector stores float32, so the repository reads vectors back as the stored float32 values
  (`array("f")`), not the doubles written.
- For 5.4 and 5.11: nothing in the database stops two non-superseded wordings of one key, or two
  reviewed periods of one parameter, from overlapping; `section_version_in_force` and
  `reviewed_parameter` raise `MultipleResultsFound` then (documented). An exclusion constraint
  would need `btree_gist` (a new dependency, an ADR).
- `pgvector` 0.5.1 (`>=0.5.1,<0.6`, released 2026-10-09; no numpy dependency, ships `py.typed`).
- The test database was moved from 0005 to 0006 to draft the migration with autogenerate (the
  test session migrates it to head anyway).
- Review (`reviewer`): nothing blocking; applied: a second statute in the point-in-time test
  (fails when the statute filter is dropped, checked by hand), a float32 round-trip case, a test
  model name instead of `bge-m3` (rule 4), the docstrings above, `get_legal_section` for the
  identity lookup, TEST marks on the chunk texts, refusing spaces inside numbers. Not done (nits):
  a shared base for `Statute` and `LegalDocument`; indexes on
  `section_version_sources.legal_version_id` and `citations.section_version_id` (small tables).

---

## 5.2 Finlex client, snapshot store and recorded fixtures
Status: done
Depends on: owner: ADR-0020 accepted; restart SeaweedFS after the entrypoint change (`corpus`
bucket)
Suggested model: sonnet medium
Parallel: yes (with 5.1 and 5.5)

- `corpus/finlex.py` on `httpx2`: list a statute's consolidated versions per language (paging
  at 10), fetch one version's XML (`{lang}@{version}`), `User-Agent` from
  `RAINDEER_FINLEX_USER_AGENT`, gzip, one request at a time with a pause, 429 and 5xx retried
  with backoff honouring `Retry-After`, typed errors without response bodies in messages.
- `corpus/snapshots.py`: `CorpusSnapshotStore` (`put` if absent, `get`) on S3 with the
  `documents` store's client setup, and an in-memory fake; key
  `finlex/{year}/{number}/{lang}@{version}/{sha256}.xml`; a different body under an existing key
  is refused. SeaweedFS entrypoint creates the `corpus` bucket; `.env.example` documents
  `RAINDEER_S3_CORPUS_BUCKET` (default `corpus`) and the user agent.
- `just corpus-fixtures`: fetches every version of the seven acts in `fin` and `swe` into
  `evals/fixtures/corpus/finlex/{year}-{number}/{lang}@{version}.xml.gz` with a manifest
  (version list, SHA-256 of each XML, fetch date). Run once in this task (live, public data).
- Client tests on `httpx2.MockTransport`: paging, retry on 429 with `Retry-After`, gzip, the
  header, a 404 for an unknown version; store tests on the fake and, `storage`-marked, on SeaweedFS.

Files: `backend/src/raindeer/corpus/finlex.py`, `backend/src/raindeer/corpus/snapshots.py`,
`backend/src/raindeer/config.py`, `infra/compose/seaweedfs/entrypoint.sh`,
`infra/compose/.env.example`, `justfile`, `evals/fixtures/corpus/finlex/**`, tests

Done when:
- [x] Fixtures committed for all seven acts in both languages, every listed version, with the
  manifest; total size recorded in Notes
- [x] The client and store tests above pass; no test calls Finlex
- [x] The `corpus` bucket exists after a SeaweedFS restart (owner) and a snapshot round-trips
  (`storage` test)
- [x] Versions Finlex lists but can't serve, and the oldest version per act, are recorded in Notes
- [x] `just lint test` green

Notes:
- Probed in planning (2026-10-24): Finnish versions listed from about 2015: 434/2003 9,
  938/2014 20, 1412/1997 28, 48/2026 4 (`fin@` plus three); `latest` works; the API states no
  licence (statutes aren't protected by copyright; the owner checks the terms before staging).
- Probed at the start of the task (2026-10-26, OpenAPI and three read-only calls). The listing
  is `.../statute-consolidated/list` with `documentNumber`, `startYear`, `endYear`, `format=json`,
  `page` and `limit` (at most 10). It answers `[{akn_uri, status}]` with both languages mixed and
  unsorted. A full page is followed by an empty one. The client keeps only the statute and
  language asked for and sorts by version.
- Versions answer gzip with `application/xml`, without an XML declaration. An unknown version
  answers 404.
- Fixtures recorded 2026-10-26 (`just corpus-fixtures`, user agent `raindeer-corpus/0.1`): 156
  versions (78 per language), none unavailable, no retries. Total 3.07 MB compressed (3.3 MB on
  disk), against ADR-0020's 2–3 MB estimate. Finnish and Swedish list the same versions. Every
  listing status is `MODIFIED`.
- Versions per act, with the oldest and newest (same in both languages):

  | Act | Versions | Oldest | Newest |
  |---|---|---|---|
  | 13/2003 | 5 | 20160534 | 20260211 |
  | 1412/1997 | 28 | 20150815 | 20260895 |
  | 150/1930 | 1 | 20050128 | 20050128 |
  | 434/2003 | 9 | 20150801 | 20250541 |
  | 48/2026 | 4 | the enacted text (`@`) | 20260633 |
  | 731/2001 | 11 | 20151030 | 20251057 |
  | 938/2014 | 20 | 20151672 | 20260632 |

  Only 48/2026 lists its enacted text.
- For 5.7: the enacted text's version is empty (`fin@`), but `LegalVersion.version_number`
  (5.1) requires 8 digits. Finlex also serves 48/2026 as `fin@20260048`, the act's own number,
  with the same size; byte equality was not checked. Options are to map `""` to the act's own
  version number or to widen the field. Decide in 5.7.
- `storage/s3.py`: the client setup moved into `s3_client(settings)`, and `_translate` became
  `translate_error`, so `S3CorpusSnapshotStore` shares both. `S3DocumentStore` is unchanged.
- The store's S3 tests carry the repo's `seaweedfs` marker; the task text says `storage`. They
  write fresh keys and delete them afterwards with their own client, because the store has no
  delete. `put` reads before writing; two writers could race, but the corpus is synced by one
  command.
- The fixtures are public statute texts, not personal data, so they carry no TEST marking
  (AGENTS.md rule 5): a marker would change their hashes.
- Review applied (reviewer, nothing blocking). 3xx is now refused instead of read as an answer. A
  body that doesn't decompress is a `FinlexResponseError`, not retried. `Retry-After` accepts
  ASCII digits only. The manifest date is Helsinki's.
- Review items deferred:
  - The listing is fetched once per language, so it is requested twice; it could be split.
  - `UnsupportedProtocol` and `ProxyError` are retried like other transport errors.
  - The version pattern is defined in both `finlex.py` and `snapshots.py`. Merge them when 5.7
    settles the enacted text's version.
- SeaweedFS restarted 2026-10-26 with `docker restart raindeer-seaweedfs-1`, approved by the owner.
  `docker compose ... restart seaweedfs` refused to run: Compose found
  `RAINDEER_NOTIFIER_CLIENT_SECRET` without a value in `infra/compose/.env`. The bind-mounted
  entrypoint ran and logged `created bucket corpus` (owner `raindeer`).
- The 16 `seaweedfs` tests pass, and the `corpus` bucket holds no test objects afterwards.
  `just lint test` is green: 4163 passed, 9 skipped, frontend green.

---

## 5.3 Akoma Ntoso parser
Status: done
Depends on: 5.2 (fixtures); owner: `lxml` (runtime) and `types-lxml` (dev) approved
Suggested model: opus high
Parallel: yes (with 5.1, once 5.2's fixtures exist)

- Tests first. `corpus/akn.py`, pure (bytes in, frozen models out; `lxml` with entity resolution
  and network access off): statute metadata (id, title, language, version number, date
  consolidated, the statute's entry into force and its editorial note, `amendedBy` with each
  act's version number, entry-into-force date and notes, repealed acts); sections in document
  order with key, label, chapter label and heading, heading, subsections' text (references kept
  as their text), `eId`, `original_version`; a note of a later entry into force before a section
  ("… tulee voimaan 1.1.2027. Aiempi sanamuoto kuuluu:") parsed into a `pending_from` date on the
  section before it; repealed-section markers; `<ref>` targets to other acts (`#sec_81` →
  section key).
- Detects an act that restarts section numbers per chapter and keys its sections by chapter.
- Every fixture parses; unknown elements inside a section are kept as text and counted, not
  dropped silently.

Files: `backend/src/raindeer/corpus/akn.py`, `backend/tests/corpus/test_akn.py`,
`backend/tests/corpus/fixtures/**` (small extracts if needed), `backend/pyproject.toml`,
`backend/uv.lock`

Done when:
- [x] 938/2014 `fin@20260632`: § 38 parsed twice, the 632/2026 wording pending from 2027-01-01
  and the earlier wording current; § 4 `original_version` 20240836; § 3 `original`; the
  `amendedBy` list with 53/2026 in force 2026-05-01 and 632/2026 in force 2027-01-01
  (`tests/corpus/test_corpus_akn.py`: `test_section_38_is_parsed_twice_pending_and_current`,
  `test_original_versions_of_amended_and_unchanged_sections`,
  `test_amended_by_lists_each_act_with_its_entry_into_force`; Swedish in
  `test_swedish_section_38_is_split_the_same_way`)
- [x] Every fixture of both languages parses without error; the count of unknown elements per
  act is reported in Notes and is zero inside section text, or each kind is listed
  (`test_every_fixture_parses`, 156 versions; counts in Notes: zero everywhere)
- [x] For each version, the Finnish and Swedish texts have the same section keys, or the
  differences are listed in Notes (`test_finnish_and_swedish_have_the_same_section_keys`: keys
  equal in all 78 versions; dated wordings differ in six, listed in Notes)
- [x] A repealed section and a cross-act reference with a section fragment are parsed (tests)
  (`test_a_repealed_section_is_marked`, `test_a_pending_repeal_comes_before_the_wording_in_force`,
  `test_the_pending_wording_keeps_its_cross_act_reference`,
  `test_references_to_other_acts_carry_their_section_and_chapter`)
- [x] `just lint test` green (2026-10-26, after the review fixes: ruff and mypy clean over 225 files, 4438 passed, frontend green)

Notes:
- Seen in planning (2026-10-26): section numbers mix a thin space (U+2009) and a plain space
  before `§` (`1\u2009§`, `2 §` in 938/2014 `fin@latest`); key normalisation (5.1) and the parser
  treat any Unicode whitespace alike.
- Owner at the plan (2026-10-26): approved expanding validity notes below section level into
  whole-section wordings in this task. A survey of all 156 fixtures at the start found that
  Finlex dates subsections (`momentti`/`mom.`), points (`kohta`/`punkten`) and headings
  (`otsikko`/`Rubriken`, the earlier heading written in the note), not only whole sections; that
  temporary wordings (`väliaikaisesti … voimassa A–B`, `temporärt`) follow the same pattern; and
  that a repeal can be pending ("5 c § on kumottu …, joka tulee voimaan 1.1.2017. Aiempi
  sanamuoto kuuluu:", inside the section; in Swedish inside its subsection).
- `parse_statute(xml) -> ParsedStatute` (frozen pydantic). Per section element the parser gives:
  a base wording (every dated part in its earlier form, added parts left out), one wording per
  pending date with every pending change up to that date (`pending_from`), one per temporary
  period on top of the pending changes in force at its start (`temporary_from`, `temporary_to`).
  `ParsedStatute.wordings(key)` orders them base, pending, temporary, unread; `sections` keeps
  document order (Finlex shows the newer wording first).
- A note is a validity note when it names a section, subsection, point or heading the way these
  notes do, or gives an earlier wording; it must name the element right before it. Notes about
  other acts ("VarhaiskasvatusL 36/1973 on kumottu …, joka tulee voimaan 1.9.2018") stay plain
  notes on the section. Matching uses the number a reader sees (the `§` label, the point's
  `1)`, the subsection's position), not the eId: Finlex numbers the pending 2 mom. of 938/2014
  `fin@20240836` § 8 `subsec_1v20240836` (Swedish has `subsec_2`).
- Anything the parser can't pair or date goes to `ParsedStatute.unread_notes`, and the
  section's wordings get `validity_unread` (ADR-0020: "nothing is resolved silently"). Also
  flagged: a pending date inside a temporary period, overlapping temporary periods (no
  whole-section wording shows both), and sub-points (`a kohta`), which the note grammar doesn't
  name. None of these occur in the fixtures: zero unread notes, zero flagged wordings.
- For 5.4 (Needs owner review): a section's `original_version` and eId don't change when only a
  part is amended. In 871 section occurrences the section is `original` but a subsection or
  point is amended, and in 826 a part was amended by another act than the section.
  `ParsedSection.part_versions` holds the parts' versions; ADR-0020 takes `valid_from` from the
  section's `original_version`, which is too early for these. 5.4's plan should amend the ADR:
  a wording is valid from the latest amending act among the section and its parts.
- Chapter headings: a heading dated by a note keeps its earlier wording on every section, and
  the note is kept in each section's `notes` (2 per language: 1412/1997 ch. 3 renamed and
  ch. 3 a heading added by 815/2015). Finlex's amendment label in headings
  (`<ref href="#entryIntoForce_…">(9.12.2022/1023)</ref>`, 106 headings) is left out:
  editorial, not the law's words.
- Text rendering (5.4 hashes it): one line per intro, numbered point (`1) …`), paragraph of
  content and table row (cells joined by ` | `; only 938/2014 has tables, the housing cost
  limits), whitespace collapsed within a line. Repealed subsections stay as their marker text
  ("4 momentti on kumottu L:lla 29.12.2005/1218."), so positions keep their numbers. A repealed
  section's text is its marker, with `repealed=True`.
- References: `<ref>` to `/akn/fi/act/statute(-consolidated)/Y/N[#chp_C__sec_S…]` become
  `ActRef(statute_id, chapter, section, text, href)`; government proposals and
  `#entryIntoForce_…` links are not act references. Finlex ids with a suffix (`39-001`,
  rikoslaki 39/1889; `4-000`, 1734) are read as their number (inferred). 4,510 act references
  across the fixtures, 45 with a section fragment.
- No corpus act restarts section numbers per chapter (no number repeats across chapters);
  detection is tested on a TEST extract (`1:1`, `3a:12a`). 434/2003 has parts; 150/1930 has no
  chapters, no `inForce` and no amendment dates (6 amending acts without one).
- For 5.7: the enacted text `48/2026 fin@` states its own version as `FRBRversionNumber`
  `20260048` (both languages), so the parser's `version_number` is always 8 digits.
- Unknown elements: zero inside and outside sections in every act and language.
- Follow-up from 5.4 (owner, 2026-10-27): a subsection or point whose own text repeals it from a
  later date is a dated alternative like a section's pending repeal. The text reads "3 momentti
  on kumottu L:lla 9.12.2022/1023, joka tulee voimaan 1.1.2023. Aiempi sanamuoto kuuluu:" or "3
  mom. har upphävts genom L …, som träder i kraft …. Den tidigare formen lyder:", and the
  earlier part follows it. The base wording shows the earlier part. The pending wording shows
  the marker as later versions write it ("3 momentti on kumottu L:lla 9.12.2022/1023."), with
  the repealing act among its part versions, so it is the same wording as theirs. A marker
  that names another position, has no date or no earlier part after it is reported unread.
  Finlex writes a repealed point without a number, so a point without one is matched by its
  position. In the fixtures this occurs in 1412/1997 @20221023 §§ 1 and 24, both languages.
  A part whose own text gives an earlier wording ("Aiempi sanamuoto kuuluu", "Den tidigare
  formen lyder") but isn't a repeal this reads is reported unread instead of kept as text; a
  section's own repeal marker, which Swedish writes inside the subsection, is read with the
  section as before. This reports one marker: 1412/1997 swe § 9 in @20231242 and @20240847 ("4
  mom. gällde temporärt 1.1.2023–31.12.2023 genom L 1228/2022. Den tidigare formen lyder:"),
  pinned in `test_every_fixture_parses`. Every other fixture still has zero unread notes.
- Finnish and Swedish: section keys are equal in every version. The documents disagree on dated
  wordings in six versions (one language gives a wording and its note, the other doesn't; read
  in the XML): 1412/1997 @20190563 § 11 (Finnish only: 1172/2018 points 7 and 8 from 1.8.2019),
  @20221228 and @20230411 § 11 (Finnish only: 984/2022's temporary points 8 and 9,
  9.12.–31.12.2022); 938/2014 @20170012 and @20170479 § 5 (Swedish only: 12/2017 from 1.3.2017)
  and @20170012, @20170479 and @20170480 § 13 (Swedish only: "13 § träder i kraft 1.9.2015").
  The test pins this list, so a new disagreement fails.
- Per act, all versions of both languages (wordings / pending / temporary / repealed):
  13/2003 258/4/0/26; 1412/1997 3,649/685/32/280; 150/1930 14/0/0/0; 434/2003 1,552/10/0/0;
  48/2026 444/4/0/2; 731/2001 842/16/0/0; 938/2014 2,380/113/2/16.
- Safety: `lxml` with entity resolution, DTD loading and network off; a DOCTYPE is refused;
  every `ValueError` while reading is an `AknParseError`. Dependencies `lxml` 6.1.3
  (`>=6.1.3,<6.2`) and `types-lxml` 2026.2.16 (`<2026.3`, dev; it brings `beautifulsoup4`,
  `soupsieve`, `cssselect`, `types-html5lib`, `types-webencodings` into the dev lock).
- The test file is `tests/corpus/test_corpus_akn.py` (the repo's `test_corpus_*` naming), not
  `test_akn.py`. Hand-written extracts are inline in the tests, marked TEST.
- Review (`reviewer`): blocking items fixed: notes inside points weren't scanned, and a
  validity note with no section before it was dropped; both are now reported (regression
  tests). Also applied: a paired note without a readable date is listed in `unread_notes`; a
  pending date inside a temporary period or overlapping periods flag the section; every
  fixture is asserted to have no flagged wording; bad dates raise `AknParseError`; fragments
  with trailing parts keep their section; chapter-heading notes stay on the sections. Not done
  (noted in code): chained alternatives of one part (2028, 2027, current) are reported unread,
  not paired; a section moved between chapters would switch the act to chapter keys.

---

## 5.4 Section history and validity
Status: done
Depends on: 5.3
Suggested model: opus xhigh

- Tests first. `corpus/history.py`, pure: from all parsed versions of one statute in one
  language, the distinct section versions (by key, `original_version` and content hash) with
  `valid_from`, `valid_to` and flags, following ADR-0020: the amending act's entry into force;
  a staggered date from a note naming the section; `temporary` and `validity_uncertain` where a
  note can't be read; `valid_to` from the next wording or the repeal; `not_covered` before the
  earliest known wording.
- The consistency check: for every consolidated version, the section versions in force on its
  amending act's entry-into-force date equal the texts that version shows as current (pending
  wordings excluded); disagreements returned as data, not raised.
- Table-driven cases `backend/tests/corpus/cases/*.yaml`, each with statute, language, section,
  date, the expected wording's `original_version` (or `not_covered` / repealed) and a one-line
  derivation from the fixture's `amendedBy` data; at least 15 (the phase criterion's list).
  Hypothesis: for any date, at most one section version of a key is in force; validity periods
  of one key never overlap.
- The purity test covers `corpus.akn` and `corpus.history` (standard library, `lxml`,
  `raindeer.domain`, pydantic; no I/O, no clock).

Files: `backend/src/raindeer/corpus/history.py`, `backend/tests/corpus/test_history.py`,
`backend/tests/corpus/cases/**`, `backend/tests/corpus/test_corpus_pure.py`

Done when:
- [x] At least 15 cases pass, covering the phase criterion's list (30 cases in
  `tests/corpus/cases/*.yaml`; `test_the_cases_cover_the_phase_criterion` checks the count and the
  coverage tags, including 938/2014 § 38 on 31.12.2026 and 1.1.2027)
- [x] The consistency check runs over every fixture; its result per act is in Notes, and every
  disagreement and flagged section version is listed under "Needs owner review" in `STATUS.md`
  (pinned in `test_the_consistency_check_over_every_fixture` and
  `test_flagged_and_unplaced_wordings_over_every_fixture`)
- [x] Hypothesis properties pass; the purity test fails on a hand mutation (an import of
  `raindeer.db` in `history.py`: two failures, the import check and the runtime check; reverted)
- [x] `just lint test` green (see the last note)

Notes:
- Owner at the plan (2026-10-27), ADR-0020 amended:
  - `valid_from` comes from the latest act among the section's `original_version` and
    `part_versions` (rule B).
  - Temporary wordings are an overlay. The task's property "at most one section version in force
    on a day" becomes: at most one permanent and one temporary; periods of each kind never
    overlap. `in_force` prefers the temporary wording, and 5.10's lookup must as well.
  - On a same-day tie, the wording shown in the newest version wins, then the one shown first.
  - A wording without dates falls back to the first version that shows it, flagged.
- Prototype at planning, all fixtures, naive check: rule A (the section's own version) gave 46
  disagreements in 434/2003 fin, 162 in 938/2014 fin and 447 in 1412/1997 fin. Rule B gave 10,
  37 and 273. The rest came from the check's definition, so the check replays in publication
  order: a version is compared on its own act's entry into force with the history of it and the
  versions before it. Finlex consolidates by publication; a later-published act with an earlier
  entry into force isn't in an earlier version.
- `corpus/history.py` (pure, mypy strict):
  - `build_history(versions)` → `StatuteHistory`, in any order. Each `HistoricalWording` carries
    `WordingId` (key, `original_version`, content hash), label, part versions, chapter label and
    heading, heading, subsections, refs, `valid_from`/`valid_to`, `temporary`,
    `validity_uncertain`, `repealed`, `superseded_by` and `sources` (version number and eId).
    Text fields come from the newest version showing the wording. `unplaced` lists wordings with
    no period.
  - `StatuteHistory.in_force(key, day)` returns a running temporary wording, else the permanent
    one, else `NOT_COVERED`. A key no version shows is also `NOT_COVERED`.
  - `check_consistency(versions)` → `ConsistencyReport` (keys checked, versions without a date,
    disagreements of kind `shown_before_in_force`, `shown_superseded` or `different_wording`).
- Content hash: SHA-256 of the JSON `[heading, subsections, repealed]`. The chapter heading is
  left out, as context rather than the section's words, so a renamed chapter doesn't make new
  wordings. 5.7 stores this hash; `tests/corpus_support.content_hash` (5.1's seed helper) hashes
  differently and is only a TEST seed.
- Dates:
  - A wording's note date (`pending_from`) wins over its acts. 1412/1997 § 7 b: 847/2024 is in
    force 1.1.2025, but its 7 b change has "tulee voimaan 1.2.2025".
  - Otherwise the latest act among its `original_version` and `part_versions`. An act's date is
    replaced by a staggered date from that act's entry-into-force note naming the section. The
    corpus has one such note: 938/2014 "13 § 1.9.2015".
  - A note that can't be read flags the act's wordings, as do two versions giving an act
    different dates (none in the fixtures).
  - The enacted text's own version (48/2026 `20260048`) is dated by the statute's entry into
    force.
- Found in the fixtures and handled with their own flagged rule (ADR-0020 amendment), the third
  after the review:
  - 1412/1997 fin shows seven repeal markers as `original` for years, fixed by Finlex in 2026.
    The marker is dated by the act its text names ("L:lla 26.6.2015/815").
  - The same words shown with different part versions over time are dated by the newest
    version's. In 1412/1997 § 1, Finlex dropped 1023/2022's part version in @20221228 to
    @20250774.
  - A wording whose text holds a validity note is flagged: "Aiempi sanamuoto kuuluu", "Den
    tidigare formen lyder", or a repeal note with a future "tulee voimaan" / "träder i kraft".
    The 5.3 parser read whole-section repeal notes but not subsection ones ("3 momentti on
    kumottu L:lla 9.12.2022/1023, joka tulee voimaan 1.1.2023. Aiempi sanamuoto kuuluu:"), so
    such a note stayed a line of the base wording's text. This first served 1412/1997 fin § 1
    (1.9.2001–31.12.2022; the wording shown only in @20221023 won the tie over the clean one
    shown in 17 versions) and fin § 24 (1.1.2017–31.12.2022), and both in Swedish as superseded
    copies. Repealed or expired parts' own markers ("4 momentti on kumottu L:lla
    29.12.2005/1218.", "9 kohta oli väliaikaisesti voimassa …") are text the parser keeps for
    numbering and aren't flagged.
  - Parser follow-up (owner, 2026-10-27, after the review): the parser now reads pending
    subsection and point repeals (5.3 notes). §§ 1 and 24 have a clean wording until
    31.12.2022 and the plain marker from 1.1.2023 in both languages; the flag stays as a safety
    net. Still flagged: 1412/1997 swe § 9 from 1.1.2023. Its marker is an expired temporary
    subsection followed by the earlier form ("4 mom. gällde temporärt 1.1.2023–31.12.2023 genom
    L 1228/2022. Den tidigare formen lyder:", @20231242 and @20240847). Finnish writes it
    without an earlier form. Not a repeal, so the parser reports it as an unread note instead
    of keeping it as text (review of the follow-up); the swe § 9 wordings of those two versions
    are `validity_unread`, and the replay counts them as 2 more disagreements.
- Results per act (both languages alike unless noted):

  | Act | Keys checked | Wordings fin/swe | Superseded | Temporary | Flagged | Disagreements fin/swe |
  |---|---|---|---|---|---|---|
  | 13/2003 | 127 | 40/40 | 1/1 | 0 | 0 | 1/1 |
  | 1412/1997 | 1,563 | 197/189 | 36/26 | 5/5 | 9/1 | 7/11 |
  | 150/1930 | 7 | 7/7 | 0 | 0 | 6/6 | 0 |
  | 434/2003 | 773 | 108/106 | 2/0 | 0 | 1/0 | 0 |
  | 48/2026 | 220 | 61/61 | 2/2 | 0 | 0 | 0 |
  | 731/2001 | 413 | 71/70 | 2/1 | 0 | 0 | 1/1 |
  | 938/2014 | 1,137 | 116/114 | 7/5 | 1/1 | 0 | 10/10 |

  - Wordings counts include superseded ones; 1412/1997 fin has one unplaced wording (§ 11, an
    empty period).
  - No version lacks a date. The disagreements, flags and the unplaced wording are listed under
    "Needs owner review" in `STATUS.md`.
  - The six Finnish–Swedish differences of 5.3 show up as follows. 1412/1997 swe @20190563 § 11
    (Swedish lacks the note) is shown before in force. 1412/1997 fin § 11 @20221228 and
    @20230411 is the unplaced wording. The 938/2014 § 5 and § 13 differences agree with the
    history: the note's date and the act's date are the same.
- Tests (`tests/corpus/test_corpus_history.py`, the repo's `test_corpus_*` naming instead of the
  task's `test_history.py`):
  - hand-built TEST versions, one per rule;
  - the 30 YAML cases;
  - invariants on every fixture: periods of each kind don't overlap; a superseded wording points
    at a served one with the same period; every wording a version shows is in the history or
    unplaced;
  - Hypothesis: random dates over the recorded histories (at most one permanent and one
    temporary wording in force, `in_force` agrees) and generated statutes (random acts out of
    publication order, whole, part, temporary, corrected and repealed changes; the invariants
    hold; the order of the versions doesn't matter).
  - Fixtures are parsed once per test session (`functools.cache`).
- Review (`reviewer`): blocking: wordings carrying unread validity notes were served unflagged
  and missing from the review list (fixed: the note-in-text flag above, listed in `STATUS.md`).
  Also applied:
  - 1412/1997 swe § 27 b stated plainly in the review list (see `STATUS.md`). A general flag for
    wordings a version contradicts was tried and dropped: comparing every version with the full
    history brings back the publication-order artefacts the replay avoids (it flagged 938/2014
    § 5 and dozens more).
  - Dead code in the temporary timeline removed (`_place` already rejects empty periods).
  - Hand-built tests for the act-date conflict, the same words shown as temporary and as
    permanent, `shown_superseded`, the note flag, the first dated version for the fallback and
    the enacted text's own number. Each failed on a hand mutation of its line.
  - A version giving an act another date: the newest version's date wins (still flagged).
  - The 7 b cases are tagged `pending_note`, not `staggered`; the generator also makes pending
    wordings.
  - 5.10's task text now carries the overlay consequence.
  Not done: flagging a tie winner shown in fewer versions than the wording it beats. In the
  fixtures that is mostly Finlex's own 2026 fixes winning, as intended (20 cases).
- `tests/corpus/test_corpus_pure.py` is the engines' checker with this package's allowlist
  (stdlib without I/O or clock, `hashlib`, `json`, `lxml`, Pydantic, `raindeer.domain`, the pure
  corpus modules), plus a fresh-interpreter check that importing `corpus.akn` and
  `corpus.history` loads no `db`, `config`, `finlex`, `snapshots`, HTTP or S3 modules. 5.8 and
  5.9 add their modules to `PURE_MODULES`.
- `just lint test` green after the review fixes (2026-10-27): ruff and mypy clean over 226 files,
  4571 backend tests passed, frontend green.
  After the parser follow-up (2026-10-27): 4583 backend tests passed, ruff and mypy clean,
  frontend green.
- Owner sign-off 2026-10-27 (with 5.3's parser choices): the history, the 42 disagreements, 23
  flagged, 1 unplaced and 85 superseded wordings approved as written (recounted at `88d633e`).
  Two flag rules go into 5.7: a permanent wording carrying a temporary act's part version
  (1412/1997 § 9) and Finnish and Swedish serving wordings of different acts on one day
  (1412/1997 § 27 b). 1412/1997 swe § 9 keeps its full text with the unread note, flagged.
  Phase criterion 2 stays open until `get_section` (5.10) serves the cases.

---

## 5.5 Reranker mapping and live rerank check
Status: done
Depends on: owner: ADR-0021 accepted; the reranker container (`bge-reranker-v2-m3`, TEI or
Infinity; Xinference in the end, see Notes) running on Unraid, its address in `RERANK_API_BASE` in `infra/compose/.env`; owner
present for the live run
Suggested model: sonnet medium
Parallel: yes (with 5.1–5.4)

- `infra/litellm/config.dev.yaml`: `raindeer-rerank` with the server's LiteLLM provider prefix
  and `api_base: os.environ/RERANK_API_BASE`, replacing the placeholder. ADR-0017's config test:
  the prefix counts as local only with that `api_base` (ADR-0021); a test for the refusal.
- Live: one rerank call through the gateway; check the route (`/v1/rerank` as the client calls
  it), the response shape against `_RerankResponse`, and whether a model is reported; fix the
  client or its fixture if they differ (a client change is a reviewed diff, not a workaround in
  the corpus code).
- Smoke suite: the rerank checks become required for `raindeer-rerank` (a Finnish query against
  three passages, the relevant one first; a Swedish one), recorded with `just smoke-models
  --record --alias rerank`.
- `docs/local-environment.md` (rerank row, VRAM or CPU use seen), the owner checklist's "one
  rerank call succeeds" item, and the 2.2 notes' open point closed.

Files: `infra/litellm/config.dev.yaml`, `infra/compose/.env.example`,
`backend/src/raindeer/llm/**` (only if the live check shows a mismatch),
`backend/tests/llm/test_external_aliases_config.py`, `evals/smoke/**`, `evals/fixtures/llm/smoke/**`,
`docs/local-environment.md`, `docs/owner-checklist.md`

Done when:
- [x] The live smoke report shows the rerank checks passing (`evals/reports/smoke-models-<date>`)
  and replays green — `evals/reports/smoke-models-2026-10-27-rerank.{md,json}`: 2/2 required pass;
  `tests/llm/test_smoke_replay.py` replays both
- [x] The config test passes with the local `api_base` and fails for the same prefix with
  another `api_base` (test) — `test_a_local_prefix_with_another_api_base_is_not_local` (hosted URL,
  none, `VLLM_API_BASE`, another server's variable; for `hosted_vllm/`, `ollama_chat/`, `ollama/`)
- [x] The route, response shape and reported model are recorded in Notes; the 2.2 note on rerank
  is closed
- [x] `just lint test` green — 2026-10-27 after the review fixes: ruff and mypy clean over 226
  files, 4600 backend tests passed, frontend green

Notes:
- Before the task (2026-10-26, owner and agent): the owner runs `bge-reranker-v2-m3` on the
  existing Xinference (`http://192.168.70.60:9997`, model UID `bge-reranker-v2-m3`, GPU 0), not
  TEI or Infinity, so the ADR-0021 amendment names Xinference. LiteLLM v1.103.0 has no Xinference
  rerank provider; its `hosted_vllm/` route posts `{model, query, documents, top_n}` to
  `<api_base>/rerank` and reads `results[].index` and `relevance_score`, which Xinference's direct
  answer has (`document: null`, `meta` without tokens), so the config is expected to be
  `hosted_vllm/bge-reranker-v2-m3` with `api_base` Xinference's `/v1`. Not yet checked through
  the gateway. Direct timing on GPU: 20 sections of 938/2014, 0.3–0.5 s, § 35 first (0.90).
  Open for the task: the load test with main, verify and embed loaded (`ollama ps` for a CPU/GPU
  split of the main model), and whether `top_n` and the model name come back as the client expects.
- CPU instance (2026-10-26, owner launched `bge-reranker-v2-m3-CPnG4WxS` on the same
  Xinference, no accelerators): 20 sections 17–20 s, 10 sections 8 s, scores identical to the GPU
  instance (GPU in the same run: 0.5–0.9 s and 0.3–1.0 s). On CPU the eval's recording run takes
  about 10 minutes for 35 questions, which is fine for phase 5; chat (phase 7) needs the GPU or a
  hosted reranker. Suggested: map the GPU instance; if the load test shows the main model split
  onto the CPU, map the CPU instance for phase 5 and decide before phase 7.
- Plan approved (owner, 2026-10-27): ADR-0021 amended to name Xinference; the `api_base` rule
  applies to every local prefix (`ollama/` and `ollama_chat/` need `OLLAMA_API_BASE`,
  `hosted_vllm/` needs `RERANK_API_BASE`), ADR-0017 amended to match; `VLLM_API_BASE` removed
  from `.env.example` and `docker-compose.yml`. Found while planning: the compose file lists the
  LiteLLM provider variables one by one, so `RERANK_API_BASE` had to be added there (not in the
  task's file list), and the smoke suite had no rerank checks yet, only a skip.
- Smoke checks: `rerank_finnish` (a query, three TEST passages, the relevant one listed last, must
  come first) and `rerank_swedish` (the same in Swedish, with `top_n: 2`: exactly two hits back,
  the relevant one first). Both required.
- Live (2026-10-27, owner present, core stack recreated with `just up`): the first call got a 400
  from Xinference ("Model not found … uid: bge-reranker-v2-m3"): its model list was empty, as
  Xinference doesn't relaunch models after a restart. The owner relaunched both instances (the CPU
  one now `bge-reranker-v2-m3-wj9ai47q`; its UID changes on every launch). Then, through the
  gateway: route `/v1/rerank` (the client's path) answers 200 with `id`, `results[]` of `index` and
  `relevance_score` (no `document`), and `meta` with zero token counts; no `model` field, so
  `RerankResult.model` is `None`; `top_n: 2` returns two results. `_RerankResponse` parses it
  unchanged; no client change. The hand-written fixture `rerank_response.json` now has the
  recorded shape (scores hand-set); the client's docstring no longer says "not verified".
- Load test (2026-10-27): 20 sections of 938/2014 (§§ 28–47, 746 characters on average) through
  the gateway: GPU 0.2–0.4 s alone, 0.2–0.8 s while main, verify and embed loaded in parallel and
  during a chat on main; CPU instance directly about 13 s, the same scores. Ollama's `/api/ps`
  after loading main, small and embed and a rerank: `qwen3.8:27b` 16.2 GiB, `qwen3.5:4b` 3.0 GiB,
  `bge-m3` 0.6 GiB, all 100% GPU, so the reranker's VRAM pushes nothing onto the CPU. Loading
  `gemma4:12b` (verify) still evicts the others, as in task 2.1. Mapped: the GPU instance.
- Seen in passing, for 5.10: for "Kuinka kauan minulla on aikaa valittaa asumistukipäätöksestä?"
  the reranker put § 40 Lainvoimaisen päätöksen poistaminen first (0.61), not § 35
  Muutoksenhakuaika, which the owner's direct test (another wording) put first at 0.90. Not a 5.5
  criterion; 5.6's questions and 5.10's eval measure it.
- Recording: `just smoke-models --record --alias rerank`, 2/2 required pass (scores 0.496 and
  0.977 for the relevant passages); no key or LiteLLM header in the cassettes. Langfuse wasn't
  running (core stack only), so the run's trace export warned and dropped the spans.
- Review (reviewer subagent, 2026-10-27): nothing blocking. Fixed: Xinference's response `id` is
  a UUIDv1 whose node field is the container's Docker MAC, which encodes the Xinference host's IP;
  both rerank cassettes now carry `rerank-TEST-000n` (the replay key covers the request only).
  No other committed cassette has a UUIDv1 id (checked with `git grep`). Also: the suite
  comment on passage order, the Depends line names Xinference, a long doc line rewrapped.

---

## 5.6 Retrieval eval questions
Status: done (2026-10-29: signed off by the owner)
Depends on: 5.2 (the acts' texts); owner: sign-off before 5.13 tunes the search (moved from 5.10,
2026-10-29)
Suggested model: opus high
Parallel: yes (with 5.3, 5.4, 5.7)

- `evals/golden/retrieval/questions.yaml` (ADR-0021): 30 Finnish questions in everyday words
  ("Kuinka kauan minulla on aikaa valittaa asumistukipäätöksestä?"), not the statute's wording,
  each with `as_of`, language and the accepted sections (statute and section key; any one is a
  hit); spread over the seven acts by how users will ask (most on the four benefit and procedure
  acts), including questions whose answer is a definition, a cross-act case (an appeal under
  938/2014 that hallintolaki also governs) and at least three with a past `as_of` where the
  wording differs. At least five Swedish questions, scored separately.
- Each question gets a one-line reason for its accepted sections, quoting the deciding words.
- A schema test: every accepted section exists in the fixtures in force on its `as_of`
  (from 5.4's history once it exists; until then, in the fixture text).

Files: `evals/golden/retrieval/questions.yaml`, `evals/golden/retrieval/README.md`, tests

Done when:
- [x] 30 Finnish and at least five Swedish questions with accepted sections and reasons
  (30 and 7, version 2026-10-27)
- [x] The schema test passes (`tests/evals/test_eval_retrieval_questions.py`, 61 tests)
- [x] The owner has signed them off (date in Notes) before 5.13's first measured run (moved from
  5.10 on 2026-10-29); the
  questions are listed under "Needs owner review" until then (listed 2026-10-27; signed off
  2026-10-29, version 2026-10-29, the schema test at 58 tests)

Notes:
- Owner at the plan (2026-10-27): the schema and loader live in `raindeer.evals.retrieval.questions`
  for 5.13 to reuse; each accepted section carries its own `quote`, checked against the wording
  in force on `as_of`; a `past` question needs an accepted section whose wording (content hash)
  differs from today's. Today is the set's latest `as_of`, 2026-10-27.
- The questions avoid wordings 5.4 flags, except 150/1930 § 5 (fi-30, sv-07): the act has one
  consolidated version, so every wording is dated from it.
- For 5.13: hits are scored by section key, so a past question whose quote is in both wordings
  (fi-07) shows the `as_of` filter works only if the runner also checks the retrieved chunk is
  the wording in force on `as_of`.
- Signed off by the owner on 2026-10-29 after a review by Olli (Finnish speaker, not a lawyer)
  against the fixture text; the decisions are in the README, "Review decisions (2026-10-29)".
  Changed: fi-16 accepts only 434/2003 § 49 c (1412/1997 § 24 has no time limit), fi-19 asks about
  rental income and accepts only 48/2026 § 17, fi-29 asks "tulleen perille" and accepts only
  731/2001 § 20 a (13/2003 § 19 gives the wrong day for Kela); fi-16 and fi-29 lose `cross_act`.
  New README rule: an accepted section must answer the question correctly on its own. Version
  2026-10-29; the other questions' `as_of` stays 2026-10-27. The reranker putting 938/2014 § 40
  first for fi-01 goes to 5.13b's misses.

---

## 5.7 Corpus commands and the sync
Status: done
Depends on: 5.1, 5.2, 5.4
Suggested model: opus high

- Tests first. `commands/corpus/` (ADR-0020): `ingest_statute(statute_id, language, versions)`
  — in one transaction: the legal document, the versions (skipped when the `source_hash` is
  stored), the sections, new section versions and their sources, changed validity and flags on
  existing ones, superseded rows for a text correction; one `corpus_events` row with counts. An
  actor (`system` with the job or CLI name). A test fails if any other module writes a corpus
  table.
- `corpus/ingest.py`: the sync for one statute and language: list → fetch new versions → store
  snapshots (before parsing) → parse → history → `ingest_statute` → stage hooks for references
  (5.8) and chunks (5.9), each its own module, so those tasks don't share a file.
- `just corpus-sync [--fixtures] [--statute 938/2014] [--language fin]` with a run report (new,
  changed, superseded, flagged section versions; consistency disagreements), written to stdout
  and, with `--report`, to `evals/reports/corpus-sync-<date>.md`.
- Two flag rules from the owner's 5.4 sign-off (2026-10-27), with an ADR-0020 amendment:
  (A) in `corpus.history`, a permanent wording carrying a temporary act's part version is
  flagged `validity_uncertain` (1412/1997 § 9 from 1.1.2023, both languages); (B) a check across
  the two languages of a statute flags both wordings when Finnish and Swedish serve wordings of
  different acts on the same day (1412/1997 § 27 b until 6.12.2026). Both pure, tests first; the
  pinned flags in `tests/corpus/test_corpus_history.py` change with them.

Files: `backend/src/raindeer/commands/corpus/**`, `backend/src/raindeer/corpus/ingest.py`,
`backend/src/raindeer/corpus/__main__.py`, `justfile`, tests

Done when:
- [x] `just corpus-sync --fixtures` ingests the seven acts in both languages into an empty
  database; counts in Notes (dev database and `corpus` bucket, 2026-10-27)
- [x] A second run writes no corpus rows and one `corpus_events` row per statute and language
  with zero counts (test; also on the dev database)
- [x] A fixture with one section's text changed under the same key adds one section version and
  supersedes one; a fixture with a new amending version closes the earlier wording's `valid_to`
  (tests)
- [x] The write-path test passes and fails on a hand mutation (a repository write from
  `corpus/ingest.py`)
- [x] The run report's flagged section versions match 5.4's list plus rules (A) and (B);
  `just lint test` green

Notes:
- Owner at the plan (2026-10-27), recorded as an ADR-0020 amendment:
  - Rule (A) as written, so it flags 1412/1997 § 11 (984/2022) as well as § 9 (1228/2022).
  - Rule (B) compares each wording's newest act (the highest of `original_version` and the
    part versions; the statute's own number counts as `original`). Comparing the whole act sets
    flagged 18 wordings per language instead of 9, mostly Swedish listing 1218/2005 on every
    § 9 wording.
  - `ingest_statute` takes the history the sync built, since (B) needs both languages;
    `--language` reads both and writes one.
  - The live sync fetches every listed version on every run.
  - `ingest_refs.py` and `ingest_chunks.py` are stages that return no rows until 5.8 and 5.9.
- Code:
  - `corpus/history.py`: (A) in `_place`, via the acts with an end date in `amendedBy`; (B)
    `flag_across_languages(fin, swe)` → `CrossLanguageCheck` (both histories flagged, and each
    difference with its first day and both newest acts). Both pure, tests first.
  - `commands/corpus/ingest_statute.py`: `IngestStatute(statute_id, language, versions,
    history)` checks that the history's sources are among the versions. `plan_ingest` (pure) is
    the diff against the stored rows. It adds new versions (by `source_hash`), sections,
    wordings and missing sources. It updates validity, flags and `superseded_at` on stored
    wordings: a superseded one keeps its first time, and one the history serves again is
    cleared. It supersedes stored wordings no current version shows. `ingest_statute` runs the
    reads, the stages, the writes and one `corpus_events` row (counts, plain SHA-256 of the
    sorted input) in one transaction. Actor `system`/`corpus-sync`.
  - `db/repositories/corpus.py`: reads of a statute's versions, sections and source pairs;
    bulk `add_section_versions` and `add_sources`.
  - `corpus/ingest.py`: `VersionSource` (`FinlexSource`, `FixtureSource` with the manifest's
    `fetched_on` at midnight UTC), `sync_statute`, `render_report`. A listed version Finlex
    doesn't serve stops the statute before anything is written (found while writing the ADR
    amendment: the incomplete history would supersede its wordings).
  - `corpus/__main__.py` and `just corpus-sync`; exit 1 on an unserved version, 2 on a missing
    setting.
- Tests: `tests/corpus/test_corpus_history.py` (A and B hand-built and over the fixtures, the
  flag pins), `tests/commands/test_commands_corpus_ingest.py` (the plan and the transaction),
  `tests/corpus/test_corpus_ingest.py` (every fixture twice, a TEST edit of 13/2003 fin § 1 in
  @20260211, @20260211 withheld then added, one language, an unserved version, XML stored before
  parsing, the report), `tests/corpus/test_corpus_write_path.py` (AST scan of `src/raindeer`).
  Hand mutations failed the tests: (A) and (B) in `history.py` (4 failures each), four lines
  of `plan_ingest`, a repository write added to `corpus/ingest.py`. The command was written
  before its tests in this session, against the protocol; the mutations above stand in for the
  red step.
- Review (`reviewer`): nothing blocking. Should-fix, all applied: the rollback test now fails
  a write after rows went in (a stage's ref to no section version), not before; only a
  `system` actor may ingest (an agent or user is refused, test); the chapter heading follows
  the newest version (mutable column, compared and in the input hash; ADR amendment); the
  fixtures test also counts the stored rows' flags and supersessions (47 and 85); the
  write-path scan catches `from raindeer.db.repositories import corpus`. Nits applied: the
  parsed version number must match the listed one; a statute with no listed version stops
  like an unserved one; `FixtureSource` imports `raindeer.evals` lazily. Not done: the history
  test's builders and `corpus_support`'s stay two sets; `expected_flags` parses the pin
  strings. For 5.10: `section_version_in_force` raises on a day a temporary wording overlays a
  permanent one, now that 1412/1997 is stored (the overlay note in 5.10 already says so). For
  5.9: stages run inside the transaction, so the embedding calls hold it open.
- `just corpus-sync --fixtures --report` on the dev database and the `corpus` bucket
  (2026-10-27, owner approved; 5.6 s). First run: 156 versions, 1,187 section versions,
  9,139 sources, 14 `corpus_events` rows.

  | Act | Versions fin/swe | Wordings fin/swe | Superseded | Flagged fin/swe | Disagreements fin/swe |
  |---|---|---|---|---|---|
  | 434/2003 | 9/9 | 108/106 | 2/0 | 4/3 | 0/0 |
  | 938/2014 | 20/20 | 116/114 | 7/5 | 0/0 | 10/10 |
  | 1412/1997 | 28/28 | 197/189 | 36/26 | 18/8 | 7/11 |
  | 48/2026 | 4/4 | 61/61 | 2/2 | 0/0 | 0/0 |
  | 150/1930 | 1/1 | 7/7 | 0/0 | 6/6 | 0/0 |
  | 13/2003 | 5/5 | 40/40 | 1/1 | 0/0 | 1/1 |
  | 731/2001 | 11/11 | 71/70 | 2/1 | 1/1 | 1/1 |

  1412/1997 fin also has 1 unplaced wording (§ 11). Flagged, 47: 5.4's 23, plus 7 from rule
  (A) (fin §§ 9 and 11 ×4, swe § 11 ×2; swe § 9 was flagged already), plus 17 from rule (B)
  (9 differences, both sides, 1412/1997 fin § 27 b flagged already). Two more runs wrote zero
  counts. The last run's report is `evals/reports/corpus-sync-2026-10-27.md`; its
  per-statute lists are the review list in `STATUS.md`.
- Owner sign-off 2026-10-30: the 24 flags from rules (A) and (B) (the list in `STATUS.md` at
  `ee83620`) signed off as flagged, no overrides. Checked in the fixtures first: rule (B)'s
  1412/1997 § 7 a and § 27 b carry the same text version in both languages in every 2025–2026
  consolidated version (`7av20231242`, `27bv20221023`), so only the amendment metadata and with
  it the start dates differ; 434/2003 §§ 29, 53 and 54 in Finnish already hold the 2010 wording
  ("oikaisu", 581/2010 in force 1.8.2010, from memory), so the Finnish history dates it from 2004
  and only dates before 1.8.2010 are off. The "lawyer before staging" note is void after the
  re-plan (2026-10-28).

---

## 5.8 References between sections and the legal reference parser
Status: done
Depends on: 5.7
Suggested model: opus high
Parallel: yes (with 5.9 and 5.11)

- Tests first. `corpus/references.py`, pure: Finnish and Swedish references to sections,
  subsections, chapters and other acts ("7 §:n 2 momentissa", "8 a §:ssä", "3 luvussa",
  "tämän lain 12 §:ssä", "hallintolain (434/2003) 50 §:ssä", "6 och 7 §", "förvaltningslagen
  (434/2003)"), ranges ("10–12 §"), to `(statute, section_key, subsection)` targets; a reference
  that can't be resolved is counted, not guessed.
- Ingest stage `corpus/ingest_refs.py`: `section_refs` for each new section version, from its
  text and its `<ref>` targets, through `ingest_statute`'s transaction (the stage returns rows;
  the command writes them).
- `legal_basis` strings of the golden Kela decisions (`evals/golden/extraction/`) resolve through
  the same parser to sections in the corpus.

Files: `backend/src/raindeer/corpus/references.py`, `backend/src/raindeer/corpus/ingest_refs.py`,
tests (5.7's `ingest_statute` already writes the stage's rows and counts them as `refs_new`)

Done when:
- [x] Table tests for every pattern above in both languages, plus 20 references sampled from
  the fixtures with their expected targets (listed in the test) — `test_corpus_references.py`:
  the tables, 24 samples (`SAMPLES`), ranges, legal_basis strings
- [x] Over the wordings `corpus-sync --fixtures` stores (every fixture's history, both
  languages), the share of references in section texts that resolve is in Notes, with the
  unresolved kinds listed; the fixtures ingest on the test database stores the stage's rows
  (counts pinned in `test_corpus_ingest_refs.py`; 1,777 rows in `test_corpus_ingest.py`)
- [x] Every golden Kela decision's `legal_basis` resolves to at least one corpus section, or the
  ones that don't are listed with the reason (4 of 5 decisions; `aleksi-yleistuki` listed)
- [x] The parser's rules (what counts as a reference, how ranges and "edellä" resolve) are under
  "Needs owner review"; `just lint test` green (2026-10-28, after the review fixes)

Notes:
- Owner at the plan (2026-10-28): a chapter-only reference to another act is a row without a
  section; a chapter of the citing act and references to the citing section itself are counted,
  not stored; no dev-database writes in 5.8 (the share is measured over the fixture histories,
  the same wordings the sync stores); `commands/corpus/**` untouched (Files line and the second
  criterion amended); the 1,187 section versions stored on the dev database get their refs from
  a backfill task before 5.10 (5.15, shared with 5.9's chunks).
- Code: `corpus/references.py` (pure, in `PURE_MODULES`): a run of numbers with their labels
  (`§`, `momentti`/`mom.`, `kohta`/`punkten`, `luku`/`kap.`), lists and ranges; its act from
  the words before it (Finnish) or after it (Swedish; before it when nothing follows, for
  decisions); act names of the seven corpus acts in `ACT_NAMES`; anaphora, remembered names and
  the sentence rule kept per wording; acts named alone; editorial notes and repeal provisions'
  amendment lists skipped. Targets once each per wording; counts per reference.
  `corpus/ingest_refs.py`: a `section_refs` row per target of each new wording, with the
  section version's timestamps, `kind` by the citing act and `in_corpus` by the registry.
- Rules found from the fixtures during the work (under "Needs owner review"): a bare Finnish run
  later in the same sentence continues the previous run's act and chapter (9 cases, all the
  other act: "sosiaalihuoltolain 41 §:ssä ... ja 35 §:ssä", "työttömyysturvalain 1 luvun 5
  §:ssä ..., 6 §:ssä"); "(703/2023), jäljempänä asiakastietolaki," names the act; repeal
  provisions' amendment lists ("sellaisina kuin niistä ovat 5 § asetuksessa 461/1962", "av
  dessa ... sådan den lyder") are skipped (731/2001 § 26 pointed at its own sections before);
  a corpus act named alone is a reference and an anaphora's antecedent (731/2001 § 20 a:
  "sähköisestä asioinnista viranomaistoiminnasta annetussa laissa. Mainitun lain 19 §:n 2
  momentissa" → 13/2003 § 19.2; the text writes "viranomaistoiminnasta", the title
  "viranomaistoiminnassa", both accepted); another act named without a number ends an earlier
  act's anaphora (not counted: the name patterns also match words like "sellain"); Swedish
  "lagen angående ..." (361/1983 in 1412/1997 swe § 7 b).
- Review (`reviewer`), applied: blocking, 48/2026 fin §§ 7, 13, 15, 19 list their items
  ("työttömyysturvalain 2 luvun:\n1) 1 §:ssä ...") on lines of their own, so the items fell
  back to the citing act and stored about 50 wrong 48/2026 rows; a list item's first run now
  takes the run that ends the list's introduction before its colon (here unresolved: no
  number). Should-fix: an unresolved run clears the remembered chapter and section (48/2026
  § 51's "mainitun pykälän 3 tai 4 momentissa" had pointed at the older § 50); a citing-act
  key the act doesn't have is unresolved (`no_section`: 1412/1997 swe § 11 "35 § och 36 §
  ... som avses i 76 a § i barnskyddslagen (417/2007)" had stored 1412/1997 §§ 35, 36) and a
  test checks every citing-act target over the fixtures; names alone end at a word end
  ("hallintolainkäyttöasiassa" had read as hallintolaki in 13/2003 § 15; "sellainen");
  Swedish "förslagen", "avslagen", "underlagen" aren't acts; a `<ref>` over a name alone
  counts once. Nits: "7 §:n momentissa" keeps § 7; a year ("vuonna 2015, 7 §") isn't a
  section and "lukukauden" isn't a chapter; a range that can't be expanded leaves the rest of
  its run; the short name after an act named alone is remembered; the subsection goes to the
  last of two equal items. Hand mutations of the four new rules each failed the tests. Noted,
  not changed: the share counts references that resolve, not that resolve correctly; the
  citing-act guard can't see a wrong attribution that lands on a key the act has.
- Over every fixture wording (1,187; 2026-10-28), references counted per run of numbers, per act
  named alone and per section anaphora:

  | | Section | Act alone | Own section | Own chapter | Named act | Anaphora | Rows | Resolve |
  |---|---|---|---|---|---|---|---|---|
  | fin | 502 | 294 | 335 | 1 | 145 | 29 | 925 | 86.7 % |
  | swe | 482 | 263 | 330 | 1 | 93 | 73 | 852 | 86.5 % |

  Swedish also has 2 `no_section` (1412/1997 swe § 11, below). Without the citing section's
  own references: fin 82.1 %, swe 81.6 %. Unresolved, both languages: an act named without a
  number (238), mostly työttömyysturvalaki (62 fin, and 45 list items under its chapters in
  48/2026 fin §§ 7, 13, 15, 19) and
  lagen om utkomstskydd för arbetslösa (over 50 swe), then sosiaalihuollon asiakkaan asemasta
  ja oikeuksista annettu laki (14 fin, 11 swe), socialvårdslagen, sosiaalihuoltolaki,
  opintotukilaki; anaphora (102), every one after such an act ("i det kapitlet" in 48/2026 swe
  §§ 5, 7, 13, 15, 19 after "2 kap. i lagen om utkomstskydd för arbetslösa"). None is a corpus
  act, none a range or a bare section with no act. The table is after the review fixes below. 731/2001 § 20 a's "19 §:n 2 momentissa" is stored as Finlex
  writes it (13/2003 § 19.2), though 5.6 found it now points at the wrong subsection.
- Golden Kela decisions: 7 `legal_basis` strings in 5 decisions (not 8, as the plan said);
  6 resolve to sections in the fixtures (938/2014 §§ 7, 17, 22; 1412/1997 §§ 7 a, 11).
  `aleksi-yleistuki` "Laki yleistuesta 2 luku 5 §" doesn't: no number, 48/2026's title is
  "Yleistukilaki", and its § 5 is in chapter 1. Fixing the TEST decision changes the
  extraction eval, so it is left to the owner.
- Tests (before the review): hand mutations of seven rules (the sentence rule, the amendment-list skip, acts named
  alone, two-way Swedish recall, the short name, own-section filtering, the anaphora block)
  each failed the tests.
- Owner sign-off 2026-10-30: the parser's rules approved as listed in `STATUS.md` at `ee83620`,
  including the sentence rule (9 of 9 fixture cases are the other act) and the chapter-key
  assumption (it can only mis-key a reference to an act outside the corpus, which `expand`
  doesn't follow). `aleksi-yleistuki` stays unresolved by design: its TEST text is unchanged, so
  the extraction eval isn't re-run; 5.14 resolves another golden decision's `legal_basis`.

---

## 5.9 Chunks, full-text index and embeddings
Status: done
Depends on: 5.7; owner present to record the embeddings (live `raindeer-embed`)
Suggested model: sonnet medium
Parallel: yes (with 5.8 and 5.11)

- `corpus/chunking.py`, pure: chunk text per ADR-0021 (title, chapter, number and heading,
  text; split at subsections over the budget); the `corpus_chunk` v1 and `corpus_query` v1
  formats versioned with the lock-file test.
- Ingest stage `corpus/ingest_chunks.py`: chunks for new section versions; embeddings through
  `LlmClient.embed` on `raindeer-embed` in batches ordered by content hash; only chunks without a
  vector for the current model and format are embedded; `embed_model` stored. Embedding runs
  after the statute's transaction commits, as a second corpus command (`embed_chunks`), so a
  model outage leaves text searchable and the next sync fills the vectors.
- The replay transport reads `.json.gz` cassettes (ADR-0021); the corpus embedding cassettes are
  recorded live (`just corpus-sync --fixtures --record`) and committed compressed.
- A deterministic fake embedder for tests (`tests/corpus/fakes.py`).

Files: `backend/src/raindeer/corpus/chunking.py`, `backend/src/raindeer/corpus/ingest_chunks.py`,
`backend/src/raindeer/commands/corpus/**` (`embed_chunks`), `backend/src/raindeer/llm/replay.py`,
`backend/src/raindeer/prompts/**` (formats and lock), `evals/fixtures/llm/corpus/**`, tests;
added at the plan (ADR-0021 amendment 2026-10-28): `corpus/__main__.py`, `corpus/ingest.py`
(embedding after the sync, the recording, the report), `db/repositories/corpus.py` (chunk
reads and the vector write), `justfile` (the recipe's comment)

Done when:
- [x] Every section version of the fixtures has at least one chunk with a `tsv` and, after the
  recorded run, a vector from `bge-m3` (1024 dimensions); counts and cassette size in Notes
  (`test_corpus_embed_chunks.py`, `test_corpus_embed_replay.py`; the gateway reports the alias,
  `bge-m3` is the mapping in `infra/litellm/config.dev.yaml`)
- [x] Replaying the sync from the cassettes reproduces every vector; a changed chunk embeds only
  that chunk (test with the fake and with a cassette miss naming the request)
- [x] An embed outage leaves the chunks without vectors and the next sync fills them (test)
- [x] The purity test covers `corpus.chunking`; `just lint test` green (2026-10-28, after the
  review fixes)

Notes:
- Owner at the plan (2026-10-28), ADR-0021 amendment: the formats are a second file kind in the
  prompt registry (`role` and `template`; `load_format`, `TextFormat`), locked in
  `versions.lock`; `embed_model` stored as the gateway reports it, which is the alias
  `raindeer-embed` (seen in the smoke cassettes and the recording), so a model swap is
  re-embedded with `--reembed`; the cassette recorded from the fixtures without a database;
  exit code 3 when vectors are missing (4 for a fixture cassette miss, added at the review).
- Code: `corpus/chunking.py` (pure, `PURE_MODULES`): `corpus_chunk` v1 is the act's title and
  number, the chapter's label and heading (left out outside chapters), the section's label and
  heading, a blank line and the subsections separated by blank lines; subsections packed
  greedily into chunks of at most 4,500 characters (about 1,500 tokens at an assumed 3
  characters per token, not measured), a subsection over the budget whole; content hash the
  SHA-256 of the text; `embed_batches` of 32 distinct hashes in sorted order. `corpus_query` v1
  is the query as it is. `ingest_chunks.stage`: chunk rows without vectors in the statute's
  transaction, with the section version's timestamps; `section_chunks` is the helper 5.15
  reuses. `commands/corpus/embed_chunks.py`: after the commit, over the whole corpus; each
  batch one call and one short transaction; a stored vector copied to a chunk with the same
  text; `ModelUnavailableError` stops the run and is reported; one `corpus_events` row.
  `corpus-sync` embeds after the statutes (`--fixtures` replays the cassette, Finlex live).
- Fixture counts (2026-10-28, pinned in `test_corpus_chunking.py`): 1,187 section versions
  (fin 600, swe 587) → 1,188 chunks; one splits, 1412/1997 swe § 7 a (4,600 characters, two
  chunks); longest chunk fin 4,245, swe 3,985 characters; 1,181 distinct texts (7 chunks
  repeat another wording's text).
- Recording (owner present, 2026-10-28, `just corpus-sync --fixtures --record`, 1 min 26 s):
  1,181 texts in 37 requests, all 200, 1,181 vectors of 1,024 dimensions, reported model
  `raindeer-embed`; `evals/fixtures/llm/corpus/embeddings.json.gz` is 6,876,931 bytes (39.4 MB
  uncompressed). No header or key in it (checked; four "…sk-…" hits are hyphenated words in the
  statute text). Replaying a fresh sync of every fixture reproduces all 1,188 vectors (float32
  as pgvector stores them) in 37 requests.
- Review (`reviewer`), nothing blocking; applied: a partial `--fixtures` sync on a database
  without the whole fixture set misses the cassette (other batches) and now exits 4 with the
  reason instead of a traceback; a `--reembed` cut short says to rerun `--reembed` (a normal run
  sees every chunk with a vector), with a test; the ADR line that a new chunk format re-embeds
  by itself corrected (the stage sees new wordings only: 5.15's backfill is per chunk format,
  its description amended); exit codes 0, 3 and 4 tested; a recording cut short exits 3 and
  says to restore the cassette; the fake-gateway recording and the CLI share `chunk_texts`; the
  gateway client is built before the Finlex client so neither leaks; a `NULL` `tsv` counts as
  empty in the test; the recipe's comment. Not changed: a section version with no subsections
  (only a repealed one, none in the fixtures) renders the header with a trailing blank line.
- Not in 5.9: the 1,187 section versions on the dev database have no chunks or vectors yet
  (5.15's backfill, live `raindeer-embed`); a chapter heading a later version changes stays in
  the stored chunk's text; the reranker's input length on Xinference is unknown (5.10).

---

## 5.10 Retrieval tools: get_section, search_corpus, expand and the section endpoint
Status: done
Depends on: 5.5, 5.8, 5.9 (the tuning, and with it the 5.6 sign-off, moved to 5.13 on 2026-10-29)
Suggested model: opus high

- Tests first. `corpus/tools.py` (ADR-0021): `get_section`, `search_corpus` (filters, FTS top 50,
  vector top 50, reciprocal rank fusion with k = 60, rerank of the top 20 on `raindeer-rerank`,
  top `k`; per-stage ranks on each hit; fused order with `reranked: false` and a warning log
  when the reranker is unavailable), `expand` (references both ways, resolved as of the date);
  `CallContext` with `corpus_query` v1 for the query embedding and rerank.
- `get_section` passes 5.4's table cases against the ingested database, not only the pure history.
- Temporary wordings overlay the permanent one (ADR-0020 amendment 2026-10-27): on a day both
  cover, `get_section` serves the temporary row. `section_version_in_force` in
  `db/repositories/corpus.py` raises `MultipleResultsFound` on such a day today, and its
  docstring says periods of one key don't overlap; change both (task 5.4 notes). Superseded rows
  are never served.
- `GET /v1/corpus/section-versions/{id}`: text by subsection, validity, statute, label,
  heading, Finlex link (ELI or API URL from the source); any authenticated user; 404 for an
  unknown id. OpenAPI regenerated.
- ~~Tuning only on the 5.6 questions' stage figures from 5.13's runner in replay~~ moved to 5.13
  (owner, 2026-10-29): 5.13 runs after 5.16 in the re-planned order, so 5.10 ships ADR-0021's
  parameters untuned.

Files: `backend/src/raindeer/corpus/tools.py`, `backend/src/raindeer/corpus/search.py`,
`backend/src/raindeer/api/corpus.py`, `backend/openapi.json`, tests

Done when:
- [x] The table cases pass through `get_section` on the database (both languages)
- [x] Search tests with the fake embedder and reranker: filters (language, as of, statute,
  benefit), fusion order, the reranker outage path, an empty result
- [x] `expand` follows references as of the date (tests): 938/2014 § 36 → § 34 (same act);
  § 38 on 1.1.2027 → hallintolaki 434/2003 § 50 (the 632/2026 wording), on 31.12.2026 no such
  reference (the earlier wording has none)
- [x] The endpoint answers for a section version and 404s otherwise; no case-file data in it
- [x] `just lint test` green

Notes:
- Plan approved by the owner 2026-10-29, with two changes: the OR-ed FTS query, and the tuning
  (with the 5.6 sign-off) moved to 5.13. Both are recorded in the ADR-0021 amendment of
  2026-10-29, which also lists the tools' shapes.
- FTS: `websearch_to_tsquery` ANDs every word. In a read-only probe on the dev database, 1 of
  the 37 eval questions matched any chunk in its language; with the lexemes OR-ed (the
  language's `to_tsvector`, joined with `|`, cast to `tsquery`), 37 of 37 did.
  `corpus/search.py` `or_query`.
- `corpus/search.py` is pure (in the purity test, `uuid` allowed for types): the candidate and
  ranking models, `fuse` (RRF, ties by best stage rank, then id; the chunk from the better
  stage) and `apply_rerank` (the reranker's order; a candidate it leaves out follows in fused
  order). Each stage ranks section versions at their best chunk; only one of the dev
  database's 1,187 section versions has two chunks.
- `corpus/tools.py`: `get_section`, `search_corpus` and `expand`. They are functions over
  `CorpusRepository`; `search_corpus` takes the embedder and the reranker, `LlmClient` or the
  fakes.
  - `get_section` answers `not_found` (no statute, section or wording in the language) or
    `not_covered` (the section exists, but no wording is served that day).
  - `search_corpus`: `k` ≤ 20; a blank query raises. The query goes through `corpus_query` v1,
    whose context goes to both model calls. An embedder outage raises. A reranker outage
    returns the fused order with `reranked: false` and the warning
    `corpus_search_rerank_unavailable`, which has no query text.
- Repository: one "served on the date" condition (not superseded, in force, and a permanent
  wording only while no temporary one covers the day). `section_version_in_force`, the search
  stages and the incoming references all use it. `section_version_in_force`'s docstring is
  corrected, and two permanent or two temporary overlapping wordings still raise. New reads:
  `has_wording`, `located` (`LocatedSection` in `domain/corpus.py`), `newest_source`,
  `citing_section_versions`, `query_lexemes`, `fts_candidates`, `vector_candidates` (an exact
  cosine scan, not HNSW: about 1,200 chunks) and `chunk_texts`.
- `GET /v1/corpus/section-versions/{id}` (`api/corpus.py`): any signed-in user; the text by
  subsection, validity, flags, statute and title, label, headings and `superseded_at`.
  Superseded rows are served too, for their citations. `finlex` is the newest consolidated
  version showing the wording: its number, the `eId` and the API URL (`corpus/finlex.py`
  `version_url`; the enacted text is `{lang}@`). `openapi.json` regenerated.
- Tests:
  - `tests/corpus/test_corpus_search.py` (pure).
  - `tests/corpus/test_corpus_tools.py`: a seeded corpus with hand-set vectors; filters,
    fusion and rerank ranks, top `k`, the outage path, an empty result, superseded rows and
    other chunk formats, a stop-words-only query, the temporary overlay, `get_section`'s
    answers, `expand`.
  - `tests/corpus/test_corpus_tools_fixtures.py`: one sync of the fixtures, then every table
    case through `get_section` in both languages, and the `expand` cases. 5.4's `latest_act`
    isn't on a row, so it isn't checked there.
  - `tests/db/test_db_corpus.py`: the overlay and the overlap error.
  - `tests/queries/test_queries_corpus_api.py`: the endpoint.
  - `FakeReranker` and fixed query vectors added to `tests/corpus/fakes.py`.
- No live model call and no write to the dev database. Two read-only queries were run on it: the
  FTS probe at the plan, and one check of a query's Finnish lexemes.
- Review: nothing blocking. Two test gaps fixed:
  - a section split into two chunks counts once, at each stage's best chunk (a mutation without
    the window's filter fails it);
  - the overlay leaves other sections' permanent wordings served.
  Nits applied: the 632/2026 wording asserted, a comment tying `_TS_CONFIG` to `chunks.tsv`,
  and labels documented as finding no section in chapter-numbered acts. Left as they are:
  - `statute_title` from the registry, which is the sync's source;
  - `tools.py` importing `Embedder` from `commands/corpus/embed_chunks`, as `ingest_chunks`
    does;
  - only `ModelUnavailableError` degrading the rerank (ADR-0021). A `ModelRequestError` (a
    hosted reranker answering 4xx) fails the search; worth knowing for 5.16.
  - `not_covered` also after a section's last wording ended; phase 7 may need to tell that apart.
  The reviewer saw `test_commands_reminder_job.py::test_each_lead_time_sends_one_in_app_and_one_email_reminder`
  fail once and pass on rerun; it is unrelated to this task.
- `just lint test` green: 5,201 backend tests, frontend 1.

---

## 5.11 Parameter table seed and get_parameter
Status: moved to phase 6 (re-plan 2026-10-28: only phase 6's rules use the parameters; planned as task 6.1 with external sources, 2026-11-10)
Depends on: 5.7; owner: sign-off of the seed
Suggested model: opus high
Parallel: yes (with 5.8 and 5.9)

- `corpus/parameters.yaml`: three to five parameters written as numbers in the ingested acts
  (candidates, to confirm from the text: housing allowance's share of acceptable housing costs,
  an earned-income disregard, a deduction in euros), each with name, value, unit, valid from/to,
  statute, section, the quoted words, and `reviewed_by`/`reviewed_on` empty until the owner
  signs off.
- Corpus command `seed_parameters` (ADR-0021): resolves each source as of `valid_from` in the
  Finnish text, refuses an entry whose quote isn't in the section version or whose value isn't in
  the quote, upserts by name and period, writes a `corpus_events` row.
- `get_parameter(name, as_of)` in `corpus/tools.py`: only reviewed rows; `NotFound` otherwise.

Files: `backend/src/raindeer/corpus/parameters.yaml`,
`backend/src/raindeer/commands/corpus/seed_parameters.py`, `backend/src/raindeer/corpus/tools.py`
(`get_parameter` only), tests

Done when:
- [ ] Seeding refuses a wrong quote and a value not in the quote (tests)
- [ ] An unreviewed parameter is stored but not served; after the owner's sign-off commit it is
  (tests)
- [ ] The seed with its sources is under "Needs owner review" and signed off
- [ ] `just lint test` green

Notes:

---

## 5.12 Deadline sources linked to the corpus
Status: moved to phase 6 as task 6.3 (owner, 2026-11-10; deferred by the re-plan 2026-10-28)
Depends on: 5.10
Suggested model: sonnet medium
Parallel: yes (with 5.13)

- `engines/deadlines/sources.py`: each Finlex `LegalSource` gets an anchor (statute id, section
  key, subsection where the quote is one), plain data in the pure engine (ADR-0018 stays pure).
- A test over every Finlex source: `get_section(anchor, as_of=checked_on, "fin")` returns a
  section version whose text contains the quoted words (whitespace-normalised). The EU sources
  stay text, marked as such.
- Deadline provenance (`/v1/provenance/deadline/{id}`) lists the section versions of its rule's
  sources as of the deadline's computation date, resolved at read time.

Files: `backend/src/raindeer/engines/deadlines/sources.py`,
`backend/src/raindeer/queries/provenance.py`, tests

Done when:
- [ ] Every Finlex source resolves and contains its quote, or each mismatch is listed under
  "Needs owner review" with the corpus wording (a quote from the signed-off table is not edited
  without the owner)
- [ ] A deadline's provenance shows its sources' section version ids (test)
- [ ] The engine purity test still passes; `just lint test` green

Notes:

---

## 5.13 Retrieval eval runner and the measured run
Status: done — 5.13a and 5.13b done (2026-10-29)
Depends on: 5.13a: 5.10, 5.16; 5.13b: 5.13a, 5.6 (signed off), owner present to record the query
embeddings and reranks (recorded on the hosted models; re-plan 2026-10-28)
Suggested model: opus high
Parallel: yes (with 5.12)

Split (owner, 2026-10-29, while 5.6's questions wait for a Finnish colleague's feedback):
5.13a builds the runner, the reranked check and its tests, with no live call, no cassette and
no measured report; 5.13b is the measured run on the signed-off questions, its replay and the
tuning. 5.13a uses 5.6's questions only through the loader (`raindeer.evals.retrieval.questions`)
and a two-question test suite, so an edit to the questions before the sign-off changes nothing
in it.

- 5.13a: `raindeer.evals.retrieval` (suite `retrieval` in `just eval`): ingest the fixtures into
  a fresh database, run each question through every stage, score recall@1/5/10 and MRR per stage
  and per language, write `evals/reports/eval-retrieval-<date>.{md,json}`; record and replay
  modes as the extraction eval; exit 1 when the gate (recall@5 ≥ 0.9, Finnish, reranked) fails.
  Every measured query reranked, or the run fails: a capped gateway answers 429 and the reranker
  then falls back quietly (5.16b, ADR-0022 amendment 2026-10-29). 5.6's note for 5.13: a past
  question counts as a hit only on the wording in force on its `as_of`.
- 5.13b: the measured run, recorded live with the owner, then replayed green; misses listed with
  the ranks of their accepted sections at each stage.
- 5.13b: tuning (moved from 5.10, owner 2026-10-29): only on the signed-off 5.6 questions' stage figures
  from this runner in replay, never by editing questions; the choices (fusion constant,
  candidate counts, chunk budget, the FTS query) recorded in Notes and, where they change
  ADR-0021's parameters, in an ADR-0021 amendment.

Files: `backend/src/raindeer/evals/retrieval/**`, `backend/src/raindeer/evals/__main__.py`,
`evals/retrieval/suite.yaml`, `evals/fixtures/llm/retrieval/**`, `evals/reports/**`, tests

Done when:
- [x] 5.13a: runner tests on a two-question suite with fakes, including a query left unreranked
  failing the run and a past question scored on its `as_of` wording; `just eval retrieval`
  refuses replay without a cassette with a clear message; `just lint test` green (2026-10-29:
  `tests/evals/test_eval_retrieval_{scoring,runner,cli}.py`; 5,524 backend tests)
- [x] 5.13b: the report is committed and the gate passes, or the task stays open with the misses
  analysed and a proposal (the gate isn't lowered without the owner) (2026-10-29:
  `evals/reports/eval-retrieval-2026-10-29.md`, recall@5 0.967 Finnish reranked, after tuning)
- [x] 5.13b: replay reproduces the recorded report exactly; `just lint test` green (2026-10-29:
  the replay's ranks and stage figures equal the recording's, checked by `outcomes.json`, and
  its report differs only in the run line; `just lint test` 5,534 backend passed, frontend green)

Notes:
- 5.13a (2026-10-29, owner at the plan): the "fresh database" is the test database
  (`RAINDEER_TEST_DATABASE_URL`, a `*_test` name), migrated, refused when it already holds an
  act, and written in one transaction that is rolled back. The chunks replay corpus-sync's
  cassette; the queries use `evals/fixtures/llm/retrieval/queries.json` (replay, `--record`, or
  `--live` into a temporary directory). `search_stages` (`corpus/tools.py`) is `search_corpus`
  before its top `k`, so the eval scores the real search; `search_corpus` keeps its signature.
  A hit is the accepted section's wording in force on `as_of` (by section version id); MRR is
  over each stage's whole list; the reranked stage is the rerank window in served order. A
  question left unreranked (the fallback, or nothing to rerank) fails the run. Every question's
  accepted wordings are checked before the first query goes out. Exit 2 also for a missing or
  stale cassette, an unavailable or refusing gateway, and an unserved accepted section; a failed
  `--record` says the cassette holds a partial recording.
- 5.13a end to end with an empty query cassette: the full fixture set ingests from the corpus
  cassette, all 37 questions' accepted wordings resolve, the run stops at the first query embed
  (exit 2), and a second run finds the database empty again. No live call, no report.
- Until 5.13b commits the query cassette, a bare `just eval` (all suites) exits 2 on `retrieval`.
- For 5.13b (from the 5.13a review):
  - "Replay reproduces the report exactly": the files differ by `started_at`, `mode`, `gateway`
    and the `.replay.local` name, so compare ranks and stage figures, as the extraction eval
    does with its outcomes file (`_reproduced`); retrieval has no such file yet.
  - Tuning in replay: the rerank request is the window's passages in fused order, so changing
    `RRF_K`, `RERANK_CANDIDATES`, the candidate counts or the FTS query misses the rerank
    cassette, and the chunk budget also misses the corpus cassette. Pure replay tunes only the
    FTS, vector and fused figures; the reranked figure needs a recording per setting.
  - A reranker answering 200 with fewer hits counts as reranked (`apply_rerank` appends the rest
    unranked); only the fallback is caught.
- 5.13b (2026-10-29, owner present; plan approved with the tuning conditional on the figures):
  - Runner additions, tests first: each accepted wording carries its section's label
    (`QuestionRun.labels`, `accepted_ranks`); the report lists the misses (no accepted wording in
    the reranked top 5) with each accepted section's rank at every stage, and the JSON holds those
    ranks per question; `--record` writes `evals/fixtures/llm/retrieval/outcomes.json` (ranks
    by stage and by section, reranked or not; no ids), and a replay that differs exits 1 naming
    the questions (`evals/retrieval/outcomes.py`). The query cassette is gzip
    (`queries.json.gz`, 456 KB; 2.1 MB uncompressed), as ADR-0021 asks of large cassettes.
  - Baseline recording (k = 60, FTS and vector top 50, window 20): recall@5 0.833 Finnish
    reranked, gate failed; replay reproduced it. Misses fi-02, fi-03, fi-08, fi-15, fi-16,
    sv-01, sv-02, sv-06, all one cause: vector rank 1–16, FTS none, fused 21–40, outside the
    rerank window.
  - Tuning: a sweep of k and the FTS count over the replayed stages (no rerank call, scratch
    script, not committed) showed FTS top 10 or a window of 40 brings every accepted wording into
    the window. Live runs (`--live`, nothing under fixtures written): FTS top 10 at k = 60 0.967
    (fused 0.533); window 40 0.967 (fused 0.667); FTS top 10 at k = 5 0.967 (fused 0.767,
    MRR 0.892). Owner chose FTS top 10 and k = 5 (ADR-0021 amendment 2026-10-29); vector top 50
    and the window of 20 unchanged. The chunk budget wasn't touched.
  - Recorded with the tuned values: recall@5 0.967 Finnish reranked (recall@1 0.833, MRR 0.892),
    Swedish 1.000; the one miss, fi-02 (938/2014 § 4), is fused 20 and reranked 18. Replay
    reproduced it. 5.6's note on fi-01 (938/2014 § 40 reranked first, on the local reranker):
    on Voyage, fi-01's accepted wording is reranked 1, so it isn't a miss.
  - Spend: one baseline record, three live tuning runs and the final record, 37 query embeds
    and 37 reranks of 20 passages each per run; estimated 0.06 USD in all, not read from
    LiteLLM's spend log. Langfuse wasn't running, so the trace export logged connection errors
    during the live runs; the results don't depend on it.
  - Review (reviewer agent): nothing blocking. Applied: the misses sentence built from the search
    constants (it still said FTS top 50; corrected in the committed report too), the ADR
    amendment says the baseline and live figures are in these Notes, not the report, `labels`
    required on `QuestionRun` (an id in the outcomes would differ on every ingest), one `GATE_AT`
    for the gate and the misses, an unreadable `outcomes.json` exits 2, stale k = 60 comments in
    two corpus tests. Kept as the extraction eval does: a replay without recorded outcomes only
    says so.
  - Owner 2026-10-30: fi-02's miss accepted as the reranker's judgement; the fallback order goes
    to task 5.17 (vector order instead of fused). A capped gateway fails the whole search, since
    the embed call goes first, so the fallback covers rerank-only failures.

---

## 5.14 Phase 5 integration test and wrap-up
Status: done (2026-10-31: phase 5 merged as PR #7)
Depends on: 5.1–5.10, 5.13, 5.15, 5.16, 5.17 (5.11 moved, 5.12 deferred: their steps below are left
out of the integration test; re-plan 2026-10-28)
Suggested model: sonnet medium

- `tests/integration/test_phase5_flow.py`: sync from the fixtures (with cassettes) into an empty
  database; `get_section` for 938/2014 § 38 on both sides of 1.1.2027; a search that finds the
  housing allowance appeal sections; `expand`; a parameter; a golden decision's `legal_basis`
  resolved; a deadline's provenance with section versions; the second sync writing nothing.
- Docs: the plan's phase 5 outcome, `docs/local-environment.md`, the owner checklist, README
  (corpus sync), `STATUS.md`.

Files: `backend/tests/integration/test_phase5_flow.py`, `docs/**`, `README.md`, `STATUS.md`

Done when:
- [x] The integration test passes locally and in CI — passes locally (1 test, about 15 s, no
  network, none skipped); CI: merged as PR #7 (`cfb6aba`, 2026-10-31), which `main`'s branch protection allows only with `backend` and `frontend` green (the run itself not read by the agent: no `gh`); the backend job's timeout raised to 30 minutes first (`14e5501`)
- [x] Every phase criterion above ticked with evidence, or left open with the reason — all eight
  ticked (the CI one with PR #7); 5.11's and 5.12's criteria moved or
  deferred by the re-plan
- [x] `just lint test` and CI green — `just lint test` green (2026-10-30: ruff and mypy clean, 5,543
  backend tests, frontend green); CI: merged as PR #7 (`cfb6aba`, 2026-10-31), which `main`'s branch protection allows only with `backend` and `frontend` green (the run itself not read by the agent: no `gh`); the backend job's timeout raised to 30 minutes first (`14e5501`)

Notes:
- The test syncs the fixtures inside one transaction that is rolled back, as the retrieval eval
  does: the corpus is shared public data, so it isn't committed like the case-file tests' rows.
  The section endpoint is called over HTTP with a signed token, on an app that reads through that
  transaction. The XML goes to the in-memory snapshot store (CI has no SeaweedFS).
- The search asks the retrieval eval's fi-01 and fi-09 on their date (27.10.2026), replayed from
  the eval's query cassette; both put 938/2014 § 35 first, reranked, as in
  `evals/fixtures/llm/retrieval/outcomes.json`.
- `expand` on § 35 (27.10.2026): it cites no other section of the corpus; § 37 cites it ("35
  §:ssä säädetyn määräajan", checked in `fin@20240836`).
- `legal_basis`: sanna's "Laki yleisestä asumistuesta (938/2014) 7 §" and mikael's "Lagen om
  allmänt bostadsbidrag (938/2014) 7 §" resolve to § 7, in force on each decision date, in its
  language.
- Left out: a parameter (5.11, phase 6) and a deadline's provenance (5.12, deferred).
- CI after the owner's push (2026-10-30): the `backend` job hit its 15-minute timeout, cancelled
  while the tests ran; no test failed. Locally the suite takes 5 min 56 s, spread over about 5,400
  fast tests (those over 2 s add up to about 2 minutes, mostly the full-corpus fixture syncs). The
  owner chose to raise the job's `timeout-minutes` to 30 in `.github/workflows/ci.yml`; sharing one
  synced corpus per test module, or `pytest-xdist`, stay options if CI keeps slowing down.
- Found while wrapping up: the owner-actions line in `STATUS.md` still listed 5.7's 24 flags and
  5.8's rules as open, though both were signed off 2026-10-30 (5.7 and 5.8 notes); corrected.

---

## 5.15 Backfill the ingest stages for stored section versions
Status: done
Depends on: 5.8, 5.9; before 5.10
Suggested model: opus high

- The references (5.8) and chunks (5.9) stages run only for new wordings, so the 1,187 section
  versions the dev database stored in 5.7 have neither. A corpus command (in
  `commands/corpus/`, one transaction per statute and language, a `corpus_events` row) runs
  the given stages for stored section versions that have none of a stage's rows (for chunks:
  none of the current chunk format, so a new format is written too; 5.9's review), from the
  history the sync builds; `just corpus-sync --backfill` or a separate recipe.
- The owner runs it on the dev database (the chunks need the live `raindeer-embed`; amended at
  the plan: `--fixtures --backfill` replays the committed cassette instead).

Files: `backend/src/raindeer/commands/corpus/**`, `backend/src/raindeer/corpus/__main__.py`,
`justfile`, tests; widened at the plan (owner, 2026-10-28): `corpus/ingest.py` (the backfill
after each language's ingest, the report), `corpus/ingest_refs.py` and `corpus/ingest_chunks.py`
(`has_rows`), `db/repositories/corpus.py` (two reads)

Done when:
- [x] A test database synced with empty stages gets every row a fresh sync would write, and a
  second backfill writes nothing (tests; `test_corpus_backfill.py`)
- [x] Run on the dev database by the owner; counts in Notes (2026-10-28, below)
- [x] `just lint test` green (5,158 backend tests, 2026-10-28)

Notes:
- Added at task 5.8's plan (owner, 2026-10-28).
- Owner at the plan (2026-10-28): `just corpus-sync --backfill` (no separate recipe); the
  backfilled rows carry the run's time, not their section version's; the Files line widened; the
  dev-database run is `just corpus-sync --fixtures --backfill --report`, which replays the
  committed embedding cassette: the dev database was synced from the fixtures, so after the
  backfill its chunks are exactly the 1,181 texts in 37 batches the cassette was recorded for
  (5.9, live `bge-m3`), and no live model call is needed.
- Code: `commands/corpus/backfill_stages.py`: `BackfillStage(name, stage, has_rows)`;
  `backfill_stages(session_factory, command, *, actor, stages)` in one transaction per statute
  and language. It matches the stored section versions to the sync's history by key, original
  version and content hash (as `plan_ingest`); one no current version shows is counted
  (`section_versions_not_in_history`) and left, as a fresh sync wouldn't store it. Each stage
  runs for the matched section versions without its rows; the rows are stamped with the run's
  time. One `corpus_events` row (`backfill_stages`) with `section_versions_stored`,
  `section_versions_not_in_history`, `<stage>_section_versions`, `refs_new`, `chunks_new`;
  system actor only. `has_rows`: any `section_refs` row (`ingest_refs`), chunks of the current
  format (`ingest_chunks`). `corpus/ingest.py`: `BACKFILL`; `sync_statute(..., backfill=...)`
  backfills each written language after its ingest; a backfill table in the run report.
  `corpus/__main__.py`: `--backfill`; `--record --backfill` exits 2. `just corpus-sync`'s comment.
- Tests (`tests/corpus/test_corpus_backfill.py`, written first): every fixture synced without
  stages and backfilled holds the same references and chunks (by section version identity and
  content, without ids or times) as a fresh sync of the emptied corpus: 1,777 references, 1,188
  chunks, rows at the backfill's time; a second backfill and a backfill after a full sync write
  no rows; only the stage without rows runs; a new chunk format is written next to an older one;
  a stored wording no current version shows is counted and left; a failing write rolls back the
  statute and language without an event; a statute not stored writes an event with zero counts;
  only a system actor; the backfilled chunks embed afterwards (fake), and the committed cassette
  embeds a backfilled fixture corpus (1,188 vectors in 37 requests); the CLI and the report.
  Hand mutations failed the tests: chunks of any format counting as present, unstamped rows,
  every matched wording run through every stage.
- A wording that cites nothing has no `section_refs` rows to tell it apart, so each backfill
  parses it again and adds nothing. A wording with references keeps them: a changed reference
  parser (after the owner's sign-off of 5.8's rules) needs a re-parse, not a backfill.
- Review (`reviewer`): nothing blocking. Applied: the Files line; the input hash's docstring
  says it doesn't cover the chunk format (the counts tell a new format's backfill from a
  repeat); `ingest_refs.has_rows` says a parser change needs a re-parse; two test typings. Not
  changed: `refs_new` and `chunks_new` add up over every stage (fine for the two stages).
- Dev database (owner approved, 2026-10-28, `just corpus-sync --fixtures --backfill --report`,
  12 s): the sync wrote no rows (zero counts, 14 `ingest_statute` events); the backfill matched
  all 1,187 stored section versions (none outside the history) and wrote 1,777 references and
  1,188 chunks (14 `backfill_stages` events); `embed_chunks` replayed the cassette: 1,188 chunks
  embedded in 37 requests, none left. Afterwards the database holds 1,187 section versions,
  1,777 `section_refs`, 1,188 chunks, all with a vector and one `embed_model`, and no section
  version without chunks. Report: `evals/reports/corpus-sync-2026-10-28.md`.

  | Act | Refs fin/swe | Chunks fin/swe |
  |---|---|---|
  | 434/2003 | 40/33 | 108/106 |
  | 938/2014 | 298/280 | 116/114 |
  | 1412/1997 | 368/343 | 197/190 |
  | 48/2026 | 93/93 | 61/61 |
  | 150/1930 | 2/2 | 7/7 |
  | 13/2003 | 7/7 | 40/40 |
  | 731/2001 | 117/94 | 71/70 |

---

## 5.16 Hosted model providers (ADR-0022)
Status: done (2026-10-29) — 5.16a and 5.16b; ADR-0022 accepted and amended (Qwen and GPT-OSS
instead of Gemma, the cap's window); the eval's regressions listed in Notes for the owner
Depends on: 5.10; before 5.13; owner: provider accounts, API keys in `infra/compose/.env`, the
budget caps
Suggested model: opus high

Added at the re-plan (owner, 2026-10-28): rAIndeer is a university project with about 100 € for
hosted models, covering development, testing by the three developers and the final showcase;
artificial data only. Moving off the owner's Unraid lets every developer make live calls.

- ADR-0022 (amends ADR-0012, ADR-0017, ADR-0021): a hosted provider per alias, chosen on price,
  Finnish quality and what each alias needs (JSON schema, tools, vision, embeddings with 1,024
  dimensions, rerank); two mappings in `infra/litellm`, a cheap development one and a showcase
  one with the strongest models the budget allows; the budget split and the gateway's caps;
  artificial data only (`synthetic_data_only`), the redaction kept; the egress allowlist for the
  hosted aliases.
- Embed and rerank first: a hosted `raindeer-embed` with 1,024 dimensions (another dimension
  needs a migration of `chunks.embedding`, with the reason); the corpus re-embedded
  (`just corpus-sync --reembed`) and 5.9's cassette recorded again; `raindeer-rerank` on a
  hosted rerank API, or none (the fused order) if 5.13's stage figures show it isn't worth the
  calls.
- The other aliases on the development mapping; the phase 2 smoke suite passes live and is
  recorded again; the extraction eval re-run once on the new mapping (AGENTS.md: changed models
  need an eval run).
- `docs/local-environment.md`, the owner checklist and `.env.example`: providers, models, prices
  as the providers list them on the day, the budget split.

Split (owner, 2026-10-29, at the plan): 5.16a without live calls or database writes (ADR-0022,
the egress changes, the mappings, the config test, the docs); 5.16b with the live calls once the
owner's accounts and keys exist (the smoke run and recording, the side-by-side Finnish check,
the corpus re-embedding and its cassette, the extraction eval, the day's prices and the spend).
Added at the plan (owner, 2026-10-29): intake's external path (names and addresses redacted for
a hosted alias), which phase 3 left to the guard.

Files: `docs/adr/0022-*.md`, `infra/litellm/**`, `infra/compose/.env.example`,
`infra/compose/docker-compose.yml` (the mapping switch, the new keys),
`backend/src/raindeer/config.py` (egress defaults), `backend/src/raindeer/llm/**`,
`backend/src/raindeer/security/public.py`, `backend/src/raindeer/prompts/registry.py`,
`backend/src/raindeer/intake/{egress,classify,extract}.py`, `backend/src/raindeer/corpus/**`,
`backend/src/raindeer/commands/corpus/embed_chunks.py`, `evals/fixtures/llm/**`,
`docs/local-environment.md`, `docs/owner-checklist.md`, tests

Done when:
- [x] ADR-0022 accepted by the owner (2026-10-29)
- [x] Every alias answers through the gateway on the development mapping; the smoke suite passes
  live and its cassettes are recorded again (5.16b); the config test checks the hosted aliases
  against the egress allowlist (done in 5.16a)
- [x] The corpus re-embedded on the hosted embedding model; 5.9's replay test green on the new
  cassette (5.16b)
- [x] The extraction eval re-run on the new mapping, report committed, regressions listed (5.16b)
- [x] The budget caps set at the gateway and the spend so far in Notes; `just lint test` green
  (caps in both hosted mappings, 5.16a; the spend and the providers' limits, 5.16b)

Notes:
- 5.16a (2026-10-29), no live call, no database write, spend 0:
  - ADR-0022 (proposed) with amendments to ADR-0012, ADR-0017 and ADR-0021. Owner's choices at
    the plan: Cerebras `gemma-4-31b` on the chat aliases and `qwen-3.8-27b` on verify (Gemma's
    Finnish, from the owner's research), Voyage `voyage-4` and `rerank-2.5`, Mistral OCR
    unchanged; Sonnet 5 for explain and draft on the showcase mapping; 40 € development, 30 €
    showcase, 30 € reserve; per-developer gateways, the shared one deferred; the query always
    redacted; a reranker's 4xx still fails the search.
  - `infra/litellm`: `config.dev.yaml` hosted, `config.showcase.yaml`, the Unraid mapping moved
    to `config.local.yaml`; `LITELLM_MAPPING` picks the mounted file (LiteLLM and the Open WebUI
    key). `max_budget` 15 USD (dev) and 35 USD (showcase), checked in v1.103.0's source
    (`litellm_settings.max_budget`, `_global_proxy_budget_check`), not live; whether it also
    stops master-key requests is 5.16b's to see. Voyage drops `encoding_format` (not verified
    that it takes "float").
  - `security/public.py`: `PublicText`, made only by `public_text`; a scan of `src` holds its
    callers to the corpus, the prompt registry and the smoke suite. The guard takes it next to
    `RedactedText`; `LlmClient.requires_redaction`.
  - The registry marks a message with no values public (system texts, value-free user
    templates). `intake/egress.py` `outbound`: classify and the text extraction redact the user
    message for an alias that needs it; grounding unchanged. `search_corpus` redacts the query
    for the embed and rerank calls, FTS reads it whole; chunk texts (`embed_chunks`,
    `record_embeddings`) and rerank passages go out public. The smoke checks send their inputs
    public.
  - `DEFAULT_EXTERNAL_ALIASES` is every alias; `RECORDED_EXTERNAL_ALIASES` (`raindeer-ocr`) for
    the phase 2-3 cassettes: `tests/conftest.py` sets it for every test, and the extraction
    eval's replay, the integration settings and the replaying test clients use it.
  - Config test: three mappings, every alias in each, the hosted ones fully hosted, an
    allowlist of hosted providers with their key variables (anthropic, cerebras, mistral,
    voyage). The smoke suite's contexts are compared with `config.local.yaml`, the mapping
    that sets `num_ctx`.
- Handover for 5.16b (2026-10-29, end of the 5.16a session, `wip:` commit after `dec8503`):
  - State: ADR-0022 accepted; Cerebras and Voyage accounts with prepaid balances, auto-recharge
    off (Voyage 5 USD, Cerebras 10 USD); `CEREBRAS_API_KEY` and `VOYAGE_API_KEY` in
    `infra/compose/.env`. Checked without printing values: Compose mounts `config.dev.yaml`,
    the settings list all nine aliases as external, synthetic mode is on. The running LiteLLM
    container still has the old (Unraid) mapping: it needs `just up` first. Nothing live has
    run; spend 0.
  - Ask the owner before each live step and before the dev-database write; report results and
    spend after the smoke run, before the corpus and eval steps (the owner's request).
  - 1. `just up` (LiteLLM on the dev mapping). Check `docker logs` for the config load only
    (no `.env`). Look at LiteLLM's admin UI or `/spend` for the spend tracking.
  - 2. Smoke run, live: `just smoke-models` (writes `evals/reports/smoke-models-<date>.{md,json}`),
    then `just smoke-models --record` to replace the cassettes in `evals/fixtures/llm/smoke/`
    with `outcomes.json` (`--alias <role>` records one alias). Check per alias: model names
    accepted, JSON schema, tool call, vision on Gemma, the reasoning block and its tokens (add
    `reasoning_effort` to the mapping if it eats tokens, as Ollama's thinking did in 2.1),
    Voyage's embed (1,024 dimensions; `encoding_format` dropped) and rerank (`top_n` honoured,
    response shape). Update `evals/fixtures/llm/smoke/README.md` ("Live recordings"). A few
    cents.
  - 3. Side-by-side Finnish (owner rates, as in 2.8): temporarily map `raindeer-explain` and
    `raindeer-draft` to `cerebras/qwen-3.8-27b` in `config.dev.yaml`, restart LiteLLM, run
    `just smoke-models --alias explain --alias draft` without `--record`, keep that report
    next to the Gemma one, revert the mapping and restart. The owner picks; if Qwen wins,
    the mapping and ADR-0022 change (amendment).
  - 4. Corpus: `just corpus-sync --fixtures --record` (live, Voyage) records
    `evals/fixtures/llm/corpus/embeddings.json.gz` again (37 requests, 1,181 texts, about
    1.03 M characters, about 0.02-0.03 USD); then `tests/corpus/test_corpus_embed_replay.py`
    must be green on it. Then the dev database (a write, ask first): `just corpus-sync --reembed`
    (live, about the same cost again). To check before: whether `--reembed --fixtures` replays
    the new cassette onto the dev database instead (ADR-0021 amendment 2026-10-28: `--fixtures`
    answers a fresh sync of the whole fixture set only, so it may miss).
  - 5. Extraction eval once on the dev mapping: `just eval extraction --live` (report under
    `evals/reports/`, no cassettes; never `--record`, ADR-0022). Rough guess 1-3 USD on
    Cerebras. List the regressions against `eval-extraction-2026-10-16` (names redacted for the
    hosted aliases is the expected one).
  - 6. Also check: whether the gateway cap stops master-key requests and with which status (a
    429 would make the reranker fall back quietly); `create_host_path: false` refusing a
    mistyped `LITELLM_MAPPING` at `just up` (only `docker compose config` was run).
  - 7. Docs: the providers' prices on the day and their region, retention and training terms
    (the owner notes the terms) in `docs/local-environment.md`; the spend per step here; the
    "Done when" boxes; STATUS; `/review`; one commit `<area>: <what>` with `Task: 5.16`, no
    Co-Authored-By trailer.
- 5.16b (2026-10-29), live, owner present for each step; gateway spend 1.61 USD in all (LiteLLM's
  list prices; Voyage's 200 M free tokens for `voyage-4` likely make its real charge 0):
  - `just up` failed: LiteLLM v1.103.0 with a database refuses `max_budget` without
    `budget_duration` (`proxy_server.py` `_add_proxy_budget_to_db`), and its reset takes a month
    count of one only. Owner's choice: `budget_duration: 365d` in both hosted mappings (the cap
    row: 15 USD, reset 2027-10-29), the config test and ADR-0022 corrected. A mapping edit needs
    `docker restart raindeer-litellm-1` (a mounted file doesn't make `just up` recreate it).
  - Smoke, first run (0.02 USD): every Gemma alias 404 (`cerebras/gemma-4-31b`), followed by
    LiteLLM's cooldown 429s. The account's `/v1/models` lists `qwen-3.8-27b` and `gpt-oss-120b`
    only; the owner confirmed Gemma 4 31B is Cerebras' dedicated capacity, not pay as you go.
    Owner: Qwen 3.8 27B on the chat aliases, GPT-OSS 120B on verify (another family); the
    showcase mapping follows (Sonnet 5 unchanged). ADR-0022 amendment 2026-10-29.
  - Reasoning (0.25 USD for two rating runs): Qwen's default reasoning spends 700-1,100 output
    tokens on a 40-word answer; `reasoning_effort: low` halved that with every check passing,
    but the Finnish answers added facts the document lacks. Owner: default reasoning. Reports
    `smoke-models-2026-10-29-qwen-default.md` and `-qwen-low.md`; the planned Gemma-Qwen rating
    (handover step 3) fell away.
  - Recording (0.13 USD): `just smoke-models --record`, 32/32 checks pass live: JSON schema,
    tools and vision on Qwen; Voyage embed 1,024 dimensions with `encoding_format` dropped;
    rerank honours `top_n` (`results[].index`, `relevance_score`); OCR cassettes came out
    identical. Report `smoke-models-2026-10-29.md`.
  - Corpus (0.02 USD): `just corpus-sync --fixtures --record`, 1,181 texts in 37 requests; the
    replay test and all 1,152 corpus tests green on it. The dev database's 1,181 distinct
    chunk hashes equal the fixture set, so `just corpus-sync --reembed --fixtures` replayed the
    cassette onto it (1,188 chunks, `chunks_left` 0, one vector checked against the cassette),
    no live call. It ran twice (the second by mistake in a check command; an identical replay).
  - Extraction eval (1.18 USD): `just eval extraction --live`, every gate passes (classification
    1.000, text layer 0.974, hosted OCR 0.977, critical wrong 0). Report committed with
    `git add -f` as `evals/reports/eval-extraction-2026-10-29.live.local.{md,json}` (the
    `.local` files are ignored; the replay baseline stays `eval-extraction-2026-10-16`).
    Regressions against 2026-10-16:
    - Direct vision (`vision_hosted`, `vision_vision`) 0.97 -> 0.59: Cerebras answers 413
      "Request payload exceeds maximum size" for Iida's 5-page register extract (both
      renderings, 87 fields each); the 2- and 3-page scans pass. The limit isn't documented
      where checked.
    - Redaction false positives on the hosted path: "Lagen om allmänt bostadsbidrag" becomes
      `[NAME]` in `legal_basis` (three paths), "Ravintola Kalliola Oy" in `employer`; both
      proposed wrong, not critical. The expected loss (landlord and payer names) didn't show:
      rental agreements 15/15, "Kansaneläkelaitos" kept.
    - Vision transcription (`ocr_vision`, not the default): Qwen drops or garbles Finnish
      letters ("Kansanelakelaitos", "Hammaslääkärriasema", "asumistueta"), one critical field
      proposed wrong (`appeal.recipient` "KEL A").
    - `invoice_date` missing on Aleksi's dental invoice on the three text paths (critical, to
      review); `entries[3].gross` missing once on Jari's restyled register (text layer).
    - Better: the dental invoice's `amount_due` now found on both direct-vision paths.
    - Owner decision 2026-10-30 (task 5.14 session, as the agent recommended): the 413 on
      direct vision, the vision transcription's Finnish letters and the missing `invoice_date`
      (flagged for review, not proposed wrong) are accepted; the hosted OCR + text default
      stays (ADR-0022 amendment 2026-10-30). Two become tasks for phase 7's planning, at its
      start: statute and company names kept out of the redaction, and a budget 429 failing as a
      rejected request instead of being retried (`STATUS.md`, "Later / parked ideas").
  - The cap, checked with `max_budget` set below the spend for one run: the gateway refuses
    master-key requests with 429, which the client takes as transient (three tries, then
    `ModelUnavailableError`): a capped reranker falls back to the fused order quietly, a capped
    embed stops the search with the embedder-outage error. Restored to 15 USD; the refused calls
    cost nothing.
  - A mistyped `LITELLM_MAPPING` (`dve`) is refused at `up` ("bind source path does not exist"),
    and the running LiteLLM stays up.
  - Prices on the providers' pages the same day match LiteLLM's table: Cerebras Developer tier
    (pay as you go, "not intended for production use") Qwen 3.8 27B 0.99 / 1.49, GPT-OSS 120B
    0.35 / 0.75; Voyage `voyage-4` 0.06 (200 M free tokens), `rerank-2.5` 0.05 (the page
    contradicts itself on its free tokens). Region, retention and training terms: the owner's.
- Review (2026-10-29, reviewer subagent): nothing blocking; five should-fix items applied
  (`LITELLM_MAPPING` required with no default, Open WebUI's unredacted reach stated, the
  re-recording rule, an ADR-0013 amendment, the scan naming its caller files one by one) and the
  nits on the scan (star import, the construction key, `PublicText()` calls), the hosted caps
  and no-content settings under test, the mapping mount refusing a missing file and the plan's
  file list. Not done: holding `Prompt(` construction to the registry (only the registry builds
  one today) and a hosted-path test of `VisionTranscription` (same reasoning as
  `extract_vision`, which is tested).
- Checks: `just lint test` green after the fixes (see the session log).
- 5.16b review (2026-10-29, reviewer subagent): nothing blocking; applied the ADR's Errors
  paragraph answered (429, an amendment bullet and a 5.13 line), the reset claim's evidence, the
  superseded side-by-side sentence and a reflow. Not done: a clause in `.claude/agents/eval-runner.md`
  on the committed `.live.local` report (its baseline rule already excludes `.local.` names).
  `just lint test` green (5,493 backend tests, frontend 1).

---

## 5.17 Vector order when the reranker is unavailable
Status: done
Depends on: 5.13
Suggested model: sonnet medium

Owner, 2026-10-30, from 5.13b: when the rerank call fails as unavailable (`ModelUnavailableError`:
connection error, timeout, 408, 429 or 5xx after the retries), `search_corpus` serves the fused
order, which ranks worse than the vector stage alone on the recorded run (recall@5 0.767 against
0.933 Finnish, 0.714 against 1.000 Swedish; `evals/reports/eval-retrieval-2026-10-29.md`). A
capped gateway fails the whole search (the embed call goes first), so this covers rerank-only
failures: a rerank timeout or 5xx, or a rate limit on rerank alone.

- Tests first, in `tests/corpus/test_corpus_tools.py`: with the reranker down, the hits come in
  the vector stage's order (candidates the vector stage found, by vector rank; FTS-only ones
  after them in fused order), `reranked` false, each hit keeping its rank at every stage; the
  existing `test_search_returns_the_fused_order_when_the_reranker_is_down` changes with it.
- `corpus/tools.py`, `search_stages`' fallback branch: `ordered` from the whole fused list in
  that order, not only the rerank window, so a vector hit fused below the window is served; the
  chunk texts are read for what is served. The order step is pure, in `corpus/search.py`
  (e.g. `vector_order(fused)`), with its own tests. A reranker answering (200) keeps the current
  path; a `ModelRequestError` still fails the search.
- The retrieval eval is unchanged: an unreranked question still fails the run, and the report's
  vector stage already measures this order. The recorded eval replays unchanged (exit 0).
- ADR-0021 amendment: the fallback order and why.

Files: `backend/src/raindeer/corpus/search.py`, `backend/src/raindeer/corpus/tools.py`,
`backend/tests/corpus/test_corpus_search.py`, `backend/tests/corpus/test_corpus_tools.py`,
`docs/adr/0021-corpus-retrieval-reranker-parameters-and-eval.md`

Done when:
- [x] With the reranker down, `search_corpus` serves the vector order, including a vector hit
  outside the rerank window (tests); the reranked path and the 4xx failure unchanged (tests)
- [x] `just eval retrieval` replays the committed recording with exit 0; ADR-0021 amended;
  `just lint test` green

Notes:
- 2026-10-30 (Opus 5.5): owner approved the plan with `ordered` capped at the rerank window
  (`vector_order(fused)[:RERANK_CANDIDATES]`): built from the whole fused list, and `k` is at
  most 20, so nothing servable is lost. The fallback reads the chunk texts the window lacks.
  Tests first: three pure `vector_order` tests; the down test now expects § 4, § 49, § 35;
  a window of 2 (monkeypatched) serves § 4 from fused rank 3 with its text; a vector stage of 2
  puts the FTS-only § 35 last; a `ModelRequestError` from the reranker fails the search (no
  test covered it before; it passed before the change). A hit keeps the chunk `fuse` chose, so
  its text can be the FTS stage's chunk (noted in the ADR). `just lint test` green (5,542
  backend, frontend green); `just eval retrieval` replay exit 0 (recall@5 0.967 Finnish
  reranked, unchanged). Reviewer: nothing blocking; the ADR's override sentence narrowed so the
  5.13b fused figure stays the fused order's, and a stale `SearchStages` docstring fixed;
  corpus tests rerun after the fixes (38 passed).
