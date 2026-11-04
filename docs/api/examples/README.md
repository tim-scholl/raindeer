# API examples: the agents' contract

Example responses for the routes of ADR-0023, for the frontend's mocks. All data is artificial:
ids, amounts, dates and codes are made up, and texts that stand for user input start with `TEST`.
`backend/tests/queries/test_queries_agents_examples.py` validates every file here against its
response model, so an example can't drift from `backend/openapi.json`.

| File | Route | Model |
|---|---|---|
| `explanation-ready.json`, `explanation-none.json` | `GET /v1/decisions/{id}/explanation?locale=` | `ExplanationView` |
| `chat-threads.json` | `GET /v1/chat/threads` | `ChatThreadsView` |
| `chat-thread.json` | `GET /v1/chat/threads/{id}` | `ChatThreadDetail` |
| `draft.json` | `GET /v1/drafts/{id}` | `DraftDetail` (with a spec, as from task 7.10) |
| `draft-spec.json` | `GET /v1/catalog` → `draft_types[].spec` | `DraftSpecView` |
| `chat-answer.sse` | `POST /v1/chat`: an answer with tool calls | `ChatStreamEvent` per `data:` line |
| `chat-referral.sse` | `POST /v1/chat`: an out-of-scope question | `ChatStreamEvent` per `data:` line |
| `chat-error.sse` | `POST /v1/chat`: a turn that fails | `ChatStreamEvent` per `data:` line |

The `.sse` files are the stream byte for byte (the test re-encodes them), in the Vercel AI SDK's UI
message stream framing; the parts and their order are described in `backend/src/raindeer/api/chat.py`
and ADR-0023. `draft-spec.json` is the served view of `docs/catalog/drafts/reconsideration_request.yaml`
(task 7.9), and `draft.json` follows its fields; the codes may change with the owner's sign-off of
the specs.

Claims show values only as resolved slots (`"type": "slot"`): the frontend formats `value` for the
locale and shows `provenance` as the badge. Text runs never contain digits.

## Changes since M1

On `phase-7/agents`, reaching `main` with M2 (task notes in `docs/tasks/phase-7.md`):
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
