# ADR-0033: The What if assistant — free-text scenarios, engine results in chat, and AI estimates

- Status: Accepted (owner, 2026-11-14)
- Date: 2026-11-14
- Amends: ADR-0006 and AGENTS.md rule 1 (one scoped exception), ADR-0004 (a tenth
  alias), ADR-0023 (a second chat agent, the thread's agent, the hand-over to the form), ADR-0024
  (a fourth claim kind, new slots, a second judge prompt), ADR-0029 (free-form changes)

## Context

What if runs four scenario types from catalog forms (ADR-0029). The owner wants it open to any
described change (2026-11-14): the person writes what would change, and an agent answers from
the case file, the corpus and the engines with its best estimate of the effect, its reasoning and
its sources, a second agent's check, and a notice that it is AI output and no legal advice. The
four types and their deterministic results stay.

What stands in the way, and what the code has (read 2026-11-14):
- ADR-0006 and AGENTS.md rule 1: a model-written amount is never stored or shown. ADR-0024: a
  model's text runs hold no digit, every claim cites its kind of source, and "a value no stored
  object or engine holds, such as a difference or an estimate, can't be said until an engine
  computes it".
- ADR-0023 (2026-11-09): no agent proposes a value the model wrote.
- The concept: "every capability has a non-chat entry point"; "questions are open; actions are
  bounded".
- `engines.scenarios.run` takes a catalog spec; its `_apply` sets eight fact keys (earned income,
  the others' income, rent, utilities, municipality, adults, children, the main situation).
- A chat thread stores its context object, not which agent answers it; a recorded request is
  matched by the hash of its body (ADR-0013), so a change to the chat agent's tools, prompt or
  output schema would invalidate every chat, eval and demo cassette.
- The corpus holds seven acts, without the Unemployment Security Act 1290/2002 (a reference
  snapshot only). What the engines leave out is listed as assumption codes (ADR-0028): children's
  ages, a subtenant, assets, months beyond the six shown.

## Decision

**A second chat agent with its own alias and tools (owner, 2026-11-14).** `raindeer.agents.
what_if` answers on the existing stream (`POST /v1/chat`, ADR-0023) with its own prompts
(`what_if_route` on the small alias, `what_if_answer` on the new alias), its own tool list and its
own structured output types. The chat agent, the explainer, the drafter and the `verify_claim`
judge keep their prompts, tools and schemas byte for byte, so every recorded request still
replays. The new alias is `raindeer-scenario` (role `scenario`): Qwen 3.8 27B on the development
and local mappings, Claude Sonnet 5.5 on the showcase mapping, so the assistant's model can change
without moving `raindeer-explain`.

**A thread keeps its agent.** `chat_messages.agent` (`chat`, the default, or `what_if`; migration
0012). `POST /v1/chat` takes `agent`; a thread's first message fixes it as it fixes the context,
and another value on a later message is 422 `agent_mismatch`. A What if thread has no context
object in this phase. `GET /v1/chat/threads` filters by `agent`.

**Three origins for a number in an answer, in this order.**
1. *Calculated.* The agent turns the described change into engine inputs and calls a tool:
   `preview_scenario` (a catalog type and its inputs, `engines.scenarios.run` as it is) or
   `simulate_changes` (a list of changes to the eight fact keys the engine applies, through a new
   pure entry point `run_changes`; the same six months, the same baseline, the same traces). The
   model writes inputs, which is extraction; the engine computes every amount.
2. *AI estimate.* Where no engine covers the amount, the model may compute it and return it as a
   structured estimate, never as digits in a sentence. This is the exception to ADR-0006 and
   rule 1, and it holds only here.
3. *No number.* Where nothing in the corpus, the parameters or the case file supports an amount,
   the answer gives a direction or a referral.

**What an estimate is.** An amount of money (EUR, or EUR a month); never a date, a deadline or a
verdict on eligibility. It carries: what it is an estimate of (text without digits); its inputs,
each a value with one source (a case-file value, a parameter with its source, a number quoted from
a section the run retrieved, a number the person wrote in the thread, or a value of a simulation
in the same answer); its working as steps over those inputs (add, subtract, multiply, divide,
minimum, maximum, round), each with its result; and its assumptions.

**Checks in code, before any judge.**
- Each input's value is found in its source: equal to the stored value, the parameter or the
  simulation's value, or present as a number in the cited passage or in the person's own message.
- The steps recompute to the stated results and the stated amount, to the cent.
- An estimate of an amount the engines compute (a benefit of the three, in one of the six months)
  is refused: the agent must simulate.
- The text-run rule stands: no digit in any sentence. A sentence names a value by a slot:
  `estimate.value`, a simulation's values (`simulation.total_difference`,
  `simulation.m1.housing_allowance.scenario`, …) or `parameter.value`.

**The second agent.** A new prompt `verify_estimate` on `raindeer-verify` gets the estimate's
subject, its inputs with their sources and the passages, and the person's question, not the
writer's results. It answers whether the sources support computing it this way, and its own
amount. It runs three times; the estimate is kept when at least two runs support it with an
amount within 1 EUR of the writer's. A dropped estimate takes its sentences with it and counts
among the statements left out. Sentences are claims as before: a new kind `calculation` cites a
simulation or an estimate of the same answer and is judged by `verify_claim` against that result.

**How it is shown and stored.** The answer's content holds its simulations (the result with its
traces, and for a catalog type the inputs) and its estimates, encrypted in the chat message, and
nowhere else: an estimate never becomes a fact, a benefit, a deadline or a scenario, and no engine
reads one. A value from an estimate has the provenance `ai_estimate`, shown as its own chip with
the working and the sources behind it, and every answer with an estimate carries a fixed notice
from the i18n files: AI output, an estimate, not legal advice. The export bundle's schema goes to
8.

