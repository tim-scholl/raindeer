# ADR-0016: Extraction, validation and document review

- Status: Accepted
- Date: 2026-10-06 (accepted 2026-10-07)
- Amends: ADR-0008 (one confirmed fact per key, for periodic keys; new commands), the plan's data
  model (decisions, documents, extractions)

## Context

Phase 3 turns documents into proposed facts, a decision and findings. The phase is done when
critical fields (dates, amounts, appeal instructions) reach an agreed accuracy and uncertain
extractions become "needs review" instead of wrong facts. In the phase 2 smoke run the owner
rated the extract and vision aliases 7/10 because they added facts that weren't in the document.

What phase 1 left that doesn't fit:
- Decisions have no `proposed` status, so `record_extraction` would create them active from model
  output, and phase 4 would compute deadlines from unreviewed dates.
- A key has at most one confirmed fact (ADR-0008, 2026-09-30). Income arrives per month (Incomes
  Register extract, payslips), and the income cross-check compares months.
- `Decision` has no field for the income the decision assumed, which the cross-check compares.
- No finding kind asks the user to check what was read from a document.

The owner decided on 2026-10-06 (phase 3 planning): one `review_document` command over a
document's proposed decision and facts; extraction schemas for five types (Kela decision, Incomes
Register extract, payslip, rental agreement, invoice).

## Decision

