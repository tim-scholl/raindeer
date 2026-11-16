# ADR-0024: Verified claims, value slots and stored explanations

- Status: Accepted
- Date: 2026-10-31 (accepted 2026-11-02)
- Builds on: ADR-0006 (engines compute), ADR-0011 (model text), ADR-0020 (section versions),
  ADR-0021 (corpus tools), ADR-0023 (agent runtime)

## Context

AGENTS.md rule 1: no amount, date or deadline a model writes is stored or shown. Rule 7: every
factual claim shown cites a corpus section version and passes the verifier. The product concept's
source-checking: the drafting agent may cite only passages it retrieved, enforced in code; a
verifier splits answers into claims, checks each against its passage and that the provision was
in force on the relevant date, checks every number, and removes or marks unsupported claims.

The prototype's decision view explains a decision in four modes (headline, plain language,
selkokieli, legal detail) and its sentences contain amounts and dates ("drops from 452 € to
412 €"). Those values exist in the case file (the decision's amount, period and dates, from the
document and confirmed by the user), but a model copying them into prose would be writing
numbers. Calculated values (the deductible, "about 434 €") need the rules engine of phase 6.

The corpus holds the seven Finnish acts (phase 5), in Finnish and Swedish. Kela guidelines, EU law
(GDPR) and the Act on the Openness of Government Activities are not in it.

## Decision

**Answers are claims, not prose.** Every agent text shown to a user is a list of claims. A claim
is one sentence made of parts: text runs the model wrote, and value slots. Each claim has a kind
and its support:
- `legal`: cites one or more section versions the run retrieved;
- `case`: cites one or more case-file objects a tool returned in the run;
- `catalog`: cites a catalog entry (a draft spec's recipient or where to submit, a referral);
- the headline and connecting sentences are claims too; there is no uncited kind.

**Value slots.** A slot names a value, never spells it: `{"slot": "decision.amount"}`,
`{"slot": "deadline.due_date", "ref": <deadline id>}`, `{"slot": "decision.appeal.period_days"}`.
The system resolves each slot from the stored object (with its provenance, as the views show
it) and the frontend formats it for the locale. A slot that doesn't resolve fails its claim. The
model's text runs may contain no digit at all (checked in code, Unicode digits included); section
labels and statute numbers are rendered from the cited section versions, not written by the
model. A value no stored object or engine holds, such as a difference or an estimate, can't be
said until an engine computes it (phase 6). Numbers written as words ("kolmekymmentä päivää")
are not checked in code (owner, 2026-11-02): an accepted gap; the prompts ask for slots, and the
owner's rating of recorded answers in the phase 7 eval would show such a number.

**Citations enforced in code.** A `legal` claim may cite only section versions returned by
`get_section`, `search_corpus` or `expand` in the same run; anything else fails the claim before
the verifier sees it. Each cited section version must be served on the claim's `as_of`, checked
against its validity. For a decision, `as_of` is the start of its period, or its decision date
when it has no period (owner, 2026-11-02): a decision issued before a change in the law for a
period after it is applied under the new wording (938/2014 § 38 changes on 1.1.2027). A period
that spans a change is cited as of its start, a known simplification. A `case` claim may cite only objects a tool returned in the run, which are the user's
own.

**The verifier.** `raindeer-verify` (another model family than explain and draft, ADR-0022) gets
one claim at a time with its cited passages or the cited objects' data (redacted), and answers
`supported`, `unsupported` or `partly` with a reason code, as structured output (prompt
`verify_claim`). Only `supported` claims are shown. Unsupported and partly supported claims are
removed; the answer records how many were removed and the UI says that some statements were left
out. An explanation whose headline fails is not stored as ready; the user sees "couldn't explain
this decision" and the decision itself. Citations of shown claims are stored as `verified` with
the verifier alias; removed claims store nothing.

**Explanations are stored (owner, 2026-10-31).** A new table `explanations` (migration 0009; 0008 became task 7.10's `drafts.language`):
`decision_id`, `locale`, `status` (`preparing`, `ready`, `failed`), `prompt_version`, `as_of`,
and encrypted `content` (the four modes as claim lists) and `removed_claims`. `ObjectType` gains
`explanation`; its citations point to it. The user command `request_explanation` creates the
row as `preparing` and enqueues a worker job, unless one for that decision, locale and prompt
version is `preparing` or `ready`; a `failed` one may be requested again. The job runs the explainer and verifier and writes the result through the system
command `record_explanation`. `GET /v1/decisions/{id}/explanation` returns the newest one for the
user's locale with its claims, resolved slots and citations, or `none`. A new decision version
(supersession) or a new prompt version means a new explanation on the next request; old ones stay
until the decision is deleted with the account.

**The explainer's sources.** The decision's `legal_basis` strings resolve to sections through the
reference parser (`corpus/references.py`) and `get_section` as of the decision's `as_of` (above); when none
resolves, `search_corpus` with the benefit's tag is the fallback. A section that is
`not_covered` or repealed on that date is not cited; the explanation says that the cited
provision couldn't be found in the corpus.

**Modes.** Headline, plain language, easy language and legal detail are generated in one
structured call per locale. Easy language is selkokieli in Finnish, lättläst svenska in Swedish
and plain English in English (owner, 2026-11-02). Corpus passages are Finnish or Swedish; an
English explanation cites the Finnish wording.

**Referrals.** An out-of-scope chat question gets a referral from `docs/catalog/referrals.yaml`
(ADR-0023): fixed catalog entries signed off by the owner, rendered from i18n, not model text.

## Consequences

Every value on screen comes from a stored object or an engine and carries its provenance; the
explainer can't invent an amount even in passing, and the eval can check it by code. The model's
prose is constrained (no digits, slots for values), which costs some fluency and needs prompt work
and evals. The verifier doubles the calls per answer (one per claim, on the cheaper verify model).
Explanations cost a migration and a worker job, but each is paid for once per decision, locale
and prompt version. Comparisons and estimates wait for phase 6's engine. Statements that only a
Kela guideline or EU law would support can't be made until those sources are in the corpus.

## Alternatives considered

- Model prose with a number filter afterwards: removes a wrong number but can't show the right
  one, and a number written in words passes the filter.
- Marking unsupported claims as uncertain instead of removing them: shows unverified text, which
  rule 7 forbids.
- One verifier call per answer: cheaper, but a single verdict hides which claim failed.
- Explanations generated per request, not stored: every view pays for the calls and waits.
- Explaining every decision at review time: ready on first open, but pays for unopened decisions.

## Amendments

**2026-11-09 — The verifier's repeatability is measured, not fixed (owner, task 7.11's review
item).** `raindeer-verify` (gpt-oss-120b, temperature 0) gave two different verdicts for the same
request on two labelled claims (c-04, c-43), so 7.16's precision rests on one sample per claim.
The agent quality task after the demo runs the labelled claims three times and reports how often
the verdicts agree, beside the precision; no voting or retries until that shows a need.

**2026-11-14 — A `calculation` claim, slots over results, and a second judge prompt (owner,
ADR-0033).** In the What if assistant's answers a claim may cite a simulation or an estimate of
the same answer and name its values by slots (`simulation.…`, `parameter.value`,
`estimate.value`); an estimate is judged by `verify_estimate`, three runs. Text runs still hold no
digit, and the explainer's, the drafter's and the chat's claims are unchanged.
