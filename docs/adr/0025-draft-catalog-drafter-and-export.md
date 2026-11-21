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

**2026-11-03 — Discarding a draft, and how "the same chat thread" is found (owner, task 7.7).**
- The thread isn't read from the thread's recorded tool calls, as the decision said: a turn's
  calls are stored only with its answer, after verification, so a draft created earlier in the
  same turn wouldn't be found, and the tool calls are ciphertext. Instead a chat turn's commands
  and messages carry the turn's correlation id, and a correlation id's thread is that of the
  `chat_messages` row whose origin event carries it. An agent's `discard_draft` runs directly
  when the draft's `create_draft` event has an agent actor (any agent) and its correlation id's
  thread is the thread of the call's correlation id; with no thread (a job) it is a proposal.
  Task 7.13 must therefore run a turn under one correlation id, from `post_chat_message` to
  `record_chat_answer`, with the tool calls in between.
- `discarded` is reached from `drafting` and `ready` and has no way out. Only `discard_draft`
  takes that step: `advance_draft_status` refuses `discarded` as its target (422). A discarded
  draft can't be edited (409), leaves `GET /v1/drafts`, and `GET /v1/drafts/{id}` answers 404 for
  it, also to the agent's `get_draft`; the export keeps it. Views offer `discard_draft` as an
  action on a draft in `drafting` or `ready`.
- Discarding closes the open proposals to discard that draft as `accepted`, whoever discarded it:
  what they asked for has happened (as the deadline commands do, ADR-0008 amendment 2026-09-30).
  Open proposals of other commands about that draft stay; accepting one answers
  `proposal_outdated` (409) and the user dismisses it. A correlation id that names more than one
  thread counts as none, so the call becomes a proposal.
- When the call runs directly the agent's tool tells the model `done`: the tool reads from the
  command's result whether a proposal was recorded (ADR-0008 amendment 2026-11-03).

**2026-11-05 — How the drafter's text is stored and shown (owner, task 7.14).**
- Storage (migration 0010, a migration of its own since 0009 had run): `drafts.text_status`
  (`none`, `preparing`, `ready`, `failed`), `text_requested_at`, `text_failure_reason` and
  `drafted`, the drafted fields' kept claims and removed counts per field, encrypted. Its
  citations are `citations` rows owned by the draft. `removed_claims` in the view is summed from
  `drafted`.
- A drafted field's text is rendered from its claims in code (`drafts/drafted.py`): one
  paragraph, each slot as its stored value in the letter's language (dates `28.9.2026`, amounts
  `412,00 €`, `€/kk` / `€/mån` per month, a count of days bare since the model writes the word in
  its grammatical case), each legal claim followed by its sections from the corpus, `(938/2014,
  34 §)`. A case claim adds nothing: it cites the decision attached to the letter. Claims past the
  field's limit are left out and counted as removed.
- What the drafter reads: the source decision (redacted), the sections its legal basis names and
  the spec's required citations for its benefit, served on the start of the decision's period
  (its decision date without one), and the words of the draft's choices. Not the user's own text
  fields. Claims are `legal` or `case`; the drafter writes no `catalog` claim, so no catalog text
  becomes public (ADR-0022). At most six claims per field; one prompt per type
  (`draft_<type>` v1).
- A run fails when a required drafted field keeps no claim (`field_removed`), its answer is
  invalid twice (`invalid_answer`), or the gateway refuses or the budget is spent
  (`models_unavailable`); an unavailable model is retried four times, as for explanations. A
  failed run leaves the fields and an earlier run's claims as they were. A draft submitted or
  discarded before the outcome lands is recorded `draft_closed` without a model call.
- Edits: a drafted field whose text changes drops its claims and deletes their citations, and
  the view shows it as `user_edited` (a drafted field with text and no stored claims); while the
  drafter writes, a drafted field takes no edit (`text_preparing`). Asking again replaces every
  drafted field, the user's edited ones included: the UI asks before it does, and an agent's call
  is refused while a drafted field holds the user's text (`user_text`, review).
- `GET /v1/drafts/{id}` types `field_details` by the spec, in its order (a stored field outside
  the spec is left out): a slot with its value resolved from the source decision as it is now,
  a drafted field with its claims as views, `spec_version` the spec's version.
- Chat offers `generate_draft_text`; the tool tells the model the text is written in the
  background. Adding it changed the chat requests' tool list, so the in-scope chat cassettes were
  recorded again.

**2026-11-06 — How the export lays out a letter (owner-approved plan, task 7.15).**
- `python-docx` 1.2 and `reportlab` 5.0 are runtime dependencies (`reportlab` moved from dev),
  each capped at the minor version; `types-reportlab` stays a dev dependency.
- Each line of the stored body is one line of the letter. The layout comes from the spec's
  template in the letter's language: the first line is the title; a fixed template line after a
  blank line and before text, with no placeholder, no `___` blank and no `- ` mark, is a section
  heading, and a body line equal to one after a blank line is set as a heading. A type without a
  spec gets its title and plain text. Both files are A4. The PDF embeds the Vera font that ships
  with reportlab: a character outside it (Sámi ŋ and ŧ, Polish, CJK) is written without an error
  but shows no glyph (STATUS.md, a wider font is an owner decision). It is written with
  reportlab's `invariant` flag (no creation time, the same bytes for the same letter). Control
  characters XML can't hold are left out of both files. Both files name no author.
- The note that the letter was prepared with rAIndeer and that the user submits it is each
  page's footer, in the letter's language (owner's sign-off pending, STATUS.md).
- The file name is the type and the export day in Helsinki (`appeal-2026-11-06.pdf`), from the
  request's clock, so the demo clock (ADR-0027) applies.
- A discarded draft is a 404 like a missing one, as `GET /v1/drafts/{id}` (the 2026-11-03
  amendment's "the export keeps it" is the account export bundle). A draft with no body, written
  before task 7.10, is 409 `no_body`. Every other status exports, also while the drafter writes:
  the letter is the body as stored then.

**2026-11-20 — The export's fonts and language (owner-approved plan, task 9.7).** Replaces the
2026-11-06 amendment's Vera font.
- The PDF embeds DejaVu Sans and DejaVu Sans Bold 2.37, Vera's superset (extended Latin with the
  Sámi and Polish letters, Greek, Cyrillic), bundled unmodified with their licence in
  `backend/src/raindeer/drafts/fonts/`. No dependency is added.
- A character the face setting its line lacks (CJK, say; the title and headings are bold) is still
  written, without a glyph. `GET /v1/drafts/{id}` lists them in `pdf_missing_characters`, and the
  draft page then points to the DOCX, whose glyphs come from the reader's fonts. The agents'
  `get_draft` result leaves the field out. Control characters, DEL and the C1 controls are left
  out of both files.
- The DOCX is proofed in the letter's language (fi-FI, sv-SE, en-GB), not python-docx's `en-US`;
  the template's `stylesWithEffects` part, Word 2010's copy of the styles, is dropped.
