# API examples: the agents' contract and the document review

Example responses for the routes of ADR-0023, the document review (task 8.7b), Now (task 8.8), and
the decision and Timeline (task 8.9), for the
frontend's mocks. All data is artificial:
ids, amounts, dates and codes are made up, and texts that stand for user input start with `TEST`.
`backend/tests/queries/test_queries_agents_examples.py` validates every file here against its
response model, so an example can't drift from `backend/openapi.json`.

| File | Route | Model |
|---|---|---|
| `explanation-ready.json`, `explanation-none.json` | `GET /v1/decisions/{id}/explanation?locale=` | `ExplanationView` |
| `explanation-preparing.json`, `explanation-recorded.json`, `explanation-failed.json` | the same route, recorded (task A.2) | `ExplanationView` |
| `draft-preparing.json`, `draft-drafted.json`, `draft-text-failed.json` | `GET /v1/drafts/{id}`, recorded (task A.2) | `DraftDetail` |
| `draft-spec-appeal.json` | `GET /v1/catalog` → `draft_types[].spec` for `appeal`, recorded (task A.2) | `DraftSpecView` |
| `chat-threads.json` | `GET /v1/chat/threads` | `ChatThreadsView` |
| `chat-thread.json` | `GET /v1/chat/threads/{id}` | `ChatThreadDetail` |
| `draft.json` | `GET /v1/drafts/{id}` | `DraftDetail` (with a spec, as from task 7.10) |
| `draft-spec.json` | `GET /v1/catalog` → `draft_types[].spec` | `DraftSpecView` |
| `onboarding-catalog.json` | `GET /v1/catalog` → `onboarding` | `OnboardingCatalog` (equal to `docs/catalog/onboarding.yaml` as served; task 8.6) |
| `document-payslip.json`, `document-incomes-register-extract.json`, `document-invoice.json`, `document-rental-agreement.json`, `document-kela-decision.json` | `GET /v1/documents/{id}`: one per extracted type, awaiting its review | `DocumentDetail` |
| `decision-proposed.json` | `GET /v1/decisions/{id}`: the Kela decision's proposed row | `DecisionDetail` |
| `decision-seeded.json` | `GET /v1/decisions/{id}`: Aleksi's seeded housing allowance decision (September's row) on the demo clock, its found deadline untracked | `DecisionDetail` |
| `benefits-seeded.json` | `GET /v1/benefits`: Aleksi's three benefits for October 2026 with their traces, the housing allowance and yleistuki decisions' reproductions (task 6.8) | `BenefitsView` |
| `scenario-preview.json` | `POST /v1/scenarios/preview`: Aleksi taking a 1 600 EUR job from November 2026 for three months, computed for October 2026 (task 6.11) | `ScenarioResultView` |
| `scenario-saved.json` | `GET /v1/scenarios/{id}`: the same scenario saved | `ScenarioDetail` |
| `now-seeded.json`, `now-tracked.json` | `GET /v1/now`: Aleksi's seeded case file on the demo clock, before and after tracking his found deadline | `NowView` |
| `timeline-tracked.json` | `GET /v1/timeline`: Aleksi's seeded case file after tracking his found deadline, with the decisions and received documents as `events` (task 10.7) | `TimelineView` |
| `chat-answer.sse` | `POST /v1/chat`: an answer with tool calls | `ChatStreamEvent` per `data:` line |
| `chat-referral.sse` | `POST /v1/chat`: an out-of-scope question | `ChatStreamEvent` per `data:` line |
| `chat-error.sse` | `POST /v1/chat`: a turn that fails | `ChatStreamEvent` per `data:` line |
| `what-if-simulation.sse` | `POST /v1/chat` with `agent: what_if`: Aleksi's take-job question answered with the catalog type's simulation (task 11.3) | `ChatStreamEvent` per `data:` line |
| `what-if-estimate.sse` | the same thread's second turn: a job and a move answered with free-form changes and three AI estimates | `ChatStreamEvent` per `data:` line |
| `what-if-thread.json` | `GET /v1/chat/threads/{id}`: the What if thread holding both turns | `ChatThreadDetail` |

The `.sse` files are the stream byte for byte (the test re-encodes them), in the Vercel AI SDK's UI
message stream framing; the parts and their order are described in `backend/src/raindeer/api/chat.py`
and ADR-0023. `draft-spec.json` is the served view of `docs/catalog/drafts/reconsideration_request.yaml`
(task 7.9), and `draft.json` follows its fields; the codes may change with the owner's sign-off of
the specs.

