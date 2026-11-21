# ADR-0022: Hosted model providers, public text and the budget

- Status: Accepted
- Date: 2026-10-29 (accepted 2026-10-29)
- Amends: ADR-0012 (providers per alias, the data policy for this project), ADR-0013 (who calls
  live models, the mappings), ADR-0017 (public text, intake's external path, the default
  external aliases), ADR-0021 (a hosted embedder and reranker, the query redacted)

## Context

The re-plan (owner, 2026-10-28) makes rAIndeer a university project of three developers with
artificial data only and about 100 € for hosted models, covering development, testing and the
final showcase. The aliases ran on the owner's Unraid server (ADR-0012 amendment 2026-10-02),
which the other developers can't reach. Moving them to hosted providers lets every developer
make live calls and record cassettes.

ADR-0017 built the line between local and external aliases. Two things stop a hosted mapping as
it stands:

- The egress guard sends an external alias only `RedactedText`. Corpus text, the rendered
  `corpus_query`, prompt system texts and the smoke suite's inputs are plain strings, so all of
  them would be refused. Running `redact` over statute or prompt text would change it.
- Intake never redacted names and addresses on the external path: it redacts identifiers and
  sends plain strings. With hosted chat aliases, every classify and extract call would be
  refused (`EgressRefusedError`).

ADR-0021 noted that a hosted embedder or reranker makes queries user text, and asked for a
public-text type. Replay matches request bodies (ADR-0013), and the committed phase 2–3
cassettes were recorded with only `raindeer-ocr` external, so changing the default changes how
their requests are redacted.

## Decision

**Providers per alias.** One hosted provider per alias, chosen on price, Finnish quality and
what the alias needs. Model names and prices below come from LiteLLM v1.103.0's model table;
`docs/local-environment.md` records the providers' own prices on the day of the first live run
(task 5.16b).

| Alias | Development mapping | Showcase mapping | Needs |
| --- | --- | --- | --- |
| extract, vision, small | Cerebras `gemma-4-31b` (0.99 / 1.49 USD per million tokens) | as development, until the showcase preparation decides | JSON schema; vision |
| explain, draft | Cerebras `gemma-4-31b` | Anthropic `claude-sonnet-5` (2 / 10 USD) | Finnish, tools |
| verify | Cerebras `qwen-3.8-27b` (0.99 / 1.49 USD) | Cerebras `gemma-4-31b` | JSON schema; another family than explain and draft |
| embed | Voyage `voyage-4` (0.06 USD, 1,024 dimensions) | as development | 1,024 dimensions |
| rerank | Voyage `rerank-2.5` (0.05 USD) | as development | rerank route |
| ocr | Mistral `mistral-ocr-latest`, unchanged | unchanged | `/v1/ocr`, approved route |

Gemma 4 31B turned out not to be on Cerebras' pay-as-you-go endpoints: see the amendment of
2026-10-29 (task 5.16b) for the chat models in use.

