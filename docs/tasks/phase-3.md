# Phase 3 — Document intake

Goal: a user uploads a document; it is stored encrypted, parsed, classified and extracted to its
type's schema, checked by deterministic rules, and turned into proposed facts, a proposed decision
and an inbox card. The user reviews it in one step. Confirmed income is cross-checked against the
decision. An eval measures field accuracy on a synthetic golden set and compares the text, OCR and
vision paths.
Spec: `docs/implementation-plan.md` → Phase 3, Data model v1, Command layer; `docs/product-concept.md`
→ User flow (step 3, first Now view), Document understanding.
Decisions: ADR-0006, ADR-0007, ADR-0008, ADR-0009, ADR-0011, ADR-0012, ADR-0013, ADR-0014,
ADR-0015 (storage, jobs, parsing), ADR-0016 (extraction, validation, review), ADR-0017 (PII
redaction, model egress).
Branch: `phase-3/document-intake`, from `main` after the phase 2 merge (PR #4).

Phase done when:
- [x] Every golden document, as a born-digital PDF and as a scan (the register extracts also in their second design, 3.3d), uploaded through `POST /v1/uploads`, ends `extracted` with an extraction, proposed facts, proposed decisions (Kela decisions, one per period) and a `document_review` finding; the out-of-scope ones end `failed` with their reason code. Shown by an integration test on recorded fixtures — `tests/integration/test_phase3_flow.py::test_a_golden_rendering_uploaded_ends_as_its_golden_file_says`, 64 renderings (32 PDFs on the text layer, 32 scans on hosted OCR + text), 2026-10-16
- [x] `just eval extraction` on the golden set, report committed under `evals/reports/`, meeting the thresholds the owner confirmed on 2026-10-07 — `evals/reports/eval-extraction-2026-10-16.{md,json}` (task 3.14): classification 1.000, critical fields 0.980 on PDFs and on scans via hosted OCR, none wrong; a replay on 2026-10-16 (3.15) reproduces it, every gate passing:
  - classification accuracy ≥ 0.95 over all renderings, out-of-scope documents included;
  - critical fields (dates, amounts, appeal type, recipient and period) correct ≥ 0.95 on born-digital PDFs and ≥ 0.90 on scans with the default image path;
  - zero critical fields proposed with a wrong value: each one is correct or marked `needs_review`
- [x] The report compares the text-layer, OCR + text (hosted and vision transcription) and direct vision paths on the scans, and the owner has picked the default image path (recorded in ADR-0015 and `docs/local-environment.md`) — five paths in the 3.14 report; hosted OCR + text picked 2026-10-16 (ADR-0015 amendment)
- [x] No value a model read becomes a confirmed fact, an active decision or a cross-check finding without `review_document` or a fact command by the user (tests) — `test_phase3_flow` (after intake every fact and decision is proposed, no benefit, the only cards are document reviews; the mismatch comes after the reviews); `test_commands_intake_job.py` (`test_the_two_period_decision_ends_extracted`: proposed decisions, no facts); `test_commands_record_crosscheck.py::test_aleksis_september_income_mismatches_after_review_only`; `confirm_fact`, `correct_fact` and `review_document` are user-only (`actors={USER}`); agents refused in `test_commands_matrix.py::test_an_agent_may_not_call_a_user_only_command`
- [x] Stored objects hold no plaintext (sentinel test), the object key holds only ids, and `delete_account` removes the user's files; a database dump holds no plain SHA-256 of a file — `tests/storage/test_storage_sentinel.py::test_stored_object_holds_no_plaintext_and_its_key_no_name`; `test_commands_delete_account.py::test_deletes_the_users_files_after_commit`; `test_phase3_flow` (no stored object left after `delete_account`; a dump of every table holds the files' HMACs and no plain SHA-256); `test_security_crypto.py::test_file_hash_is_not_a_plain_sha256_nor_another_purposes_hmac`
- [x] No henkilötunnus, IBAN, phone number or email address from a golden document appears in any recorded model request (test over every cassette); the client refuses unredacted text and any image for an external alias that isn't approved (tests) — `test_intake_text_path_cassettes.py::test_no_request_holds_an_identifier` over every text-request cassette; the image requests (hosted OCR, vision) are stored as their hash only (`test_vision_requests_are_kept_as_their_hash_only`) and their page images necessarily show the identifiers, which go only to the approved `raindeer-ocr` and the local vision alias (ADR-0017; owner, 2026-10-16: ticked on this reading); `tests/llm/test_egress.py` (`test_plain_text_to_an_external_alias_is_refused_before_sending`, `test_an_image_to_an_external_alias_is_refused_even_with_redacted_text`, `test_ocr_to_an_external_alias_that_is_not_approved_is_refused`)
- [x] The income cross-check adds an `income_mismatch` finding for the golden mismatch case and none for the consistent case, after review only — `test_commands_record_crosscheck.py` (`test_aleksis_september_income_mismatches_after_review_only`, `test_sannas_consistent_income_adds_no_finding`); end to end from the recorded extractions in `test_phase3_flow` (one finding, September, 1 410,10 € against 1 650,00 €)
- [x] ADR-0015, ADR-0016 and ADR-0017 accepted by the owner (2026-10-07)
- [x] `just lint test` and CI green; mypy strict covers `raindeer.intake.*`, `raindeer.storage.*` and `raindeer.evals.*` — `just lint test` green 2026-10-16 (2917 backend tests); the strict overrides in `backend/pyproject.toml` cover all three; CI: merged into `main` as PR #5 (merge commit `b84ae59`, 2026-10-16); `main`'s branch protection requires `backend` and `frontend` to pass. Recorded in phase 4 planning from the merge; the run itself not read by the agent (no `gh` on this machine)

Who runs what (ADR-0013): only the owner's machine reaches the models. 3.7, 3.8, 3.9 and 3.14 need
the owner present for live calls and recordings. The other tasks need no models and can be taken
by the other developers, on fakes and recorded fixtures.

Not in this phase:
- deadlines from the extracted appeal instructions and sending date → phase 4 (phase 3 extracts and stores the inputs);
- benefit amounts and the "maybe eligible" card → phase 6;
- employment services letters and receipts: classified, not extracted (ADR-0016) → their specs come with obligations (phase 4) or later;
- email intake (`received_via=email`), HEIC images, malware scanning, retention of orphaned objects → phase 8 or 9;
- the parked agent-proposal items (duplicate proposals for one fact key, `accept_finding` 409 mapping) → phase 7, when agents start proposing. Phase 3's proposals come from the system, and duplicates are handled by the file hash and the finding rule in ADR-0016;
- Docling → only by a new ADR, if the eval shows layout or table errors (ADR-0015).

