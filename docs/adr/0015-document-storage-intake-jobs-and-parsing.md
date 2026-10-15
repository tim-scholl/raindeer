# ADR-0015: Document storage, intake jobs and parsing

- Status: Accepted
- Date: 2026-10-06 (accepted 2026-10-07)
- Amends: ADR-0008 (after-commit enqueue), ADR-0009 (files), the plan's stack table (document parsing)

## Context

Phase 3 brings the first stored files and the first background work on the case file. Several
earlier decisions left phase 3 a choice:

- ADR-0009 requires files to be decryptable only through the user's data key, and deletion to
  remove them after commit.
- ADR-0008 left open how a command enqueues work only after it commits: Procrastinate in the
  command's transaction (its async connector takes a pool, not a connection, so this needs a
  custom connector; task 0.5 notes), or an outbox.
- The plan names Docling and PyMuPDF for parsing. Docling pulls in PyTorch and downloads layout
  and OCR models from Hugging Face on first use, also in CI. PyMuPDF is AGPL-3.0, which can
  oblige a hosted service to publish its whole source. Kela and Incomes Register documents from
  the e-services are born-digital PDFs with a text layer; scans and phone photos are the minority.
- OCR: `raindeer-ocr` is hosted (Mistral, ADR-0012). A local engine behind `/v1/ocr` was never
  verified. Page images can't be redacted (ADR-0017).
- The owner chose pypdfium2 plus the `OcrProvider` over Docling and PyMuPDF on 2026-10-06
  (phase 3 planning).

## Decision

**Storage.**
- One bucket `documents`, created by the SeaweedFS entrypoint like `langfuse` (ADR-0007). Object
  key `users/{user_id}/documents/{document_id}`; ids only, no file name, no content type.
- A `DocumentStore` interface (`put`, `get`, `delete`, `delete_user`) with an S3 implementation on
  `boto3` (sync calls run in a thread, path-style addressing) and an in-memory fake for tests.
- The original file name is not stored: it often holds a name or an identity code.

**File encryption.** AES-256-GCM over the whole file, in memory (files are at most 20 MB). The key
is derived from the user's DEK with HKDF-SHA256, info `raindeer/file/v1`; the associated data is
`raindeer/v1/file/{document_id}/{user_id}`; the byte format is ADR-0009's (version byte, nonce,
ciphertext with tag). Destroying the DEK makes every stored file unreadable.

**File hash.** `documents.sha256` holds an HMAC-SHA256 of the plaintext file, keyed from the DEK
(info `raindeer/file-hash/v1`), not a plain SHA-256: a plain hash lets anyone with the database
confirm that a user holds a known file. It serves duplicate detection per user (unique
`(user_id, sha256)`); a duplicate upload returns the existing document.

**Upload limits.** PDF, JPEG and PNG, recognised by their leading bytes, not the declared type.
At most 20 MB and 30 pages. Encrypted PDFs are refused. Other types (HEIC from phones among them)
get 415 until the frontend converts them (phase 8).

**Order of writes.** The upload route stores the encrypted object under a new document id, then
dispatches `register_document` with that id. If the command fails, the route deletes the object
(best effort). An object without a row is unreadable without the row's user, and is removed by a
retention job in phase 9.

**Enqueue after commit; the document row is the outbox.**
- `register_document` and `retry_document` register an after-commit effect that defers
  `intake_document(document_id, user_id)` with a queueing lock per document. Job arguments are
  ids only (task 0.5 rule).
- A periodic sweeper (every 5 minutes) defers the job for documents still `received` after
  2 minutes, and for documents `parsing` longer than 30 minutes with no job in the queue (a worker
  that died). So a lost enqueue delays a document, it never loses it.
- The job is idempotent: it starts with the system command `start_document_intake`, which moves
  the document to `parsing` only from `received`, and a stale `parsing`; any other status ends
  the job without changes.
This closes ADR-0008's open question without a custom Procrastinate connector.

**One job, every stage.** `intake_document` runs: start → fetch and decrypt → parse → redact
(ADR-0017) → classify → extract → validate → `record_extraction` (ADR-0016). Each status change is
a system command (`start_document_intake`, `fail_document`, `record_extraction`); the job writes
nothing else. Parsed text is not stored; a retry parses again.

**Failures.**
- `ModelUnavailableError` (ADR-0013): Procrastinate retries the job with backoff for about an hour.
  The document stays `parsing`; views show it as delayed after 10 minutes (derived, no new status).
  When the retries run out, `fail_document` with `models_unavailable`.
- Other failures end in `failed` with a plaintext reason code in a new column
  `documents.failure_reason`: `unreadable`, `not_recognized`, `unsupported_type`,
  `extraction_failed`, `models_unavailable`. The user can `retry_document` (failed → received).

**Parsing.**
- pypdfium2 reads the text layer page by page. A page with less text than a threshold (set from
  the golden set) counts as an image page.
- Pages are rendered to PNG with pypdfium2 and Pillow; uploaded images are normalised (EXIF
  orientation, longest edge capped) with Pillow.
