# ADR-0023: Agent runtime, tools and the chat API

- Status: Accepted
- Date: 2026-10-31 (accepted 2026-11-02)
- Amends: ADR-0013 (Pydantic AI in phase 7), ADR-0017 and ADR-0022 (messages built from public
  and redacted parts)

## Context

Phase 7 adds four agents: the explainer, the verifier, the chat agent and the drafter
(implementation plan, phase 7). The plan names Pydantic AI for them and ADR-0013 says it comes in
phase 7 on the client's transport. Phase 7 runs alongside phase 8, so its first task fixes the
API contract the frontend builds against (re-plan 2026-10-28).

What the code has (read in phase 7 planning, 2026-10-31):
- `LlmClient.chat` takes `system`, `user` and `assistant` messages with text and images, and
  tools as `ToolSpec`; it returns text or tool calls. It can't send an assistant message that
  carries tool calls, or a tool result, so a multi-step tool loop can't be written on it. It
  doesn't stream.
- The egress guard sends an external alias only `RedactedText` or `PublicText` (ADR-0017,
  ADR-0022), and every alias is external on both hosted mappings. A message mixing corpus text
  (public) with a user's values (to be redacted) is a plain `str`; redacting all of it replaces
  statute names with `[NAME]` (ADR-0022 amendment 2026-10-30).
- `chat_messages` exists (thread, context object, role, encrypted content and tool calls), with
  no command writing it. Citations have an owner reference and a section version.

AGENTS.md rule 7 requires every factual claim shown to pass the verifier. A chat answer can
therefore only be shown once it is complete and checked: streaming its tokens to the user would
show unverified text.

## Decision

**Own tool loop, no Pydantic AI (owner, 2026-10-31).** `raindeer.agents` runs a small loop over
`LlmClient`: send the messages and the tools, run the tool calls the model made, append their
results, repeat until the model answers without tool calls or a step limit is reached (6 for
chat; the explainer and drafter run fixed steps, below). The client gains:
- an assistant message with tool calls and a `tool` message with the call id and the result;
- nothing else: no streaming, since nothing streams model tokens to the user.

Tool arguments are validated with the tool's Pydantic model; an invalid call goes back to the
model once as a tool error, then the turn fails. Replay, tracing (one parent observation per
agent run, ADR-0014) and the egress guard stay where they are. ADR-0013's sentence on Pydantic AI
is superseded.

**Outbound messages built from parts.** `raindeer.security` gains `OutboundText`, made only by a
function that joins `PublicText` and `RedactedText` parts (and fixed separators from the prompt
file, which are public). The guard accepts it like the other two. Agents build a message from
parts: prompt text and corpus passages as public, every case-file value, tool result and user
message through `redact`. Statute names therefore reach the model as written, and nothing the
user wrote or the case file holds leaves unredacted. A test holds the constructor's callers to
`raindeer.agents`.

**Tools.** One registry in `raindeer.agents.tools`, each tool a typed function with a Pydantic
argument model, a description and a result model:
- read tools over the view queries (`queries/`) and the corpus tools (`corpus/tools.py`):
  the object in view, the user's decisions, deadlines, facts and drafts, `get_section`,
  `search_corpus`, `expand`. Read tools open their own short read transaction; no transaction
  is held across a model call;
- command tools: a command from the registry, dispatched with `Actor(agent, <agent name>)` in the
  user's request, under its declared `agent_mode` (ADR-0008): `propose` records a proposal,
  `direct` runs, `forbidden` is never offered. Each call gets an idempotency key derived from the
  chat turn's id and the call's position, so a replayed turn doesn't act twice.
The tools offered to each agent are listed with the agent; the catalog (`GET /v1/catalog`) lists
the command tools, so forms and chat stay on the same commands.

**Chat persistence through commands.** `post_chat_message` (user only) stores the user's
question and its context object; `record_chat_answer` (agent, `direct`) stores the verified
answer with its tool calls and claims, and its citations (ADR-0024). A turn that fails stores the
answer with status `failed` and no text. Threads are per user; a thread keeps its context object.
The last 10 messages of a thread go to the model, redacted.