Order: 3.1, 3.4 and 3.5 in parallel → 3.2 → 3.3, 3.6, 3.10, 3.12 and 3.13 (engine) in parallel →
3.3a → 3.3b → 3.3c → 3.3d → 3.7 → 3.8 → 3.9 → 3.11 → 3.14 → 3.15. (3.3a and 3.3b added 2026-10-13: the golden documents
follow the co-developer's reference set before any recording; 3.3c split from 3.3a the same day; 3.3d added 2026-10-14.)
3.2, 3.5 and 3.6 all touch `config.py` or `pyproject.toml`; expect trivial merge conflicts there.

---

## 3.1 Domain and schema changes for intake
Status: done
Depends on: phase 2 merged; owner: ADR-0015 and ADR-0016 accepted (done 2026-10-07)
Suggested model: opus high

- Decisions: statuses `proposed` and `dismissed` with the ADR-0016 lifecycle; `income_basis_monthly` (`Money`, encrypted column); `corrected_fields` (plaintext field names).
- Documents: `failure_reason` code (plaintext, the ADR-0015 list), set exactly when `failed`; lifecycle `failed` → `received` for a retry (replaces `failed` → `parsing`); unique `(user_id, sha256)`.
- Extractions: `parse_path` (plaintext code); `validation_errors` becomes a typed tuple of field issues (field name, reason code), no values.
- Findings: kind `document_review` with its payload (document, document type, values to check, values missing), and its i18n strings in all three frontend files.
- Fact registry: a `periodic` flag on keys (`income.*`); for periodic keys the one-confirmed-fact rule applies per key and calendar month. Change `_facts.supersede_open` and its tests first. Migration 0004; repositories, export bundle and the views (`/v1/documents`, `/v1/decisions/{id}`, `/v1/benefits`) follow the new fields; proposed and dismissed decisions don't count as active anywhere.

Files: `backend/src/raindeer/domain/**`, `backend/src/raindeer/db/**` (migration `0004_intake.py`), `backend/src/raindeer/commands/_facts.py`, `backend/src/raindeer/queries/**`, `frontend/src/**/i18n*` (finding strings), `backend/openapi.json`, tests

Done when:
- [x] Lifecycle tables for decisions and documents tested pair by pair, including `failed` → `received`
- [x] Tests: two confirmed income facts for different months coexist; a new one for the same month supersedes only that month's; a non-periodic key keeps one confirmed fact
- [x] Migration 0004 up, down and up on a fresh database; the encrypted columns are `bytea`; the metadata-driven export and deletion tests cover the new columns without being listed
- [x] A decision in `proposed` or `dismissed` appears in neither `/v1/benefits` nor the Now view's totals (tests)
- [x] `just lint test` green; `backend/openapi.json` regenerated; owner ran `just migrate` on the dev database — lint, tests and schema done 2026-10-07; owner ran `just migrate` 2026-10-12 (`alembic current`: `0004 (head)`)

Notes:
- Finding strings deferred (owner, 2026-10-07): the frontend has no i18n files yet and none of the six earlier kinds have strings. Strings for every finding kind, `document_review` included, move to phase 8 (`docs/implementation-plan.md`, Phase 8). No frontend change in 3.1.
- Periodic facts (owner, 2026-10-07): a fact of a periodic key needs `valid_from` and `valid_to` in one calendar month (not necessarily the whole month); its month is `valid_from`'s (`fact_month`). `supersede_open` takes that month and leaves other months alone. A superseded periodic fact keeps its validity instead of ending today. `correct_fact` keeps the old fact's month. `answer_onboarding` refuses periodic keys (422): an answer has no month, and the onboarding spec doesn't ask for income.
- `validation_errors` holds `FieldIssue(field, reason)`; both are snake_case identifiers until 3.6 defines the reason codes.
- `corrected_fields` is a tuple of `DecisionField` names (plaintext JSONB), unique, and empty while a decision is `proposed`. A corrected field shows provenance `user` in `/v1/decisions/{id}` and in the decision summaries (`decision_date`).
- Views: `/v1/documents` shows `failure_reason`; the document detail hides dismissed decisions (like dismissed deadlines) and shows proposed ones; `/v1/decisions/{id}` returns a proposed decision with its status (a dismissed one is a 404 since 3.12). The Now card of a `document_review` finding offers no actions and points at the document; since 3.12 `accept_finding`/`dismiss_finding` refuse this kind (409).
- The export bundle's `schema_version` is now `"2"` (new fields).
- Unique `(user_id, sha256)` tested in `test_a_file_hash_is_unique_per_user`. `supersede_open` raises when `month` doesn't match the key's periodic flag.
- Before `just migrate`: an income fact stored without a month (possible only through `answer_onboarding` before 3.1; the onboarding spec never asked for income) would no longer load. None is expected on the dev database; not checked by the agent.
- Migration 0004 adds `extractions.parse_path NOT NULL` and unique `(user_id, sha256)` without a backfill (no intake has run). `decisions.corrected_fields` gets `[]` for existing rows. Test fixtures now give each document its own hash.

---

## 3.2 Document catalog specs and extraction schemas
Status: done
Depends on: 3.1
Suggested model: opus high
Parallel: yes (with 3.4, 3.5)

- `docs/catalog/documents/<type>.yaml` for `kela_decision`, `incomes_register_extract`, `payslip`, `rental_agreement`, `invoice`: description and classification hints, fields with `critical`, the fact key each feeds and how its validity is set, named validation rules with their bounds, golden case ids (filled in 3.3).
- `domain/extraction/<type>.py`: one frozen output model per type, `Money` in cents and ISO dates; the Kela decision covers authority, benefit, decision and sending date, delivery method, period, amount, income basis, legal basis and appeal instructions (type, recipient, period in days).
- A loader and a test that each spec and its model list the same fields, every mapped fact key is registered with a matching value type, and every named rule exists (rules themselves come in 3.6).
- Spec fields stay inside what the fact registry and `Decision` can hold; anything else is listed in Notes for owner review, not added silently.

Files: `docs/catalog/documents/*.yaml`, `docs/catalog/README.md`, `backend/src/raindeer/domain/extraction/**`, `backend/src/raindeer/intake/catalog.py`, tests

Done when:
- [x] Five specs and five models; the spec-model agreement test passes and fails on a hand mutation (a field removed from one side)
- [x] The JSON schema of each model is accepted by the client's structured-output call (test against a fake, as in 2.2)
- [x] The specs' field lists, critical flags, fact mappings and rule bounds are listed under "Needs owner review" in `STATUS.md`
- [x] `just lint test` green

Notes:
- Two periods (owner, 2026-10-09): the Kela decision schema has the shared `Decision` fields plus `periods[]` rows (period, amount, income basis); 3.11 creates one proposed decision per row, 3.12 reviews each. ADR-0016 amendment; 3.11, 3.12 and the phase criterion updated. A test checks shared plus row fields equal `DecisionField`.
- Model shape: every leaf required and nullable (null when the document lacks the value), lists and objects required and not nullable, `extra="forbid"`. `ExtractedPeriod` has no order check, so a reversed period fails one field (`period_order`), not the whole answer; an open-ended period and an unstated end are both `end: null`.
- Rule kinds are a closed set in `domain/extraction/rules.py` (`date_range`, `date_order`, `date_within`, `period_order`, `amount_range`, `integer_range`, `sum_equals`); 3.6 implements one check per kind. `date_range` counts from the day the document was received (3.6 to confirm). A rule may not mix two lists.
- Grounding terms for codes live in the specs (`codes: {code: [terms]}`); `other` has none. How terms match (case-insensitive substring, stems) is 3.6's to decide.
- The loader checks (`intake/catalog.py`, `spec_problems`): field tree and codes against the model; repeated names; facts against the registry (value type, codes, periodic key ⇔ `month_of`, validity fields are dates of the same list item, list fields only `aggregate: sum` per month); several facts from one field need disjoint `where` filters; every value that feeds a fact, its validity dates and its filter field are critical; rule fields exist with the right kind.
- From the review: `income_type` and invoice `category` made critical (they pick the fact or are its value). 3.11 must mark an entry's amount `needs_review` when its `income_type` is null or fails, or the amount drops out of the monthly sum.
- `Decision` can't hold every extraction outcome: `authority`, `benefit` and `decision_date` are required on `Decision`, `AppealInstructions` needs all three parts, `DatePeriod.start` is required; the extraction allows null for each (a `needs_review` field leaves the decision's field empty, ADR-0016). Decide in 3.11 whether a proposed decision allows these nulls, or such a row stays out of the decision until the review fills it. Listed for owner review.
- `Money.currency` has a default, so it isn't `required` in the JSON schema; the client sends no `strict: true` (`llm/client.py`), so this only matters if strict mode is switched on.
- `GET /v1/catalog` still returns no document types (not in this task's files); serving the specs is open for 3.10 or phase 8.
- Follow-up (owner, 2026-10-09): `delivery_method` and `benefit` are critical (phase 4's service date, superseding); `in_person` gained terms (`henkilökohtaisesti`, `personligen`, the agent's choice). Yleistuki has no Swedish term (unknown), so a Swedish decision's benefit goes to review. Empty required `Decision` fields: proposed decisions may lack them, confirming requires them (task 3.12, migration 0005); 3.11 depends on 3.12.
- `raindeer.intake.*` added to the mypy strict overrides now (a phase criterion). Test samples in `backend/tests/intake/samples/` are hand-written TEST values, not the golden set (3.3).

---

## 3.3 Synthetic document generator and golden set
Status: done (owner approved the renderings 2026-10-14; the Incomes Register structure moved to 3.3c)
Depends on: 3.2; owner: `reportlab` approved as a dev dependency (ADR-0015; done 2026-10-07)
Suggested model: sonnet high

- One YAML source per document under `evals/documents/sources/`: the values (the golden truth, in the 3.2 schema's shape), the layout data and every PII value placed (names, addresses, identity codes from the test range 900–999, IBANs). Every page carries a visible TEST mark.
- A generator (`python -m raindeer.evals.documents`, `just documents`) renders each source to a born-digital PDF with reportlab and to a scan: rasterised, slightly rotated, noise and JPEG artefacts, with Pillow. Deterministic: same source, same bytes. Golden extraction files under `evals/golden/extraction/` are derived from the sources, never hand-copied.
- Set: 15–20 documents over the five types, built around the Aleksi story (a revised housing allowance decision, a yleistuki decision, an Incomes Register extract that disagrees with one decision's income basis, a payslip, the rental agreement, a dental invoice), plus one consistent cross-check case, one employment services letter and one receipt (out of scope, for classification), and one unrelated document.
- Hard cases on purpose: an amount split over a line break, a decision with two periods, a payslip whose net doesn't follow from a misprint, a missing sending date.

Files: `evals/documents/**`, `evals/golden/extraction/**`, `backend/src/raindeer/evals/documents/**`, `justfile`, `backend/pyproject.toml`, tests

Done when:
- [x] `just documents` regenerates every PDF and scan byte for byte (test runs the generator twice into a temp directory and compares hashes)
- [x] A test checks every golden file validates against its type's model, and every source's PII list is non-empty and found in the rendered PDF's text layer
- [x] Every page of every rendering carries the TEST mark (test on the text layer; scans by their source)
- [x] Owner has compared the layouts with real documents of each type and noted changes (Notes); `docs/owner-checklist.md` test data item updated (checklist updated 2026-10-11; compared 2026-10-13, changes went into 3.3a and 3.3b; renderings approved 2026-10-14; the Incomes Register extract is 3.3c's criterion)
- [x] `just lint test` green

Notes:
- Built (2026-10-11): `raindeer.evals.documents` (sources, renderers per type on reportlab platypus, scan, golden, generator, `__main__`), `just documents`, 19 sources in `evals/documents/sources/`, renderings in `evals/fixtures/documents/` (AGENTS rule 5) with `manifest.json`, golden files in `evals/golden/extraction/`, `golden_cases` filled in the five specs. Tests: `tests/evals/test_eval_documents.py`, `test_eval_identifiers.py`.
- Owner decisions (2026-10-11): renderings are committed (later cassettes hash the image bytes); `pypdfium2` and `Pillow` come in now as runtime dependencies (approved; 3.7 uses them), `reportlab` and `types-reportlab` (newly approved) as dev dependencies, all capped at the minor version because the bytes depend on them; phone numbers and email addresses are placed and listed as PII too (ADR-0017). The 3.2 specs are approved for the current state, not final.
- Set: personas `aleksi` (revised housing allowance with two periods, yleistuki without sending date, Incomes Register extract, two payslips, rental agreement, dental invoice with the total split over a line break, employment services letter, receipt), `sanna` (the consistent cross-check case and the unrelated gym newsletter), `mikael` (Swedish bostadsbidrag decision with an open-ended period, fixed-term rental agreement with charges included and no deposit), `jari` (toimeentulotuki without delivery method, an extract with benefit, wage and other income, the payslip misprint, health care and water invoices). Every extracted type has 2–5 documents.
- Cross-check story for 3.13: Aleksi's revised decision assumes 1 650,00 € a month from September; his September income is 812,50 € wages (extract and payslip agree) plus 597,60 € yleistuki, a mismatch either way. Its August row (905,00 €) equals the August payslip. Sanna's basis 1 240,00 € equals her two September wage entries; she has no benefit income. Jari's decision covers October, after his extract ends. Golden files carry `persona` so later tasks group a user's documents.
- Golden file: id, type (`null` for the unrelated document), persona, language, received date (the date rules count from it, 3.6), `expected_failure` (`unsupported_type` for the letter and the receipt, `not_recognized` for the unrelated one; an assumption for 3.8's classifier), hard cases, rendering file names, PII per category, extraction in the model's JSON form. The golden value is what is printed: the misprinted net stays, `sum_equals` should send it to review.
- Renderers print every golden value from `values`, and every person and identifier from `parties`; tests check every golden value, grounding term and PII value against the PDF text layer. Organisations' names and streets aren't PII (ADR-0017 redacts person names and street addresses); their IBANs, phones and emails are. The reverse holds too: a test scans every text layer for henkilötunnus, IBAN, email and phone shapes and fails on any value the source doesn't list.
- Scan: pypdfium2 at 150 dpi greyscale, rotation within ±1.2°, blur, paper tone, seeded speckle, JPEG quality 55, one image per page in an image-only PDF (no text layer). Uploaded images (JPEG, PNG, EXIF) aren't in the golden set; 3.7 and 3.10 test them on their own. Renderings total about 6 MB.
- Determinism: reportlab runs with `invariant` and uncompressed page streams (no dependence on the zlib build), noise comes from `random.Random` seeded with the id and page. A fresh PDF must equal the committed one on any platform; scans are compared between two runs on one machine and, committed, by their manifest hash; the manifest also records the scan parameters, so a change to `scan.py` without `just documents` fails. A stale rendering or golden file fails the tests with "run `just documents`". Not verified in CI yet (the PDF comparison is expected to hold on Linux; inference).
- Reviewer (2026-10-11): nothing blocking. Fixed: TEST-mark test asserts the footer per page (TEST-prefixed ids in the body made it weak), uncompressed PDFs, scan parameters in the manifest, the reverse PII scan, an end-only period prints `… asti` / `t.o.m. …`, a payslip basis count check, DVV's published hetu example in the tests. Left: mypy isn't run on tests (repo convention); `format_date`/`format_money` keep an unused `language` parameter so every formatter has one signature.
- Layout comparison (owner, 2026-10-13): a Finnish co-developer wrote student demo documents (`evals/fixtures/documents/student-demo*/` on branch `demo-docs`); the agent compared them with this set (shared page "Golden Set Realism Check"). Owner answers: real payslips show the daily allowance fee as its own deduction (keep it and the spec's `health_insurance` code), employee TyEL is 7,30 % (ours 7,15 %); Kela decisions print both the decision date and the sending date; form-style and clause-style leases both exist. The Incomes Register structure waits for the owner's own extract (ordered 2026-10-13). Decided: the demo-docs documents are the reference for realism and are ported into this generator (3.3a, 3.3b), not imported as PDFs; the general documents (newsletter, receipt, invoices) stay. Unsigned drafts and offers end `unsupported_type` (ADR-0016 amendment 2026-10-13). Study grant decisions and the student persona's benefit rules are parked until after phase 3.
- For owner review (also in `STATUS.md`): layouts and texts are the agent's approximation from memory; statute references, the appeal recipient `Kela, PL 10, 00056 KELA` and the deduction rates are illustrative, not checked; IBANs pass mod 97 but fail the account number's national (Luhn) check digit, which should keep them from being real accounts (tested); phone numbers sit in live mobile and landline ranges, and whether a range is reserved for fiction isn't known. Company names are invented and may match real companies; business ids are `TEST-000000N`.

---

## 3.3a Restyle the golden documents after the reference set
Status: done (owner approved the renderings 2026-10-14)
Depends on: 3.3
Suggested model: sonnet high

- Payslip renderer after the reference (`student-demo-2`, payslips 05–14): employer business id, role and contract term, deduction rows with base, rate and amount, deductions total, "Maksetaan tilille (nettopalkka)", a year-to-date block, the Incomes Register footer. Keep the daily allowance fee line (owner, 2026-10-13); employee TyEL 7,30 %. At least one payslip's year-to-date gross differs from the month's (hard case `ytd_totals`).
- Kela decision renderer after the reference letters (03, 15): sender with unit line, "Päätöksen tunniste", applicant block, longer reasoning with more amounts, full appeal section (channels, the service rule, the next step) and "Tämä päätös on tehty automaattisesti". Decision date and sending date stay printed (owner, 2026-10-13); some periods print as `d.m.yyyy - d.m.yyyy`, one splits over a line break.
- Leases: a clause-style variant next to the form style (owner: both exist); one golden lease moves to it, with an index clause naming a first review date (hard case `review_date`).
- Golden values unchanged unless the layout adds a value or a rate changes (TyEL 7,30 %, daily allowance fee 0,88 %: pension, fee and net recomputed, owner 2026-10-13); gross pay and Aleksi's and Sanna's cross-check values stay (3.13 tests).
- The Incomes Register extract moved to 3.3c (owner, 2026-10-13).

Files: `backend/src/raindeer/evals/documents/**`, `evals/documents/sources/**`, `evals/fixtures/documents/**`, `evals/golden/extraction/**`, tests

Done when:
- [x] `just documents` regenerates everything; the 3.3 tests pass unchanged (determinism, golden values and PII in the text layer, TEST mark, no unlisted identifier) — `test_eval_documents.py` unmodified, 51 passed in `tests/evals`
- [x] Sources list the new hard cases `ytd_totals` and `review_date`; at least one period in each of the two formats — `test_eval_document_layouts.py` (`test_year_to_date_totals_differ_from_the_month_only_when_tagged`, `test_a_review_date_is_what_it_claims`, `test_kela_periods_print_in_both_formats`)
- [x] `test_commands_record_crosscheck.py` passes unchanged — 20 passed against the test database
- [x] The owner or the co-developer compared the restyled PDFs with the reference; changes noted — owner, 2026-10-14: the documents in `evals/fixtures/documents` approved, no changes
- [x] `just lint test` green — 2257 backend tests

Notes:
- Built (2026-10-13): payslips with business id (`layout.business_id`, `TEST-0000005`/`6`), role, contract term, earnings with quantity and unit price, deductions with base, rate and amount (rates in the layout; the renderer checks each amount is the rate of the gross, rounded half up), "Vähennykset yhteensä", "Maksetaan tilille (nettopalkka)", "Kertymät tältä työnantajalta" and the Incomes Register line; pay periods print `d.m.yyyy - d.m.yyyy`. Kela letters with the unit line, "Päätöksen tunniste" (sv "Beslutets identifierare", the agent's wording), an applicant block (Hakija, Henkilötunnus, Hakemus saapunut), longer reasoning, and an appeal section with the service rule (only when the letter names the delivery method), the channels, the recipient and the next step; `automated` prints "Tämä päätös on tehty automaattisesti." (Aleksi's revised and Sanna's decisions). Leases: `style: clause` renders numbered clauses after reference 01 (Aleksi's lease, with the index clause, first review 1.5.2027). Tests: `tests/evals/test_eval_document_layouts.py`.
- Golden values: pension, daily allowance fee and net recomputed on the three payslips at TyEL 7,30 % and 0,88 % (owner, 2026-10-13); gross unchanged. Jari's misprint is now 388,57 € printed against 388,75 €. No other golden value changed.
- Hard cases: `ytd_totals` on aleksi-payslip-2026-09 (1 717,50 € since July) and jari-payslip-misprint (896,00 €, his August payment in jari-incomes-register); `review_date` on aleksi-rental-agreement; `period_line_break`, added by the agent, on jari-toimeentulotuki (the period cell wraps after the hyphen). Periods: Aleksi's revised and Jari's letters use the hyphen, Sanna's the en dash.
- Incomes Register restyle split into 3.3c (owner, 2026-10-13); 3.7 and 3.8 depend on it.
- Reviewer (2026-10-13): nothing blocking. Fixed: deduction rates print with `%` (3.6's amount pattern skips them), a service-rule test, phrase checks ignore line wraps, an unchecked 300 € protected-amount claim dropped from the yleistuki letter (may have been abolished in 2024; inference), an accidental wrap of a reasoning total. Left for the owner (`STATUS.md`): the reference texts put "valittamalla"/"besvär" in every reconsideration letter and "OmaKelassa" in every Finnish letter, so grounding no longer tells appeal type or delivery method apart on them; 3.14 relies on field accuracy there, 3.6 could weigh context-aware terms.
- For owner review: the appeal texts (3rd day after electronic sending, 7th after post), the 400 € income-change reporting threshold, the overpayment set-off sentence, five days a week of yleistuki in four-week payments, perusosa 580,00 €, the landlord's 3/6-month notice and the Swedish wordings are illustrative, not checked. The daily allowance fee threshold (17 255 € a year) now shows: the year-to-date blocks (896–1 717,50 €) sit far below it with the fee still withheld.

---

## 3.3b Student persona in the golden set
Status: done
Depends on: 3.3a
Suggested model: sonnet high

- Persona from `student-demo-2` (reference on branch `demo-docs`) as YAML sources rendered by this generator: the current lease (clause style), one hourly and one monthly payslip from the two employers, the Incomes Register extract (two employers and benefits).
- Out-of-scope documents for classification: the basic and a revised tax card and an employment contract (`expected_failure: not_recognized`, no document type); the rental offer with its draft lease and the job offer with its draft contract (`unsupported_type`, owner 2026-10-13).
- New renderers: tax card, employment contract, offer letter with a draft attached.
- Study grant decisions stay out (parked until after phase 3, owner 2026-10-13). Names, identity codes and IBANs follow the 3.3 rules (test range, PII listed per source).

Files: `backend/src/raindeer/evals/documents/**`, `evals/documents/sources/**`, `evals/fixtures/documents/**`, `evals/golden/extraction/**`, `docs/catalog/documents/*.yaml` (golden cases), tests

Done when:
- [x] The new sources render to PDFs and scans; their golden files validate; the 3.3 tests cover them — 28 sources in the manifest, the 3.3 tests iterate every source; the 19 existing PDFs and scans unchanged byte for byte
- [x] The specs' `golden_cases` list the new in-scope documents; each draft and offer and each tax card or contract carries its expected failure — `test_spec_golden_cases_list_the_golden_files_of_their_type`, `test_a_draft_has_no_extraction`, `test_tax_cards_and_contracts_are_not_recognized`
- [x] `just lint test` green — 2270 backend tests

Notes:
- Built (2026-10-13): persona `iida` after `student-demo-2`. In scope: `iida-rental-agreement` (clause style, ref 01), `iida-payslip-2026-04` (bookshop, hourly, basic tax card, ref 08), `iida-payslip-2026-08` (Datatiimi, monthly, April tax card, ref 14), `iida-incomes-register` (8 wage and 10 benefit entries, 1.1.–28.9.2026; wages 18 400 €, benefits 2 876,90 €, ref 16; current register layout until 3.3c). Out of scope: `iida-tax-card-2026` (ref 02) and `iida-tax-card-revised` (14.4.2026, ref 10; owner) and `iida-employment-contract` (ref 04) end `not_recognized`; `iida-job-offer` (ref 17) and `iida-rental-offer` (ref 18) end `unsupported_type`. Both payslips are `ytd_totals`.
- Sources: `template` (`tax_card`, `employment_contract`, `offer`) picks the renderer before the type; `draft: true` exactly for an offer. A draft keeps its type (the draft lease `rental_agreement`, the draft contract `null`) and, for the lease, its values to print them; it has no golden extraction. Golden files gained `draft` (all 28; owner, 2026-10-13). The 3.3 set test allows up to 30 documents, keeps exactly one unrelated document, and requires a draft lease and a draft contract; type-based checks skip drafts. New renderers `tax_card.py`, `employment_contract.py`, `offer.py`; the clause-style lease prints an optional landlord business id and a draft marking. Tests: `tests/evals/test_eval_document_student.py`.
- Owner decisions (2026-10-13): Iida's payslips keep the daily allowance fee line at 0,88 % as in 3.3a, so the net is 1 446,88 € and 2 667,90 € (reference 1 460,96 € and 2 694,30 €), gross as the reference.
- Deviations from the reference: business ids `TEST-0000007`–`TEST-0000011` and organisation names without "(TEST)", as in the rest of the set; "Kela (TEST)" is "Kansaneläkelaitos" and benefit labels read "Opintoraha, etuus" (the spec's grounding term for benefit, as in Aleksi's extract); the offers greet "Hei," (a lone given name would be unlisted PII); the signatory and the recruiter have invented names (listed as PII); "Et ole kirkon jäsen" is left out of the tax cards; the draft lease's rent review stays in its terms (no `review_date`, which is for golden leases).
- Reviewer (2026-10-13): blocking "Hei Iida," on both offers (the given name wasn't in the PII list) fixed; fixed the template-rule tests (they failed on the values before reaching the rule), the exactly-one-unrelated-document check, a comment. Left: the tax card's basis rows aren't checked to add up (a nit).
- For 3.8 and 3.14: a draft's golden `type` is what the draft would be, and `draft: true` says it must not be extracted. The classifier needs a draft signal next to the type, and 3.14 should score both, so an extracted draft lease doesn't count as a correct classification.
- For owner review (also in `STATUS.md`): the tax cards' texts and figures (the made-up 9 500 € limit, "noin 21/290 euroa", 5 917,52 € paid and 29,60 € withheld by 14.4.) and the contract and offer wordings come from the reference, unchecked.

---

## 3.3c Incomes Register extract after the official template
Status: done (owner compared the extracts 2026-10-14; a second design follows in 3.3d)
Depends on: 3.3b; reference: the co-developer's reports after the official "Raportti tulonsaajalle" template (`student-demo/10b`, `student-demo-2/16b` on `demo-docs`, 2026-10-14; was: the owner's own extract)
Suggested model: sonnet high

- Incomes Register extract renderer after the official template (split from 3.3a, owner 2026-10-13); every register source, the student's from 3.3b included, renders with it.
- Golden values unchanged unless the layout adds a value; the cross-check values stay (3.13 tests).
- Before 3.7: no cassette is recorded against the old register layout.

Files: `backend/src/raindeer/evals/documents/**`, `evals/documents/sources/**`, `evals/fixtures/documents/**`, `evals/golden/extraction/**`, `docs/catalog/documents/incomes_register_extract.yaml`, tests

Done when:
- [x] `just documents` regenerates everything; the 3.3 tests and `test_commands_record_crosscheck.py` pass unchanged — regenerated, only the four register renderings, the manifest and their golden files changed; `tests/evals` 82 passed; `test_eval_documents.py` changed in one place, approved (bare amounts for the register); `test_commands_record_crosscheck.py` 20 passed against the test database (`just test` loads `infra/compose/.env`; confirmed by the owner's run 2026-10-14)
- [x] The owner compared the restyled extracts with a real one (their own extract, or the co-developer against the template); changes noted — owner, 2026-10-14, against the co-developer's 10b/16b: the design differs (colours, shading, watermark, centred cover), content not judged (no Finnish); the agent's row-by-row check below; a second design in the set is task 3.3d
- [x] `just lint test` green — 2288 backend tests

Notes:
- Reference findings (2026-10-14, the previous session's comparison of `10b`/`16b` with our layout; owner answers the same day): (1) wages print no earning period, so golden wage entries carry `earning_period: null`; nothing downstream needs it (optional, not critical; facts and the cross-check use the payment date). (2) The section headings "Maksetut palkat" and "Maksetut etuudet" contain no grounding term, so the spec's codes gain "palkat" and "etuudet" (approved spec change). (3) Each wage amount prints about ten times per payment (five rows and the month total); new hard case `register_month_total`: Iida's March bookshop pay comes in two payments (13.3. 760,00 €, 31.3. 920,00 €), so the month total 1 680,00 € is neither; her totals, payslips and facts are unchanged. (4) The benefits section is the co-developer's assumption (the template shows wages only). (5) The template has no section for other income; ours is "Muut maksetut tulot" with the benefit rows' shape, assumed (owner). (6) Iida's period stays 1.1.–28.9.2026 with the September study grant (16b ends 31.8.). (7) Amounts print without the euro sign, as in the template; the 3.3 golden-value test accepts bare amounts for this type only (owner). (8) The deduction rows need layout data, below.
- Built (2026-10-14): `renderers/incomes_register_extract.py` rewritten: cover (Raportti tulonsaajalle, printed date and time, Tulonsaaja, Tunniste, Maakoodi, Tunnisteen tyyppi, Aikaväli with an en dash), then wages, benefits and other income, each per payer ("Maksaja: name, business id") and month; a wage payment prints the template's eight rows, a benefit its label with "ajalle" and the earning period, then the tax withheld; every month ends with "Kuukausi yhteensä". `Document.running_head` in `layout.py` prints "Tulorekisteriote Aikaväli: d.m.yyyy-d.m.yyyy" from page 2 (unset for the other renderers: their bytes are unchanged). Layout data per source: `printed_time`, `payers` (business id, withholding rate on wages) and one `entries` item per golden entry (label and tax withheld for benefits and other income; empty for wages). The renderer refuses entries out of the printed order (wages, benefits, other; by payer, then date), so golden entries are listed as printed: Aleksi's and Jari's were reordered. Tests: `tests/evals/test_eval_document_register.py` (cover, running head, wage rows and their deductions, benefit rows, payer headings, order, the hard case, and task 3.6's validation grounding every golden value on each text layer; it fails without the new terms).
- Deductions: employee TyEL 7,30 % and unemployment insurance 0,89 % of the gross (as the payslips; 16b agrees), withholding at the payer's rate, which equals its payslips' (Kide 18,50 %, Kirjakauppa Esimerkki 0,50 %, Datatiimi 2,00 %, Kalliola 15,00 %; tested). Made up: Sanna's employers' rates (21,50 %, 12,00 %) and business ids `TEST-0000012`/`13`, the insurer's `TEST-0000014`; Kela's tax on yleistuki at the person's payslip rate (Aleksi 110,56 €, Jari 96,00/99,36/60,18 €), on Iida's study grant 1,40 € (16b), none on the housing supplement and the insurance compensation. Jari's other income is labelled "Vakuutuskorvaus" (was "Muu tulo (korvaus)").
- Deviations from the reference: our TEST header and footer replace its banner, and the footer's page number its "1(3)"; payer names without "(TEST)" and `TEST-` business ids as in the rest of the set; Kela prints as "Kansaneläkelaitos".
- Comparison (2026-10-14): owner, design: theirs looks closer to real paperwork (blue headings, shaded table heads, striped rows, a centred cover box, a TEST watermark, `n(m)` page numbers); ours has the same sections, rows and order in black and white. Agent, content: 144 of Iida's rows equal 16b's, every month total included; the only differences are the planned ones (March in two payments, the September study grant), payer names ("(TEST)", "Kela") and business ids, none of them a checked value. Task 3.6's validation on the co-developer's reports with their true values: 10b 61 and 16b 81 values grounded, none to review; one wrong March gross goes to review. Both carry the classification hints "tulorekisteri", "tulorekisteriote", "maksupäivä". Model extraction on either design is unmeasured until 3.14; the owner asked for a second design in the golden set to measure it (3.3d).
- Reviewer (2026-10-14): nothing blocking. Fixed: the payslip test now checks the register itself (the wage entry, the rates and the printed tax for the four payslips paid within an extract's period), negative tests for every renderer guard, a payer layout no entry uses is refused, the tax withheld stays last in a month total. Left: the classification hints "ansaintajakso" and "tulotiedot" are no longer printed (the type still has "tulorekisteri" and "tulorekisteriote"; adding "Raportti tulonsaajalle" is a spec change for 3.8); a month heading can end a page with its rows on the next (cosmetic); the employee rates are written in the renderer and the tests (as in 3.3a).
- For owner review (also in `STATUS.md`): the benefits and other income sections (assumed), the made-up tax rates and amounts above.

---

## 3.3d The register extracts in a second design
Status: done
Depends on: 3.3c
Suggested model: sonnet high

- A second rendering of every Incomes Register source in the co-developer's visual style (`10b`, `16b` on `demo-docs`): blue headings with an accent bar, a centred cover with a grey box of bold labels, shaded table heads and month rows, striped payment rows, a diagonal TEST watermark, the running head split left and right, `n(m)` page numbers from page 2, the footer band. Our TEST header and footer stay. Same golden values; the eval measures whether extraction survives a redesign (owner, 2026-10-14).
- `<id>.restyled.pdf` and `<id>.restyled.scan.pdf`; a source opts in with `restyled: true` (register sources only); golden `renderings` gain `restyled` and `restyled_scan` (null elsewhere); the manifest records them.
- Every existing rendering stays byte for byte.

Files: `backend/src/raindeer/evals/documents/**`, `evals/documents/sources/*-incomes-register.yaml`, `evals/fixtures/documents/**`, `evals/golden/extraction/**`, tests

Done when:
- [x] `just documents` regenerates everything; the existing PDFs and scans are unchanged; the 3.3 tests pass unchanged — only `manifest.json` and the golden files (two null fields each, the registers' file names) changed besides the 8 new renderings; `test_eval_documents.py` untouched
- [x] The restyled PDFs pass the plain ones' text-layer checks (golden values, PII listed and found, no unlisted identifier, TEST mark per page, running head, deductions) and task 3.6's validation grounds every golden value on both designs — `test_eval_document_register.py` runs its text-layer tests on both designs (`design` fixture); `tests/evals` 103 passed
- [x] `just lint test` green — 2309 backend tests

Notes:
- Owner decisions (2026-10-14): all four register sources; restyled scans too; the restyled renderings count toward 3.14's thresholds.
- Built (2026-10-14): `render_restyled` in `renderers/incomes_register_extract.py` (the plain path draws exactly as before), `RESTYLED` dispatch in `renderers/__init__.py`, `Source.restyled` (register sources only), golden `renderings.restyled`/`restyled_scan`, manifest entries `restyled`/`restyled_scan`; scans seeded with `<id>.restyled`. `Document.decorate` in `layout.py` draws behind each page with its number and the page count; a decorated document is laid out twice (the first pass, on a deep copy of the flowables, counts the pages), the others once as before. The second design: blue headings and payer lines, an accent bar beside the cover title and the running head, a centred cover (34 pt title) with the fields in a grey box, shaded table heads and month rows, striped payment rows, a diagonal light TEST watermark, "Tulorekisteriote" left and "Aikaväli: …" right, `n(m)` from page 2 (the cover not counted), the three-block footer band. Our TEST header and footer stay. Same words as the plain design (tested word by word); the 8 new renderings add 3,5 MB (scans are about as large as the plain design's), the fixtures 16 MB in all.
- Tests: the register tests that read a text layer run on both designs; new: every register source has a second design and only those, the flag is refused on another type, committed second-design files match the manifest and a fresh render, same words in both designs, `n(m)` page numbers, restyled scans are one image per page, and the 3.3 text-layer checks (TEST footer, PII printed and listed, golden values printed) for both designs.
- Reviewer (2026-10-14): nothing blocking. Fixed: the same-words test checks both directions (the restyled design may add only page numbers, the watermark and a table head repeated where a table breaks at another row: Iida's does once), separate errors for a type without a second design and a source not marked restyled (tested), the generator asserts the restyled files instead of skipping them silently. Left: the 3.3 PII patterns are copied into the register test, not shared, because sharing them means editing `test_eval_documents.py`, which this task keeps unchanged.

---

## 3.4 Encrypted document storage
Status: done
Depends on: phase 2 merged; owner: ADR-0015 accepted and `boto3` approved (both done 2026-10-07)
Suggested model: opus high
Parallel: yes (with 3.1–3.3, 3.5)

- SeaweedFS entrypoint creates the `documents` bucket; settings for endpoint, keys and bucket from the existing `RAINDEER_S3_*` variables.
- `storage/`: `DocumentStore` interface, S3 implementation on `boto3` (in a thread, path-style), in-memory fake. Object keys from ids only.
- `security/crypto.py`: file encryption with the HKDF label `raindeer/file/v1` and the ADR-0015 associated data; keyed file hash with `raindeer/file-hash/v1`.
- ADR-0009 gets a dated amendment for files once the owner has accepted ADR-0015.

Files: `infra/compose/seaweedfs/entrypoint.sh`, `infra/compose/.env.example`, `backend/src/raindeer/storage/**`, `backend/src/raindeer/security/crypto.py`, `backend/src/raindeer/config.py`, `backend/pyproject.toml`, `docs/adr/0009-*.md`, tests

Done when:
- [x] Round-trip test; a ciphertext moved to another document id or user fails to decrypt; a ciphertext made with the field key fails as a file and the reverse (`tests/security/test_security_crypto.py`: `test_file_round_trip`, `test_file_moved_to_another_document_raises`, `test_file_moved_to_another_user_raises`, `test_field_ciphertext_fails_as_a_file_and_the_reverse`, `test_file_key_is_neither_the_data_key_nor_the_field_key`)
- [x] Sentinel test against the dev SeaweedFS (marked like the `keycloak` test, skipped when unreachable): the stored object contains no plaintext, its key no name (`tests/storage/test_storage_sentinel.py`, marker `seaweedfs`; passed against the dev instance 2026-10-12)
- [x] The keyed hash differs between users for the same file and is stable for one user (`test_file_hash_is_hex_hmac_stable_for_one_user`, `test_file_hash_differs_between_users_for_the_same_file`)
- [x] `just up` from a clean SeaweedFS data directory creates both buckets (checked by the owner or with a throwaway data directory) — checked twice by the agent with a throwaway container on a temporary data directory (same image and entrypoint): both buckets exist, the `langfuse` identity is refused on `documents`, and with `-volume.max=64` both buckets take writes in either order
- [x] `just lint test` green; `raindeer.storage.*` under mypy strict (1752 backend tests passed, 2026-10-12)

Notes:
- Built (2026-10-12): `security/crypto.py` gains `FileCipher` (by document id) and `file_hash` (lowercase hex, fits `Sha256Hex`); `FieldCipher` and `FileCipher` share private `_seal`/`_open`, the field byte format and messages unchanged except the `TypeError` text (now one id per message). `raindeer.storage`: `DocumentStore` protocol, `document_key`/`user_prefix` (UUID objects only), `StorageError` with `ObjectNotFoundError` and `StorageUnavailableError`; `storage/memory.py` (`InMemoryDocumentStore`, inspectable `objects`); `storage/s3.py` (`S3DocumentStore.from_settings`, `StorageConfigMissingError`, `close()`). Settings `s3_endpoint`, `s3_access_key`, `s3_secret_key` (optional like the LLM settings), `s3_bucket` (`documents`), `s3_region` (`us-east-1`, signing only). Tests: `tests/storage/` (contract tests over the fake and live S3, sentinel, S3 configuration and error mapping on a stub client).
- The store doesn't encrypt: callers store `FileCipher` output. Not wired into the API or `delete_account` yet (3.10).
- Dependency: `boto3>=1.43.111,<1.44` (resolved 1.43.111, with `botocore` 1.43.111, `s3transfer` 0.19.2, `jmespath` 1.1.0). No type stubs (owner, 2026-10-12): mypy ignores missing imports for `boto3` and `botocore.*`; the untyped values stay inside `storage/s3.py`. boto3's default request checksums work with SeaweedFS 4.47 (`DeleteObjects` included), so no checksum setting.
- Errors: `NoSuchKey` → `ObjectNotFoundError`; connection errors, timeouts and 5xx after boto3's retries (standard mode, 3 attempts) → `StorageUnavailableError`; anything else (`AccessDenied`, `NoSuchBucket`) → plain `StorageError`, so a missing bucket never reads as a missing document. Messages carry codes and type names only.
- `delete_user` lists from the start on every page (no continuation token over deleted keys), deletes in batches of up to 1000, raises on any per-key error, and raises when the store still lists keys it reported deleted (review).
- SeaweedFS deviation (approved by the owner 2026-10-12): `entrypoint.sh` now runs `weed server -volume.max=64`. With the default of 8, Langfuse's collection held all 8 volumes on the dev instance and every write to `documents` failed with 500 ("No writable volumes and no free volumes left"); a fresh stack races the same way. Volumes aren't preallocated, so unused slots cost no disk. The dev SeaweedFS was restarted twice by the agent (data kept); an empty test folder from the failed run was removed with `fs.rm`.
- Existing stacks: `just up` doesn't recreate a running container when only the mounted entrypoint changes; `docker compose -f infra/compose/docker-compose.yml restart seaweedfs` once. The owner's is the only stack and was restarted (owner, 2026-10-12). The live tests fail with that hint on `NoSuchBucket`.
- The live tests write to the dev `documents` bucket under fresh user ids and delete them afterwards. The unreachable-endpoint test takes about 5 s (boto3 retries against a closed port).
- For owner review (also in `STATUS.md`): SeaweedFS removes empty folders on its own, a few minutes after the last object goes, so a deleted user's `users/{id}/` folder name and timestamps stay visible for that long; a folder left by a failed upload (no object ever stored) isn't removed at all. Candidates: the phase 9 retention job, or an explicit folder removal in `delete_account` (3.10).
- Reviewer (2026-10-12): nothing blocking. Fixed: the `delete_user` progress check, the raw client closed in the sentinel test, a `delete_user` count assertion there. Left: `_require_uuids` exists in both `security/crypto.py` and `storage/__init__.py` (a private helper; sharing it would couple the packages).

---

## 3.5 PII redaction and the model egress guard
Status: done
Depends on: phase 2 merged; owner: ADR-0017 accepted, `presidio-analyzer` and a Finnish spaCy model approved (both done 2026-10-07)
Suggested model: opus high
Parallel: yes (with 3.1–3.4)

- `security/pii.py`: deterministic recognizers for henkilötunnus (checksum, every century sign including the 2023 additions), IBAN (mod 97), Finnish phone numbers and email addresses; a `RedactedText` type returned only by the redactor.
- Name and street-address redaction through Presidio with a Finnish spaCy model, keeping postal code and municipality. Check the model's install path with uv (wheel URL or package) and record it.
- Settings `RAINDEER_LLM_EXTERNAL_ALIASES` (default `raindeer-ocr`) and `RAINDEER_SYNTHETIC_DATA_ONLY`; the approved external aliases as a constant in `llm/aliases.py` (`raindeer-ocr`, ADR-0017). `LlmClient` raises `EgressRefusedError` for text that isn't fully redacted, and for any image or document, sent to an external alias that isn't approved, without synthetic mode. No content in the error.
- Test that every alias in `infra/litellm/config.*.yaml` whose provider prefix isn't local is in the default list, and that each approved alias still maps to the approved provider (the provider name lives in the test, not in `backend/src`).

Files: `backend/src/raindeer/security/pii.py`, `backend/src/raindeer/llm/client.py`, `backend/src/raindeer/llm/errors.py`, `backend/src/raindeer/config.py`, `infra/compose/.env.example`, `backend/pyproject.toml`, tests

Done when:
- [x] Table tests: valid identity codes with each century sign are redacted, ones with a wrong checksum are not; valid IBANs are, mod-97 failures are not; phone and email formats as listed in the test (`tests/security/test_security_pii.py`: 13 century signs valid and with the next check character, impossible dates, IBANs grouped, compact, lowercase and failing mod 97, 13 phone formats and 10 look-alikes that stay, two identifiers in a row, emails)
- [x] Tests: the client refuses plain text, image and document calls to an external alias that isn't approved, and allows them to a local alias and to the approved OCR alias; synthetic mode allows images (`tests/llm/test_egress.py`, over `chat`, `structured`, `embed`, `rerank` and `ocr`; the refusal log in `test_no_text_in_logs.py`)
- [x] The config-versus-setting test fails when an external alias is removed from the default, and when the approved OCR alias is remapped to another provider (`tests/llm/test_external_aliases_config.py`: the real files against the `Settings` default and `.env.example`, and the check run on altered mappings)
- [x] Redaction recall on the 3.3 sources is measured in 3.14; here, a test on hand-written Finnish samples finds every placed name and street address (10 name samples: first name first, surname first, inflected, hyphenated, all capitals; 8 address samples; postal code and municipality kept)
- [x] `just lint test` green (1903 backend tests, 2026-10-12)

Notes:
- Built (2026-10-12): `security/pii.py` with `redact_identifiers(text) -> str` (henkilötunnus with date and mod-31 check, every century sign, the 900-999 range included; IBAN mod 97, any country, grouped or compact, case-insensitive; Finnish phone numbers, international and domestic, 8-11 digits; email) and `redact(text) -> RedactedText` (also names and street addresses). Placeholders `[HETU]`, `[IBAN]`, `[PHONE]`, `[EMAIL]`, `[NAME]`, `[ADDRESS]`. Each pattern match is accepted only when a checksum or digit count passes; a shorter prefix is tried when a match runs into the next word, and the search resumes right after the replaced part. Phone numbers aren't looked for inside IBAN-shaped tokens, so a mod-97 failure stays whole.
- `RedactedText` is a `str` subclass whose constructor needs a key private to `pii.py`; any string operation on it gives a plain `str`. The client checks the type (owner, 2026-10-12): for an external alias that isn't approved, every message, the system prompt included, must be `RedactedText`, so a rendered prompt goes through `redact` as a whole. Synthetic mode lifts only the image and document rule.
- Names and addresses: Presidio with only two recognizers, spaCy's `PERSON` and a street pattern (Finnish and Swedish street suffixes, house number, staircase, apartment; spaces only, so the postal code line stays). Presidio's predefined recognizers stay off (some use `tldextract`, which fetches the public suffix list). Two deterministic steps around the model: ALL-CAPS words are title-cased before NER (same length, offsets hold; "VIRTANEN MATTI" was missed otherwise), and a one-word name takes in one capitalised word next to it on the same line (the model found only "Virtanen" of "Virtanen Matti" when an address line followed). Presidio and spaCy are imported on first `redact`, not when the client is imported (0.36 s); a missing model raises `RedactionModelMissingError` instead of Presidio's runtime download.
- Model choice (measured on the samples): `fi_core_news_sm` missed five names, `md` two (first names after the surname, all capitals), `lg` none. `fi_core_news_lg` 3.8.0: 230 MB wheel, 261 MB installed. Install path: spaCy models aren't on PyPI; the release wheel `https://github.com/explosion/spacy-models/releases/download/fi_core_news_lg-3.8.0/fi_core_news_lg-3.8.0-py3-none-any.whl` in `[tool.uv.sources]`, its hash in `uv.lock`; `uv sync` installs it like any dependency.
- Dependencies: `presidio-analyzer>=2.2.364,<2.3` (resolved 2.2.364; ships `py.typed`, no mypy override), `spacy>=3.8,<3.9` (3.8.16, needed by the 3.8 model), `fi-core-news-lg` (URL above). Pulled in: `thinc`, `phonenumbers`, `tldextract`, `regex` and spaCy's helpers.
- Client: `LlmClient(external_aliases=..., synthetic_data_only=...)`, defaulting to the settings' defaults; `from_settings` passes `RAINDEER_LLM_EXTERNAL_ALIASES` (comma-separated, unknown alias names rejected, empty means none) and `RAINDEER_SYNTHETIC_DATA_ONLY`. `_check_egress` runs first in `chat`, `structured` (the caller's messages; the retry adds only the model's answer and the correction), `embed`, `rerank` (query and documents) and `ocr`, before tracing, so a refused call sends nothing and leaves no trace. `EgressRefusedError(alias, reason)`, reason `unredacted_text`, `image` or `document`; the warning `llm.egress_refused` carries the alias, the reason and the call context only. `DEFAULT_EXTERNAL_ALIASES` and `APPROVED_EXTERNAL_ALIASES` (both `{raindeer-ocr}`) in `llm/aliases.py`.
- Config test: local means the prefixes `ollama/`, `ollama_chat/`, `hosted_vllm/`; a model without a prefix counts as external. The approved provider (`mistral/` for `raindeer-ocr`) lives in the test.
- Known limits, for 3.14's recall measurement and owner review (also in `STATUS.md`): an organisation name can lose words that read as a first name ("Kiinteistö Oy Hervannan Helmi" → "Kiinteistö Oy [NAME]"); streets without a suffix ("Esplanadi 5", "Toinen linja 3") are kept; Swedish names rely on a Finnish model. The phone pattern may take a space-separated date ("01 09 2026") or a reference number written with leading zeros ("0024 1170 0035"), on the local path too, since identifiers are always redacted; Finnish reference numbers normally have no leading zero. A henkilötunnus followed directly by "/" and a digit is kept.
- Reviewer (2026-10-12): one blocking item, fixed: after a shorter prefix was accepted, the rest of the match wasn't searched again, so a second phone number or IBAN right after the first leaked (four cases now in the tests). Also fixed: the domestic phone lookbehind (missed "Puh.040…"), case-insensitive IBANs, the refusal log test (structlog wasn't capturing; now in `test_no_text_in_logs.py`), the missing-model guard, a bounded lookback for the name widening, an ALL-CAPS heading test. Left for the owner: whether `_is_local` by prefix is enough (an Ollama cloud tag, or `hosted_vllm/` with a remote `api_base`, would count as local); the phone numbers in the tests have real-number shapes.

---

## 3.6 Validation rules and the grounding check
Status: done
Depends on: 3.2
Suggested model: opus high
Parallel: yes (with 3.3–3.5, 3.10)

- `intake/validation.py`, pure (no I/O, no models), tests first: the named rules from the specs (date range, period order, sending date not before decision date, amount bounds, sums to the cent) and the grounding check.
- Grounding: normalise Finnish formats (`1 234,56 €`, `1234,56`, `23.10.2026`, `23.10.26`, month names) and find each critical value in the document text; report the field as `needs_review` with a reason code when it isn't there.
- Output: per field `ok` or `needs_review` (reason code), plus the payload with failed fields removed. Nothing in the result or its errors quotes a value.

Files: `backend/src/raindeer/intake/validation.py`, tests

Done when:
- [x] At least 40 table cases over the five types, including an amount split over a line break, a date in two formats, an invented amount and an invented date (both `needs_review`)
- [x] Property test (Hypothesis): any amount formatted the Finnish way and placed in random text is found; an amount not in the text is never reported as grounded
- [x] `raindeer.intake.*` under mypy strict; `just lint test` green

Notes:
- 67 table cases, 22 amount and 14 date parsing cases, two Hypothesis properties (also run at 10,000 examples). `hypothesis` 6.169 added as a dev dependency (owner, 2026-10-12).
- `validate_extraction(spec, extraction, text, received_on)`: the extraction is already schema-valid (`LlmClient.structured`); `received_on` is the Helsinki date the document was received, `date_range` counts from it. Result: `fields` (every leaf by indexed path, `periods[1].amount`, with reason codes) and `payload` (the extraction with every `needs_review` field null, kept out of `repr`). Errors name paths and types only.
- Reason codes: `missing` (a critical value is null, an empty period or a blank string), `not_in_text`, `out_of_range`, `date_order`, `outside_period`, `period_order`, `sum_mismatch`. A failed rule marks every field it reads (`date_within` also marks the reporting period); a rule is skipped when a value it reads is null. A legitimately absent critical value (an agreement until further notice, no deposit, no sending date) is `missing` too; 3.12 decides how the review shows it.
- Grounding (owner, 2026-10-12): whitespace collapsed, soft and line-end hyphens joined. Amounts: `1 234,56`, `1234,56`, `1.234,56`, split by a line break inside the thousands or after the comma; whole euros only with `€`, `e`, `eur`, `euroa` or `,-`; no decimal point; not a percentage or hours; a number inside a longer thousands group isn't found on its own, and a number just before one is read as part of it. Dates: `d.m.yyyy` (spaces allowed), `d.m.yy` (20yy), ISO, Finnish and Swedish month names, a period's yearless start (`1.8.–31.8.2026`, `1.–31.8.2026`, across a year end). Codes: each term at a word start, any ending, case-insensitive; a code without terms (`other`) needs none. Integers: standalone, not part of a date, amount or range. Critical text (`appeal.recipient`): case-insensitive substring.
- `posti` dropped from the Kela `post` terms (owner, 2026-10-12): as a word start it grounded on every postal address.
- Reviewer: one blocking item fixed (a blank text value counted as grounded), three false groundings fixed (`9, 10` read as an amount, percentages and hours, the day of a date as a number of days), two nits taken (a lone `E`, spaced dates with a two-digit year).
- Open for the owner: an extraction with an empty `periods` or `entries` list passes as all `ok` (lists aren't checked); 3.11 or the spec could send it to review.

---

## 3.7 Parsing and the OCR provider
Status: done
Depends on: 3.3, 3.3a, 3.3b, 3.3c, 3.3d (recordings run on the final golden scans, the restyled ones included), 3.5; owner: `pypdfium2` and `Pillow` approved (done 2026-10-07); present for the live OCR and transcription recordings
Suggested model: opus medium

- `intake/parsing.py`: text layer per page with pypdfium2; image-page threshold set from the golden PDFs and scans; page rendering to PNG; image normalisation (EXIF orientation, longest edge capped).
- `intake/ocr.py`: the `OcrProvider` protocol, `VisionTranscription` (`raindeer-vision`, prompt `transcribe_page/v1`) and `HostedOcr` (`LlmClient.ocr`); setting `RAINDEER_INTAKE_OCR` (default `hosted`, ADR-0015).
- Record cassettes for both providers on the golden scans. Check with a page that has an embedded image whether LiteLLM forwards `include_image_base64: false` (parked from phase 2).
- Update ADR-0012's open question on a local engine behind `/v1/ocr` (not pursued, ADR-0015).

Files: `backend/src/raindeer/intake/parsing.py`, `backend/src/raindeer/intake/ocr.py`, `backend/src/raindeer/prompts/transcribe_page/v1.yaml`, `backend/src/raindeer/prompts/versions.lock`, `evals/fixtures/llm/intake/**`, `backend/pyproject.toml`, `docs/adr/0012-*.md`, tests

Done when:
- [x] Every golden PDF's text layer contains its source's values; every scan is detected as image pages
- [x] Both providers return text for each golden scan from cassettes; word recall per scan in the test output; no `image_base64` in any OCR cassette
- [x] Encrypted and over-long PDFs and a corrupt file raise typed errors the job maps to `unreadable` (tests)
- [x] `just lint test` green

Notes:
- Done 2026-10-14 (owner present for the recordings). Plan approved as proposed: image page below 50 non-whitespace characters (golden: born-digital pages 252 and up, scan pages 0); greyscale PNG at 200 DPI, longest edge at most 2400 px; hosted OCR per page image, not per PDF (same input as vision); word recall printed, no pass mark (3.14 measures accuracy); hosted calls traced as `hosted_ocr`/`v1`. `pyproject.toml` unchanged: pypdfium2 and Pillow were pinned in 3.3 and 3.10.
- Cassettes match on the request body, so page PNGs must be byte-identical in CI. Checked in Docker (linux/amd64, same pypdfium2 5.14.0 and Pillow 12.3.0) against macOS arm64: scan pages decode to the same pixels; PNG level 9, JPEG q90, uncompressed PNG and the scanner's embedded JPEG give the same bytes; PNG levels 1, 3 and 6 (Pillow's default) don't; born-digital pages differ in pixels (font rasterisation). PNG level 9 chosen; `evals/fixtures/llm/intake/ocr/pages.json` pins every scan page's SHA-256, and a test fails with that cause if a dependency changes the bytes.
- Recorded with `just record-ocr` on 32 scans (57 pages), both designs of the register extracts: word recall against the born-digital twin, hosted 0.986–1.000 (mean 0.997), vision 0.888–1.000 (mean 0.977; lowest `sanna-incomes-register.scan` 0.888, `iida-payslip-2026-04.scan` 0.912). Vision took about 30 s a page. The first vision attempts failed on the owner's VPN, not on the model.
- `include_image_base64: false` is forwarded by LiteLLM: on `evals/fixtures/smoke/ocr-embedded-image.pdf` Mistral listed the picture with `image_base64: null`. ADR-0012's local OCR question closed (not pursued, ADR-0015).
- `evals/documents/text.page_texts` now reads through `intake.parsing`, so 3.3's golden-value tests check intake's parser; `PDFIUM_LOCK` moved to `intake.parsing` and uploads use it. Uploads still repeat the PDF checks of `parsing._open_pdf` (reviewer nit, left).
- Reviewer: nothing blocking; fixed the bitmap closed outside the PDFium lock, ICC profiles kept on uploaded images, a test that compared a constant with itself, malformed EXIF and zero-size pages as untyped errors, and `--missing` re-recording the embedded-image page. Left: a cut-off vision answer can't be detected (`ChatResult` has no `finish_reason`), noted in 3.9.
---

## 3.8 Classification and text-path extraction
Status: done
Depends on: 3.2, 3.3, 3.3a, 3.3b, 3.3c, 3.5, 3.6, 3.7; owner: present for prompt iteration and recordings
Suggested model: opus high

- `intake/classify.py`: prompt `classify/v1` on `raindeer-small` over the redacted text of the first pages, with the specs' hints; `other` and the two out-of-scope types map to their failure reasons. An unsigned draft or an offer (a draft lease, a job offer with a draft contract) ends `unsupported_type` whatever its type (owner, 2026-10-13; ADR-0016 amendment).
- `intake/extract.py`: prompt `extract_<type>/v1` per type on `raindeer-extract`, structured output with the 3.2 model, then 3.6's validation. Returns the payload, field issues, alias, prompt version and parse path.
- Iterate the prompts on the golden PDFs with the owner; record cassettes of the final versions. Prompt changes after recording mean a new version and a re-record (ADR-0014).

Files: `backend/src/raindeer/intake/classify.py`, `backend/src/raindeer/intake/extract.py`, `backend/src/raindeer/prompts/{classify,extract_*}/v1.yaml`, `backend/src/raindeer/prompts/versions.lock`, `evals/fixtures/llm/intake/**`, tests

Done when:
- [x] From cassettes: every golden PDF is classified as its type, and each out-of-scope document gets its reason (`test_every_golden_pdf_is_classified_as_its_type`, 32 PDFs with the 4 restyled; type, draft flag and failure reason)
- [x] From cassettes: every golden PDF extracts to a valid payload; field results printed per document in the test output (the measured accuracy is 3.14's) (`test_every_extracted_pdf_gives_a_valid_payload`, 24 PDFs)
- [x] A test fails if a request in the extraction cassettes contains an identity code, IBAN, phone number or email address (`test_no_request_holds_an_identifier` over the classify and extract cassettes, plus self-tests of the check)
- [x] `just lint test` green (2518 backend tests, 2026-10-15)

Notes:
- From 3.3b: drafts (`draft: true` in the golden file) keep the type they would have (`iida-rental-offer` is `rental_agreement`) and must end `unsupported_type`; the classifier needs a draft signal next to the type, and "classified as its type" for a draft means type and draft flag both right.
- Done 2026-10-15 (owner present for the live runs and recordings). Plan approved as proposed: `classify` sends pages 1–2, joined, identifiers redacted (`redact_identifiers`), then capped at 6000 characters (no golden PDF reaches it); the answer is `document_type` (seven types or `other`) and `draft`; `classification_failure` maps `other` to `not_recognized`, the two unextracted types and any draft to `unsupported_type`. `extract` sends the whole text, redacted, and grounds on that same text; it takes the parse path from the caller, so 3.9 can pass OCR text. Model errors pass through to the job (3.11). Hints and field guidance are written in the prompt files, not filled in from the specs; tests check that every spec hint is in `classify/v1` and every spec field is named in its `extract_<type>/v1`.
- Owner-approved deviations: an optional `temperature` in prompt files, sent by `chat` and `structured` only when set (ADR-0016 asks for 0 and nothing sent it; ADR-0014 amendment 2026-10-15; touches `llm/client.py` and `prompts/registry.py`). Known gap left open: `Prompt.render` turns `RedactedText` into `str` and the system text is never `RedactedText`, so any prompt call to an external alias that isn't approved is refused (safe, and every text alias is local today); intake therefore uses `redact_identifiers` only (ADR-0017). Logged in STATUS.md.
- Iteration (`just record-text-path --live`): classification 31/32 at first, `iida-job-offer` came back as `employment_services_letter` (draft, so the outcome was already right). Saying that employers' letters are never employment services letters and that employment contracts are `other` didn't help; naming the rental-offer and job-offer cases in the draft paragraph did (32/32 twice). Those examples mirror golden cases, so 3.14's classification figure may flatter real documents. Extraction: the dental invoice's issuer is printed over two lines and came back cut; one sentence fixed it. Final: 0 wrong values on all 24 PDFs in two live runs and the recording; the fields left for review are correct nulls that validation marks `missing` (by design, 3.6) and the payslip misprint (`sum_mismatch` on gross, deductions and net). About 0.5 s per classification and 2–20 s per extraction (the five-page register extract).
- Recorded with `just record-text-path`: `evals/fixtures/llm/intake/classify/` (32) and `extract/` (24), every request at temperature 0 and without a retry. Born-digital PDFs only, as their text layer is the same on every platform. Prompts locked as v1.
- For 3.14: a dense 30-page document may not fit `raindeer-extract`'s 32k-token context (longest golden PDF about 11k characters); there is no cap on the extraction text beyond the upload's page limit.
- Reviewer: nothing blocking; fixed a cap-order test that passed either way, an unused `prompt` parameter, `--type other` in the recorder, a non-zero exit on wrong classifications, several reasons per field in the printout and the PII categories as enum members. Left: `classification_failure` repeats `golden._expected_failure` (the golden one is the independent expectation), and `classify` imports `model_text` from `intake.extract`.

---

## 3.9 Vision-path extraction
Status: done
Depends on: 3.8; owner: present for recordings
Suggested model: opus medium

- Prompts `extract_<type>_vision/v1` on `raindeer-vision` with page images; classification of image documents with `raindeer-vision`.
- Path choice per document: text layer when every page has one; otherwise the configured OCR provider + text extraction, or direct vision, chosen by a setting so 3.14 can compare all three. Grounding on the vision path checks against the OCR text.
- Record cassettes on the golden scans for each path, the restyled register scans included (3.3d).

Files: `backend/src/raindeer/intake/extract.py`, `backend/src/raindeer/intake/classify.py`, `backend/src/raindeer/prompts/extract_*_vision/v1.yaml`, `backend/src/raindeer/prompts/versions.lock`, `evals/fixtures/llm/intake/**`, tests

Done when:
- [x] From cassettes: each golden scan runs through each path to a valid payload or a typed failure (`test_every_scan_gives_a_valid_payload_or_a_typed_failure`, 24 scans × 3 paths, all valid payloads; `test_every_scan_is_classified_as_its_type_from_its_ocr_text`, 32 scans × 2 OCR texts)
- [x] A vision answer with a value absent from the OCR text marks that field `needs_review` (`test_a_vision_value_absent_from_the_ocr_text_needs_review`, and its counterpart `test_a_vision_value_in_the_ocr_text_passes`)
- [x] `just lint test` green (2705 backend tests, 2026-10-15)

Notes:
- Done 2026-10-15 (owner present for the live runs and recordings). Plan approved as proposed, with three owner decisions: image documents are classified from their OCR text with `classify` on `raindeer-small`, not with a vision prompt (ADR-0016 amendment 2026-10-15); `classify/v2`; whitespace collapsed in text values. `RAINDEER_INTAKE_IMAGE_PATH` (`ocr` default, `vision`) next to `RAINDEER_INTAKE_OCR` (ADR-0015 amendment 2026-10-15). `intake/paths.py`: `read_text` OCRs only the image pages and keeps the others' text layer; `extract_document` sends every page image to `extract_<type>_vision/v1` on the vision path and grounds on that text. Vision requests carry no document text, only the fixed prompt and the images; the five vision prompts take no placeholders (tested), so their hash-only cassettes can't hold identifier text. `ChatResult.finish_reason` added; `VisionTranscription` raises `TranscriptionCutOffError` on `length` (none of the 57 recorded pages ended there).
- `classify/v2` (owner-approved deviation): on OCR text v1 set `draft` on 3 of 64 `other` documents (the employment contract on both OCR texts, the revised tax card on vision transcription). OCR drops the blank signature lines; nothing in the text says draft. v2 sets `draft` only when the text says so and treats a signature section with place, date and names as signed. Live: 32/32 PDFs (twice) and 64/64 OCR texts. 3.8's 32 classification cassettes re-recorded on v2.
- Whitespace collapsed in every string of an answer before validation (owner-approved, `intake.extract._collapsed`): on hosted OCR text the dental invoice's issuer came back with the letterhead's line break. Text-path cassettes unchanged.
- Vision prompt iteration: direct vision merged the two Kela benefits paid on one day into one entry, because the prompt said "a payment is one payment date of one payer". Rewording it for benefits gave 0 wrong on all 8 register scans live. A wrapped invoice total (`1` / `245,60 €`) is read as 245,60 € by direct vision; grounding marks it `needs_review`; two wordings didn't help, the general one stays.
- Recorded with `just record-image-path` (OCR replays from 3.7's cassettes): `classify_ocr_{hosted,vision}/` (32 each, all right), `extract_ocr_{hosted,vision}/` and `extract_vision/` (24 each). Field results over the 24 scans: hosted OCR 448 ok, 14 review, 0 wrong; vision OCR 444 ok, 17 review, 1 wrong (critical); direct vision 439 ok, 15 review, 8 wrong (not critical). About 2–23 s per scan on the OCR paths and 8–52 s on direct vision; a golden scan page costs about 4,200 prompt tokens, the five-page register about 19,500, inside the 32k context.
- For 3.14: (1) vision transcription swapped 640,00 and 96,00 in a table row of `jari-incomes-register.restyled.scan`; extraction copied it, and grounding can't catch it (96,00 is elsewhere on the page), so `ocr_vision` has one wrong critical value. (2) Direct vision varies between runs at temperature 0: `iida-incomes-register.scan` had 0 wrong live and 8 wrong `earning_period` starts (the payment date taken as start) in the recording, which was kept as recorded. (3) `extract_incomes_register_extract/v1` (text) has the same "one payment date of one payer" wording that made vision merge benefits; it got them right, but a v2 would match the vision prompt. (4) The vision cassettes ground on hosted OCR text; grounding on vision transcription needs no new recordings, as the vision request holds no OCR text.
- Reviewer: one blocking item fixed: the whitespace collapse skipped strings inside tuple fields (register entries, deductions, Kela periods, legal basis), as `model_dump` keeps them as tuples; a nested test added. Should-fix items: the paths test now grounds a value on the OCR text only (it passed without the OCR text before); the cut-off error noted for 3.11. Nit: a vision cassette must hold exactly one request. Left: the cut-off message counts pages from 0 (logs only). Field results after the fix are as recorded above.
- From 3.7: `VisionTranscription` can't tell a transcription cut off at the model's output limit from a complete one: `ChatResult` has no `finish_reason`. Expose it in the client and fail or flag a page that ended on `length` before vision answers count in 3.14 (reviewer, 3.7).
- From 3.7: cassettes match on the request body, page images included. Scan pages render to the same PNG bytes on macOS arm64 and Linux x86_64 (PNG level 9; checked in Docker, pinned by `evals/fixtures/llm/intake/ocr/pages.json`), but born-digital pages don't (font rasterisation differs). Record direct vision on scans only; a vision cassette on a born-digital page would miss in CI.

---

## 3.10 Upload and `register_document`
Status: done
Depends on: 3.1, 3.4; owner: `python-multipart` approved (done 2026-10-07)
Suggested model: sonnet high
Parallel: yes (with 3.6–3.9)

- `POST /v1/uploads` (multipart, user): the ADR-0015 limits by leading bytes, page count from pypdfium2, keyed hash; store the encrypted object, then dispatch `register_document`; delete the object if the command fails.
- `register_document` (user, system): creates the document `received`, or replays the existing document for the same keyed hash. The after-commit enqueue comes with the job in 3.11.
- `GET /v1/documents/{id}/file`: decrypts and streams the user's own file.
- `export_case_file` bundle version 2 includes each file, base64-encoded (the owner may pick a zip instead; record the choice). `delete_account` deletes the user's objects after commit (ADR-0009).

Files: `backend/src/raindeer/api/uploads.py`, `backend/src/raindeer/api/queries.py`, `backend/src/raindeer/commands/register_document.py`, `backend/src/raindeer/commands/delete_account.py`, `backend/src/raindeer/commands/export_case_file.py`, `backend/src/raindeer/queries/export.py`, `backend/pyproject.toml`, `backend/openapi.json`, tests

Done when:
- [x] Tests: a text file named `.pdf`, a 21 MB file, a 31-page PDF, an encrypted PDF and an HEIC file are refused with their status codes, and nothing is stored; a PDF named `.png` is stored as `application/pdf` (type by leading bytes, ADR-0015; owner 2026-10-13) (`tests/commands/test_commands_uploads.py`: `test_refused_files_store_nothing`, `test_a_pdf_named_png_is_stored_as_a_pdf`)
- [x] The same file twice gives one document; another user's identical file gives a separate one (route and command tests, concurrent uploads included)
- [x] A command failure after the object was stored leaves no object (test with the fake store): `test_a_failing_command_leaves_no_object`, `test_a_refused_command_leaves_no_object`
- [x] Export round-trip returns the original bytes; after `delete_account` the store holds no object under the user's prefix (`test_bundle_holds_each_original_file`, `test_deletes_the_users_files_after_commit`; also live against the dev SeaweedFS, below)
- [x] 404 for another user's file; `test_commands_matrix.py` covers `register_document` (permissions, replay; its input names the id it creates, so a taken id is tested in `test_commands_register_document.py`)
- [x] `just lint test` green; `backend/openapi.json` regenerated (2079 backend tests, 2026-10-13)

Notes:
- Owner decisions (2026-10-13): the type comes from the leading bytes only, so a PDF named `.png` is stored as a PDF (criterion amended); export files go base64 into the JSON bundle, not a zip (schema version stays `"2"`, set in 3.1 on this unreleased branch); a repeated upload writes a `register_document` event whose result is the existing document, and the route answers `duplicate: true`; SeaweedFS's empty-folder cleanup (3.4) goes to the phase 9 retention job.
- Built: `POST /v1/uploads` (`api/uploads.py`) reads the body itself with a cap (20 MiB file plus 64 KiB of multipart framing, also checked against `Content-Length` first) and parses it with `python-multipart`'s low-level parser in memory: Starlette's form parser spools files over 1 MB to a plaintext temporary file. Exactly one part named `file`; its name and declared type are ignored. Then leading bytes (PDF, JPEG, PNG), page count and encryption by pypdfium2 (open password and owner-only password both refused), keyed hash and encryption in the thread pool, `put`, `register_document`. Refusals: 413 `file_too_large`, 415 `unsupported_type`, 422 `invalid_form`, `one_file_required`, `too_many_pages`, `encrypted_pdf`, `unreadable_pdf`; 503 `storage_unavailable`; logs carry the reason code only (log capture test). Images count as one page and are checked by their leading bytes only; a corrupt image or a decompression bomb fails in intake (3.7).
- `register_document` (user, system; not on `/v1/commands/`, `OWN_ROUTE_COMMANDS`): takes the user lock, returns the existing document for the same keyed hash, else creates it `received`, `unclassified`, `received_via=upload`, with `storage_key`, `mime` and `pages`. A taken `document_id` is an integrity error (ids come from the route). `DocumentRepository.get_by_sha256`.
- `CommandServices.document_store` (required) and `ctx.document_store`; the app builds `S3DocumentStore.from_settings` in its lifespan (missing S3 settings stop the API at startup; `just openapi` and test apps need none) and closes it on shutdown. `delete_account` calls `delete_user` after commit; a failure is logged and leaves unreadable objects.
- `GET /v1/documents/{id}/file`: the stored type, `attachment` named `document-{id}.pdf|.jpg|.png`, `no-store`, `nosniff`; 404 for another user's document or a missing object, 503 when the store is down. `ViewContext.files` (`FileCipher`) and `load_data_key` in `queries/_view.py`; `read_document_file` in `queries/documents.py` is shared with the export.
- Export: `files` per document (`document_id`, `mime`, `data` base64 or null when the object is gone); 503 when the store is down.
- PDFium isn't thread-safe: the upload holds a module lock (`api/uploads.py`) around it. 3.7's parser and `evals/documents` use pypdfium2 too; move the lock to a module they share when intake parses in the same process.
- Dependency: `python-multipart>=0.0.32,<0.1` (resolved 0.0.32; ships `py.typed`). mypy ignores `pypdfium2.raw` like `pypdfium2`.
- Live check (2026-10-13, dev stack, a `TEST-` user): the app's lifespan built the S3 store; upload 200, the same file again `duplicate: true`, one object under the id-only key with no plaintext, download returned the original bytes, export held one file, after `delete_account` no object under the prefix. The user's tombstone stays in the dev database.
- Reviewer (2026-10-13): one blocking item, fixed: a test file name held a checksum-valid identity code outside the 900-999 test range. Also fixed: one copy less of the body, hash and encryption off the event loop, a log capture test, a docstring line on duplicate events. Parked (`STATUS.md`): the export's memory and the user lock it holds while reading files; no bound on concurrent uploads (about 60 MB each at peak).

---

## 3.11 Intake job and `record_extraction`
Status: done (2026-10-15)
Depends on: 3.7, 3.8, 3.9, 3.10, 3.12 (nullable decision fields)
Suggested model: opus high

- Worker: `intake_document(document_id, user_id)` with a queueing lock; after-commit enqueue in `register_document` and the new `retry_document` (user; `failed` → `received`); the sweeper (ADR-0015); `remove_old_jobs` for finished jobs, heartbeats included (parked since 0.5). The key provider at startup and the after-commit enqueue were built in 3.13: use `ctx.defer_after_commit` and the worker's `CommandServices` (task 3.13 notes).
- System commands `start_document_intake`, `fail_document` (reason code) and `record_extraction` (ADR-0016: extraction, proposed facts, one proposed decision per period row of a Kela decision (ADR-0016 amendment 2026-10-09), `document_review` finding, document `extracted`).
- Retries on `ModelUnavailableError` with backoff, then `models_unavailable`; views show a document `parsing` for more than 10 minutes as delayed.
- The job never writes to the database except through these commands; its logs carry ids and reason codes only.

Files: `backend/src/raindeer/worker/**`, `backend/src/raindeer/intake/pipeline.py`, `backend/src/raindeer/commands/{start_document_intake,fail_document,record_extraction,retry_document}.py`, `backend/src/raindeer/queries/{documents,now}.py`, tests

Done when:
- [x] Job test from cassettes: a golden decision ends `extracted` with one extraction, the expected proposed facts, a proposed decision per period row (the two-period decision gives two) and one `document_review` finding; every step has its event with the system actor (`tests/commands/test_commands_intake_job.py`: `test_the_two_period_decision_ends_extracted` on the PDF and on the scan via hosted OCR, every decision field equal to the golden one; facts: `test_an_incomes_register_extract_proposes_its_facts`, equal to the golden payload's plan; a Kela decision proposes none)
- [x] A field marked `needs_review` creates no fact and leaves its decision field empty, including `decision_date`, `benefit`, a period without start and an incomplete appeal (tests) (`tests/intake/test_intake_decisions.py`, 12 cases; `test_fields_that_need_review_leave_the_decision_fields_empty`)
- [x] Running the job twice, or after a sweep, creates nothing twice (test); a document lost from the queue is picked up by the sweeper (test with a fake clock) (`test_running_the_job_twice_creates_nothing_twice`, `test_a_run_after_a_lost_one_takes_a_parsing_document_over`, `test_a_document_lost_from_the_queue_is_extracted_after_a_sweep`, `test_the_sweeper_queues_documents_whose_job_was_lost`; a dead worker's job: `tests/test_worker.py::test_a_dead_workers_intake_job_goes_back_in_the_queue`)
- [x] An unavailable model leaves the document `parsing`, then `failed` with `models_unavailable` after the retries; `retry_document` brings it back (tests) (`test_an_unavailable_model_is_retried_then_fails_and_can_be_retried`; the last attempt: `tests/test_worker.py::test_the_intake_job_runs_on_demand_and_is_retried_for_about_an_hour`)
- [x] A log capture over a full job finds no sentinel value from the document (`test_a_full_job_logs_no_value_from_the_document`, scan path; also the retry and refusal paths)
- [x] `just lint test` green (2794 backend tests, 2026-10-15)

Notes:
- Done 2026-10-15. Plan approved as proposed, with the owner's choices: every error that isn't a typed failure is retried (`RetryStrategy(max_attempts=7, exponential_wait=3)`, waits 3 … 2187 s, about 55 minutes) and the last attempt fails the document with `models_unavailable` or `extraction_failed` (ADR-0015 amendment 2026-10-15); `document_review` severity `attention`; `remove_old_jobs` daily, finished jobs after 72 hours, failed ones included; `prompt_version` stored as `extract_<type>/v1`.
- Commands: `start_document_intake` (system; `received` → `parsing`, a document already `parsing` stays so, anything else 409 and nothing written); `fail_document` (system; only from `parsing`, as a job that lost a race must not undo an extraction; stores the classified type, e.g. `employment_services_letter` with `unsupported_type`); `record_extraction` (system; only from `parsing`; payload checked against the type's model, errors name locations and types only; extraction with `schema_version` `"1"`, proposed facts from `plan_stored`, one proposed decision per period row from the pure `intake/decisions.py`, review finding, document `extracted` with its type; dismisses anything an earlier extraction of the document left proposed, unreachable with today's lifecycle); `retry_document` (user only; `failed` → `received`, reason cleared, type back to `unclassified`, job queued). `commands/_intake.py` holds the task name, lock and helpers.
- Job (`worker/intake.py`, `run_intake`): start → read and decrypt through `open_view` → `intake/pipeline.py` (`run_pipeline`: parse off the loop, `read_text`, `classify`, `extract_document`; maps `UnreadableDocumentError` to `unreadable`, classification's reasons, and `StructuredOutputError`, `ModelRequestError`, `TranscriptionCutOffError`, `EgressRefusedError` to `extraction_failed`) → `record_extraction` or `fail_document`. An extraction the command refuses fails at once with `extraction_failed` (reviewer). Anything else raises `IntakeRetryError` named by the cause's type only (`from None`; Procrastinate logs failed jobs); logs carry ids, reason codes, error types and `file:function:line` frames. A deleted user ends the job quietly. A missing object is `unreadable`.
- Sweeper (`raindeer.worker.sweep_documents`, every 5 minutes): first puts the intake jobs of dead workers back in the queue (`get_stalled_jobs`, `retry_job`: Procrastinate only deletes a dead worker's row and leaves its job `doing`; reviewer's blocking item), then queues `received` documents older than 2 minutes and `parsing` ones older than 30 minutes unless a job with their queueing lock is waiting or running. The read across users is `db/repositories/intake.py` (ids, statuses, times; 500 per sweep).
- Worker startup now also builds the `LlmClient` and the `OcrProvider` (`RAINDEER_INTAKE_OCR`, `RAINDEER_INTAKE_IMAGE_PATH`); missing gateway settings stop it, like storage. Not run live against the dev stack this session (it would process the dev database's documents with the owner's models).
- Views: `DocumentItem.delayed` (`parsing` and `updated_at` more than 10 minutes ago; `ViewContext.now` added) and `actions` (`retry_document` on a failed document). The Now view is unchanged (owner). `backend/openapi.json` regenerated.
- Tests: the job tests replay the classify, extract and OCR cassettes of one document together; documents are registered on the golden receipt date, as validation's date rules depend on it. `seed_review` (tests) builds its decisions with `proposed_decisions`.
- Reviewer (2026-10-15): one blocking item fixed (a dead worker's job kept its document out of the sweep for good). Should-fix items fixed: a refused `record_extraction` was retried for an hour; the attempts-to-last-attempt wiring untested (`is_last_intake_attempt`); fact values unchecked. Left: an extraction with an empty `periods` list gives a Kela decision no proposed decision and an empty review (open owner item from 3.6, now with this consequence; `STATUS.md`); `intake/` imports `DocumentMime` from `commands.register_document`, as `intake/parsing.py` already did; a wrong gateway key (401/403, `ModelRequestError`) fails documents as `extraction_failed`, not `models_unavailable`.
- From 3.9: `intake.paths` (`read_text`, `extract_document`) gives the job its path; `intake/pipeline.py` may wrap it or call it directly (agent's suggestion). The job must map the typed failures to a reason: `TranscriptionCutOffError` (`intake.ocr`, a vision transcription cut off at the output limit) is not an `llm.errors` class and is easy to miss; `extraction_failed` fits it, as it does `StructuredOutputError`.
- From 3.6 (owner, 2026-10-12): `FieldIssue.field` (`domain/models.py`) is an `Identifier` and can't hold the paths validation reports (`appeal.type`, `periods[0].amount`); widen it here before `record_extraction` stores the field issues. Done in 3.12 (`IndexedFieldPath`).
- From 3.12: `record_extraction` stores validation's payload (`ValidationResult.payload`: failed fields null, the rest as read) and one `FieldIssue` per field and reason; `intake.facts.plan_stored` and the review read them back that way. Its proposed facts are `plan_facts(...).proposed` (source `document`, the document as `source_id`); `DocumentReviewPayload.values_missing` is `len(plan.missing)`. `schema_version` isn't checked on read yet. A re-extraction (retry) must dismiss or replace the earlier extraction's proposed facts and decisions: the review takes every proposed fact of the document but only the latest extraction's missing values.
- From 3.7: `intake.parsing` is synchronous and holds `PDFIUM_LOCK`; run `parse` and `page_images` off the event loop. Its `UnreadableDocumentError`s (`failure_reason`) map to `fail_document(unreadable)`. A vision transcription of a full page took about 30 s on the dev mapping (recording run, 2026-10-14), inside the client's 120 s timeout.

---

## 3.12 `review_document`
Status: done (owner ran `just migrate`, migration 0005, 2026-10-13)
Depends on: 3.1, 3.2
Suggested model: opus high
Parallel: yes (with 3.6–3.11; tests build proposed objects through repositories until 3.11 lands)

- `review_document` (user only): per proposed fact confirm, correct or dismiss; values for `needs_review` fields (provenance user); each of the document's decisions (one per period) confirmed with field corrections or dismissed; every proposed value must be answered. Applies the fact rules, records `corrected_fields`, accepts the `document_review` finding, moves the document to `reviewed`.
- A confirmed decision supersedes the active decision it revises and adds a `new_decision` finding (ADR-0016).
- Incomplete proposed decisions (owner, 2026-10-09, from 3.2): `Decision.authority`, `benefit` and `decision_date` become nullable; a domain validator requires all three once a decision is `active` or `superseded`. `appeal` and `period` stay all-or-nothing: empty on a proposed decision when any part is missing (the extraction payload keeps what was read, for prefilling). Migration 0005 drops `NOT NULL` on the three columns. Confirming a decision with an empty required field is refused unless the review supplies the value.
- System findings rule: no second open finding of the same kind for the same related objects.
- Provenance (`/v1/provenance`) shows document values as `document` with the document as source, and corrected values as told by the user.

Files: `backend/src/raindeer/domain/models.py`, `backend/src/raindeer/db/**` (migration `0005_incomplete_decisions.py`), `backend/src/raindeer/commands/review_document.py`, `backend/src/raindeer/commands/_facts.py`, `backend/src/raindeer/commands/_findings.py`, `backend/src/raindeer/queries/{provenance,documents,decisions}.py`, `backend/openapi.json`, tests

Done when:
- [x] Tests: full review; a partial review is refused with nothing written; a corrected decision field shows as user-provided; a dismissed decision stays out of every view (`test_a_full_review_of_facts`, `test_a_partial_review_is_refused_with_nothing_written`, `test_a_corrected_decision_field_is_the_users`, `test_a_value_corrected_in_a_review_is_told_by_the_user`; dismissed: hidden in the document detail since 3.1, 404 from `/v1/decisions/{id}` in `test_a_dismissed_decision_is_not_found`; benefits and Now count active ones only)
- [x] Revising decision: the old one `superseded`, one `new_decision` finding with both amounts (`test_a_revising_decision_supersedes_the_active_one`)
- [x] A proposed decision without `decision_date`, `benefit` or `authority` is stored; an active one without them is refused by the domain (lifecycle tests); a review that confirms it without supplying the value is refused with nothing written; migration 0005 up, down and up; owner ran `just migrate` — owner ran it 2026-10-13 (`test_an_incomplete_decision_is_stored_and_confirmed_only_with_the_value`, `test_an_active_or_superseded_decision_needs_every_required_field`, `test_incomplete_decisions_migration_down_and_up`)
- [x] Agent call refused (403); `test_commands_matrix.py` covers it; concurrent duplicate replays (`command_input` covers `review_document`, so the matrix and `test_concurrent_duplicates_of_every_user_command_replay` run it)
- [x] `just lint test` green; `backend/openapi.json` regenerated (2188 backend tests, 2026-10-13)

Notes:
- Owner decisions (2026-10-13): missing values come from a pure `intake/facts.py` (`plan_facts`, option A): from the spec's fact mappings it derives the facts to propose and the *missing values* (fact key, indexed field path, validity, `validity_known`) the review must answer. `FieldIssue.field` widened here (from 3.11). The assumptions below were approved; the ones marked (review) are in `STATUS.md`.
- Input: `document_id`; `facts` (`fact_id`, `confirm` | `correct` with `value` | `dismiss`); `missing` (`key`, `field`, `value` or null to skip, `valid_from`/`valid_to` only when the validity is unknown; a monthly key takes any day of its month); `decisions` (`decision_id`, `confirm` with `corrections` | `dismiss`). A correction is `{field, value}` per `DecisionField`, so a correction to null differs from none; `authority`, `benefit` and `decision_date` can't be cleared. Each object answered once.
- Refusals (422 `invalid_input`, `loc` and `type` only): `unanswered`, `not_in_review`, `value_error`, `validity_required`, `unexpected_validity`, `required_field_missing`, `month_taken`. A document not `extracted` is 409.
- `corrected_fields` lists a field only when its value changes; a fact corrected to the same value still becomes the user's (as `correct_fact`).
- Proposed facts the user resolved with the single fact commands before the review need no answer.
- Superseding (review): same benefit, overlapping periods (open end runs on), both periods known, `other` never, rows of one document never each other. All overlapping active decisions are superseded; one `new_decision` finding per document (severity attention, review) with the latest-starting row's amount and the latest-starting superseded decision's amount. An older letter reviewed after a newer overlapping one is superseded at once, without a finding.
- Missing values (review): a `valid_to` field that is only `missing` is open-ended (rental "until further notice"); any other failed validity, month or `where` field turns the fact into a missing value. A list entry that failed makes its month's total missing; an undated entry is its own missing value, answered with a month and that month's total. That total may not share a key and month with another value the review keeps (`month_taken`, reviewer's blocking item): the user adds it to the month's value instead.
- `accept_finding` and `dismiss_finding` refuse a `document_review` finding (409); only the review clears it.
- Provenance: `FactSource.document` (with the document as `source_object`) and `document_review` for facts the review created; decisions name their document as `source_object`. Provenance still traces a dismissed decision.
- Document detail: `missing_values` while the document is `extracted`. Decision views show the three nullable fields as null on a proposed decision.
- Shared: `confirm`, `correct` and `dismiss` moved into `commands/_facts.py` (the fact commands use them); `add_system_finding` (`commands/_findings.py`) applies the no-duplicate rule; `document_specs()` caches the specs.
- Reviewer (2026-10-13): one blocking item, fixed (`month_taken`). Also fixed: one finding per document with the amounts in force last; card actions refused; a stored payload that doesn't fit raises without values; failed validity fields give no hint; duplicate slots raise; one `REQUIRED_IN_FORCE`. Moved to 3.11 notes: the stored payload contract and re-extraction. Not changed: `document_specs()` reads the YAML on first use in the request path (small, once per process).

---

## 3.13 Income cross-check
Status: done (2026-10-13)
Depends on: 3.1 (engine); 3.12 (wiring)
Suggested model: opus high
Parallel: yes (engine with 3.6–3.11)

- `engines/crosscheck/`: pure; a decision's income basis against the confirmed income facts for the months of its period; a tolerance parameter with its source noted, marked for owner review (the plan and the concept give no number).
- After-commit job from `review_document` and from fact commands on income keys; system command `record_crosscheck` adds `income_mismatch` findings under the no-duplicate rule.

Files: `backend/src/raindeer/engines/crosscheck/**`, `backend/src/raindeer/commands/record_crosscheck.py`, `backend/src/raindeer/worker/tasks.py`, tests. Beyond the list (approved plan; plumbing 3.11 needed too): `commands/_crosscheck.py`, `commands/_framework/{jobs,context,dispatch}.py`, `commands/{confirm_fact,correct_fact,review_document}.py`, `domain/findings.py`, `db/repositories/case_file.py`, `worker/{app,queue,__main__}.py`, `api/app.py`, `backend/openapi.json`

Done when:
- [x] Table tests (≥ 15): within tolerance, above, month missing, several months, a decision without income basis, a period crossing a year (`tests/engines/test_engines_crosscheck.py`: 23 cases, plus the tolerance parameter and the one-fact-per-month guard)
- [x] End to end on the golden Aleksi documents (built through repositories): one `income_mismatch` finding after review, none for the consistent case, none before review (`test_aleksis_september_income_mismatches_after_review_only`, `test_sannas_consistent_income_adds_no_finding`)
- [x] Tolerance and month attribution listed under "Needs owner review"
- [x] `just lint test` green; `raindeer.engines.*` stays pure (the purity test covered `domain/` only; it now covers `engines/` too)

Notes:
- Owner decisions (2026-10-13): all gross income is compared (`income.earned_monthly_gross` + `income.other_monthly` per month), so `IncomeMismatchPayload.observed_source` became `observed_sources` (no rows stored yet); tolerance 50 €/month, strictly more is a mismatch, no legal source (the Kela revision threshold is a phase 6 question); `record_crosscheck` dismisses its own open findings that no longer hold (ADR-0016 amendment 2026-10-13).
- Engine rules (review): active decisions with an income basis and a period only; every month the period touches, even in part, an open end runs on; a month without any confirmed income fact is skipped, not zero, and within a compared month a key without a fact counts as zero; an income's month is its fact's month (the payment date, 3.2 specs). Two confirmed facts for one key and month raise (the fact commands prevent it).
- `record_crosscheck` (system only, actor `crosscheck`, no input): one finding per decision and month, severity `attention`, related objects the decision and the facts behind the observed amount. A mismatch whose objects and month were already accepted or dismissed isn't raised again (agent's addition: the no-duplicate rule looks at open findings only, so a dismissed card would come back on the next run).
- Job `raindeer.worker.crosscheck(user_id)`: queueing lock per user, retried 4 times over about a minute, fresh idempotency key per run, a deleted user skipped. Asked for after commit by `review_document` (when it confirms a decision or answers an income value), `confirm_fact` and `correct_fact` on income keys, including `confirm_fact` nested in `accept_finding`. No sweeper: a lost enqueue or a run that fails for good waits for the next change.
- Plumbing for 3.11: `CommandServices.jobs` (`JobQueue`: `InMemoryJobQueue` in tests, `ProcrastinateJobQueue` in the API and the worker), `CommandContext.defer_after_commit`; the API opens its Procrastinate app on the first job (its pool waits for the database on open, and the API must start without it); the worker builds `CommandServices` (key provider, storage, session factory) and passes them to tasks in `additional_context` under `SERVICES`. Live check: `just worker` starts against the dev stack with the cross-check task registered.
- Known limit (3.2 gap): two payslips paid in one month supersede each other, so the check sees only the one confirmed last.
- Reviewer (2026-10-13): one blocking item (these notes and the owner review entries), done. Also done: job retry, lazy-open tests, accepted-mismatch and agent-proposal tests, the 3.11 hand-over, the ADR amendment. Not changed: `add_system_finding` reloads the open findings per mismatch (small); effects run before the response, so the API's first job after startup waits for the queue pool to open.

---

## 3.14 Extraction eval
Status: done (2026-10-16)
Depends on: 3.8, 3.9, 3.11; owner: thresholds confirmed (done 2026-10-07), present for the live run
Suggested model: opus high

- `raindeer.evals.extraction` with `just eval [suite]`, per the 2.7 pattern (code in `backend/src`, config under `evals/extraction/`): runs every golden rendering through the pipeline's stages (no database), per path.
- Metrics per type, field and path: correct, `needs_review`, wrong, missing; critical fields separately; classification accuracy; redaction recall per PII category from the 3.3 sources; latency.
- Design comparison (3.3d): the register extracts' accuracy per design (plain, restyled) on the same golden values, PDF and scan side by side. The restyled renderings count toward the thresholds (owner, 2026-10-14).
- Report `evals/reports/eval-extraction-<date>.{md,json}`; exit 1 when a confirmed threshold fails. Record mode writes outcomes that replay must reproduce (2.7 decision); a replay test runs in `just test`.
- Live run with the owner; prompt fixes become new versions and a re-record. The owner picks the default image path from the comparison.

Files: `backend/src/raindeer/evals/extraction/**`, `evals/extraction/**`, `evals/reports/**`, `evals/fixtures/llm/extraction/**`, `justfile`, prompts if changed, `docs/adr/0015-*.md`, `docs/local-environment.md`, tests

Done when:
- [x] Live report committed; every confirmed threshold passes, or the task stays open with the failing fields listed (`evals/reports/eval-extraction-2026-10-16.{md,json}`: classification 64/64, critical fields 296/302 = 0.980 on PDFs and on scans via hosted OCR)
- [x] Zero wrong critical fields in the report (none on any of the five paths in this recording)
- [x] Replay of the recorded run reproduces its outcomes in `just test` (`tests/evals/test_eval_extraction_replay.py` against `evals/fixtures/llm/intake/outcomes.json`; 2846 backend tests, 2026-10-16)
- [x] Default image path recorded (ADR-0015 note, `docs/local-environment.md`): hosted OCR + text, both defaults unchanged (owner, 2026-10-16)
- [x] The eval-runner subagent runs `just eval extraction` and reports against this baseline (2026-10-16: replay identical to the baseline in gates, path counts, classification and all 52 findings; verdict "no regressions")

Notes:
- Done 2026-10-16 (owner present for the live run). Plan approved as proposed, with the owner's answers: the record run re-records OCR too; a flagged null where the golden value is null (a correct null) counts as correct; no `extract_incomes_register_extract/v2` (3.9's finding 3), as the run showed no merged benefits.
- Built: `raindeer.evals.extraction` (`scoring`, `suite`, `runner`, `outcomes`, `metrics`, `report`, `cli`) and `python -m raindeer.evals [suite]` behind `just eval [suite]`; config `evals/extraction/suite.yaml` (version, the confirmed thresholds). Field results `ok`, `review`, `wrong`, `missing`; scoring moved here from `evals.text_path` (its users now pass the golden document). Gates: classification over the PDFs and the scans' default OCR text, critical accuracy on the PDFs (text layer) and on the scans on the default image path (the settings' code defaults, not `.env`), wrong critical fields on both; the other paths are reported, not gated.
- Deviation from the file list: no `evals/fixtures/llm/extraction/`; the eval reads and re-records the 3.7–3.9 cassettes under `evals/fixtures/llm/intake/` (same layout), with `outcomes.json` next to them. Modes: replay (default, any machine, no `.env` needed), `--record`, `--live` (records into a temporary directory). Only a full recording writes `eval-extraction-<date>.{md,json}`; replay, live and partial runs write `.local.` files, which git ignores (eval-runner agent updated). `intake.pipeline.EXTRACTION_FAILURES` made public: the eval counts the same typed failures as the job.
- The runner calls the stages as `intake.paths` does (scans are all image pages), on page images rendered once per process (`evals.ocr.scan_pages`, shared with the OCR tests): a full replay went from 69 s to 22 s. A fifth path, direct vision grounded on vision transcription (3.9's finding 4), replays the one vision answer.
- Live run 2026-10-16, every stage recorded, every cassette rewritten (OCR page hashes unchanged). Critical fields correct / wrong, median end to end per scan: text layer (PDFs) 296/302, 0, 4.1 s; hosted OCR + text 296/302, 0, 9.0 s; vision transcription + text 294/302, 0, 27.0 s; direct vision with hosted grounding 295/302, 0 (8 wrong non-critical), 20.0 s; with vision grounding 293/302, 0 (8 wrong), 38.3 s. The 6 critical fields not correct on the default path are the payslip misprint (`sum_mismatch`, by design). Classification 32/32 on each text. No typed failure. Owner picked hosted OCR + text (ADR-0015 amendment 2026-10-16).
- 3.9's findings: (1) vision transcription did not swap the 640,00/96,00 row this time; it did in 3.9's recording, so the swap is intermittent; (2) direct vision gave the same 8 wrong `earning_period` starts on `iida-incomes-register.scan` as in 3.9's recording, so it is not a one-off; (3) no v2 (above); (4) measured as the fifth path.
- Redaction recall: identifiers (`redact_identifiers`, intake) 1.000 in every category on every text. `redact` (external path only, ADR-0017): names 1.000 on the text layer and hosted OCR, 0.973 on vision transcription (`Iida Testilä`, `iida-tax-card-2026.scan`); addresses 0.920–0.960 (`Kauppapuistikko 18 B 9`, `Handelsesplanaden 18 B 9`: suffixes the street pattern lacks). No effect today, as intake's text aliases are local; logged in STATUS.md for the switch to a hosted alias.
- Reviewer (2026-10-16): nothing blocking. Fixed: a correct null is now only a field flagged `missing` alone (it counted any flagged null; this run's 8 are all `missing`, numbers unchanged); the report's last column reads "Proposed" with a line that validation empties a flagged field (applied to the committed report by hand, the only edit to it; a replay gives the same text); tests for both critical-accuracy gates failing, a typed failure against the scan gate and exit 1; a replay that doesn't reproduce the recording exits 1; replay settings pin the external aliases to the code default; page rendering moved out of the OCR timer; a scan with a text-layer page is refused; the doc's latency figures named. Left: `outcomes.json` keeps results without reason codes (a format change for the next recording); the `wrong_critical` gate covers the text layer and the default path only, the other paths had none in this run (checked in the report).
- From 3.9: four findings to measure or decide on are in 3.9's notes (vision transcription swapped a table row's amounts, direct vision varies between runs, the text register prompt's payment rule, grounding the vision path on either OCR text). `intake.paths` and `evals.image_path` already run each scan on each path from cassettes.

---

## 3.15 Phase integration test and wrap-up
Status: done (2026-10-16; CI green as PR #5 was merged)
Depends on: 3.1–3.14
Suggested model: opus high

- `tests/integration/test_phase3_flow.py`: over HTTP with signed tokens and real commits, on cassettes: upload the Aleksi documents → worker runs the jobs → views show proposed values and the inbox cards → `review_document` for each → cross-check finding → export holds the files → `delete_account` leaves no objects.
- Check every phase criterion with evidence; README sections for upload and `just eval`; plan, owner checklist and catalog README updated.

Files: `backend/tests/integration/test_phase3_flow.py`, `README.md`, `docs/implementation-plan.md`, `docs/owner-checklist.md`, `docs/tasks/phase-3.md`, `STATUS.md`

Done when:
- [x] The flow test passes; every step leaves its event with the right actor (`test_phase3_flow`, 2026-10-16: `register_user` and `register_document` … `delete_account` checked step by step with `Steps`, the intake job's commands as the system actor `intake`, the cross-check's as `crosscheck`)
- [x] Every phase criterion ticked with evidence, or left open with the reason (phase criteria above; open: CI green, for the owner)
- [x] CI green on the phase branch (owner reads the run) — merged into `main` as PR #5 (merge commit `b84ae59`, 2026-10-16); `main`'s branch protection requires `backend` and `frontend` to pass. Recorded in phase 4 planning from the merge; the run itself not read by the agent (no `gh` on this machine)

Notes:
- Plan approved as proposed (owner, 2026-10-16), the open points as recommended: the worker's jobs run in-process (the in-memory queue drained into `run_intake` and `run_crosscheck`, the functions the Procrastinate tasks call; the wiring is in `tests/test_worker.py`); phase criterion 6 ticked on the reading that image requests, stored as hashes, show the identifiers in their pixels and go only to approved or local aliases (ADR-0017); CI left to the owner.
- Built: `test_phase3_flow` with Aleksi's nine golden PDFs, the register extract in its first design only (the second would read the same incomes again; the plan said ten PDFs and eight extracted, it is nine and seven). Two end `failed` with `unsupported_type`; the seven others are reviewed in the order they arrived (confirm everything proposed, skip every missing value), which gives exactly the 3.13 mismatch (September, 1 410,10 € against 1 650,00 €). The export decodes byte for byte to every upload; a dump of every table holds the files' HMACs and no plain SHA-256; the store holds nine objects under the user's prefix before `delete_account` and none after.
- Beyond the task's bullet, for phase criterion 1: `test_a_golden_rendering_uploaded_ends_as_its_golden_file_says` over all 64 renderings (PDFs on the text layer, scans on hosted OCR + text), each by upload, intake job and views; about 30 s for the integration directory.
- Beyond the file list: `tests/integration/conftest.py` (a `SettableClock` that keeps system time until set: uploads land on the golden receipt date, as validation's date rules need), `integration_support.py` (`MultiCassetteTransport`; `Steps`, `copy_table` and `public_tables` moved there from `test_phase1_flow.py` unchanged but for `api` → `services`), `docs/catalog/README.md` (how intake uses a spec, adding a document type).
- The test pins the client settings to the recorded ones (external aliases, synthetic mode), as the eval's replay does, and fails if the settings' default image path stops being hosted OCR + text.
- Docs: README sections 9 (upload) and 10 (evaluations); implementation plan (phase 3 parsing as built, the golden set, the default image path decision, the outcome); owner checklist (the image path decision, the push and CI step; the test-data item left for the owner, as in the plan).
- Reviewer (2026-10-16): nothing blocking. Fixed: settings pinned (a local `.env` alias list would have missed the cassettes); the catalog README's claims on classification hints and grounding, and the two missing steps for a new type (`AnswerType`, a classify prompt version); the test-data item ticked in the plan but not the checklist (both left open); the dump check now proves the hashes are in the dump; a cassette that should exist fails with its name; the default path asserted; the transport renamed; README: replay mismatch also exits 1.