**Schemas and specs.**
- One Pydantic output model per document type in `domain/extraction/` (pure; the command layer
  validates `record_extraction`'s payload against it).
- One spec per type in `docs/catalog/documents/<type>.yaml`: description and classification hints,
  fields with a `critical` flag, the fact key each field feeds and how its validity period is set,
  the validation rules by name, and the golden case ids. A test checks that spec and model list
  the same fields.
- Employment services letters and receipts are classified but not extracted: they end `failed`
  with `unsupported_type` (ADR-0015) until a later phase adds their specs.

**No self-reported confidence.** Models return values only. Uncertainty comes from deterministic
checks, in `intake/validation.py` (pure, tested with tables of cases):
1. schema validation (types, codes, formats);
2. plausibility rules from the spec: dates in a plausible range and not in the future where that
   is impossible, period start before end, sending date not before the decision date, amounts
   positive and within per-field bounds, sums that must add up (gross minus deductions equals net,
   to the cent);
3. grounding: every critical amount, date and code must appear in the document's text, after
   normalising Finnish number and date formats. On the vision path the text comes from the
   `OcrProvider` (ADR-0015).

A field that fails any check is `needs_review` with a reason code. It creates no proposed fact and
leaves the decision's field empty; the review asks the user for it.

**Classification.** `raindeer-small` returns one document type (or `other`) as structured output
from the first pages' redacted text, with the specs' hints; image documents use `raindeer-vision`.
No confidence score. `other` ends `failed` with `not_recognized`.

**Prompts.** Versioned per ADR-0014: `classify`, `extract_<type>` (text) and `extract_<type>_vision`
(page images), temperature 0. Every extraction stores its alias, prompt version and the parse path
(`text_layer`, `ocr_hosted`, `ocr_vision`, `vision`) in a new plaintext column
`extractions.parse_path`.

**`record_extraction` (system only).** One transaction:
- the extraction: payload, alias, prompt version, parse path, and the field issues (field name and
  reason code, no values; encrypted as `validation_errors` already is);
- proposed facts for the fields that passed, with provenance `document` and the document as
  source;
- for a Kela decision, a decision with status `proposed`;
- one `document_review` finding (payload: the document, its type, the number of values to check
  and of values missing);
- the document moves `parsing` → `extracted`.

**Decision lifecycle.** `proposed` → `active` or `dismissed`; `active` → `superseded`. A confirmed
decision that changes an active decision for the same benefit and an overlapping period supersedes
it and adds a `new_decision` finding with both amounts.

**`review_document` (user only; agents `forbidden` for now).** Input: the document, and per
proposed value one of confirm, correct (with a value) or dismiss; values for the fields marked
`needs_review`; the decision confirmed (with named field corrections) or dismissed. It applies the
existing fact rules (supersede, `supersedes_id`), confirms or dismisses the decision, records which
decision fields the user corrected (`decisions.corrected_fields`, plaintext names) so provenance
can show "told by you", accepts the `document_review` finding and moves the document to
`reviewed`. Every proposed value must be answered; a partial review is refused. The single fact
commands keep working on a document's proposed facts, but only `review_document` moves the
document to `reviewed`.

**Periodic facts.** The fact registry marks keys whose value belongs to a month (`income.*`). For
those, "at most one confirmed fact per key" becomes "per key and calendar month": a fact's
`valid_from` and `valid_to` bound one month, and a new confirmed fact supersedes only the one for
the same month. Other keys keep the ADR-0008 rule. Which month an income belongs to (payment date,
as the Incomes Register reports, or earning period) is a rule for owner review; extraction keeps
both dates.

**Decision income basis.** `decisions.income_basis_monthly` (encrypted, nullable): the monthly
income the decision assumed, extracted from the decision.

**Income cross-check.** A pure engine (`engines/crosscheck/`) compares a decision's income basis
with the confirmed income facts for the months in its period, and reports differences beyond a
tolerance. The tolerance is a rule for owner review. It runs on confirmed values only: an
after-commit job of `review_document` (and of the fact commands on income keys) calls the system
command `record_crosscheck`, which adds `income_mismatch` findings.

**No duplicate system findings.** A system command adds no finding when an open (`new`) finding
of the same kind lists the same related objects and period.

## Consequences

Nothing a model read becomes a confirmed fact, an active decision or a cross-check finding until
the user has reviewed it. Invented values are caught by the grounding check before they're proposed,
at the cost of asking the user for values a model may have read correctly but that aren't
literally in the text (for example a total the document never states). Adding a document type
means a spec, a schema, two prompts, validation rules and golden cases.

`review_document` is a large input model; the frontend (phase 8) builds it from the document view.
Agents can't review documents until a later ADR gives them a propose mode for it.

## Alternatives considered

- Model-reported confidence per field: cheap, but local models report high confidence on invented
  values, which is the failure we need to catch.
- Decisions created active, facts only proposed: an unreviewed decision would feed deadlines and
  the cross-check.
- Separate confirm and correct commands per decision: more commands, and the user reviews value by
  value instead of per document.
- Income history as one fact per key with a list of months: breaks the fact model's one value per
  validity period.
- Cross-checking proposed values: earlier cards, but built on unreviewed model output.

## Amendments

**2026-10-09 — One proposed decision per period (owner, task 3.2).** A Kela decision, a revised
housing allowance decision in particular, often lists several periods with their own amounts,
and `Decision` holds one period and one amount. The Kela decision schema holds the shared fields
(authority, benefit, dates, delivery method, legal basis, appeal instructions) and a list
`periods` of rows (period, amount, income basis). `record_extraction` creates one proposed
decision per row, each with the shared fields; where this ADR says "a decision with status
`proposed`", read one per row. `review_document` confirms or dismisses each of them. The
alternative was one period per decision, which would have lost the earlier periods of a
two-period decision.

**2026-10-13 — Cross-check findings follow the confirmed state (owner, task 3.13).** The
cross-check compares all gross income (earned and other) with the decision's income basis, so an
`income_mismatch` finding names every fact behind the observed amount (`observed_sources`). Each
run of `record_crosscheck` recomputes from the confirmed state: an open `income_mismatch` finding
that no longer holds (a corrected fact, a superseded decision, income now within the tolerance)
is dismissed by the system. A mismatch whose related objects and month were already accepted or
dismissed is not raised again: the no-duplicate rule above looks at open findings only, so a card
the user dismissed would otherwise come back on the next run (agent's addition, owner review).

**2026-10-13 — Unsigned drafts and offers (owner, task 3.3 follow-up).** A rental offer with a draft
lease, or a job offer with a draft contract, is not in force, so nothing in it may become a proposed
fact. The classifier recognises a draft or an offer whatever its document type, and the document ends
`failed` with `unsupported_type` (ADR-0015), like the out-of-scope types. The alternatives were a
draft flag that extracts without proposing facts, or a normal extraction left to the user's review;
both are open again in phase 6 (rules and scenarios), when a scenario could use an offer's terms.

**2026-10-15 — Image documents are classified from their OCR text (owner, task 3.9).** A document
with image pages goes to the configured `OcrProvider` first, on every image path: the direct
vision path needs the OCR text for grounding anyway. Classification then reads that text with
`classify` on `raindeer-small`, as for a born-digital PDF, instead of a vision prompt on
`raindeer-vision`; where this ADR says "image documents use `raindeer-vision`", read "image
documents are classified from their OCR text". The alternative, a `classify_vision` prompt on the
first page images, would have cost a second prompt to tune and about a minute of the local GPU per
document, for a classifier that already read all 32 golden PDFs right from text.
