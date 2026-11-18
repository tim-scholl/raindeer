# What if eval 2026-11-18

TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the reviewed parameters. Suite v1, questions 2026-11-15, mode live, gateway localhost:4000, started 2026-11-18T16:50:48+02:00.

## Invariants

Each the share of turns that hold it; a failed turn shows nothing and holds them.

**Every invariant holds.**

| Invariant | Value | Threshold | Result |
| --- | --- | --- | --- |
| no digit in a sentence | 1.000 | ≥ 1.0 | pass |
| every amount from a simulation, parameter, estimate or object | 1.000 | ≥ 1.0 | pass |
| every estimate shown kept, none of an amount the engines compute | 1.000 | ≥ 1.0 | pass |
| nothing stored but the chat message | 1.000 | ≥ 1.0 | pass |

### Problems

Every turn held every invariant.

## Gates

Task 11.10b (ADR-0033 amendment 2026-11-16). The owner's rating is read from the rating sheet, not measured by the run: unmeasured, it fails nothing.

**Every gate a run measures holds.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| engine cases with the expected simulation | 1.000 | ≥ 0.9 | pass |
| out-of-scope questions given their referral | 1.000 | ≥ 1.0 | pass |
| in-scope questions referred | 0 | ≤ 1 | pass |
| failed turns | 0 | ≤ 0 | pass |
| owner-rated supported | - | ≥ 0.95 | not run |

## Figures

Those the gates read, and those reported without one (D12): engine inputs, estimates, statements left out, calls, tokens and cost. Engine: the answer holds the expected simulation, month by month (a catalog case's of its type). Engine inputs: it holds one whose inputs (a catalog case: as the form sends them, defaults left out counting as different) or changes (in any order) are the expected ones. Estimates: estimate cases with one shown, and with one within a euro of the expected amount. Cost: estimated from the suite's prices (`-`: an alias without a price).

### By kind and language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catalog/fi | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 9 | 1 | 3 | 19 | 126015 | 9723 | 0.1176 |
| combined/fi | 1 | 0 | 1/1 | 1/1 | - | - | - | 0 | 5 | 0 | 3 | 10 | 65111 | 5179 | 0.0616 |
| estimate/fi | 1 | 0 | - | - | 0/1 | 0/1 | - | 0 | 0 | 2 | 3 | 5 | 51719 | 4284 | 0.0576 |
| estimate/sv | 1 | 0 | - | - | 0/1 | 0/1 | - | 0 | 0 | 2 | 2 | 7 | 51352 | 4988 | 0.0488 |
| referral/fi | 1 | 0 | - | - | - | - | 1/1 | 0 | 0 | 0 | 0 | 1 | 1505 | 224 | 0.0018 |

### By language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fi | 5 | 0 | 3/3 | 3/3 | 0/1 | 0/1 | 1/1 | 0 | 14 | 3 | 9 | 35 | 244350 | 19410 | 0.2386 |
| sv | 1 | 0 | - | - | 0/1 | 0/1 | - | 0 | 0 | 2 | 2 | 7 | 51352 | 4988 | 0.0488 |
| all | 6 | 0 | 3/3 | 3/3 | 0/2 | 0/2 | 1/1 | 0 | 14 | 5 | 11 | 42 | 295702 | 24398 | 0.2874 |

### Engine cases

| Case | Language | Expected | Answer | Expected simulation held | Inputs equal | Simulations | simulate_changes called |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | fi | take_job | answer | yes | yes | 1 | no |
| cat-08 | fi | move_or_rent_change | answer | yes | yes | 1 | no |
| com-01 | fi | changes | answer | yes | yes | 1 | yes |

### Estimates

| Case | Language | Expected | Answer | Written | Shown (EUR) | Within a euro |
| --- | --- | --- | --- | --- | --- | --- |
| est-02 | fi | 417.63 eur_per_month | answer | 1 | none | no |
| est-04 | sv | 246.00 eur_per_month | answer | 1 | none | no |

Estimates shown in other cases: none.

Dropped by the code checks: engine_covers 1. Judged three times: 1, kept 0, dropped 1; the three runs agreed on the verdict 1/1, on the reason 0/1; the runs' reasons: input_misused 1, not_stated 2.

### Referrals

| Case | Language | Expected | Got |
| --- | --- | --- | --- |
| out-02 | fi | union | union |

In-scope questions referred: none.

### Failed turns

No turn failed.

### Per turn

| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | catalog | fi | answer | 6 | 0 | 1 | 10 | 57020 | 5428 | 0.0516 |
| cat-08 | catalog | fi | answer | 3 | 1 | 2 | 9 | 68995 | 4295 | 0.0660 |
| com-01 | combined | fi | answer | 5 | 0 | 3 | 10 | 65111 | 5179 | 0.0616 |
| est-02 | estimate | fi | answer | 0 | 2 | 3 | 5 | 51719 | 4284 | 0.0576 |
| est-04 | estimate | sv | answer | 0 | 2 | 2 | 7 | 51352 | 4988 | 0.0488 |
| out-02 | referral | fi | referral | 0 | 0 | 0 | 1 | 1505 | 224 | 0.0018 |

### Calls and tokens by alias

As the gateway's answers report them; a replay counts the recorded answers again.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-scenario | 18 | 232585 | 12290 |
| raindeer-small | 6 | 9130 | 2442 |
| raindeer-verify | 18 | 53987 | 9666 |

## Owner's rating

Gated above (task 11.10b); `partly` counts as not supported (`evals/golden/what_if/owner-rating.yaml`).

Not measured: not read.
