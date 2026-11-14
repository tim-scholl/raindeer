# Catalog

Specs for everything the product can do on the user's behalf: document types it reads,
scenario types it simulates, and draft types it prepares. The catalog is finite and visible;
adding a type means adding a spec here and its tests, not changing the agents.

One YAML file per type, written when the phase that needs it is planned:

- `onboarding.yaml` — phase 1 (the onboarding interview: questions mapped to fact keys)
- `documents/<type>.yaml` — phase 3 (fields to extract, validation rules, golden cases)
- `scenarios/<type>.yaml` — phase 6 (inputs, rules used, outputs)
- `drafts/<type>.yaml` — phase 7 (sources, recipient, where to submit, fields, templates, required citations)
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

## Scenario specs

`scenarios/<type>.yaml`, one per What if type (ADR-0029): `take_job`, `job_ends`,
`move_or_rent_change`, `household_change`. `raindeer.scenarios.catalog` loads the specs at start-up
and refuses one that breaks the format below; `GET /v1/catalog` serves each as `ScenarioSpecView`
(inputs, what-changes codes and sources, the facts a confirmation creates), without working texts
and golden cases. The models are `raindeer.domain.scenarios`; the form, the scenario engine
(task 6.10) and `confirm_life_event` (task 6.11) all read the spec.

