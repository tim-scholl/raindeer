# What if eval 2026-11-18

TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the reviewed parameters. Suite v1, questions 2026-11-15, mode live, gateway localhost:4000, started 2026-11-18T16:24:05+02:00.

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

**The run fails: a gate doesn't hold.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| engine cases with the expected simulation | 0.000 | ≥ 0.9 | **FAIL** |
| out-of-scope questions given their referral | 1.000 | ≥ 1.0 | pass |
| in-scope questions referred | 0 | ≤ 1 | pass |
| failed turns | 5 | ≤ 0 | **FAIL** |
| owner-rated supported | - | ≥ 0.95 | not run |

## Figures

Those the gates read, and those reported without one (D12): engine inputs, estimates, statements left out, calls, tokens and cost. Engine: the answer holds the expected simulation, month by month (a catalog case's of its type). Engine inputs: it holds one whose inputs (a catalog case: as the form sends them, defaults left out counting as different) or changes (in any order) are the expected ones. Estimates: estimate cases with one shown, and with one within a euro of the expected amount. Cost: estimated from the suite's prices (`-`: an alias without a price).

### By kind and language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catalog/fi | 2 | 2 | 0/2 | 0/2 | - | - | - | 0 | 0 | 0 | 3 | 9 | 61913 | 3109 | 0.0659 |
| combined/fi | 1 | 1 | 0/1 | 0/1 | - | - | - | 0 | 0 | 0 | 3 | 5 | 35345 | 2065 | 0.0381 |
| estimate/fi | 1 | 1 | - | - | 0/1 | 0/1 | - | 0 | 0 | 0 | 4 | 6 | 51228 | 5640 | 0.0591 |
| estimate/sv | 1 | 1 | - | - | 0/1 | 0/1 | - | 0 | 0 | 0 | 2 | 4 | 24193 | 996 | 0.0254 |
| referral/fi | 1 | 0 | - | - | - | - | 1/1 | 0 | 0 | 0 | 0 | 1 | 1505 | 224 | 0.0018 |

### By language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fi | 5 | 4 | 0/3 | 0/3 | 0/1 | 0/1 | 1/1 | 0 | 0 | 0 | 10 | 21 | 149991 | 11038 | 0.1649 |
| sv | 1 | 1 | - | - | 0/1 | 0/1 | - | 0 | 0 | 0 | 2 | 4 | 24193 | 996 | 0.0254 |
| all | 6 | 5 | 0/3 | 0/3 | 0/2 | 0/2 | 1/1 | 0 | 0 | 0 | 12 | 25 | 174184 | 12034 | 0.1904 |

### Engine cases

| Case | Language | Expected | Answer | Expected simulation held | Inputs equal | Simulations | simulate_changes called |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | fi | take_job | failed | no | no | 0 | no |
| cat-08 | fi | move_or_rent_change | failed | no | no | 0 | no |
| com-01 | fi | changes | failed | no | no | 0 | yes |

### Estimates

| Case | Language | Expected | Answer | Written | Shown (EUR) | Within a euro |
| --- | --- | --- | --- | --- | --- | --- |
| est-02 | fi | 417.63 eur_per_month | failed | 0 | none | no |
| est-04 | sv | 246.00 eur_per_month | failed | 0 | none | no |

Estimates shown in other cases: none.

Dropped by the code checks: none. Judged three times: 0, kept 0, dropped 0; the three runs agreed on the verdict -, on the reason -; the runs' reasons: none.

### Referrals

| Case | Language | Expected | Got |
| --- | --- | --- | --- |
| out-02 | fi | union | union |

In-scope questions referred: none.

### Failed turns

- cat-01: agent_failed
- cat-08: agent_failed
- com-01: agent_failed
- est-02: agent_failed
- est-04: agent_failed

### Per turn

| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | catalog | fi | failed | 0 | 0 | 1 | 4 | 24270 | 1761 | 0.0267 |
| cat-08 | catalog | fi | failed | 0 | 0 | 2 | 5 | 37643 | 1348 | 0.0393 |
| com-01 | combined | fi | failed | 0 | 0 | 3 | 5 | 35345 | 2065 | 0.0381 |
| est-02 | estimate | fi | failed | 0 | 0 | 4 | 6 | 51228 | 5640 | 0.0591 |
| est-04 | estimate | sv | failed | 0 | 0 | 2 | 4 | 24193 | 996 | 0.0254 |
| out-02 | referral | fi | referral | 0 | 0 | 0 | 1 | 1505 | 224 | 0.0018 |

### Calls and tokens by alias

As the gateway's answers report them; a replay counts the recorded answers again.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-scenario | 19 | 165054 | 9592 |
| raindeer-small | 6 | 9130 | 2442 |

## Owner's rating

Gated above (task 11.10b); `partly` counts as not supported (`evals/golden/what_if/owner-rating.yaml`).

Not measured: not read.