Gemma 4 31B carries the development chat aliases because Finnish quality matters most there,
and a multilingual leaderboard ranked it high on Finnish (owner, 2026-10-29; the claim is from
before Qwen 3.8's release). Task 5.16b runs the smoke suite's Finnish explain and draft checks on
both Cerebras models side by side, for the owner to rate as in task 2.8 (superseded by the
amendment of 2026-10-29: Gemma isn't pay as you go). Voyage has native
embedding and rerank routes in LiteLLM v1.103.0. `voyage-4` gives 1,024 dimensions by default,
so `chunks.embedding` keeps its size and needs no migration; the corpus is re-embedded
(`just corpus-sync --reembed`, ADR-0021 amendment 2026-10-28). Whether the reranker is worth its
calls is task 5.13's call, from its stage figures; without it, the fused order is the answer.

**Three mappings.** `infra/litellm/config.dev.yaml` is the hosted development mapping and the
default. `config.showcase.yaml` holds the showcase models; its live smoke run comes with the
showcase preparation (phase 9), not with this task. `config.local.yaml` is the former Unraid
mapping, free, for the owner. `LITELLM_MAPPING` in `infra/compose/.env` picks one; Compose
mounts that file. It has no default: an older `.env` without it, still listing only
`raindeer-ocr` as external, would otherwise mount a hosted mapping while the app redacts as if
the aliases were local. Compose fails to start instead.

**Data policy for this project.** Only artificial data goes to the hosted providers, as the
ADR-0012 interim rule already says. `.env.example` sets `RAINDEER_SYNTHETIC_DATA_ONLY=true`, so
page images reach the vision alias; the `Settings` default stays `false`. Redaction stays: the
guard's text rule is unchanged, so names, addresses and identifiers in a document still leave
redacted. Only `raindeer-ocr` is approved for unredacted content. The full data policy, before
any real person's data, stays open (ADR-0012) and isn't needed for this project.

**Public text.** `raindeer.security.public` adds `PublicText`, made only by `public_text`, next
to `RedactedText`. The guard accepts either for an external alias that isn't approved. Text is
public where it is no one's data, and only these modules make it (a test scans `src`):
- the corpus: statute chunks to the embedder (`embed_chunks`, the fixture recording) and
  passages to the reranker (`search_corpus`);
- the prompt registry: a rendered message with no values filled in (every system text, a user
  template without placeholders);
- the smoke suite: its committed TEST inputs, so the checks test the model, not the redaction.

**Queries.** `search_corpus` redacts the rendered query, always, before the embed and rerank
calls (in a worker thread, spaCy being CPU-bound). The FTS stage stays in the database and
reads the query whole. Always rather than only for an external alias: no setting reaches the
tools, and a query rarely holds what redaction removes; task 5.13's run shows the cost, if any.

**Intake's external path.** `intake.egress.outbound` runs the user message through `redact`
when the client says the alias needs it (`LlmClient.requires_redaction`: external and not
approved), for classify and the text extraction. The prompt's own text is public. Grounding
still checks the answer against the text with identifiers redacted only, so a value the model
can't have seen, a redacted name, is reported for review rather than stored. The vision paths
send public prompt text and page images, which need synthetic mode.

**External aliases.** `DEFAULT_EXTERNAL_ALIASES` is every alias, both hosted mappings being
fully hosted. `RECORDED_EXTERNAL_ALIASES` (`raindeer-ocr` only; renamed and no longer the
recorded set since the 2026-11-03 amendment) is the set the committed phase
2–3 cassettes were recorded under: their replays, the extraction eval's replay, the integration
test and every test (`tests/conftest.py`) use it, so those cassettes stay valid without being
recorded again. Cassettes recorded from task 5.16 on (the corpus embeddings, the smoke suite)
replay identically under either set, since public text isn't redacted. One set covers all the
phase 2–3 cassettes: recording any of them again on a hosted mapping (`just record-text-path`,
the image-path recorder, `just eval extraction --record`) means recording all of them and
switching their replays to `DEFAULT_EXTERNAL_ALIASES`. Until then the extraction eval runs on a
hosted mapping with `--live`, which writes a report and no cassette.

**Hosted allowlist.** `backend/tests/llm/test_external_aliases_config.py` holds the hosted
providers allowed, each with the variable that holds its key: `anthropic/`
(`ANTHROPIC_API_KEY`), `cerebras/` (`CEREBRAS_API_KEY`), `mistral/` (`MISTRAL_API_KEY`), `voyage/`
(`VOYAGE_API_KEY`). A hosted alias on another provider, with an `api_base`, or with its key
from another variable fails the test, as does a hosted mapping with a local alias. Adding a
provider is a reviewed change of that list citing this ADR.

**Budget.** About 100 €: 40 € for development and testing, 30 € for the showcase, 30 € in
reserve. Two caps:
- The gateway's: `litellm_settings.max_budget` in USD, as LiteLLM prices calls from its model
  table, with `budget_duration: 365d`, so it caps the total for the project's life (corrected in
  5.16b, 2026-10-29, owner's choice: LiteLLM v1.103.0 with a database refuses to start on a
  `max_budget` without a `budget_duration`, and its reset takes a month count of one only, so
  days). The development mapping stops each
  developer's gateway at 15 USD (about 13 €, a third of the development share); the showcase
  mapping at 35 USD (about 30 €), for the owner's gateway only.
- The providers' own spending limits, set by the owner per account: the hard cap behind it.
The spend so far goes into the task notes after each live run.

**Open WebUI.** The workbench's virtual key covers every alias of the mounted mapping. Text typed
there goes to the hosted providers unredacted, outside the client's guard, and counts against
the same `max_budget`: artificial data only there too.

**Who runs what.** Each developer runs their own gateway (the shared gateway of ADR-0012 stays
deferred) with keys of the project's provider accounts, one key per developer where a provider
issues several, so one can be revoked alone. Any developer with keys may make live calls and
record within the caps. Tests and CI still never call a model.

**Errors.** A hosted reranker answering 4xx (a bad key, the budget cap, an input too long)
raises `ModelRequestError` and fails the search, as the embedder's does: only
`ModelUnavailableError` (connection, timeout, 408, 429, 5xx) degrades to the fused order. So a
misconfigured reranker isn't taken for a degraded one, and task 5.13's measured run can't report
unreranked figures as reranked. The cap answers 429 with the error type `budget_exceeded`
(5.16b; the body captured in 7.4): the client raises that as `ModelRequestError` (`reason`
`budget_exceeded`) without retries, while any other 429 stays unavailable (corrected in task 7.4,
2026-11-02; amendment below).

## Consequences

Every developer can make live calls, and cassettes no longer depend on the owner's machine. The
providers see synthetic documents' text with names and addresses redacted, the statutes as they
are, and the queries redacted. Extraction on the hosted path loses what redaction removes
(landlord and payer names): the extraction eval's run on the development mapping lists it. The
phase 2–3 cassettes keep replaying under the recorded set, but they no longer show the mapping
in use; they are recorded again when their prompts change. Costs show up in LiteLLM's spend
tracking and stop at the caps, which then fail calls with a 4xx. Cerebras and Voyage are US
providers; their region, retention and training terms go into the owner checklist before the
first live run.

## Alternatives considered

- Mistral for every chat alias (EU, existing key, cheaper): no Finnish rating yet, and verify
  would still need another family on another provider.
- Qwen 3.8 27B on the chat aliases: the owner's ratings carry over, but its Finnish isn't a
  headline claim; it stays on verify.
- `bge-m3` on DeepInfra for embeddings (the model of task 5.9): LiteLLM's route for it isn't
  verified, and 5.13's measured run is the first baseline anyway.
- Synthetic mode lifting the text rule: least work, but it drops the redaction the owner kept.
- Redacting corpus and prompt text: changes the text the models read, and the statute citations
  with it.
- Recording the phase 2–3 cassettes again on the hosted mapping: costs budget and churns tests
  whose prompts haven't changed.
- A shared gateway: needs a server and an exposure choice (ADR-0012), more than the project
  needs; per-developer gateways with caps do.

## Amendments

**2026-10-29 — Qwen and GPT-OSS instead of Gemma, the cap's window (owner, task 5.16b).**
- Cerebras offers Gemma 4 31B only as dedicated capacity, not pay as you go; the account's public
  endpoints are `qwen-3.8-27b` and `gpt-oss-120b` (its `/v1/models`, checked in the console by the
  owner). Every Gemma route answered 404 in the first live smoke run.
- Development mapping: Qwen 3.8 27B on extract, vision, explain, draft and small; GPT-OSS 120B
  (0.35 / 0.75 USD per million tokens) on verify, keeping it on another family than explain and
  draft. Showcase mapping: Qwen on extract, vision and small, GPT-OSS on verify, Sonnet 5
  unchanged. Every check of the smoke suite passed live on these, vision included.
- Qwen keeps its default reasoning. `reasoning_effort: low` halved the output tokens with every
  check passing, but the Finnish answers added facts the document doesn't have (an invented
  appeal authority, a fee rule); reports `evals/reports/smoke-models-2026-10-29-qwen-default.md`
  and `-qwen-low.md`. The planned side-by-side rating of Gemma and Qwen falls away.
