# Catalog

Specs for everything the product can do on the user's behalf: document types it reads,
scenario types it simulates, and draft types it prepares. The catalog is finite and visible;
adding a type means adding a spec here and its tests, not changing the agents.

One YAML file per type, written when the phase that needs it is planned:

- `onboarding.yaml` — phase 1 (the onboarding interview: questions mapped to fact keys)
- `documents/<type>.yaml` — phase 3 (fields to extract, validation rules, golden cases)
- `scenarios/<type>.yaml` — phase 6 (inputs, rules used, outputs)
- `drafts/<type>.yaml` — phase 7 (fields, required facts, recipient, where to submit, template, required citations)

## Document specs

`documents/<type>.yaml`, one per extracted type (ADR-0016). Employment services letters and
receipts are classified but not extracted, so they have no spec yet. Each spec pairs with an
output model in `backend/src/raindeer/domain/extraction/<type>.py`; `raindeer.intake.catalog`
loads the specs and refuses one that disagrees with its model, the fact key registry or the
rule kinds.

- `type`, `version` (the extraction's `schema_version`), `description`
- `hints`: words that mark the type, in `fi` and `sv`, for the classification prompt
- `fields`: the model's fields, same names and nesting:
  - `type`: `text`, `text_list`, `code`, `integer`, `money` (cents), `date`, `period`
    (start and end; end null when open-ended), `object` or `list` (with nested `fields`)
  - `critical`: the value is grounded in the document's text and counts in the accuracy
    thresholds; a critical value that isn't found is `needs_review`
  - `codes` (code fields): every code with the words that ground it in the text; `other`
    has none
  - `facts`: the fact key the value feeds and how its validity is set: `month_of` a date
    field (periodic keys), or `valid_from` and optionally `valid_to`. A field inside a list
    feeds its fact summed per month (`aggregate: sum`), optionally only for items whose code
    field is in a list (`where`)
- `rules`: plausibility rules by kind (`domain/extraction/rules.py`): `date_range`,
  `date_order`, `date_within`, `period_order`, `amount_range`, `integer_range`, `sum_equals`.
  Paths are dotted, with `[]` after a list (`entries[].gross`)
- `golden_cases`: ids of the golden documents of this type (`evals/golden/extraction/`),
  generated with their PDFs and scans from `evals/documents/sources/` by `just documents`

Every model field is required and nullable: the model answers null for a value the document
lacks. Models return values only, no confidence.

## Scope

MVP scope (from the product concept):

- Documents v1: Kela decisions, Incomes Register extract, payslip, rental agreement, employment services letters, invoices and receipts
- Scenarios v1: take a job, job ends, move or rent change, household change
- Drafts v1: reconsideration request, change report, data request (GDPR Art. 15), benefit application preparation, request for a decision's grounds, reply to a request for more information
