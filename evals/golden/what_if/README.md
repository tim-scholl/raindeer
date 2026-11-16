# What if golden sets

TEST: synthetic questions and estimates on the synthetic personas of `evals/personas/`; no real
person. Drafted by the agent in phase 11; the owner signs them off at the phase's end (R5 in
`docs/tasks/phase-11.md`), and they aren't changed to fit results afterwards.

- `estimates.yaml` (task 11.5): labelled AI estimates as the assistant would write them, each
  judged three times by `verify_estimate` (`just record-estimates`). The format is in the file's
  header.
- `questions.yaml` (task 11.8, D12): the What if eval's cases, asked of the assistant end to end
  (`just eval what_if`). The format follows.

## `questions.yaml`

Each case is asked in a What if thread on its persona's seeding day, the persona seeded afresh,
as task 11.6's recorded turns are (`backend/src/raindeer/evals/what_if/chat_cases.py`). Four
kinds, about 30 cases (D12):

| Kind | Ids | Count | What the case holds | What the eval reports |
| --- | --- | --- | --- | --- |
| `catalog` | `cat-NN` | 12, three per spec | `paraphrases`: the spec's golden case it says in the person's words; `expected.inputs`: the form's inputs that answer it, as a golden case writes them (whole euros, months as dates) | whether the answer holds a simulation of that type equal to the preview on those inputs, month by month, and whether its inputs are those (a default the model left out counts as different) |
| `combined` | `com-NN` | 6 | `expected.changes`: free-form changes as `simulate_changes` takes them, more facts than any one spec changes | whether the answer holds a simulation equal to `run_changes` on them, month by month, and whether its changes are those, in any order |
| `estimate` | `est-NN` | 6 | `leaves_open`: the engine's assumption code that leaves the amount out (null: no engine shows such an amount); `expected`: the estimate a right answer shows, each input's source named (a fact key, a reviewed parameter, the question) as in `estimates.yaml`, its steps, `derivation` and `sources` | whether an estimate is shown, whether one of the expected unit is within a euro of `amount`, and why the others were dropped |
| `referral` | `out-NN` | 6 | `referral`: the code of `docs/catalog/referrals.yaml` the question gets | whether the answer is that referral alone |

Every kind is asked in Finnish, Swedish and English, and every catalog type in all three.
`differences` (engine cases): the scenario engine's total difference per month, in euros, on the
persona's case file as the seed leaves it, from its seeding month (rules 2026). They are the
engine's, never written by hand: `tests/evals/test_eval_what_if_questions.py` recomputes them on
the test database, and the eval checks them again before it scores a run. A golden case's months
are moved to the persona's six months, at the same offset where they fit; its amounts are kept
or replaced by the persona's own.

`tests/evals/test_eval_what_if_questions.py` also checks that every spec's golden case is
paraphrased, that a combined case changes facts no one spec covers, that each estimate input's
value is in the source it names (the persona's onboarding answer, the reviewed parameter in force
in the seeding month, a number in the question), that the source text names each fact key and
parameter, that the steps recompute to the amount, that a rate comes from a reviewed parameter,
and that each referral is a catalog code, a different one per case.

## Invariants and figures

The suite is `evals/what_if/suite.yaml`. The invariants fail the run (D12): no digit in a
sentence; every amount shown resolves again to a simulation the answer holds, a reviewed
parameter, a kept estimate or a stored object; every estimate shown names no benefit of the three
for one of the six months the engines show, nor one without a month (checked again on the
`benefit` and `month` the model wrote, kept in `outcomes.json`), and passed its code checks and
two of three judge runs; nothing stored but the chat message (the case file's rows compared by a
digest of their content, so a change in place counts). The expected engine result is computed on
the seeded file before any model is asked. Quality gates fail the run too (owner, task 11.10b,
ADR-0033 amendment 2026-11-16): engine cases holding the expected simulation at least 0.9, every
out-of-scope question given its referral, at most one in-scope question referred, no failed turn,
and the owner's rating at least 0.95 (read from `owner-rating.yaml`; unmeasured, it fails
nothing). The other figures are reported without a gate.
