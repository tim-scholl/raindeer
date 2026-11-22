# ADR-0027: Demo clock, replayed intake and the case-file seed

- Status: Accepted (owner, 2026-10-30); amended 2026-11-02 (seed); amended 2026-11-09 (agents in the demo)
- Date: 2026-10-30

## Context

Phase 8 builds the screens without paying for model calls (re-plan 2026-10-28: about 100 € for
the whole project), and its end-to-end test runs the Aleksi story on synthetic documents. The
golden Aleksi documents are dated: the housing allowance decision arrived 2026-09-17 and its
appeal deadline is 2026-10-23 (phase 4 flow test). With the real clock that deadline is already
missed, so "deadline found → Track" can't be shown. The backend already has what's needed in
pieces: commands take a `Clock`; the LLM client has `replay` mode (ADR-0013); the phase 3 flow
test uploads every golden Aleksi document and runs intake on the recorded cassettes; CI keeps
those cassettes matching the current prompts.

## Decision

**Fixed clock.** A setting `RAINDEER_FIXED_NOW` (an aware ISO datetime) makes the API and the
worker use a clock frozen at that instant instead of `SystemClock`. It is refused at startup
unless `RAINDEER_SYNTHETIC_DATA_ONLY=true`, and the API logs a warning at startup while it is
set. The demo instant is `2026-10-05T09:00+03:00`: after every golden Aleksi document arrived
(the latest, 2026-10-03) and before his deadline. Time doesn't move while it is set; reminders
and missed deadlines are shown by changing the value and restarting.

**Replayed intake in the worker.** With `RAINDEER_LLM_REPLAY_MODE=replay`, a new setting
`RAINDEER_LLM_CASSETTES` (a directory) makes the worker answer every model call from the
cassettes in it (as `MultiCassetteTransport` does in the tests). A request with no recorded answer
fails the document as a model outage does; nothing calls a live model. Replay is still refused
without a cassette path (`ReplayTransport`). The replayed worker runs with the external aliases the
cassettes were recorded with (`raindeer-ocr` only, as in the tests): with the dev `.env`'s list the
requests are redacted differently and miss every cassette; in replay nothing leaves the machine
(task 8.2).

**Seed** (replaced 2026-11-02, see the amendment). `just seed <user>` (dev realm users only, e.g. `eero.testi`) fills that user's case file
with the Aleksi story up to the first Now view: onboarding answers, every golden Aleksi PDF
uploaded through `POST /v1/uploads`, intake run on the recorded cassettes, each document
reviewed as the golden file says. It runs in-process like the phase 3 flow test, against the dev
database, with the clock set to each document's golden receipt date; every write goes through
commands. It refuses a user whose case file isn't empty. The shared helpers move from
`tests/integration/integration_support.py` to `raindeer.dev` so the test and the seed use one
copy.

## Consequences

Screens and the end-to-end test run on realistic data at no model cost, and the story's dates
stay valid however late the demo is. A frozen clock hides time-dependent bugs, so the reminder
and missed-deadline behaviour stays covered by the phase 4 tests on a settable clock. The lost-job
sweep doesn't run on a frozen clock (its grace periods never pass); a worker that died is still
recovered by Procrastinate's stalled-job retry (task 8.2). A prompt
change that breaks the cassettes breaks the seed and the replayed worker as it already breaks CI;
re-recording costs model calls once. The fixed clock must never be set outside synthetic
development: the startup check is the guard.

## Alternatives considered

- Re-dated golden documents: re-render every PDF and scan, re-record every cassette (model
  cost), and the dates expire again.
- Golden extractions written straight into `record_extraction`: simpler, but skips parsing and
  validation, and the end-to-end upload would still need a model.
- A clock offset instead of a fixed instant: time moves during a demo, but the story's state
  drifts between runs and the end-to-end assertions depend on the hour they run.

## Amendment (2026-11-02): phase 7's seed replaces this one

