# ADR-0020: Legal corpus — Finlex ingestion, section versions and the corpus write path

- Status: Accepted
- Date: 2026-10-24 (accepted 2026-10-24)
- Amends: the plan's data model (legal corpus tables), ADR-0008 (scope of commands and events),
  ADR-0007 (a `corpus` bucket)

## Context

Phase 5 builds the legal corpus the explainer, verifier and drafter will cite (AGENTS.md rule 7):
statutes with their versions over time, so that "what did the law say when my decision was made"
has one deterministic answer. The plan's tables are `legal_documents`, `legal_versions` (per
statute version), `sections` (per version), `section_refs`, `chunks` and `parameters`;
`citations.section_version_id` waits for a foreign key (task 1.3).

What the Finlex open data API gives (probed 2026-10-24, `https://opendata.finlex.fi`, OpenAPI at
`/v3/api-docs`):
- Consolidated statutes as Akoma Ntoso XML at
  `/finlex/avoindata/v1/akn/fi/act/statute-consolidated/{year}/{number}/{lang}@{version}`, with
  `fin` and `swe` texts. `{version}` is the version number of the **amending act** the
  consolidation follows (`fin@20240836` = after 836/2024), or `latest` (cached for 10 minutes).
  `.../statute-consolidated/list?documentNumber=…&startYear=…&format=json` lists the versions;
  page size is at most 10. No authentication; a `User-Agent` header is required; throttling
  answers 429; gzip is recommended. No licence is stated on the open data pages (statutes
  themselves aren't protected by copyright; the consolidated text carries
  `FRBRauthoritative=false`).
- The listing goes back to about 2015 for these acts: 434/2003 has 9 Finnish versions,
  938/2014 20, 1412/1997 28, 48/2026 4 (the enacted text and three amendments).
- Each version carries `finlex:amendedBy` with every amending act and its
  `dateEntryIntoForce`, free-text editorial notes for staggered dates (`13 § 1.9.2015`) and
  temporary changes (`väliaikaisesti`), and the repealed act.
- A section's `eId` changes with its wording: `chp_1__sec_4v20240836` with
  `finlex:originalVersion="@20240836"` is § 4 as worded by 836/2024; `chp_1__sec_3` is unchanged
  since enactment. Cross-statute links point at `#sec_81`, without the chapter.
- **The newest version can hold text not yet in force.** `938/2014 fin@20260632` (consolidated
  26.6.2026) has § 38 as worded by 632/2026, in force 1.1.2027, followed by a note
  ("… tulee voimaan 1.1.2027. Aiempi sanamuoto kuuluu:") and the wording in force today. One
  consolidated version is not one point in time.
- References inside the same act ("7 §:ssä tarkoitettu") are plain text; only references to
  other acts and government proposals are `<ref>` elements.

Owner decisions (2026-10-24, phase 5 planning): seven acts — the plan's four (434/2003,
938/2014, 1412/1997, 48/2026) and the three the deadline table cites (150/1930, 13/2003,
731/2001); Finnish and Swedish texts.

## Decision

**Section versions are the unit of law.** A section's wording is stored once, however many
consolidated versions repeat it, and carries its own validity:
- `legal_documents`: one row per statute (`statute_id` `938/2014`, type, Finnish and Swedish
  titles, benefit tags from a static registry in `corpus/statutes.py`).
- `legal_versions`: one row per fetched consolidated version and language (`version_number`,
  `date_consolidated`, `source_hash` (SHA-256 of the XML), `snapshot_key`, `fetched_at`). The
  audit trail of what Finlex said.
- `legal_sections`: a section's stable identity in a statute: `section_key` from its number
  (`38`, `8a`, `49c`), prefixed by the chapter only in an act that restarts numbering per chapter
  (the parser detects it); the number label (`8 a §`).
- `section_versions`: one wording of one section in one language: `original_version` (the
  amending act from `finlex:originalVersion`, or `original`), heading, chapter heading, text by
  subsection, `content_hash`, `valid_from`, `valid_to` (open-ended when in force), flags
  (`validity_uncertain`, `temporary`, `repealed`). A row's text and identity never change; its
  validity and flags may, when a later version arrives (an open `valid_to` gets closed by a new
  amendment), and the run's report lists each such change. A Finlex text correction under the
  same key is a new row and the old one gets `superseded_at`, so a citation never changes the
  words under a user.
- `section_version_sources`: which consolidated versions contain which section version, with the
  `eId` there (the citation anchor and the Finlex link).
- `section_refs`, `chunks` and `parameters`: ADR-0021. `citations.section_version_id` gets its
  foreign key to `section_versions.id`.

The plan's `sections (version_id, …)` becomes `legal_sections` + `section_versions`; the plan's
data model is updated with this ADR.

