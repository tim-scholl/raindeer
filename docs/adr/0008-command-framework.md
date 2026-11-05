# ADR-0008: Command framework — actors, policies, idempotency and events

- Status: Accepted
- Date: 2026-09-28
- Amended: 2026-09-29 (one route per command; handler result shape), 2026-09-30 (fact commands
  and their proposals; deadline and finding commands; draft commands), 2026-10-01 (export,
  deletion and the user lock), 2026-10-02 (concurrent duplicates after a refusal), 2026-11-03
  (agent proposals: dedupe, an outdated proposal, acting directly); see Amendments

## Context

ADR-0002 makes typed commands the only write path. The implementation plan names the parts
(registry, permissions, idempotency key, one transaction, one event, propose semantics) but not
how they fit together. Phase 1 builds the framework; every later phase adds commands to it, and
phase 7 exposes the same commands to agents. Decisions made now are expensive to change later.

## Decision

**Shape of a command.** One module per command in `backend/src/raindeer/commands/`. It defines a
frozen Pydantic input model (`extra="forbid"`), a handler `async (ctx, input) -> CommandResult`,
and registers itself with a `@command(name, allowed_actors, agent_mode)` decorator.
`commands/__init__.py` imports each module, so the registry is complete at import time.

**Actors.** `Actor(kind, id)` with kind `user`, `agent` or `system`.
- `user`: the authenticated user (ADR-0010).
- `agent`: an agent acting inside that user's authenticated chat request; `id` is the agent name.
  The user id comes from the request, never from the agent.
- `system`: a worker job or an internal service; `id` is the job name. Never reachable over HTTP.

**Policies.** Each command declares which actor kinds may call it and, for agents, one mode:
- `forbidden` — user-only commands: confirming or dismissing facts and findings, advancing a
  draft's status, export, account deletion, preferences.
- `direct` — reversible, low-risk: `create_draft`, `update_draft_fields` (later `save_scenario`,
  `generate_draft_text`). The UI offers undo.
- `propose` — anything that changes what the system believes, e.g. `answer_onboarding`,
  `track_deadline`. An agent call creates objects with status `proposed`, or leaves an existing
  object unchanged, and adds a finding of kind `agent_proposal` whose payload holds the follow-up
  command (name and input). `accept_finding` on that finding dispatches the follow-up command as
  the user, in the same transaction, writing its own event with the same correlation id.

**Dispatcher.** `dispatch(name, raw_input, ctx)`: validate input → check actor and policy →
idempotency check → run handler → insert event → commit → run after-commit effects.
- One database transaction per command. Handlers never commit. Rows a handler changes are
  loaded with `SELECT … FOR UPDATE`.
- `CommandContext` carries actor, user id, correlation id, session, the user's field cipher
  (ADR-0009) and an injected clock (UTC now; "today" in Europe/Helsinki).
- After-commit effects (e.g. enqueue recomputation or intake) are registered by the handler and
  run only after a successful commit. Phase 1 registers none that do work. Before phase 3 relies
  on them, decide between enqueueing in the same transaction (check whether Procrastinate can
  share the SQLAlchemy connection) and an outbox scan over `events`.

**Events.** Columns: `id` (UUIDv7), `user_id`, `command`, `actor_kind`, `actor_id`,
`idempotency_key`, `payload_hash`, `correlation_id`, `result` (object references only),
`created_at`.
- `payload_hash` is an HMAC-SHA256 of the canonical JSON input with a key derived from the
  user's data key (ADR-0009), not a plain hash: inputs such as a rent amount have little entropy
  and a plain hash could be brute-forced. It becomes meaningless once the key is destroyed.
- Append-only: a database trigger rejects `UPDATE`. `DELETE` is issued only by
  `delete_account` (ADR-0009).
- Objects created by a command store `origin_event_id`. The event row carries the final result,
  so it is inserted last; the `origin_event_id` foreign keys are `DEFERRABLE INITIALLY DEFERRED`.