- The gateway cap takes `budget_duration: 365d` (Budget, above): LiteLLM v1.103.0 refuses to
  start on a `max_budget` without one when it has a database, and its reset takes a month count
  of one only. The reset date (2027-10-29) stayed the same across the session's restarts.
- The cap's answer, checked with `max_budget` set below the spend: 429. The client retries it as
  unavailable, so a capped reranker falls back to the fused order quietly (Errors, above, isn't
  met) and a capped embedder stops the search. Open for the owner (STATUS, "Needs owner
  review"); task 5.13 checks that every measured query was reranked before it reports reranked
  figures.

**2026-10-30 — The extraction eval's regressions on the hosted mapping (owner, task 5.14 session).**
- Accepted: Cerebras refuses a direct-vision request of five page images (413, payload too
  large), so direct vision isn't usable on long scans; Qwen's vision transcription drops or
  garbles Finnish letters. Neither path is the default; hosted OCR + text stays the default image
  path (ADR-0015 amendment 2026-10-16). A page cap or smaller images come back as a task only if
  direct vision is wanted again.
- Accepted: `invoice_date` missing on one invoice on the text paths, flagged for review, not
  proposed wrong.
- To fix at the start of phase 7 (tasks to plan): the redaction before hosted aliases replaces
  statute names ("Lagen om allmänt bostadsbidrag") and company names ("Ravintola Kalliola Oy")
  with `[NAME]`; the corpus acts' names and company forms are to be kept. A capped gateway's 429
  is to fail as a rejected request (`ModelRequestError`, no retry), not as an outage, so a spent
  budget stops the search instead of the reranker falling back (since task 5.17 to the vector
  order) without saying why.

**2026-11-02 — A spent budget is a rejected request (task 7.4).**
- The cap's answer, captured live with `max_budget` set to 0.01 USD below the spend (2.86 USD)
  for one rerank and one embed request, then restored to 15 USD: both routes answer 429 with
  `{"error": {"message": "Budget has been exceeded! Current cost: …, Max budget: …", "type":
  "budget_exceeded", "param": null, "code": "429"}}`. Stored with hand-set figures as
  `backend/tests/llm/fixtures/budget_exceeded_response.json`.
- `LlmClient._send` matches the error type, not the message: a `budget_exceeded` answer raises
  `ModelRequestError` (`reason` `budget_exceeded`) after one request, whatever its status (LiteLLM
  also sends some budget errors as 400); a 429 with another type, none or a non-JSON body
  (LiteLLM's rate limits and cooldowns) is still retried as unavailable. A capped reranker now
  fails the search, as a capped embedder does, so the Errors paragraph is met.
- Elsewhere a spent budget isn't the caller's own failure (task 7.4b, owner): intake fails the
  document `models_unavailable` at once, without the queue's retries (a bad key stays
  `extraction_failed`); the extraction eval stops instead of reporting every case failed; corpus
  embedding stops like an outage, with its `corpus_events` row, so a live `corpus-sync` exits 3
  with the reason. Callers check `BUDGET_EXCEEDED` in `llm/errors.py`.
- `corpus-sync --fixtures --record` stopped by a rejected request prints the partial-cassette hint
  as it does for an unavailable model.

**2026-11-03 — The phase 2–3 cassettes recorded on the hosted mapping (owner, task 7.5).**
- The four corrected Kela letters changed their text and page images, so their cassettes had to
  be recorded again; under "External aliases" that means all of them. The owner chose a full
  record over the task's narrower set (text and hosted OCR for all, direct vision dropped for the
  changed letters): under every alias external, classify and extract on the vision transcripts
  are redacted too, so the old `*_ocr_vision` cassettes would miss; and direct vision works on the
  two-page letters (only the five-page register scans hit the 413).
