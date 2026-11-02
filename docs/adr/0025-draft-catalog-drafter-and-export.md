# ADR-0025: Draft catalog specs, the drafter and DOCX/PDF export

- Status: Accepted
- Date: 2026-10-31 (accepted 2026-11-02)
- Amends: ADR-0008 (draft commands: field validation, the agent's edits, the body)
- Builds on: ADR-0024 (claims and slots)

## Context

Phase 1 built the draft object and its commands (`create_draft`, `update_draft_fields`,
`advance_draft_status`; ADR-0008 amendment 2026-09-30). Field names are free identifiers until the
catalog specs exist; the merged field map has no cap across calls; an edit doesn't touch a
generated `body`; an agent in `direct` mode can write any field text, which could put a
model-written amount or date in front of the user (task 1.8 notes, STATUS "Later").

The plan's phase 7 drafts are a reconsideration request, a change report and a data request, with
DOCX and PDF export. Task 4.3 found that the housing allowance and yleistuki decisions are appealed
by valitus to the social security appeals board, sent to Kela within 30 days of service (938/2014
§§ 34–35, 48/2026 §§ 35–36), and only toimeentulotuki by reconsideration; `DraftType` has no
valitus. The user's name, address and henkilötunnus are not stored (ADR-0009, implementation plan).
GDPR Art. 15 and the Act on the Openness of Government Activities are not in the corpus.
`reportlab` is a dev dependency (the synthetic documents); nothing writes DOCX.

## Decision

**Draft types this phase (owner, 2026-10-31).** `DraftType` gains `appeal` (valitus). Phase 7
specifies and builds four: `reconsideration_request`, `appeal`, `change_report`, `data_request`.
The other three codes stay codes. Starting a draft from a decision picks `appeal` or
`reconsideration_request` from the decision's `appeal.type`; the catalog says which.

**Specs.** `docs/catalog/drafts/<type>.yaml`, loaded and checked at start-up like the document
specs:
- `type`, `version`, `description`, `languages` (`fi`, `sv`: the language of the letter);
- `source`: the object types the draft may start from, and conditions (an `appeal` needs a
  decision whose appeal type is `appeal`), or none;
- `recipient` and `where_to_submit`: catalog text, or a code list the user picks from
  (`data_request`), signed off by the owner;
- `fields`: name, `kind` and limits. Kinds: `user_text` (the user writes it; never sent to a
  model unredacted, never checked for numbers: the user is the author), `choice` (a code from a
  list), `drafted` (written by the drafter as verified claims, ADR-0024, then editable by the
  user, after which it is the user's text), `slot` (a value from the source object, resolved by
  the system);
- `template` per language: fixed text with the fields and slots in place, including blanks the
  user fills in by hand or in the authority's e-service (name, henkilötunnus, signature), since
  none is stored;
- `required_citations`: the sections the drafted text must be able to cite (statute and section),
  and fixed `legal_text` for sources outside the corpus (GDPR Art. 15), which is catalog text,
  not a model claim;
- `golden_cases`: source objects of the seeded personas and the expected structure.

**Commands.**
- `update_draft_fields` accepts only the spec's fields, enforces their limits and a total of
  20,000 characters per draft (owner, 2026-11-02). An agent may set only `choice` fields; it
  can't write text into a draft except through the drafter (owner, 2026-11-02: what the user
  wants to add in their own words, they type in the draft). An edit of a `drafted` field drops
  that field's citations: the text is now the user's, and the draft view shows it as such.
- `generate_draft_text` (user; agent `direct`, ADR-0008's deferral) runs the drafter for the
  spec's `drafted` fields: retrieval from the source object's legal basis and the spec's required
  citations, one structured call on `raindeer-draft`, the verifier per claim. Verified paragraphs
  are stored in their fields with their citations (owner: the draft); removed claims are counted
  as for chat. It refuses a draft without its required source.
- `body` is the template rendered with the fields and resolved slots, recomputed by every command
  that changes a field. No model writes the body, so an edit can't leave it stale.
- `discard_draft`: a draft in `drafting` or `ready` becomes `discarded`, so a draft an agent
  created can be undone (STATUS "Later": undo for direct agent actions). The user may discard any
  draft. An agent's call runs directly only for a draft an agent created in the same chat thread
  (its `create_draft` event has an agent actor and the thread's recorded tool calls name it);
  for any other draft it records a proposal the user accepts (owner, 2026-11-02). The command
  handles its proposals itself, as ADR-0008's amendment of 2026-09-29 allows.

**Export.** `GET /v1/drafts/{id}/export?format=docx|pdf` renders the stored body and the spec's
layout on request, with `python-docx` and `reportlab` as runtime dependencies (owner approval;
versions capped at the minor version in the task that adds them). Nothing is stored; the
response is `Content-Disposition: attachment` with a file name from the type and date, no
personal data. The export says it was prepared with rAIndeer and that the user submits it
themselves.

## Consequences

Chat and the draft buttons call the same commands, now bounded by the specs. A drafted paragraph
is verified like any other model text; once the user edits it, it is theirs. Letters carry blanks
for the identity details the product never stores, which costs the user a step and keeps the
henkilötunnus out of the system. Two runtime dependencies are added. Draft texts and recipients
are legal content: the owner signs off each spec before the drafter uses it, as with the deadline
table. The synthetic Kela letters for housing allowance and yleistuki still name a
reconsideration; they are corrected in a phase 7 task so the appeal route is extracted right.

## Alternatives considered

- One `reconsideration_request` spec with a variant per appeal route: no enum change, but the code
  would name the wrong legal remedy for valitus.
- A model-written body: fluent, but every edit would need a new verification and the body could
  carry model numbers.
- Storing exported files: nothing needs them once the body is stored; they would be one more copy
  of personal data.
- Asking for the henkilötunnus in the draft: convenient, but the product promises not to store it.

## Amendments

**2026-11-02 — The drafter runs as a worker job (owner, task 7.1 review).** ADR-0023 holds no
transaction across a model call, and drafting with its verification takes about as long as an
explanation, so `generate_draft_text` doesn't draft inside the request: like
`request_explanation` (ADR-0024), it marks the draft's text `preparing` and enqueues a job, unless
one is already `preparing`; the job runs the drafter and the verifier and stores the verified
paragraphs, their citations and the re-rendered body through a system command. `GET
/v1/drafts/{id}` shows `text_status` (`none`, `preparing`, `ready`, `failed`); a `failed` run may
be requested again. Where the status is stored (a column on `drafts`, so a migration) is decided
in task 7.14. The alternative, drafting inside the request, would hold the command's transaction
and the user's lock across the model calls, or need a second command to store the result anyway.