**Idempotency.** `POST /v1/commands/{name}` requires an `Idempotency-Key` header (UUID). Unique
constraint on `(user_id, command, idempotency_key)`.
- Same key and same payload hash: return the stored result with `replayed: true`, write nothing.
- Same key, different payload: 409.
- Concurrent duplicates: the unique violation is caught, the stored result is returned.
- Nested dispatch (accepting a proposal) derives its key from the parent key.

**Results.** `CommandResult` = event id, `replayed`, and a list of `{type, id, status}` for the
objects created or changed. No personal values; clients refetch views. Exception:
`export_case_file` returns the export bundle in the response; it is never stored in the event.

**Errors.** Invalid input 422, unknown or system-only command over HTTP 404, actor not permitted
403, object missing or owned by another user 404, invalid status transition 409, idempotency
conflict 409.

**Command list changes.** Added: `register_user` (system, ADR-0010), `update_preferences` (user),
`complete_deadline` (user; deadlines have a `done` status but the plan had no command for it).
Deferred: `register_document` and `record_extraction` to phase 3; `save_scenario` and
`confirm_life_event` to phase 6 (their results need the rules engine); `generate_draft_text` to
phase 7. Engines and jobs will need system commands (recompute benefits, propose deadlines,
create notifications, document status changes); each is added in the phase that needs it.

## Consequences

Agents, UI and jobs share one path with one audit trail. Permission and propose rules are data on
the command, so they can be tested exhaustively. Every command pays for an event insert and an
idempotency lookup. Handlers must not write outside the session they are given; reviewers check
this. The event table grows with every action and is deleted per user on account deletion.

## Alternatives considered

- Central command list in one file: simple, but every parallel task edits the same lines.
- Idempotency table separate from events: one more table and a second write per command.
- Optimistic locking with a version column on every row: more work for the UI, little gain with
  one user per case file; row locks in the handler cover concurrent requests.
- Plain SHA-256 payload hash: brute-forceable for low-entropy personal inputs.

## Amendments

**2026-09-29 — one HTTP route per user command (owner-approved, task 1.4).** The endpoint is
still `POST /v1/commands/<name>`, but each command a user may call gets its own route with its
input model as the typed request body, so the committed OpenAPI schema and the generated frontend
client know every command's input. Commands a user may not call (system-only) get no route, so
they return 404 like unknown names. Invalid input is rejected by FastAPI with 422 before the
dispatcher runs; 422 bodies list only location and error type, never the submitted value.

**2026-09-29 — implementation details (task 1.4).**
- A handler returns the object references it created or changed; the dispatcher builds the
  `CommandResult` and the event. The event id is taken before the handler runs, so created
  objects can set `origin_event_id` to it; events therefore sort by the start of their command
  (a nested command's event sorts after its parent's).
- A replay must also come from the same actor kind as the stored event; otherwise it is an
  idempotency conflict (409). An agent's call to a `propose` command only records a proposal, so
  a user reusing that key must not get it back as if the change had been applied.
- A concurrent duplicate is recognised by any unique violation: the transaction is rolled back
  and retried once, and the retry finds the winner's event and replays it (or fails again).
  A duplicate that is refused instead is covered by the 2026-10-02 amendment.
- `register_user` is idempotent per Keycloak subject rather than per idempotency key: a known
  subject returns the user's origin event with `replayed: true`.
- An agent calling a `propose` command gets an `agent_proposal` finding with the command and its
  input, and the handler doesn't run, unless the command declares that it handles proposals
  itself (e.g. by creating `proposed` objects plus the finding).
- A nested command's idempotency key is `uuid5(parent_key, command_name)`; only user commands
  may dispatch nested commands.

**2026-09-30 — fact commands and their proposals (owner-approved, task 1.6).**
- An agent's `answer_onboarding` creates one `proposed` fact and one `agent_proposal` finding per
  answer; each finding's follow-up command is `confirm_fact` for its fact, because accepting a
  finding runs one command.