- `just record-ocr` for the four scans (it keeps `pages.json`), then `just eval extraction
  --record` over every document and path on the development mapping, 2026-11-03: all gates pass,
  the same figures as the 2026-11-02 live run but for vision transcription + text (295/302
  critical, 10 wrong non-critical fields) and direct vision with vision transcription grounding
  (180/302 critical, was 178). Committed baseline
  `evals/reports/eval-extraction-2026-11-03.{md,json}`; the two five-page scans' direct-vision
  requests are recorded with their 413 and replay as `ModelRequestError` outcomes.
- Every replay of these cassettes uses `DEFAULT_EXTERNAL_ALIASES`: the extraction eval, the
  intake cassette tests, the intake job and integration tests; synthetic mode where the vision
  paths run (the vision alias is now external), not on the job and integration tests' hosted-OCR
  path. `RECORDED_EXTERNAL_ALIASES` is renamed `LOCAL_EXTERNAL_ALIASES`: it now only names the
  local mapping's external set, which `config.local.yaml` is checked against; `tests/conftest.py`,
  the mock-gateway tests and the retrieval eval's replay (its own cassette, not a phase 2–3 one)
  keep it, so a client built from settings in a test still sends plain text.
- The hosted mapping's answers change two replayed expectations: direct vision of the five-page
  register scans is an expected `ModelRequestError`, and the dental invoice's `invoice_date` is
  flagged for review (accepted 2026-10-30), so the one-document replay test uses another letter.