**API contract** (task 7.1 commits it to `backend/openapi.json` and merges it to `main` before the
agents exist; the routes answer 501 until their task lands):
- `POST /v1/chat` with `{thread_id?, context?: ObjectRef, message, locale}`, answered as
  `text/event-stream`. Events, in order: the user message's id; zero or more `status` events
  (`thinking`, `searching`, `checking`), each tool call with its name and the object references
  it returned (the frontend renders object cards from those), one `answer` event with the
  verified answer as structured claims (ADR-0024: text runs, value slots, citation ids), and
  `done` (or `error` with a fixed code). The event names and framing follow the Vercel AI SDK's
  UI message stream where it fits (custom data parts for `status` and `answer`), so assistant-ui
  can consume it; task 7.1 checks the protocol against the AI SDK version phase 8 pins and
  agrees it with the co-developer. Not verified yet: that assistant-ui renders custom data parts
  as typed components without a custom runtime.
- `GET /v1/chat/threads?context_type=&context_id=` and `GET /v1/chat/threads/{id}`.
- `GET /v1/decisions/{id}/explanation` and the command `request_explanation` (ADR-0024).
- `POST /v1/commands/generate_draft_text`, `GET /v1/drafts/{id}`,
  `GET /v1/drafts/{id}/export?format=docx|pdf`, and the draft specs in `GET /v1/catalog`
  (ADR-0025).
- Example responses and one recorded SSE transcript per event sequence under
  `docs/api/examples/`, for the frontend's mocks.

**Out of scope, honestly.** Before any tool call, the chat agent classifies the question on
`raindeer-small` against the catalog: in scope, or out of scope with a referral from
`docs/catalog/referrals.yaml` (codes, organisations and when to refer; texts in the i18n files as
for findings, ADR-0011). An out-of-scope answer is the referral alone, with no model-written
claims.

## Consequences

No new dependency, and the loop is small enough to read in one sitting; we own tool schemas,
argument validation and the stream encoder that Pydantic AI would have given us. The type-based
egress guard keeps covering agents without a second mechanism in the transport. Chat answers
arrive whole after verification, typically 10–30 s on the development mapping (an estimate from
the phase 5 smoke latencies, not measured); the status events show progress meanwhile. The
contract merges before its implementation, so later tasks may only add to it; a change after the
merge is agreed with the co-developer. Redacting every tool result costs a spaCy pass per call
(about a second on first load, then fast; ADR-0017).

## Alternatives considered

- Pydantic AI behind a custom `Model` over `LlmClient`: its loop and AI SDK adapter, but coupled
  to its model internals, and its streaming would be unused under rule 7.
- Pydantic AI with its own OpenAI provider on the shared transport: closest to the plan, but the
  egress guard would have to move into the transport and lose the text types.
- Streaming the answer and verifying afterwards: shows unverified claims (rule 7).
- Redacting whole messages: mangles statute names and company forms in the passages.
- MCP for the tools: nothing outside the backend calls them yet (ADR-0021 left it for later).

## Amendments

**2026-11-02 — The chat stream's framing and the contract as merged (task 7.1; to be confirmed by
the phase 8 developer).** Checked against the AI SDK's stream protocol and data-part
docs (ai-sdk.dev, read 2026-11-02; the pages name no version). Phase 8 pins no AI SDK version yet
(no `ai` or assistant-ui in `frontend/package.json`, no phase 8 branch), so the check is against
the current UI message stream, protocol `v1`:
- Framing: header `x-vercel-ai-ui-message-stream: v1`, one JSON part per `data:` line, then
  `data: [DONE]`. Field names on the wire follow the SDK (`messageId`, `errorText`); our own data
  payloads are snake_case like the rest of the API.
- Parts, in order: `start` (the assistant message's id); `data-user-message`, transient (the
  stored question's id and thread id); `data-status`, transient, always id `status` so the client
  replaces it (`thinking`, `searching`, `checking`); `data-tool` per tool call, id the call's id,
  with the tool's name and the case-file objects it returned (no arguments, since the model's
  arguments can echo case-file values); `data-answer`, id `answer` (`ChatAnswer`: `answer` or
  `referral`, claims, removed count, referral code, objects); `finish`. Or `error` with a fixed
  code (`agent_failed`, `model_unavailable`, `budget_exceeded`), which ends the turn. No
  `text-*` parts: nothing streams model tokens.
