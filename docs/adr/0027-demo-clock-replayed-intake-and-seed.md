# ADR-0027: Demo clock, replayed intake and the case-file seed

- Status: Accepted (owner, 2026-10-30); amended 2026-11-02 (seed)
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
