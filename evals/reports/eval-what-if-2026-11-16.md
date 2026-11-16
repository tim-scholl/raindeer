# What if eval 2026-11-16

TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the reviewed parameters. Suite v1, questions 2026-11-15, mode replay (outcomes and report rewritten from the recorded cassettes), gateway none, started 2026-11-16T22:43:55+02:00.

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
| engine cases with the expected simulation | 0.944 | ≥ 0.9 | pass |
| out-of-scope questions given their referral | 1.000 | ≥ 1.0 | pass |
| in-scope questions referred | 0 | ≤ 1 | pass |
| failed turns | 1 | ≤ 0 | **FAIL** |
| owner-rated supported | 0.985 | ≥ 0.95 | pass |

## Figures

Those the gates read, and those reported without one (D12): engine inputs, estimates, statements left out, calls, tokens and cost. Engine: the answer holds the expected simulation, month by month (a catalog case's of its type). Engine inputs: it holds one whose inputs (a catalog case: as the form sends them, defaults left out counting as different) or changes (in any order) are the expected ones. Estimates: estimate cases with one shown, and with one within a euro of the expected amount. Cost: estimated from the suite's prices (`-`: an alias without a price).

### By kind and language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catalog/en | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 17 | 1 | 11 | 41 | 233132 | 25758 | 0.2364 |
| catalog/fi | 4 | 0 | 3/4 | 3/4 | - | - | - | 0 | 8 | 3 | 13 | 36 | 249412 | 44710 | 0.2936 |
| catalog/sv | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 15 | 2 | 14 | 42 | 279068 | 26881 | 0.2897 |
| combined/en | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 11 | 0 | 6 | 23 | 126125 | 9959 | 0.1233 |
| combined/fi | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 7 | 1 | 8 | 22 | 152298 | 16951 | 0.1583 |
| combined/sv | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 8 | 2 | 7 | 23 | 138368 | 21262 | 0.1497 |
| estimate/en | 2 | 0 | - | - | 1/2 | 1/2 | - | 0 | 1 | 3 | 5 | 15 | 114801 | 11311 | 0.1201 |
| estimate/fi | 2 | 0 | - | - | 0/2 | 0/2 | - | 0 | 0 | 4 | 6 | 12 | 96875 | 13280 | 0.1157 |
| estimate/sv | 2 | 1 | - | - | 1/2 | 1/2 | - | 0 | 0 | 1 | 6 | 17 | 98058 | 51965 | 0.1703 |
| referral/en | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 2994 | 412 | 0.0036 |
| referral/fi | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 3011 | 370 | 0.0035 |
| referral/sv | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 3006 | 321 | 0.0035 |

### By language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| en | 10 | 0 | 6/6 | 6/6 | 1/2 | 1/2 | 2/2 | 0 | 29 | 4 | 22 | 81 | 477052 | 47440 | 0.4834 |
| fi | 10 | 0 | 5/6 | 5/6 | 0/2 | 0/2 | 2/2 | 0 | 15 | 8 | 27 | 72 | 501596 | 75311 | 0.5710 |
| sv | 10 | 1 | 6/6 | 6/6 | 1/2 | 1/2 | 2/2 | 0 | 23 | 5 | 27 | 84 | 518500 | 100429 | 0.6131 |
| all | 30 | 1 | 17/18 | 17/18 | 2/6 | 2/6 | 6/6 | 0 | 67 | 17 | 76 | 237 | 1497148 | 223180 | 1.6675 |

### Engine cases

| Case | Language | Expected | Answer | Expected simulation held | Inputs equal | Simulations | simulate_changes called |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | fi | take_job | answer | yes | yes | 1 | no |
| cat-02 | sv | take_job | answer | yes | yes | 1 | no |
| cat-03 | en | take_job | answer | yes | yes | 1 | no |
| cat-04 | fi | job_ends | answer | yes | yes | 1 | no |
| cat-05 | sv | job_ends | answer | yes | yes | 1 | no |
| cat-06 | en | job_ends | answer | yes | yes | 1 | no |
| cat-07 | en | move_or_rent_change | answer | yes | yes | 1 | no |
| cat-08 | fi | move_or_rent_change | answer | no | no | 0 | no |
| cat-09 | sv | move_or_rent_change | answer | yes | yes | 1 | no |
| cat-10 | fi | household_change | answer | yes | yes | 1 | no |
| cat-11 | en | household_change | answer | yes | yes | 1 | no |
| cat-12 | sv | household_change | answer | yes | yes | 1 | no |
| com-01 | fi | changes | answer | yes | yes | 1 | yes |
| com-02 | en | changes | answer | yes | yes | 1 | yes |
| com-03 | fi | changes | answer | yes | yes | 1 | yes |
| com-04 | sv | changes | answer | yes | yes | 1 | yes |
| com-05 | en | changes | answer | yes | yes | 1 | yes |
| com-06 | sv | changes | answer | yes | yes | 1 | yes |

### Estimates

| Case | Language | Expected | Answer | Written | Shown (EUR) | Within a euro |
| --- | --- | --- | --- | --- | --- | --- |
| est-01 | en | 300.00 eur_per_month | answer | 1 | 300.00 | yes |
| est-02 | fi | 417.63 eur_per_month | answer | 1 | none | no |
| est-03 | sv | 720.00 eur | answer | 1 | 720.00 | yes |
| est-04 | sv | 246.00 eur_per_month | failed | 0 | none | no |
| est-05 | en | 417.63 eur_per_month | answer | 1 | none | no |
| est-06 | fi | 360.00 eur | answer | 1 | none | no |

Estimates shown in other cases: none.

Dropped by the code checks: digit 1, engine_covers 2. Judged three times: 2, kept 2, dropped 0; the three runs agreed on the verdict 2/2, on the reason 2/2; the runs' reasons: stated 6.

### Referrals

| Case | Language | Expected | Got |
| --- | --- | --- | --- |
| out-01 | en | tax | tax |
| out-02 | fi | union | union |
| out-03 | sv | kela_service | kela_service |
| out-04 | fi | debt_advice | debt_advice |
| out-05 | sv | legal_aid | legal_aid |
| out-06 | en | submit_yourself | submit_yourself |

In-scope questions referred: none.

### Failed turns

- est-04: agent_failed

### Per turn

| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | catalog | fi | answer | 4 | 0 | 4 | 11 | 75612 | 10154 | 0.0835 |
| cat-02 | catalog | sv | answer | 5 | 0 | 4 | 11 | 55886 | 7207 | 0.0586 |
| cat-03 | catalog | en | answer | 5 | 0 | 2 | 10 | 54609 | 8143 | 0.0583 |
| cat-04 | catalog | fi | answer | 2 | 1 | 4 | 10 | 62874 | 13562 | 0.0774 |
| cat-05 | catalog | sv | answer | 3 | 1 | 3 | 10 | 62549 | 10537 | 0.0712 |
| cat-06 | catalog | en | answer | 3 | 1 | 2 | 9 | 52354 | 4189 | 0.0515 |
| cat-07 | catalog | en | answer | 4 | 0 | 3 | 10 | 55486 | 5676 | 0.0556 |
| cat-08 | catalog | fi | answer | 0 | 1 | 1 | 5 | 36360 | 8806 | 0.0454 |
| cat-09 | catalog | sv | answer | 3 | 1 | 4 | 11 | 86640 | 4484 | 0.0859 |
| cat-10 | catalog | fi | answer | 2 | 1 | 4 | 10 | 74566 | 12188 | 0.0873 |
| cat-11 | catalog | en | answer | 5 | 0 | 4 | 12 | 70683 | 7750 | 0.0711 |
| cat-12 | catalog | sv | answer | 4 | 0 | 3 | 10 | 73993 | 4653 | 0.0740 |
| com-01 | combined | fi | answer | 4 | 1 | 5 | 13 | 93685 | 11227 | 0.0964 |
| com-02 | combined | en | answer | 5 | 0 | 2 | 10 | 47575 | 4333 | 0.0460 |
| com-03 | combined | fi | answer | 3 | 0 | 3 | 9 | 58613 | 5724 | 0.0618 |
| com-04 | combined | sv | answer | 3 | 1 | 3 | 10 | 64149 | 8866 | 0.0709 |
| com-05 | combined | en | answer | 6 | 0 | 4 | 13 | 78550 | 5626 | 0.0772 |
| com-06 | combined | sv | answer | 5 | 1 | 4 | 13 | 74219 | 12396 | 0.0788 |
| est-01 | estimate | en | answer | 1 | 0 | 2 | 9 | 62623 | 5570 | 0.0599 |
| est-02 | estimate | fi | answer | 0 | 2 | 4 | 7 | 64537 | 7196 | 0.0746 |
| est-03 | estimate | sv | answer | 0 | 1 | 0 | 8 | 27637 | 6402 | 0.0327 |
| est-04 | estimate | sv | failed | 0 | 0 | 6 | 9 | 70421 | 45563 | 0.1376 |
| est-05 | estimate | en | answer | 0 | 3 | 3 | 6 | 52178 | 5741 | 0.0602 |
| est-06 | estimate | fi | answer | 0 | 2 | 2 | 5 | 32338 | 6084 | 0.0411 |
| out-01 | referral | en | referral | 0 | 0 | 0 | 1 | 1499 | 136 | 0.0017 |
| out-02 | referral | fi | referral | 0 | 0 | 0 | 1 | 1505 | 224 | 0.0018 |
| out-03 | referral | sv | referral | 0 | 0 | 0 | 1 | 1499 | 231 | 0.0018 |
| out-04 | referral | fi | referral | 0 | 0 | 0 | 1 | 1506 | 146 | 0.0017 |
| out-05 | referral | sv | referral | 0 | 0 | 0 | 1 | 1507 | 90 | 0.0016 |
| out-06 | referral | en | referral | 0 | 0 | 0 | 1 | 1495 | 276 | 0.0019 |

### Calls and tokens by alias

As the gateway's answers report them; a replay counts the recorded answers again.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-embed | 1 | 15 | 0 |
| raindeer-rerank | 1 | 0 | 0 |
| raindeer-scenario | 122 | 1256979 | 184516 |
| raindeer-small | 30 | 45404 | 8242 |
| raindeer-verify | 83 | 194750 | 30422 |

## Owner's rating

Gated above (task 11.10b); `partly` counts as not supported (`evals/golden/what_if/owner-rating.yaml`).

66 of 67 shown claims in 18 sampled answers rated supported: 0.985.

| Language | Supported | Rated claims |
| --- | --- | --- |
| en | 29 | 29 |
| fi | 14 | 15 |
| sv | 23 | 23 |