- A refusal before the turn starts is an HTTP status, not a stream: 401, 404 (thread or context
  object), 409 (idempotency), 422 (body), and 501 until task 7.13. So `POST /v1/chat` returns its
  own streaming response; FastAPI's native SSE routes start the stream before the endpoint runs
  and can't refuse that way. The schema shows `ChatStreamEvent` (one part) under
  `text/event-stream`.
- The request body is `{thread_id?, context?, message, locale}` with an `Idempotency-Key` header,
  as for commands; the SDK's default transport sends `{messages}`, so the frontend shapes the
  request itself (the transport's request hook). `post_chat_message` has no
  `/v1/commands` route: it runs only as the start of a chat turn.
- A repeated `Idempotency-Key` with the same body doesn't run the turn again: a finished turn
  replays from the stored messages as `start`, `data-user-message`, `data-answer`, `finish` (no
  status or tool parts), a failed one as `start`, `data-user-message`, `error`; a turn still
  running answers 409. The same key with another body is 409 `idempotency_conflict`, as for
  commands. So a client retries a cut-off stream with the same key.
- `data-tool` ids are assigned by the server from the call's position in the turn (`call-1`,
  `call-2`, …, the position the command tools' idempotency keys use), never the provider's call
  id. `GET /v1/chat/threads` filters by `context_type` and `context_id` together, over the same
  object types a chat context may have.
- The thread id reaches the client only in the transient `data-user-message`, so the client reads
  it in `useChat`'s `onData` to send the next question to the same thread.
- Not verified: how assistant-ui renders `data-*` parts as typed components, and whether
  `transient` parts reach it outside `useChat`'s `onData`. Phase 8 starts from the merge that carries
  this contract (M1, owner 2026-11-02); its developer confirms the framing against the version
  they pin as a first step, and a change is amended here before task 7.13 replaces the 501.

Other choices in the merged contract: `GET /v1/decisions/{id}/explanation` takes a required
`locale` query parameter, the same locale as `request_explanation` and the chat request, so a
user without a locale preference can be served. A claim's citations are shown inline
(`LegalCitationView` with the stored citation's id, statute, section key, label and `as_of`;
an object reference; or a catalog entry), so a popover needs no second request. Each claim cites
one kind of source, its own (`legal` cites section versions only, `case` objects, `catalog`
entries). A text run with any Unicode digit is refused by its type, `TextRun` (`domain/claims.py`).
`GET /v1/drafts/{id}` is built in task 7.1 already (no task had it): the fields as stored,
untyped until the specs (7.9), without claims until the drafter (7.14). Routes and commands
whose task hasn't landed answer `501 not_implemented` (`NotImplementedYetError`, mapped once
with the other command errors).

**2026-11-03 — The stream's framing confirmed by phase 8 (task 8.3; Parke).** Against the
versions phase 8 pins: `ai` 7.0.154, `@ai-sdk/react` 4.0.158, `@assistant-ui/react` 0.15.31 and
`@assistant-ui/react-ai-sdk` 1.4.20 (ADR-0026 amendment 2026-11-03). The three example streams
(`docs/api/examples/chat-*.sse`) replay unchanged (`frontend/src/lib/chat/transport.test.tsx`);
nothing in the 2026-11-02 framing changes, so task 7.13 can build on it as written:
- `useChat` with `DefaultChatTransport` and its `prepareSendMessagesRequest` hook sends
  `{thread_id?, context?, message, locale}` and the `Idempotency-Key` header
  (`frontend/src/lib/chat/transport.ts`). The thread goes as `sendMessage(…, { body: { thread_id } })`.
- Transient parts (`data-user-message`, `data-status`) reach only `onData`, never the message's
  parts, so assistant-ui never sees them: the status line and the thread id are read in `onData`
  (answers the "not verified" item above). `data-tool` and `data-answer` stay on the assistant
  message in order, under the `start` part's `messageId`.
- assistant-ui renders them as typed components without a custom runtime: `useAISDKRuntime` over
  `useChat`, and `MessagePrimitive.Parts components={{ data: { by_name: { tool, answer } } }}`
  (the converter turns `data-tool` into a data part named `tool`).
- `error` ends the turn with `useChat`'s `status` `error` and `error.message` the code
  (`model_unavailable`).
- The SDK's transport doesn't check the `x-vercel-ai-ui-message-stream` header; the API still
  sends it.