**2026-11-09 — No `max_tokens` cap on the development mapping (owner, tasks 7.13 and 7.16b).**
A reasoning loop cut off at the provider's 40,960 output tokens costs about 0.06 USD on the
development mapping, and a cap tight enough to matter would cut good answers off (the drafter
wrote about 22,700 completion tokens for a letter that verified, task 7.17). Revisited with the
showcase mapping in phase 9, where a loop at Sonnet's 10 USD per million output tokens costs about
0.40 USD. A cap goes in the gateway's model config (`infra/litellm`), not in the app's requests:
a request parameter changes every request's hash and so every cassette. That LiteLLM applies a
per-model `max_tokens` default is expected, not checked.

**2026-11-14 — The showcase pairing: Sonnet 5.5 on explain and draft, Haiku 5.5 on verify (owner).**
- Showcase mapping: `anthropic/claude-sonnet-5-5` on explain and draft (was `claude-sonnet-5`;
  the same 2 / 10 USD per million tokens) and `anthropic/claude-haiku-5-5` on verify (was
  GPT-OSS 120B; 0.10 / 0.50 USD, 0.50 / 2.50 for a prompt above 100,000 tokens). Prices are
  Anthropic's first-party ones as Claude Code's bundled Claude API reference lists them (its
  model table is marked as cached 2026-11-03): read in the session, not fetched from the
  provider's page. "The model reference" below is the same source. The other aliases, and the
  development and local mappings, are unchanged: verify stays on another family there.
- On this mapping the verifier is of the writers' family, against the plan's rule ("a different
  model family from the drafter": independence reduces shared blind spots). The owner chose it
  knowing the rule; nothing measured stands behind it. A shared blind spot would show as
  `supported` verdicts on claims labelled unsupported when task 7.16's labelled claims run on
  this mapping.
- The three Anthropic aliases drop `temperature` in the mapping (`additional_drop_params`, as
  embed drops `encoding_format`). Every prompt sets `temperature: 0`, and Anthropic's model
  reference says both models answer a non-default sampling value with a 400 (and Sonnet 5 too,
  so the mapping as it was would have met it). Dropped in the gateway, not the app: request
  bodies and cassettes stay as they are. The verifier's repeatability on this mapping therefore
  rests on agreement across runs (ADR-0024 amendment 2026-11-09), not on a temperature.
- Not verified; for the showcase smoke run (phase 9), which needs the Anthropic key and budget:
  that LiteLLM v1.103.0 routes and prices both model ids, Haiku's higher price above 100,000
  prompt tokens included (an unpriced model's spend wouldn't count towards the cap); how LiteLLM
  turns the client's JSON-schema `response_format` into an Anthropic request (the model
  reference says Sonnet 5.5 refuses a forced tool choice, and doesn't list Haiku 5.5 among the
  models that do; if LiteLLM sends one, explain and draft go back to `claude-sonnet-5`); that
  dropping `temperature` is needed and enough; and the prices on the provider's page. Both models think by default and bill it as output, which the
  2026-11-09 amendment's `max_tokens` question covers.

**2026-11-16 — Medium reasoning on `raindeer-scenario` (owner, task 11.10a).**

- On the development mapping `raindeer-scenario` sends `reasoning_effort: medium`; every other
  Qwen alias keeps the default, as the 2026-10-29 amendment decided. At the default, four of
  the What if eval's 30 turns (2026-11-15) reasoned until Qwen's 40,960-token output limit and
  never answered. At medium, two of them answered (cat-08, cat-12, about 6,000 to 9,000 completion
  tokens instead of 41,000). est-04 still runs out at medium (`eval-what-if-2026-11-16`). The
  2026-10-29 concern, facts the document doesn't have at `low`, is caught here by the What if
  answer's code checks and the judges. The setting is in the gateway, so request bodies and
  cassettes don't carry it.
- The showcase and local mappings aren't changed.

**2026-11-18 — The showcase mapping's cap, verifier and limits (owner, phase 9 planning).**
Status: Accepted (owner, 2026-11-18), with task 9.1's findings (next amendment). The owner answered these decisions in
phase 9's planning (`docs/tasks/phase-9.md`, D3, D5, D8 to D10).
- The cap: the gateway is expected to keep one spend counter for both mappings (an inference,
  checked in 9.1 before any spend). The showcase mapping's `max_budget` is the total read at
  the switch plus 35 USD, so the showcase share stands on its own. The hard cap behind it is the
  Anthropic account's prepaid balance, 20 USD with auto-reload off, monitored and topped up by
  the owner.