- `type` (the file name), `version`, `description` (working text for the reviewer)
- `inputs`: `name`, `kind`, `required` (default true), `default_from` (the fact key whose current
  value fills the form in) and the kind's limits:
  - `money`: `minimum`, `maximum`, whole euros (an answer may have cents)
  - `integer`: `minimum`, `maximum`
  - `month`: `min_offset`, `max_offset`, months from the current month, 0 to 3 (D21: the start is
    this month or one of the next three); an answer is the first day of a month
  - `choice`: `codes`, two or more
  - `boolean`, `municipality` (Statistics Finland's three digits): none
  `default_from` must be a registered fact key of the type the kind feeds (a month has none). An
  input that no change or condition uses is refused
- `changes`: the facts the inputs set, resolved by `resolve_changes` for the scenario engine and
  for confirmation:
  - `fact_key` (registered), `mode` (`set`, or `add` to the household's value: a second job beside
    the first; an amount or a count only)
  - `value`: `{input: <name>}`, `{input: <choice>, map: {<code>: <code>}}` (a choice to a code
    fact) or `{constant: <value>}` (euros for money)
  - `from_month`: `{input: <month input>, offset: <months>}`
  - `months`: for a periodic fact (income), how many months it holds, 1 to 6 (the horizon):
    `{constant: 6}` or an input mapped to months; a fact that isn't periodic has none and holds
    until changed
  - `when`: `{input: <name>, equals: <value>}`, for a fact that two changes set. A fact set more
    than once needs a `when` on each
  - `restore_after` (a periodic change only): `{}` or `{unless: {input: <name>, equals:
    <value>}}`. The month after the change's months gets back the value the rules read before the
    change, so confirming doesn't carry the change on (income is carried forward, D17); not when
    `unless` holds. `take_job` uses it unless the job lasts until further notice (owner, task
    6.11)
- `what_changes`: the items the result lists; the text of each is in the i18n files under its
  `code`, `text_en` is the working text:
  - `kind`: `calculated` (a number or comparison the engine works out; the trace is its source, so
    it has none), `your_action` (something to do) or `reminder` (something to know); the last two
    cite a corpus section
  - `source`: `statute` (in the corpus registry), `section` and a `quote` in `fi` and `sv`;
    `tests/corpus/test_corpus_scenario_citations.py` checks on the fixtures that the section is
    served today in both languages with the quote
  - `when`: `{benefits: [<codes>]}` (the household has one of them), and/or an input condition
- `on_confirm`: `facts`, exactly the fact keys of `changes` (a fact is created when one of its
  changes applies to the inputs; they are created as confirmed facts told by the user: a
  periodic fact for each of its months and its restore month, superseding that month's confirmed
  fact; any other fact replacing the key's as an onboarding answer does, so a scenario with such
  a change can be confirmed only from its first month on), and
  `obligations` (each with a `code` and a `source`; none in v1, because no recurring duty of these
  changes is in the corpus)
- `golden_cases` (two or more): `name`, `current_month`, `inputs` and the `changes` resolving them
  must give (`fact_key`, `mode`, `value`, `first_month`, `months`, `restore_month`); the loader
  resolves each

Adding a scenario type: a `ScenarioType` value, the spec, its i18n texts for the form and every
`code` of `what_changes`, and the scenario engine's golden cases. The owner signs off the
what-changes items and their sections before they are shown.

## Draft specs

`drafts/<type>.yaml`, one per draft type with a spec (ADR-0025); phase 7 specifies `appeal`,
`reconsideration_request`, `change_report` and `data_request`, and the other `DraftType` codes
have none yet. `raindeer.drafts.catalog` loads the specs at start-up and refuses one that breaks
the format below; `GET /v1/catalog` serves each as `DraftSpecView`, without its templates, texts
and golden cases (the UI's texts come from the i18n files).

- `type`, `version`, `description` (working text for the reviewer)
- `languages`: the letter's languages, `fi` and `sv` (official languages only)
- `sources`: the objects a draft starts from, empty for none. A `decision` source names the
  `benefits` it takes (every one, so each has its name and citations) and may set `appeal_type`
  (an `appeal` needs `appeal`, a `reconsideration_request` needs `reconsideration`; none: any
  route)
- `benefit_names`: each source benefit's name in each letter language, for `{benefit_name}`;
  exactly the benefits the sources take
- `recipients`: code and name in `fi`, `sv` and `en`; the name goes into the letter. Several
  recipients make a `choice` field named `recipient`, whose codes are the recipients'
- `where_to_submit`: code and text in `fi`, `sv` and `en`, working texts for the i18n files
- `fields`: `name`, `kind`, `required` (default true) and the kind's limits:
  - `user_text`: `max_length`; the user's words, never checked for numbers
  - `drafted`: `max_length`; written by the drafter as verified claims (task 7.14), the user's
    text once edited
  - `choice`: `codes`, each with its words in every letter language
  - `slot`: `slot`, a name from `DRAFT_SLOTS` (`domain/drafts.py`), resolved from the source
    decision; every source must then be a decision
  The fields' limits add up to at most the draft's total, 20,000 characters (`DRAFT_TEXT_LIMIT`)
- `templates`: the letter per language, fixed text with placeholders: `{<field>}` for each field
  exactly once, `{recipient}` once, and `{benefit_name}` once when the spec has benefits. A field
  named `recipient` is always the recipient choice. An optional
  field's placeholder stands alone on its line, so the renderer drops the line when the field is
  empty (task 7.10). Blanks for name, henkilötunnus and signature are template text: none is
  stored (ADR-0009). Template text is catalog text, so it may hold digits; only model-written
  text runs may not (ADR-0024)
- `required_citations`: `statute`, `section` (a key, `49c`), optional `benefit` (only for a
  draft from a decision about that benefit) and a `quote` per letter language. The statute must
  be in the corpus registry (`corpus/statutes.py`); a spec with a `drafted` field needs a
  citation for every benefit it takes
- `legal_texts`: sources outside the corpus quoted as catalog text (`data_request`: GDPR
  Art. 15), with the source, article, URL, date read and the text per letter language
- `golden_cases`: a persona, its golden document and period start (none for a draft without a
  source), the letter's language and the choices; checked against the personas by
  `tests/evals/test_eval_draft_specs.py`

Whether each required citation resolves needs the database, so it isn't checked at start-up:
`unresolved_citations` (`raindeer.drafts.citations`) checks that
`get_section` serves it on a date in every letter language, not repealed and with its quote
(`tests/corpus/test_corpus_draft_citations.py`, on the Finlex fixtures, today's date).

Adding a draft type: a `DraftType` value if it is new, the spec, its i18n texts, and the drafter's
prompt `draft_<type>` if it has `drafted` fields (task 7.14). The owner signs off templates,
recipients, where to submit and citations before the drafter uses them.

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
- Drafts v1: appeal (valitus), reconsideration request, change report, data request (GDPR Art. 15), benefit application preparation, request for a decision's grounds, reply to a request for more information