- Retries: the transport keeps the key and the request as first sent per question, so
  `regenerate` (which passes no body of its own) resends the same body, thread included, under
  the same key: the case the 2026-11-02 amendment replays from the stored messages. One
  transport per chat, so the keys survive re-renders.
- Open for Tim (7.13): a failed turn replays as `error` under its key, so "try again" after
  `model_unavailable` would show the same error again. Either the UI sends a failed question
  again under a new key (8.13 would do this unless 7.13 decides otherwise), or a failed turn's key
  runs the turn again.

**2026-11-03 — The runtime as built (task 7.6; owner approved the four choices in the plan).**
- **Handles for ids.** Tool results reach the model redacted, and `redact_identifiers` takes
  some UUIDs for phone numbers: 4,323 of 200,000 generated ids came back with a `[PHONE]` part
  (measured in 7.6, e.g. `01a1a135-0443-7348-…`). The model therefore sees `ref-1`, `ref-2`, …
  per run (`agents/handles.py`), for case-file objects and section versions alike; its arguments
  are mapped back before validation; an unknown handle, or an id written out, is an invalid
  call. So it can name only what a tool returned in that run, which the citation check
  (ADR-0024) builds on. A free-text argument that is exactly a handle is mapped too (accepted).
- **The model's own output goes back redacted.** In a tool loop the assistant's text and
  tool-call arguments are sent again; the guard now checks the arguments too, and the runtime
  redacts both like any text. No exception for model output: a type that let it pass would have
  to know whether a local alias (which sees unredacted text) wrote it. Empty text carries nothing
  and passes the guard. A tool name the model made up goes on as `unknown_tool`, in its turn and
  in the run's records, since the guard doesn't check names.
- **The loop's edges.** Calls made on the last allowed step aren't run: their results could
  never reach the model, and a direct command would change the case file for a failed turn. A
  call's position counts in the turn: a second run under the same turn id starts at
  `first_position`, so idempotency keys and `call-N` ids don't collide.
- **One parent observation per run** is `ModelTracer.run`: a context variable makes every call
  inside it nest under the run's span, tool calls' embed and rerank included, without a parent
  argument on the client.
- **`search_corpus` keeps one read transaction across its embed and rerank calls** (corpus
  tables only, about a second). The rule above holds for the agent's model calls, which a test
  checks; splitting the corpus search's stages is parked (STATUS, Later).
- Corpus results go to the model as `Passage` JSON made public by `corpus.tools.public_result`
  (the corpus is already a `PublicText` source); case-file results as redacted JSON. A command
  tool's refusal (not found, invalid transition or input, not implemented) goes back as a tool
  error with its code; any other error fails the run. The corrective tool error lists error
  types and places, not values or messages (a message can quote the value). Tool descriptions for
  commands live in `agents/tools.py`; a test requires one for every command agents may call.