**Validity comes from the amending acts, checked against every version.**
- `valid_from` of a section version is the entry into force of the act named in its
  `original_version`, read from `amendedBy`; for `original`, the statute's own entry into force.
  A staggered date in the editorial notes that names the section (`13 § 1.9.2015`) wins; a note
  the parser can't read sets `validity_uncertain`.
- `valid_to` is the next wording's `valid_from`, or the repeal's entry into force. A
  temporary change (`väliaikaisesti`) is flagged `temporary` and its end date taken from the note
  when readable, else `validity_uncertain`.
- A consistency check replays every consolidated version: for each one, the section versions in
  force on its amending act's entry-into-force date must be the texts that version shows as
  current (the wording after an "aiempi sanamuoto" note counts as current when the note's date
  is later). Disagreements and every flagged section version go into the ingestion report and
  under "Needs owner review"; nothing is resolved silently.
- History before the oldest listed version is what that version's section versions say about
  themselves: `get_section` for a date before a section's earliest known wording answers
  `not_covered`, never the earliest text.

**Ingestion.**
- `corpus/finlex.py`: a Finlex client on `httpx2` (already a runtime dependency): list versions,
  fetch XML, `User-Agent` from `RAINDEER_FINLEX_USER_AGENT`, gzip, one request at a time with a
  pause, 429 and 5xx retried with backoff (`Retry-After` honoured).
- Raw XML goes, before parsing, to a new `corpus` bucket under
  `finlex/{year}/{number}/{lang}@{version}/{sha256}.xml`, never overwritten. The bucket is
  created by the SeaweedFS entrypoint like `documents`. Public data: not encrypted.
- `corpus/akn.py` (parser) and `corpus/history.py` (validity) are pure functions over XML bytes
  and parsed versions, under mypy strict, tested on recorded XML.
- Recorded fixtures: every version of the seven acts in both languages, gzip-compressed under
  `evals/fixtures/corpus/finlex/` (estimated 2–3 MB compressed). Tests and CI never call Finlex.
  `just corpus-sync` fetches live; `just corpus-sync --fixtures` ingests the fixtures.
- Sync is idempotent: a version whose `source_hash` is already stored is skipped; only new or
  changed section versions are written and embedded. A run ends with a report of new, changed,
  superseded and flagged section versions.
- No periodic job in phase 5. A daily poll with change alerts for rules and golden tests comes
  with phase 9, once the rules engine (phase 6) can say what a change affects.

**The corpus write path.** The corpus is public, shared data, not a case file: it has no user,
no data key and no user lock, which ADR-0008's dispatcher and events require (`events.user_id`,
an HMAC keyed from the user's data key). Corpus writes therefore go through **corpus commands**
in `backend/src/raindeer/commands/corpus/` (`ingest_statute`, `seed_parameters`), called
by the sync CLI and, later, the worker. They are the only code that writes the corpus tables (a
test checks this). `ingest_statute` takes one statute in one language with all its parsed
versions (validity needs them together) and runs in one transaction; each command appends a row to an
append-only `corpus_events` table (command, actor kind and id, input hash (plain SHA-256: the
input is public), result counts, correlation id, time). AGENTS.md rule 2 holds for them; ADR-0008
keeps governing case-file writes, and is amended to say so.

## Consequences

Point-in-time answers are deterministic and checkable: one test can ask "which § 38 was in force
on 31.12.2026" and get the old wording, and on 1.1.2027 the new one. Storing section versions
once keeps embeddings to the number of distinct wordings (an estimated 1,000–1,500 rows for
seven acts in two languages), not versions × sections. In return the validity rules are ours: they
read Finlex's amendment metadata and editorial notes, which are free text in places, so flagged
cases need an owner's review, and a lawyer's before staging (as the deadline table). History
starts where Finlex's consolidated versions start (about 2015 for these acts).

Corpus rows are not personal data and survive account deletion; citations point into them, so a
section version is never deleted. The corpus commands add a second, simpler audit log next to
`events`.

## Alternatives considered

- The plan's `sections` per statute version: simple to load, but every amendment duplicates every
  unchanged section, and a version's own date can't say which of its parallel texts is in force.
- Validity from the consolidated versions' dates alone: fails on texts not yet in force inside the
  newest version, and on staggered entry into force.
- Corpus writes through ADR-0008's dispatcher with a nullable `events.user_id`: touches the
  idempotency, HMAC and lock rules every case command relies on, for data that needs none of them.
- Finlex bulk packages (`/fi/avoin-data/lataa-aineistoja`): whole collections through the web
  interface, no API; the REST API serves the seven acts directly.
- Only the newest version (`latest`): no past dates, which the phase's done criterion requires.

## Amendments