- A user can also resolve a proposed fact directly (`confirm_fact`, `correct_fact`,
  `dismiss_fact`, or a new answer for the same key). That command then closes the open
  proposals to confirm that fact in its own event: accepted on confirmation, dismissed
  otherwise. So the inbox never offers a proposal whose fact is already resolved.
- A key has at most one confirmed fact. A command that confirms a fact supersedes the key's
  previous confirmed one, and the new fact's `supersedes_id` points to the fact it replaced.
  The fact commands lock the user row first (`FOR NO KEY UPDATE`), so they run one after the
  other per user. A command's timestamp is taken before it waits for that lock, so a row it
  then changes may be newer: `updated_at` never moves backwards.
- A handler may refuse input that only stored state can judge (a corrected value that doesn't
  fit the fact's key) with `InvalidInputError`. Over HTTP it gets the same 422 body as request
  validation: location and error type, prefixed with `body`.

**2026-09-30 — deadline and finding commands (owner-approved, task 1.7).**
- The finding commands only say what happens to the finding. `accept_finding` marks it
  accepted and, for an `agent_proposal`, runs the proposed command; no other kind has a
  follow-up command. `dismiss_finding` marks it dismissed and changes nothing else: a proposed
  fact or deadline it was about stays proposed. The buttons on a "deadline found" card call
  `track_deadline` and `dismiss_deadline`, not the finding commands.
- A deadline command the user calls (`track_deadline`, `dismiss_deadline`,
  `complete_deadline`) closes the inbox findings that asked the user to resolve that deadline,
  in its own event: the `deadline_found` finding (which asks for tracking) and agent proposals
  to track or dismiss it. A finding that asked for the command the user ran is accepted, the
  others are dismissed. The findings are found through `related_objects`, so whatever creates
  them must list the deadline there. A later system command that resolves a deadline (marking
  it missed, phase 4) has to clear the inbox the same way.
- An agent's `track_deadline` or `dismiss_deadline` is checked like the user's call (the
  deadline exists and can make that step) before the proposal is recorded, with the deadline
  as the related object. `complete_deadline` is user only.
- `accept_finding` marks the finding accepted before it dispatches the follow-up command, so
  the finding appears once, in the parent's result, followed by the objects the follow-up
  changed. A refused follow-up (object gone, step no longer allowed, a command the user may
  not call) refuses the whole command: nothing is written and the finding stays in the inbox.
- Lock order for every command that changes existing rows: the user row first
  (`lock_case_file`), then the object, then its findings. Commands that start from the finding
  and commands that start from the object would otherwise deadlock.

**2026-09-30 — draft commands (owner-approved, task 1.8).**
- `create_draft` and `update_draft_fields` are `direct`: an agent's call runs as called, its
  event carries the agent as actor, and no finding is created. `advance_draft_status` is user
  only; an agent can't propose a step either.
- A draft's source object is optional. It is a document, decision, benefit, fact, deadline,
  obligation, finding or scenario, and must be the user's own (404 otherwise); any other
  object type is invalid input. Which source a draft type needs is left to the catalog specs
  (phase 7).
- `update_draft_fields` merges a map of field names (lowercase identifiers) to text. A field
  can be set to empty text but not removed. It is allowed in `drafting` and `ready`; every
  accepted edit of a `ready` draft returns it to `drafting`, also when an agent makes it. A
  refused map is reported as a whole (`fields`), because a per-entry location would quote a
  name the client chose.
- `advance_draft_status` names the target status and takes one lifecycle step, including
  `ready` back to `drafting`. `submitted_at` is set on the step to `submitted`, from the
  command's time (never earlier than the draft's last change). `reply_due` stays empty until
  the deadline engine computes it (phase 4).
- All three take the user lock first, then the draft row.

**2026-10-01 — export, deletion and the user lock (owner-approved, task 1.10).**
- Every write to a case file takes the user lock first, an agent's proposal too:
  `record_proposal` takes it, and `answer_onboarding` takes it before its proposing branch.
  The lock refuses a user that is no longer active (404), so a command that loaded the key just
  before `delete_account` committed can't write to the tombstone. A dispatcher-level lock was
  considered and dropped: it would make the handler-level concurrency tests impossible to set up.