- `OcrProvider` turns image pages into text. Two implementations:
  - `VisionTranscription`: the `raindeer-vision` alias transcribes the page (local in the dev
    mapping);
  - `HostedOcr`: `LlmClient.ocr` on `raindeer-ocr`.

  The setting `RAINDEER_INTAKE_OCR` selects one: `hosted` (default) or `vision`. Hosted Mistral
  OCR is an approved route for any data (ADR-0017, owner 2026-10-07). The eval (task 3.14)
  confirms or changes the default image path.
- Docling is not added. If the eval shows layout or table errors the text layer can't fix, it
  can come in behind the same parser interface, by a new ADR. PyMuPDF is not used (AGPL-3.0).
- A local OCR engine behind LiteLLM's `/v1/ocr` is not pursued; local OCR goes through the vision
  alias (ADR-0012's open question).

**New dependencies.** Runtime: `pypdfium2`, `Pillow`, `boto3`, `python-multipart` (FastAPI's
form parsing). Dev only: `reportlab` (with its stubs `types-reportlab`, owner 2026-10-11), to render the synthetic test documents. Versions are pinned
and recorded in the tasks that add them.

## Consequences

Born-digital PDFs are read exactly, without OCR or a model, and nothing about them leaves the
machine before extraction. Image pages depend on a model, and the eval decides which path is the
default for them. No PyTorch, no model downloads at runtime, and no copyleft parsing library. Table
structure isn't recovered by the text layer path; the extraction model sees text in reading order.

A crashed worker or a lost enqueue delays a document by minutes, never loses it. The sweeper
queries every user's documents by status, a system read across users; it touches ids and statuses
only. Every stage change shows up in the event log.

## Alternatives considered

- Docling: layout and table recovery, but PyTorch, model downloads in CI, and slower parsing for
  documents that already have a text layer.
- PyMuPDF: capable and fast, but AGPL-3.0.
- Procrastinate in the command transaction: exact, but needs a custom connector over the
  SQLAlchemy connection, which nothing else needs.
- An outbox table or a scan over `events`: general, but a second mechanism where the document's
  own status already says what is pending.
- A per-file random key wrapped by the DEK: the same protection with one more stored key per file.
- Storing parsed text, encrypted: faster retries and evals, but one more copy of the document's
  content to protect and delete.

## Amendments

**2026-10-15 — The image path is a setting (owner, task 3.9).** A document with an image page goes
to the `OcrProvider` (`RAINDEER_INTAKE_OCR`); only its image pages are rendered and sent, and their
text takes their place among the text-layer pages. `RAINDEER_INTAKE_IMAGE_PATH` then picks the
extraction: `ocr` (default) extracts from that text with `extract_<type>` (parse path
`ocr_hosted` or `ocr_vision`); `vision` sends every page image to `extract_<type>_vision` on
`raindeer-vision` and grounds the answer on that text (parse path `vision`, ADR-0016). A document
with a text layer on every page always takes the text-layer path. The three image paths are what
the eval (task 3.14) compares before it confirms or changes both defaults.

**2026-10-15 — Every job failure is retried; the sweeper skips documents with a job (owner, task
3.11).** Where "Failures" retries only `ModelUnavailableError`, read: the job retries any error
that isn't one of intake's typed failures (an unavailable model, the database or the store down,
a bug), 7 times with waits of 3, 9, … 2187 s, about 55 minutes in all. The last attempt fails the
document with `models_unavailable` for an unavailable model and `extraction_failed` for anything
else. Typed failures (an unreadable file, classification's reasons, an unusable model answer) fail
the document at once, as before. A retried job raises an error that names the cause's type only:
Procrastinate logs failed jobs, and a cause's message could quote the document. The alternative
was to leave the document `parsing` and let the sweeper rerun it every 30 minutes, which would
call the models again and again for a document that fails the same way each time, while the user
sees it as delayed forever.
`start_document_intake` accepts any document already `parsing`, not only a stale one: a retried
job finds it so. `record_extraction` and `fail_document` take a document only from `parsing`, under
the user lock, so two jobs for one document can't both record it, without Procrastinate's
execution lock. The sweeper queues a document only when no job with its queueing lock is waiting
or running (`list_jobs_async`): a second job would collide with the waiting one's lock when
Procrastinate schedules a retry. Procrastinate leaves a dead worker's job `doing` for good (it only
deletes the worker's row), so each sweep first puts the intake jobs of workers without a recent
heartbeat back in the queue (`get_stalled_jobs`, `retry_job`); that is how "a worker that died"
above is recovered. Finished jobs, failed ones included, are deleted after 72 hours by
a daily `remove_old_jobs`; they hold ids only.

**2026-10-16 — The default image path stays hosted OCR + text (owner, task 3.14).** The extraction
eval's live run (`evals/reports/eval-extraction-2026-10-16.md`, 24 golden scans with the register
extracts' second design) compared the four image paths. Hosted OCR + text
(`RAINDEER_INTAKE_OCR=hosted`, `RAINDEER_INTAKE_IMAGE_PATH=ocr`) matched the born-digital text layer
(critical fields 296/302 correct, none wrong) and was the fastest (median 9 s per scan end to end).
Vision transcription + text: 294/302, none wrong in this run but one swapped table amount in task
3.9's recording, median 27 s. Direct vision: 295/302 (hosted OCR grounding) and 293/302 (vision
transcription grounding), 8 wrong non-critical values on one register extract in both recordings,
median 20 s and 38 s. Both defaults stay; the settings remain for a fully local deployment.
