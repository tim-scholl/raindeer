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
| `onboarding-catalog.json` | `GET /v1/catalog` → `onboarding` | `OnboardingCatalog` (equal to `docs/catalog/onboarding.yaml` as served; task 8.6) |
| `chat-answer.sse` | `POST /v1/chat`: an answer with tool calls | `ChatStreamEvent` per `data:` line |
| `chat-referral.sse` | `POST /v1/chat`: an out-of-scope question | `ChatStreamEvent` per `data:` line |
| `chat-error.sse` | `POST /v1/chat`: a turn that fails | `ChatStreamEvent` per `data:` line |

The `.sse` files are the stream byte for byte (the test re-encodes them), in the Vercel AI SDK's UI
message stream framing; the parts and their order are described in `backend/src/raindeer/api/chat.py`
and ADR-0023. The draft spec's codes (`kela`, `kela_eservice`, …) are placeholders until the specs
of task 7.9 are signed off.

Claims show values only as resolved slots (`"type": "slot"`): the frontend formats `value` for the
locale and shows `provenance` as the badge. Text runs never contain digits.