- `delete_account` takes the user lock as `FOR UPDATE` from the start, not `FOR NO KEY UPDATE`:
  it also waits for any transaction that inserted a row referencing the user (its foreign key
  check holds `FOR KEY SHARE`), so the deletes see that row once committed, and the lock isn't
  upgraded half-way when the tombstone's `keycloak_sub` (a unique column) is cleared.
- `delete_account` is the one command with `deletes_user` on its spec (user only). Its event has
  no payload hash. Once the key is gone, a call with the same idempotency key replays the
  tombstone's event without a hash check (the input is always `confirm: true`); any other call
  for the deleted user is a 404. A concurrent duplicate deletion is replayed too (2026-10-02
  amendment).
- `export_case_file` records the export under the user lock; its result lists no objects. The
  route then reads the bundle in a second transaction that takes `FOR SHARE` on the user row,
  so it waits for a running command of that user and shows none half-way. The bundle includes
  the export's own event. A replay writes no event and returns a bundle of the case file as it
  is then; the bundle is never stored.

**2026-10-02 — concurrent duplicates after a refusal (owner-approved, before task 1.11).**
- Two identical calls with the same key can both pass the key lookup before either commits.
  The loser then waits for the user lock and is refused: its object was already changed (409,
  every status transition) or its user deleted (404, `delete_account`). It used to return that
  refusal instead of the stored result.
- Now the dispatcher, on `ObjectNotFoundError` or `TransitionNotAllowedError`, looks the key up
  again in a fresh transaction, which sees the winner's committed event: same command, actor
  kind and payload hash is a replay; another input or actor kind under that key is an
  idempotency conflict (409); no event means the refusal stands. For a deleted user the lookup
  goes through the tombstone replay. Other refusals don't depend on a concurrent call and
  stand without a second lookup; `register_user` keeps its own path (lookup by subject and the
  unique-violation retry).
- The refused attempt was rolled back, so its after-commit effects are dropped; only the
  winner's run.

**2026-11-03 — Agent proposals: dedupe, an outdated proposal, acting directly (owner-approved,
task 7.7).**
- An agent proposing what an open (`new`) proposal already proposes gets that finding back
  instead of a second one, whichever agent made the first. `record_proposal` compares the
  command and its canonical input, which covers the same deadline step and every proposal on
  the generic path; `answer_onboarding` compares the key and value of the proposed fact behind
  each open `confirm_fact` proposal, and returns that fact and finding instead of a new fact.
  The agent's call is still recorded as an event, whose result names the open finding. An
  accepted or dismissed proposal no longer counts: the same proposal again is a new one.
- `accept_finding` whose follow-up is refused (object gone, step not allowed, input refused,
  a command the user may not call or that no longer exists) answers one 409
  `proposal_outdated` instead of the follow-up's own error. Nothing is written, so the finding
  stays in the inbox for the user to dismiss. The concurrent-duplicate replay (2026-10-02)
  doesn't apply: a duplicate accept is refused on the finding's own status first.
- A command that handles its proposals may let an agent's call run as called, where its own
  rule allows it (`discard_draft`, ADR-0025 amendment 2026-11-03), through
  `CommandContext.act_directly()`. The dispatcher checks that an agent's call in propose mode
  either recorded proposals and lists each in its result, or acted directly and lists no `new`
  finding. So whether a proposal was recorded can be read from the result, a replayed one too
  (`recorded_proposal`), which is what the agent's command tool tells the model (`proposed` or
  `done`), instead of guessing from the agent mode. No column was added to `events`.