**The hand-over to the form.** A catalog-type simulation links to its What if form with the
inputs filled in and marked as taken from the question; the person checks them and saves there
(`save_scenario`, user only, as before). No agent gets `save_scenario` or `confirm_life_event`,
and a free-form simulation can't be saved in this phase. So saving and confirming keep their
non-chat entry point, and ADR-0023's rule holds: the person, not the agent, submits the values.

**Limits.** Ten steps for the tool loop; at most six claims, two simulations and three estimates
per answer. The scope check refers anything that isn't a change to the person's own situation and
its effect on their benefits or income to the referral catalog, as chat does.

## Consequences

Any change the eight fact keys can express gets engine amounts with traces, in any combination,
without a new form. Beyond that, a number can appear that no engine produced: it is labelled,
shows its working, is recomputed by code and by a second model, and can't leak into the case
file, but it can still be wrong in the choice of rule, and both models can share that mistake
(on the showcase mapping they are of one family, ADR-0022 amendment 2026-11-14). The assistant's
quality rests on the model: the development mapping's Qwen is expected to route to the engines
well and to estimate poorly, which the phase's eval records as a baseline without a gate (owner,
2026-11-14; gated since 2026-11-16, "Amendments"). The corpus limits what an estimate can cite;
without 1290/2002 it covers mostly what the engines assume away. Three judge runs per estimate
and a ten-step loop cost more per turn than chat. A What if thread is chat-only for free-form
results until they can be saved.

## Alternatives considered

- The model computes freely in prose, with a number filter: no working to check, and a number
  written in words passes (ADR-0024's alternative, rejected there for the same reason).
- A calculator tool only, the model never stating an amount: the tightest, but the owner chose to
  let the model compute where no code covers it (2026-11-14); the code check on the working keeps
  most of the guarantee.
- New tools on the existing chat agent: every chat, eval and demo cassette would be recorded
  again (as in task 7.14), and the chat's tool list would grow for every question.
- Inferring the agent from a missing context object: a plain chat without an object would become
  a What if thread.
- More catalog types instead of free text: each needs a spec, texts and tests, and combinations
  still wouldn't be covered.
- Storing a free-form result as a scenario: `scenarios` is typed by the catalog, and confirming
  one would write facts from model-extracted values without a form to check them in.

## Amendments

**2026-11-16 — Quality gates on the What if eval; the alias stays (owner, task 11.10b).**

- The eval is no longer a baseline without a gate (D12; "Consequences" above). Beside the four
  invariants, `evals/what_if/suite.yaml` gates: engine cases whose answer holds the expected
  simulation, at least 0.9; every out-of-scope question given its referral; at most one in-scope
  question referred; no failed turn; and the owner's rating of the sampled answers, at least 0.95
  with `partly` counted as not supported, as in the agents' eval. The rating is read from the
  rating sheet, not measured by a run: unrated or changed, it fails nothing. A gate a run had
  nothing to measure on fails it. The thresholds aren't changed afterwards to fit results.
- The recording they were set on (`eval-what-if-2026-11-16`: `what_if_answer` v3, `what_if_route`
  v2) passes four of the five: engine cases 17 of 18, referrals 6 of 6, no in-scope question
  referred, 66 of 67 rated claims supported (0.985). "No failed turn" fails on est-04, cut off in
  reasoning at medium (ADR-0022 amendment 2026-11-16). Accepted by the owner rather than set to
  one: `just eval what_if` exits 1 until the "agent quality" task records again; until then a
  replay's signal is that it reproduces the recorded outcomes.
- Estimates keep no gate: two of the six estimate cases showed one, as expected of the
  development mapping's Qwen.
- `raindeer-scenario` stays on Qwen 3.8 27B with medium reasoning on the development mapping.
  The rating is of this model's answers; another model means every What if recording and the
  rating again. The mapping's other chat model, GPT-OSS 120B, judges the estimates
  (`raindeer-verify`), so writer and judge would be one model; that isn't measured. A run on the
  showcase mapping waits for its smoke run (phase 9).
