# Catalog

Specs for everything the product can do on the user's behalf: document types it reads,
scenario types it simulates, and draft types it prepares. The catalog is finite and visible;
adding a type means adding a spec here and its tests, not changing the agents.

One YAML file per type, written when the phase that needs it is planned:

- `onboarding.yaml` — phase 1 (the onboarding interview: questions mapped to fact keys)
- `documents/<type>.yaml` — phase 3 (fields to extract, validation rules, golden cases)
- `scenarios/<type>.yaml` — phase 6 (inputs, rules used, outputs)
- `drafts/<type>.yaml` — phase 7 (fields, required facts, recipient, where to submit, template, required citations)
- `referrals.yaml` — phase 7 (where an out-of-scope chat question is referred)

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

How intake uses a spec (phase 3): the classify prompt names every type with its `hints` (a test
checks that it names every hint); the extraction prompt `extract_<type>` (`extract_<type>_vision`
on the vision path) asks for the model's fields; validation checks the `rules`, grounds the
critical values in the text (code fields by their `codes` words) and empties a field that fails
(`needs_review`); `record_extraction` turns the rest into proposed facts through `facts`, or
into one proposed decision per period row for a Kela decision. The user confirms them with
`review_document` (ADR-0016).

Adding a document type: a `DocumentType` value and the same value in `AnswerType`
(`intake/classify.py`), the spec, its output model in `EXTRACTION_MODELS`
(`domain/extraction/__init__.py`), a new classify prompt version that names the type and its
hints, the two extraction prompts under `backend/src/raindeer/prompts/` (with `versions.lock`),
one or more golden sources and `just documents`, then `just eval extraction --record` with the
owner (it records the cassettes the tests replay) and the report reviewed against the
thresholds.

## Referrals

`referrals.yaml` lists where the chat refers a question outside the catalog (ADR-0023,
ADR-0024). An out-of-scope answer is one entry alone: the scope check (task 7.13) picks a code,
the frontend shows the entry's i18n text, and no model writes anything. `raindeer.agents.referrals`
loads the file.

- `code`: snake_case, unique; the i18n key and the code in `ChatAnswer.referral`
- `organisation`: the organisation's name in `fi`, `sv` and `en`
- `when`, `not_when`: the requests to refer, and the near ones that stay in scope; for the scope
  check prompt and the agent eval (`evals/golden/agents/questions.yaml` uses every code)
- `text`: the working text in English; the display texts go into the i18n files in phase 8
  (ADR-0011), with any contact details the owner checks

Adding a referral: the entry, an out-of-scope prompt for it in the agent eval, and its i18n
texts. The owner signs off codes, organisations and when to refer.

## Scope

MVP scope (from the product concept):

- Documents v1: Kela decisions, Incomes Register extract, payslip, rental agreement, employment services letters, invoices and receipts
- Scenarios v1: take a job, job ends, move or rent change, household change
- Drafts v1: reconsideration request, change report, data request (GDPR Art. 15), benefit application preparation, request for a decision's grounds, reply to a request for more information