The document and decision examples are recorded, not written: the golden PDFs (`evals/fixtures/documents`)
uploaded through the API with intake replayed from the cassettes, as `tests/integration/test_phase3_flow.py`
does (the payslip, register extract, invoice and Kela decision are Aleksi's, the rental agreement
Iida's: it has a missing value). The Now examples are `just seed aleksi`'s case file (`seed_persona` on the query tests' harness)
read at the demo clock, 2026-10-05T09:00+03:00, then after `track_deadline` on the found deadline;
the decision example is the decision that deadline comes from. The three are rebuilt from the seed
by `backend/tests/queries/test_queries_seeded_examples.py`, which fails when they differ from what
the seed serves (ids aside; `WRITE_EXAMPLES=1` rewrites them, task 9.3). The found deadline is an
appeal, since the Kela letters name the valitus route. `timeline-tracked.json` was recorded again
for its `events` (task 10.7, the same seed and clock), so its ids differ from theirs.
Re-record the document examples when intake's output changes; the three seeded ones follow the seed with `WRITE_EXAMPLES=1`.

`benefits-seeded.json` is computed, not recorded: Aleksi's case file built in memory from the golden
extractions (as `backend/tests/engines/rules/test_rules_assess_personas.py` does), assessed for
2026-10-01 with D12's reviewed parameters, and written through the view's own mapping. The
section version ids (parameters' corpus sources and the statute rules) are made-up uuid5 values,
so they resolve nowhere, and so is every other id (uuid5), which keeps the file reproducible:
`backend/tests/engines/rules/test_rules_benefits_view.py` rebuilds it and fails when it differs
(`WRITE_EXAMPLES=1` rewrites it). The HTTP test
`tests/queries/test_queries_benefits_http.py` shows them resolving on the seeded database. It is
about 43 kB compact: the list is the whole view, there is no per-benefit route. Re-generate it
when the rules, the seed or the view change.

The scenario examples are computed the same way: Aleksi's case file in memory, the scenario
engine run for October 2026 with D12's reviewed parameters, written through the views' own
mapping with uuid5 ids; `backend/tests/queries/test_queries_scenarios_examples.py` rebuilds them
(`WRITE_EXAMPLES=1` rewrites them). Money inputs are cents, months ISO dates. Each is about
130 kB with indentation, most of it the six traces (baseline and scenario per benefit).

The What if examples (task 11.3, ADR-0033) are computed the same way, for the frontend's mocks of
the assistant (task 11.7): `backend/tests/queries/test_queries_what_if_examples.py` builds them
through the thread view's own mapping (`queries.chat.chat_answer`) from Aleksi's case file in
memory for October 2026, with uuid5 ids (`WRITE_EXAMPLES=1` rewrites them). The catalog
simulation is `scenario-preview.json`'s scenario, with the inputs the form opens with; the
free-form one is the job and the move of `backend/tests/engines/scenarios/cases/changes.yaml`'s
first case. The three estimates read Aleksi's rent fact, a reviewed parameter (with its external
source), the sixth month's total difference of the simulation, and numbers in his question; a
section version as a source isn't in them (its view is a claim citation's without `citation_id`).
Every amount of a simulation is the engine's; an estimate's working is checked by its type. Each
answer counts one statement left out. The question and claim texts are TEST examples, not the
assistant's wording, which tasks 11.6 and 11.10 write. The thread is about 380 kB with
indentation, again mostly traces; the streams are its two answers, byte for byte as encoded.

The A.2 examples are recorded on the dev stack with the development mapping (2026-11-09):
`just seed aleksi --user aino.testi` (the dev clock, not the demo's), then `request_explanation`
in Finnish (preparing, then ready), and `create_draft` from the September decision with
`own_words` "TEST Tulot on arvioitu liian suuriksi." and `generate_draft_text` (preparing, then
ready). The failed ones are a Swedish explanation and a Swedish appeal requested with the gateway
stopped, failed after the worker's retries. Re-record them when the explainer's or the
drafter's prompts or views change.

Claims show values only as resolved slots (`"type": "slot"`): the frontend formats `value` for the
locale and shows `provenance` as the badge. Text runs never contain digits.

## Changes since M1

Task 9.7 (phase 9, export fonts): `DraftDetail.pdf_missing_characters` lists the characters of the
body the PDF's font (DejaVu Sans) can't show, each once in the letter's order; the draft page then
points to the DOCX. Empty in every example here. The `get_draft` tool leaves it out.

Task 11.3 (phase 11, ADR-0033): `POST /v1/chat` takes `agent` (`chat`, the default, or `what_if`,
501 until task 11.6); a thread keeps its agent (422 `agent_mismatch`) and a What if thread takes
no context (422 `context_not_allowed`). `GET /v1/chat/threads` takes `?agent=`; a thread summary
and detail carry `agent`. `ChatAnswer` carries `simulations` and `estimates` (empty for the chat
agent), a claim may be of kind `calculation` citing one of them (`type: calculation`), and a
value from an estimate has the provenance `ai_estimate`. The export bundle is at schema version 8.

On `phase-7/agents`, reaching `main` with M3 (M2 dropped, owner 2026-11-05; task notes in `docs/tasks/phase-7.md`):
- 7.7: `DraftStatus.discarded` and the user action `discard_draft` (offered on a draft in
  `drafting` or `ready`); a discarded draft leaves `GET /v1/drafts` and its detail answers 404;
  `advance_draft_status` refuses `discarded` (422); editing a discarded draft is 409;
  `accept_finding` answers 409 `proposal_outdated` when its follow-up no longer fits.
- 7.9: `DraftType.appeal`; `RequiredCitation.benefit`; `draft-spec.json` is the served
  reconsideration spec.
- 7.10: `CreateDraft.type` optional (the decision's appeal route picks it) and
  `CreateDraft.language` (`fi`/`sv`) new; `DraftSourceSpec.benefits`; `DraftItem.language`
  (also in `DraftDetail`); a type without a spec can't be created; `create_draft` and
  `update_draft_fields` refuse with 422 codes listed in the ADR-0008 amendment of 2026-11-04;
  every edit renders `body` again.
- 7.14: `GET /v1/drafts/{id}` fills in `spec_version`, `field_details` typed by the spec (a
  slot's value, a drafted field's claims, `user_edited`), `removed_claims` and `text_status`;
  `generate_draft_text` works (it was 501), and `update_draft_fields` answers 422
  `text_preparing` for a drafted field while the drafter writes. The export bundle is at schema
  version 6 (the draft's text status and drafted claims).
- 7.15: `GET /v1/drafts/{id}/export?format=docx|pdf` works (it was 501): an attachment named
  `<type>-<YYYY-MM-DD>.<ext>` by the export day; 404 for a missing, another user's or a
  discarded draft, 409 `no_body` for a draft without a body (written before 7.10).
