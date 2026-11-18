# What if eval 2026-11-18

TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the reviewed parameters. Suite v1, questions 2026-11-15, mode replay (outcomes and report rewritten from the recorded cassettes), gateway none, started 2026-11-18T01:22:46+02:00.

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
| owner-rated supported | 1.000 | ≥ 0.95 | pass |

## Figures

Those the gates read, and those reported without one (D12): engine inputs, estimates, statements left out, calls, tokens and cost. Engine: the answer holds the expected simulation, month by month (a catalog case's of its type). Engine inputs: it holds one whose inputs (a catalog case: as the form sends them, defaults left out counting as different) or changes (in any order) are the expected ones. Estimates: estimate cases with one shown, and with one within a euro of the expected amount. Cost: estimated from the suite's prices (`-`: an alias without a price).

### By kind and language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catalog/en | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 19 | 1 | 11 | 44 | 263107 | 27581 | 0.2659 |
| catalog/fi | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 18 | 0 | 10 | 40 | 239657 | 30700 | 0.2547 |
| catalog/sv | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 17 | 1 | 9 | 39 | 249482 | 29565 | 0.2596 |
| combined/en | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 8 | 0 | 5 | 19 | 114656 | 16851 | 0.1260 |
| combined/fi | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 8 | 1 | 6 | 20 | 127316 | 14169 | 0.1349 |
| combined/sv | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 11 | 0 | 3 | 21 | 120223 | 20302 | 0.1257 |
| estimate/en | 2 | 0 | - | - | 1/2 | 1/2 | - | 0 | 1 | 3 | 3 | 14 | 86509 | 10607 | 0.0909 |
| estimate/fi | 2 | 0 | - | - | 1/2 | 1/2 | - | 0 | 2 | 3 | 7 | 22 | 144650 | 32316 | 0.1763 |
| estimate/sv | 2 | 0 | - | - | 2/2 | 2/2 | - | 0 | 3 | 0 | 6 | 20 | 108747 | 15620 | 0.1173 |
| referral/en | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 2994 | 412 | 0.0036 |
| referral/fi | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 3011 | 370 | 0.0035 |
| referral/sv | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 3006 | 321 | 0.0035 |

### By language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| en | 10 | 0 | 6/6 | 6/6 | 1/2 | 1/2 | 2/2 | 0 | 28 | 4 | 19 | 79 | 467266 | 55451 | 0.4864 |
| fi | 10 | 0 | 6/6 | 6/6 | 1/2 | 1/2 | 2/2 | 0 | 28 | 4 | 23 | 84 | 514634 | 77555 | 0.5693 |
| sv | 10 | 0 | 6/6 | 6/6 | 2/2 | 2/2 | 2/2 | 0 | 31 | 1 | 18 | 82 | 481458 | 65808 | 0.5061 |
| all | 30 | 0 | 18/18 | 18/18 | 4/6 | 4/6 | 6/6 | 0 | 87 | 9 | 60 | 245 | 1463358 | 198814 | 1.5618 |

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
| cat-08 | fi | move_or_rent_change | answer | yes | yes | 1 | no |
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
| est-04 | sv | 246.00 eur_per_month | answer | 1 | 246.00 | yes |
| est-05 | en | 417.63 eur_per_month | answer | 1 | none | no |
| est-06 | fi | 360.00 eur | answer | 2 | 30.00, 360.00 | yes |

Estimates shown in other cases: none.

Dropped by the code checks: engine_covers 2. Judged three times: 5, kept 5, dropped 0; the three runs agreed on the verdict 4/5, on the reason 4/5; the runs' reasons: not_stated 1, stated 14.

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

No turn failed.

### Per turn

| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | catalog | fi | answer | 5 | 0 | 4 | 12 | 79295 | 7237 | 0.0814 |
| cat-02 | catalog | sv | answer | 5 | 1 | 1 | 10 | 38837 | 7696 | 0.0410 |
| cat-03 | catalog | en | answer | 6 | 0 | 3 | 12 | 71596 | 6884 | 0.0720 |
| cat-04 | catalog | fi | answer | 5 | 0 | 1 | 9 | 38588 | 7678 | 0.0415 |
| cat-05 | catalog | sv | answer | 4 | 0 | 2 | 9 | 59832 | 6487 | 0.0592 |
| cat-06 | catalog | en | answer | 5 | 0 | 2 | 10 | 61797 | 5097 | 0.0577 |
| cat-07 | catalog | en | answer | 3 | 1 | 3 | 11 | 67389 | 9539 | 0.0742 |
| cat-08 | catalog | fi | answer | 5 | 0 | 2 | 10 | 56758 | 8865 | 0.0616 |
| cat-09 | catalog | sv | answer | 4 | 0 | 3 | 10 | 76593 | 6038 | 0.0786 |
| cat-10 | catalog | fi | answer | 3 | 0 | 3 | 9 | 65016 | 6920 | 0.0702 |
| cat-11 | catalog | en | answer | 5 | 0 | 3 | 11 | 62325 | 6061 | 0.0620 |
| cat-12 | catalog | sv | answer | 4 | 0 | 3 | 10 | 74220 | 9344 | 0.0809 |
| com-01 | combined | fi | answer | 4 | 0 | 3 | 10 | 63677 | 6347 | 0.0663 |
| com-02 | combined | en | answer | 4 | 0 | 2 | 9 | 47577 | 8548 | 0.0535 |
| com-03 | combined | fi | answer | 4 | 1 | 3 | 10 | 63639 | 7822 | 0.0685 |
| com-04 | combined | sv | answer | 6 | 0 | 2 | 12 | 82498 | 10480 | 0.0815 |
| com-05 | combined | en | answer | 4 | 0 | 3 | 10 | 67079 | 8303 | 0.0726 |
| com-06 | combined | sv | answer | 5 | 0 | 1 | 9 | 37725 | 9822 | 0.0443 |
| est-01 | estimate | en | answer | 1 | 0 | 0 | 7 | 35896 | 4913 | 0.0323 |
| est-02 | estimate | fi | answer | 0 | 3 | 5 | 9 | 91543 | 18311 | 0.1179 |
| est-03 | estimate | sv | answer | 1 | 0 | 2 | 9 | 39489 | 7415 | 0.0457 |
| est-04 | estimate | sv | answer | 2 | 0 | 4 | 11 | 69258 | 8205 | 0.0716 |
| est-05 | estimate | en | answer | 0 | 3 | 3 | 7 | 50613 | 5694 | 0.0586 |
| est-06 | estimate | fi | answer | 2 | 0 | 2 | 13 | 53107 | 14005 | 0.0584 |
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
| raindeer-embed | 1 | 12 | 0 |
| raindeer-rerank | 1 | 0 | 0 |
| raindeer-scenario | 109 | 1174928 | 153301 |
| raindeer-small | 30 | 45404 | 8242 |
| raindeer-verify | 104 | 243014 | 37271 |

## Owner's rating

Gated above (task 11.10b); `partly` counts as not supported (`evals/golden/what_if/owner-rating.yaml`).

77 of 77 shown claims in 20 sampled answers rated supported: 1.000.

| Language | Supported | Rated claims |
| --- | --- | --- |
| en | 28 | 28 |
| fi | 23 | 23 |
| sv | 26 | 26 |