- `max_tokens` (the 2026-11-09 amendment's open question): 32,000 on the Sonnet 5.5 aliases and
  16,000 on Haiku 5.5, in the gateway's model config. A cut-off answer raises a cap, never
  the reverse.
- The verifier of the writers' family (2026-11-14) stays only if Haiku 5.5 meets the agents
  eval's `verifier_supported_precision` of at least 0.95 on each of three runs of 7.16's labelled
  claims (task 9.2). Otherwise `raindeer-verify` on the showcase mapping goes back to Cerebras
  GPT-OSS 120B.
- extract, vision and small stay on Qwen 3.8 27B on the showcase mapping ("as development, until
  the showcase preparation decides", Decision): the routing prompts were tuned on it, and the
  demo replays intake.

**2026-11-18 — The showcase smoke run (task 9.1).**
Checked in LiteLLM v1.103.0's code in the gateway container and through the running gateway on
the showcase mapping, then live with the smoke suite.
- One spend counter serves both mappings: the owner read 23.8376 USD on the development mapping
  and the same after the switch to `showcase`. The showcase mapping's `max_budget` is
  58.8376 USD (that reading plus 35, D3).
- Prices: the price list bundled with v1.103.0 lacks `claude-sonnet-5-5` and `claude-haiku-5-5`
  (it has `claude-sonnet-5`). At startup the gateway downloads LiteLLM's current list from
  GitHub (`LITELLM_LOCAL_MODEL_COST_MAP` unset), and that list has both: Sonnet 5.5 at 2 / 10 USD
  per million tokens, Haiku 5.5 at 0.10 / 0.50 and 0.50 / 2.50 above 100,000 prompt tokens, so
  the tier is expressed. The gateway's `/model/info` showed these for the four aliases. No
  `model_info` costs are added to the mapping: flat costs there would drop Haiku's tier, and the
  same list carries the capability flags below, which config costs wouldn't replace. The
  dependency is on that download: read from the code, not observed, a gateway started without
  it would count these models at nothing and send `response_format` as a forced tool, which
  Anthropic's model reference says Sonnet 5.5 refuses (2026-11-14 amendment). LiteLLM falls back
  to the bundled list silently. So a start on the showcase mapping is checked with `/model/info`
  showing these costs and `supports_native_structured_output` for the four aliases (9.4's
  runbook). Open for 9.4: the list comes from GitHub `main` and can change between restarts;
  `LITELLM_MODEL_COST_MAP_URL` could pin it to a fixed commit. The owner accepted the downloaded
  list in place of `model_info` costs (2026-11-18), on condition that after each live task the
  spend read is compared with the task's estimate (phase 9's R4).
- `response_format`: both models are listed with `supports_native_structured_output`, so LiteLLM
  sends the client's JSON schema as Anthropic's `output_format`, with no tool and no
  `tool_choice` (`/utils/transform_request`, which builds the request without sending it). The
  move back to `claude-sonnet-5` (2026-11-14 amendment) isn't needed, for explain, draft and
  scenario alike.
- `temperature`: both models are listed with `supports_sampling_params: false`, and LiteLLM
  itself refuses `temperature=0` on them with a 400 before any call ("Only temperature=1 is
  supported"). The drop is needed, and with it the request carries no `temperature`. Whether
  Anthropic would refuse it too wasn't reached, and no longer matters.
- `max_tokens`: without a value LiteLLM sends the model's maximum (128,000 for both). The
  mapping sets 32,000 on the Sonnet aliases and 16,000 on Haiku in `litellm_params`; the
  transformed request carries them. The app sends none.
- Smoke suite, live, `--alias explain --alias draft --alias verify --alias scenario`: 16 of 16
  checks pass, every answer valid on its first attempt
  (`evals/reports/smoke-models-2026-11-18-explain-draft-verify-scenario.md`). No cassette written.
  The run cost 0.2222 USD (the owner read 24.0598 after it): Sonnet 5.5 0.2202 for 12 requests,
  Haiku 5.5 0.0020 for 4 (read by the session from the gateway's `/global/spend/models`; the
  spend page rounds Haiku to 0.00).
  Both models are counted towards the cap.
- extract, vision and small stay on Qwen 3.8 27B (D10), not called here.
- Not checked: Anthropic's price page (the prices above are LiteLLM's list, which names
  Anthropic's pages as its source); thinking: Sonnet 5.5 is listed as always thinking and Haiku
  5.5 as thinking by default, and thinking counts as output. The smoke report holds no token
  counts, so whether 32,000 and 16,000 suffice for the agents' longest answers shows in 9.2
  and 9.4. The smoke report's `long_context` rows ("likely overflowed the context") measure
  against the suite's own 32,768 and 16,384-token setting, not these models' window.

**2026-11-18 — The verifier and the answers on the showcase mapping (task 9.2).**
Status: Accepted (owner, 2026-11-18); the hook below was the owner's choice of fix (option A).
- The verifier (D5 of phase 9): Haiku 5.5 judged 7.16's 78 labelled claims three times live
  (`just eval agents --live --only judge/`). `verifier_supported_precision` 0.968, 0.971 and
  1.000, so each run meets the 0.95 gate and `raindeer-verify` stays on Haiku 5.5; ADR-0004's
  exception of 2026-11-14 stays in force. Recall 0.732, 0.805 and 0.732, against GPT-OSS 120B's
  recorded 0.951 (one run, 7.16): Haiku calls 8 to 11 claims labelled supported "partly", so on
  this mapping more correct claims are left out. The one claim it called supported against its
  label is c-56 (labelled unsupported), in two runs of three. Repeatability (ADR-0024 amendment
  2026-11-09): the three runs give the same verdict on 66 of 78 claims (0.846), pairs agree on
  69 to 71; every disagreement but c-56's is between "partly" and a neighbour. The three runs
  cost 0.0607 USD (Haiku).
- 9.1's smoke run didn't show it: Anthropic refuses the structured-output schemas of the
  explainer's, the drafter's, the chat's and the What if assistant's answers, "output_format.schema:
  For 'anyOf', 'discriminator' is not supported". Pydantic writes `discriminator` for every
  discriminated union, and LiteLLM passes the schema on as Anthropic's `output_format`. The
  verifier's and the estimate judge's schemas have none, nor the smoke suite's.
- Behind it, after a tool loop: the chat and the What if assistant ask for their answer with the
  loop's history, which holds tool calls, and no tools; LiteLLM then adds a dummy tool, since
  Anthropic requires `tools` beside tool blocks, and Anthropic refuses the What if answer's schema
  beside it: "The compiled grammar is too large". The same schema alone, and the chat's after the
  same history, pass.
- The fix is in the gateway, not the app: `infra/litellm/hooks/` holds a LiteLLM
  `async_pre_call_deployment_hook`, registered by the showcase mapping only, that acts on requests
  to an `anthropic/` model with a JSON-schema `response_format`. It drops `discriminator` beside
  `anyOf` or `oneOf` (the branches keep their own constant `type` or `kind`, and the app validates
  the answer against the full model as before), and when such a request has tool calls in its
  history and no tools or `tool_choice` of its own, it sends `tool_choice` none. The app's
  requests are unchanged, so no cassette is affected; provider details stay in `infra/litellm`
  (ADR-0004). Compose mounts the directory at `/raindeer/hooks` and puts it on `PYTHONPATH`, so
  the gateway is recreated once (from a checkout with the mount) and restarted after an edit.
  Checked: four single requests, one per answer schema, then each after a tool-call history,
  all accepted with the hook (`tool_choice` none checked first through `/utils/transform_request`).
- With the hook, live (`evals/reports/showcase-9.2/`): the What if subset of six cases has no
  failed turn, every invariant holds, the three engine cases match and the referral is right;
  neither estimate case shows its estimate (one refused as `engine_covers`, one judged
  unsupported). Aleksi's three explanations, five chat answers, four drafts and the
  track-deadline turn have no failed turn, and the chat proposes `track_deadline`. No answer was
  cut off at the 32,000 or 16,000-token caps.
- Spend of 9.2: 2.3258 USD of its 3.00 ceiling (the owner read 24.0598 and 26.3856; by
  `/global/spend/models` Sonnet 5.5 2.1779, Haiku 5.5 0.0979, Qwen 3.8 27B 0.0476, Voyage 0.0025);
  0.86 of it the two refused What if runs and the probes.