**2026-11-05 — The chat as built (task 7.13; owner approved the plan's eight choices).**
- **Two steps write an answer.** The tool loop (`chat_answer` v1 on the explain alias, step
  limit 6) ends when the model answers in prose. One structured call over the same conversation
  (`AgentResult.conversation`), the prose and the prompt's user text then writes it as at most
  six claims (`ModelChatAnswer`), which the verifier judges. The plan proposed a third prompt for
  that instruction; it is `chat_answer`'s user template instead, so the task's two prompts hold.
- **The scope check** (`chat_route` v1 on the small alias) reads the kind of object in view, the
  thread's earlier questions (not its answers) and the question. The referral catalog's `when`
  and `not_when` are in the prompt word for word (a test holds them to
  `docs/catalog/referrals.yaml`): committed prompt text, so no new source of public text, and a
  changed catalog is a new prompt version. A code outside the catalog fails validation, so the
  turn fails rather than guesses.
- **`record_chat_answer` is a system command** (actor `chat`), not an agent's `direct` one: the
  turn's code records the outcome, and an agent-allowed command would be offered to the model as a
  tool. Chat offers `create_draft`, `discard_draft`, `dismiss_deadline`, `track_deadline` and
  `update_draft_fields`; `generate_draft_text` joins with the drafter (7.14). Not
  `add_obligation` or `answer_onboarding`: their proposals would store a date or an amount the
  model wrote (AGENTS rule 1), which the owner decides on (task 7.6's review item). It offers no
  catalog entries: a referral is the answer's `referral`, not a
  claim, so a `catalog` claim in a chat answer is refused.
- **One turn, one correlation id.** `post_chat_message`'s event carries it; `record_chat_answer`
  refuses an answer under another one (`another_turn`). A replay finds the turn's answer by the
  question's thread and that id; the assistant message keeps the id the `start` part announced.
- **The turn runs on its own.** The question is stored before the stream starts (refusals are
  statuses: 404 thread or context, 409 key, 422 body or `context_mismatch` when a `thread_id`
  comes with another context than the thread's). The turn then runs in an in-process task and
  the response reads its parts, so a client that goes away doesn't cancel it. The same key while
  it runs is 409 `turn_running`; a turn whose process died has no outcome, and after five minutes
  (`TURN_TIMEOUT`) its key replays as `agent_failed`, with nothing stored. A failed turn's key
  replays its `error`; "try again" sends the question under a new key, as task 8.13 does.
- **What is stored.** An assistant message holds typed, encrypted content: the shown claims with
  their values as judged, the removed count, the objects the loop's tools returned once each
  (a proposal as its finding) and the day the sections were served on; or the referral code; or
  the failure's code. Its tool calls are name, position, returned objects and refusal code,
  encrypted, never arguments. Tool results aren't stored as `tool` messages: a later turn calls
  the tools again. The export bundle's schema is version 5.
- **What the model reads.** The object in view first: a decision, a deadline's or a draft's
  source decision through `get_decision`, a document through `get_document`, a draft through
  `get_draft`, an obligation, fact or benefit through its list tool; a finding or scenario has no
  read tool yet. Law is read as of that decision's period start or decision date (ADR-0024),
  otherwise today. Then the thread's last ten messages, redacted: an earlier answer as its claims
  with their values, a referral by its code, a failed turn's answer left out.
- **Errors** map to the stream's codes: an unavailable model to `model_unavailable`, a spent
  budget (`ModelRequestError` with reason `budget_exceeded`) to `budget_exceeded`, anything else
  to `agent_failed`. The API builds its model client at startup, as the worker does, so it needs
  the gateway settings; demo mode replays from its cassettes (ADR-0027).
- `GET /v1/chat/threads` lists the most recently active first (the client may still sort), and
  `context_type` without `context_id`, or the reverse, is 422.

**2026-11-09 — No agent proposes a value the model wrote (owner, task 7.6's review item).**
`add_obligation` and `answer_onboarding` stay out of every agent's tool list. Accepting a
proposal runs the proposed command as the user with the stored input unchanged (`accept_finding`
takes only the finding), so the user can accept the model's date or amount or dismiss it, never
correct it; the card shows it before, and the case file stores it after (AGENTS rule 1). Two ways
in, when there is a use case, each with its own amendment: the agent names a stored value as a
slot the system fills (as claims do), or it proposes without the value and the user enters or
confirms it in the card, the provenance saying "suggested by the assistant, completed by you"
(which changes `accept_finding`'s input).

**2026-11-10 — The answer's object cards are what it cites (owner, task A.6).** The `answer`
event's `objects` were every object the loop's tools returned, so one `list_facts` call put the
whole case file under an answer as cards, each reading only its type (the owner, trying the chat
before the alignment's pull request). Now `objects` holds the objects the kept claims cite, then
the findings the tools returned (an agent's proposal, accepted from its card), once each in that
order, without the object in view. Each `tool` event still carries every reference its tool
returned. The stream keeps sending references only; the frontend names each card from the view
its page reads (a fact's label, a deadline's kind, a decision's title), the type where no view
gives a name. Answers stored before keep their objects as stored. Nothing sent to a model changes.

**2026-11-14 — A second chat agent, and a thread's agent (owner, ADR-0033).** The What if
assistant answers on this stream with its own prompts, tools and output types; `chat_messages`
gains `agent`, which a thread's first message fixes, and `POST /v1/chat` takes it. The chat
agent's requests don't change. The assistant gets no command tool: a catalog-type result opens
the What if form prefilled and the person saves there, so the 2026-11-09 rule holds. The
2026-11-05 amendment's "schema is version 5" is out of date: the export bundle is at 7 and goes
to 8 with ADR-0033.