**2026-10-27: how validity is computed (owner-approved at the plan of task 5.4).** Measured
on the 156 recorded versions (task 5.4 Notes). Each item replaces or adds to a rule under
"Validity comes from the amending acts".
- `valid_from` is the latest entry into force among the acts in the section's `original_version`
  and its parts' versions (`part_versions`). A section stays `original`, with the same eId, when
  only a subsection or point is amended (871 occurrences in the fixtures), so its own
  `original_version` alone dates such a wording years too early. A date in a note on the wording
  (`pending_from`) wins. So does a staggered date in an act's entry-into-force note that names
  the section.
- A temporary wording is an overlay. The permanent wording keeps its own period. The temporary
  one runs from the later of its period's start and its acts' entry into force, to the day after
  the period ends, flagged `temporary`. On a day covered by both, the temporary one is served. The
  `section_versions` unique key (section, language, `original_version`, content hash) allows only
  one row per wording, so the permanent wording can't be split around the period. This drops "at
  most one row in force per day": at most one permanent and one temporary row are. 5.10's lookup
  prefers the temporary row; `section_version_in_force` (5.1) would raise `MultipleResultsFound`
  on such a day.
- Two wordings of a key valid from the same day are a Finlex text correction, or a wording
  replaced before it took effect (1412/1997 § 14 e: 815/2015 and 299/2016, both from 1.1.2017).
  The wording shown in the latest version wins, then the one Finlex shows first. The other keeps
  the winner's period and is superseded by it, never served (5.7 sets `superseded_at`).
- When an act has no entry-into-force date, its wordings are valid from the day the first
  version showing them takes effect, flagged `validity_uncertain`. Earlier days answer
  `not_covered`. This applies to 150/1930 and three of its amending acts.
- Flagged as well, and dated the same way: a repeal marker shown as `original` is dated by the
  act its text names. The same words shown with different part versions over time are dated by
  the newest version's. A wording whose text holds a validity note the parser didn't read as one
  ("3 momentti on kumottu …, joka tulee voimaan …. Aiempi sanamuoto kuuluu:") is flagged; a
  repealed or expired part's own marker is text and isn't. A temporary wording whose acts take effect only after its period ends
  gets no row and is reported as unplaced.
- The consistency check replays the versions in publication order. Each version is compared, on
  its own act's entry into force, with the history of it and the versions before it. Finlex
  consolidates by publication, so a later-published act with an earlier entry into force isn't
  in a version yet. A section whose every wording in a version takes effect later counts as
  "not in force yet".

**2026-10-27: two flag rules and the corpus write path (owner-approved at the sign-off of task
5.4 and the plan of task 5.7).** Measured on the 156 recorded versions (task 5.7 Notes).
- (A) A permanent wording carrying a temporary act (an act with an end date in `amendedBy`) in
  its `original_version` or part versions is flagged `validity_uncertain`. Finlex leaves an
  expired temporary act's part version on the permanent wording: 1412/1997 § 9 from 1.1.2023
  (1228/2022) and § 11 from 1.1.2023 (984/2022), both languages.
- (B) Where Finnish and Swedish serve wordings of a section whose newest act (the highest of
  `original_version` and the part versions, the statute's own number read as `original`)
  differs on the same day, both wordings are flagged. Compared on every day either language's
  wording changes, served wordings only. Comparing the whole act sets instead flagged twice as
  many, mostly Swedish listing an older part Finnish doesn't. In the fixtures: 1412/1997 §§ 7 a
  (twice), 14, 14 g, 27 b; 434/2003 §§ 29, 53, 54; 731/2001 § 5. The run report lists each
  difference with its acts.
- Rule B needs both languages, so `ingest_statute` takes the history the sync built, not the
  parsed versions: `ingest_statute(statute_id, language, versions, history)`, still one
  statute in one language per call and transaction, one `corpus_events` row per call. It checks
  that every wording's sources are among the versions given. A sync limited to one language
  reads both and writes one.
- The sync fetches every listed version on every run: the history needs all of them, and a
  version Finlex republishes under the same number is caught by its hash. A stored wording that
  no current version shows any more is superseded, its validity left as stored. A superseded
  wording that wins its day again (shown in the newest version) is served again.
  A listed version Finlex doesn't serve stops the statute before anything is written: an
  incomplete history would supersede its wordings and rewrite the validity around them.
- The ingest stages for references (5.8) and chunks (5.9) are called inside `ingest_statute`'s
  transaction with the new section versions and return rows the command writes.
- A stored wording's chapter heading follows the newest version: it is context, outside the
  content hash, so a renamed chapter changes it on the row instead of making a new wording.
  `legal_sections.label` stays as first stored.
- Corpus commands skip the case-file dispatcher, so they check the actor themselves: only a
  system job (`corpus-sync`) writes the corpus, never an agent or a user (AGENTS.md rule 3).