**2026-11-04 — draft commands follow the catalog specs (owner-approved, task 7.10; ADR-0025).**
Replaces the 2026-09-30 amendment's free field names and its "which source a draft type needs is
left to the catalog specs".
- `create_draft` starts only a type with a spec in `docs/catalog/drafts`; the other codes are
  refused (422 `no_spec`). The spec's source conditions are checked: no source for a type
  without sources (`not_allowed`), a source for the others (`missing`), of an object type the
  spec takes (`source_object.type`, `not_allowed`); a decision must be in force, `active` or
  `superseded` (`not_in_force`), name the spec's appeal route when it has one
  (`wrong_appeal_route`) and be about a benefit the spec takes (`benefit_not_covered`). The
  source is looked up first, so an unknown or foreign one is 404 as before.
- `type` is optional: without it, the source decision's appeal route picks the type ("the
  appeal" of the decision: `appeal` for valitus, `reconsideration_request` for
  oikaisuvaatimus). No decision is `needs_a_decision`, a decision without appeal instructions
  `no_appeal_route`.
- A draft has a letter language, `fi` or `sv`, stored in `drafts.language` (migration 0008,
  plaintext like `users.locale`). `create_draft` takes it as `language`; without it, the user's
  locale when the spec has a template in it, else the spec's first language. A language the spec
  has no template in is `not_offered`.
- `update_draft_fields` accepts only the spec's fields: a name the spec doesn't have is
  `unknown_field`, located at `fields` alone since the name is the client's; a slot is
  `slot_field`; a text over the field's `max_length` is `too_long`; a choice outside its codes
  `unknown_code` (an empty text clears a choice as any other field); the merged fields over
  20,000 characters `total_too_long`. An agent may set only `choice` fields
  (`agent_choice_only`). Every problem is reported at once, each with its location and type. A
  draft whose type has no spec (written before 7.10) takes no fields (`no_spec`); one whose
  stored source no longer meets its spec's conditions (started before 7.10, or its decision
  changed since) takes no edits (`draft_id`, `outdated_draft`). The lifecycle is checked first:
  from `submitted` on, an edit is 409 whatever its fields.
- Both commands render `body` from the template, the fields, the source decision's slots and
  benefit, read again on each edit (`drafts/render.py`). An edit of a `drafted` field doesn't
  drop citations yet: nothing stores a drafted field's claims before the drafter, so that rule
  moves to task 7.14 (owner, 2026-11-04).

**2026-11-05 — the drafter's commands and the drafted-field edit rule (owner-approved, task 7.14;
ADR-0025 amendment 2026-11-05).**
- `generate_draft_text` (user; agent `direct`) refuses a type without a spec (`draft_id`,
  `no_spec`), a type without a `drafted` field (`draft_id`, `nothing_to_draft`: the data
  request) and a source that breaks the spec's conditions with `source_problem`'s own location
  and type (`source_object`: `missing`, `not_in_force`, ...); a draft from `submitted` on is 409.
  An agent's call is refused (`draft_id`, `user_text`) while a drafted field holds the user's
  own text, since the outcome replaces every drafted field (review); the user's own call isn't.
  It sets the text `preparing` and queues the drafter; a ready draft returns to `drafting`. While
  a run is `preparing` it returns the draft unchanged, queueing the job again (and restarting the
  request time) once the run is older than 10 minutes.
- `record_draft_text` (system `drafter` only) records once, from `preparing` (409 otherwise). A
  ready outcome names only the spec's drafted fields (`fields`, `not_drafted`), each required one
  (`fields.<name>`, `missing`), with no stored citation (`fields`, `citations_stored`); a cited
  section the corpus doesn't hold is `fields.<name>`, `unknown_section`. Claims past a field's
  limit are left out and counted; a required field left without a claim, or a draft submitted or
  discarded meanwhile, is stored as `failed` (`field_removed`, `draft_closed`) instead of a
  refusal, so the job's outcome always lands.
- `update_draft_fields`: a drafted field whose text changes drops its claims and deletes their
  citations (the user's text from then on); the same text sent again changes nothing. While the
  drafter writes, an edit of a drafted field is 422 `fields.<name>`, `text_preparing`; the other
  fields stay open.