Numbered ADR-0024 at planning; renumbered when phase 7's ADR-0023 to ADR-0025 reached `main`
first (PR #8). Task 7.2 merged `just seed <persona> --user <test user>` (`raindeer.evals.seed`):
it records the golden extractions through the commands without a model call, for five personas,
and the agent tests and eval use it. Two seeds of one story would drift, so `raindeer.dev` and
`just seed <user>` are removed and the helpers stay in `tests/integration/integration_support.py`
(`MultiCassetteTransport` stays in `raindeer.llm.replay`, used by the worker in replay). The demo
runs `just seed aleksi --user eero.testi` and then `just demo-up`: Aleksi is seeded on
2026-10-04, before the demo instant, and his appeal deadline is left proposed. What the
alternative above warned of now holds for the seeded documents: their parsing and validation are
checked against the golden file by the seed, but no upload runs intake; a document uploaded in
the demo still goes through the replayed worker (task 8.7's manual checks). Owner (Parke), 2026-11-02.

## Amendment (2026-11-08, accepted 2026-11-09): the agents in the demo, recorded on the demo's own story

Status: Accepted (owner, 2026-11-09; built in task A.1). The agents' requests depend on the day: replayed
on the demo instant, the explanation recorded on Aleksi's seeding day (2026-10-04) misses its
cassette (checked 2026-11-08 by moving `test_phase7_flow.py`'s clock to the demo instant). And
the Playwright story doesn't use the seed: it signs in a fresh test user, answers onboarding,
uploads and reviews one letter. So the agent cassettes of phase 7's recorders can't answer the
demo; its own must be recorded on the story's own state, on the demo instant.

**Record mode on the demo stack.** With `RAINDEER_FIXED_NOW` and
`RAINDEER_SYNTHETIC_DATA_ONLY=true`, `RAINDEER_LLM_REPLAY_MODE=record` sends each model call to
the live gateway and writes its answer to a cassette of its own process under
`evals/fixtures/llm/demo/` (the API's chat, the worker's explanations and drafter texts). Intake
still replays its cassettes: only the agents call the gateway. `just demo-record` starts the
stack that way; running `just e2e` against it once records the story. `just demo-up` then
replays the intake and the demo cassettes, so nothing leaves the machine. Record mode is refused
without the fixed clock and synthetic mode, as the fixed clock already is.

Built in task A.1: the setting `RAINDEER_LLM_AGENT_CASSETTES` (a directory) names the demo
cassettes, recorded in record mode and replayed with `RAINDEER_LLM_CASSETTES` in replay mode; it
is refused without the fixed clock, and recording with it needs `RAINDEER_LLM_CASSETTES` for
intake. The API's client records to `api.json`, the worker's agents' client to `worker.json`;
the worker keeps a second client that only replays intake. `ReplayTransport` rewrites a cassette
after every call, so a stopped process loses nothing, and a new run replaces each cassette from
its first call. `RAINDEER_LLM_REPLAY_MODE=record` without the agent directory stays as before: the
evals and the smoke suite record through a transport they pass in, and a client built from the
settings alone is refused.

**Consequences.** One live run of the story per recording (an estimate: an explanation, one
chat turn and one drafted letter with their verification, well under 1 USD on the development
mapping). The demo cassettes are tied to the story's steps, the prompts and the demo instant: a
change to any of them needs a new `just demo-record`. CI doesn't run the stack, so a prompt
change breaks the demo silently; the alignment wrap-up notes when they were recorded.

**Alternatives considered.** The story on the seeded user with cassettes from a backend
recorder on the demo clock: no new mode, but the Playwright story would drop its onboarding,
upload and review steps (8.14's coverage) or need a second story. A clock offset per agent
request: hides the dependency instead of recording it.

## Amendment (2026-11-18, accepted 2026-11-19): the demo's cassettes recorded on the showcase mapping

Status: Accepted 2026-11-19 with task 9.4 (owner's decision D2 in phase 9's planning,
`docs/tasks/phase-9.md`). The demo cassettes were recorded on the development mapping (Qwen), so a
replayed demo never showed the showcase models. From task 9.4 on, the committed cassettes under
`evals/fixtures/llm/demo/` are one recording of the Aleksi story on the showcase mapping
(ADR-0022: Sonnet 5.5 on explain, draft and scenario, Haiku 5.5 or GPT-OSS 120B on verify).
`just demo-up` replays them, free and deterministic. Recording them again uses the showcase
mapping, at about 1 to 1.5 USD a run (task 9.4's estimate). A live run on the showcase mapping
stays a rehearsed fallback, not the plan. Its cassettes aren't committed.

Outcome (task 9.4, 2026-11-19): recorded on the showcase mapping with verify on Haiku 5.5 (task
9.2 kept it), 19 calls in each cassette, none failed or cut off, in the second run of the story;
the first stopped at a check of the story that held the Qwen recording's words, now read from
the page. The story then passed twice in both Playwright projects on `just demo-up` with no
request reaching the gateway. For the showcase, `just demo` brings the replayed demo up with
its frontend from a stopped stack, `just demo-reset` empties the story user's file through
`delete_account`, and `just demo-live` is the live fallback, recording to a temporary folder so
the committed cassettes stay as they are (`docs/showcase.md`).

## Amendment (2026-11-22): the live stack leads the showcase, the replay is its standby

Status: Accepted (owner, 2026-11-22; built in task L.2, `docs/tasks/showcase-live.md`). This
reverses the 2026-11-18 amendment's "a live run on the showcase mapping stays a rehearsed
fallback, not the plan". The showcase now runs on the live stack (`just live`, task L.1): every
agent answer and every document reading is a live call on the showcase mapping, on its own
database `raindeer_live`. The replayed demo (`just demo`) runs beside it as the standby, for when
the spend should stop; its cassettes stay the recording above.

The live stack takes the demo's fixed clock (2026-10-05T09:00+03:00) and is seeded with the demo
users' files, as `just demo` is: the story's letters and the seeded files are dated around that
instant, and under the real date the story's appeal deadline would already have passed. That
stays within this ADR's rule: the fixed clock runs only with `RAINDEER_SYNTHETIC_DATA_ONLY=true`,
and the live stack is for TEST letters only, uploaded by the presenter. `just demo-reset` resets
each running stack. `just demo-live` stays, no longer named in the runbook's main path.
