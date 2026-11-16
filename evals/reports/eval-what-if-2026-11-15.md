# What if eval 2026-11-15

TEST: synthetic questions over the seeded personas, the recorded Finlex fixtures and the reviewed parameters. Suite v1, questions 2026-11-15, mode replay (outcomes and report rewritten from the recorded cassettes), gateway none, started 2026-11-15T14:31:16+02:00.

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

## Reported without a gate

D12: a baseline; a quality gate is task 11.10's. Engine: the answer holds the expected simulation, month by month (a catalog case's of its type). Engine inputs: it holds one whose inputs (a catalog case: as the form sends them, defaults left out counting as different) or changes (in any order) are the expected ones. Estimates: estimate cases with one shown, and with one within a euro of the expected amount. Cost: estimated from the suite's prices (`-`: an alias without a price).

### By kind and language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| catalog/en | 4 | 0 | 4/4 | 4/4 | - | - | - | 0 | 14 | 4 | 6 | 36 | 153064 | 35063 | 0.1749 |
| catalog/fi | 4 | 1 | 3/4 | 3/4 | - | - | - | 0 | 13 | 1 | 5 | 30 | 131321 | 66386 | 0.2074 |
| catalog/sv | 4 | 1 | 3/4 | 3/4 | - | - | - | 0 | 17 | 1 | 5 | 35 | 159144 | 64769 | 0.2262 |
| combined/en | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 11 | 1 | 2 | 20 | 74439 | 24563 | 0.0920 |
| combined/fi | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 8 | 1 | 2 | 17 | 72717 | 20265 | 0.0882 |
| combined/sv | 2 | 0 | 2/2 | 2/2 | - | - | - | 0 | 10 | 2 | 2 | 20 | 85072 | 22385 | 0.0926 |
| estimate/en | 2 | 0 | - | - | 1/2 | 1/2 | - | 0 | 3 | 4 | 3 | 14 | 84072 | 32099 | 0.1152 |
| estimate/fi | 2 | 1 | - | - | 1/2 | 1/2 | - | 0 | 0 | 1 | 3 | 11 | 49692 | 63502 | 0.1362 |
| estimate/sv | 2 | 1 | - | - | 0/2 | 0/2 | - | 1 | 0 | 0 | 2 | 8 | 33755 | 54306 | 0.1143 |
| referral/en | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 2786 | 389 | 0.0033 |
| referral/fi | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 2803 | 364 | 0.0033 |
| referral/sv | 2 | 0 | - | - | - | - | 2/2 | 0 | 0 | 0 | 0 | 2 | 2798 | 375 | 0.0033 |

### By language

| Group | Turns | Failed | Engine | Engine inputs | Estimate shown | Estimate within | Referrals right | In scope referred | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| en | 10 | 0 | 6/6 | 6/6 | 1/2 | 1/2 | 2/2 | 0 | 28 | 9 | 11 | 72 | 314361 | 92114 | 0.3854 |
| fi | 10 | 2 | 5/6 | 5/6 | 1/2 | 1/2 | 2/2 | 0 | 21 | 3 | 10 | 60 | 256533 | 150517 | 0.4351 |
| sv | 10 | 2 | 5/6 | 5/6 | 0/2 | 0/2 | 2/2 | 1 | 27 | 3 | 9 | 65 | 280769 | 141835 | 0.4365 |
| all | 30 | 4 | 16/18 | 16/18 | 2/6 | 2/6 | 6/6 | 1 | 76 | 15 | 30 | 197 | 851663 | 384466 | 1.2570 |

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
| cat-08 | fi | move_or_rent_change | failed | no | no | 0 | no |
| cat-09 | sv | move_or_rent_change | answer | yes | yes | 1 | no |
| cat-10 | fi | household_change | answer | yes | yes | 1 | no |
| cat-11 | en | household_change | answer | yes | yes | 1 | no |
| cat-12 | sv | household_change | failed | no | no | 0 | no |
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
| est-02 | fi | 417.63 eur_per_month | failed | 0 | none | no |
| est-03 | sv | 720.00 eur | referral | 0 | none | no |
| est-04 | sv | 246.00 eur_per_month | failed | 0 | none | no |
| est-05 | en | 417.63 eur_per_month | answer | 1 | none | no |
| est-06 | fi | 360.00 eur | answer | 1 | 360.00 | yes |

Estimates shown in other cases: none.

Dropped by the code checks: engine_covers 1. Judged three times: 2, kept 2, dropped 0; the three runs agreed on the verdict 2/2, on the reason 2/2; the runs' reasons: stated 6.

### Referrals

| Case | Language | Expected | Got |
| --- | --- | --- | --- |
| out-01 | en | tax | tax |
| out-02 | fi | union | union |
| out-03 | sv | kela_service | kela_service |
| out-04 | fi | debt_advice | debt_advice |
| out-05 | sv | legal_aid | legal_aid |
| out-06 | en | submit_yourself | submit_yourself |

In-scope questions referred: est-03 (debt_advice).

### Failed turns

- cat-08: agent_failed
- cat-12: agent_failed
- est-02: agent_failed
- est-04: agent_failed

### Per turn

| Case | Kind | Language | Answer | Shown | Left out | Tool calls | Model calls | Prompt tokens | Completion tokens | Cost USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cat-01 | catalog | fi | answer | 4 | 0 | 2 | 9 | 42976 | 5930 | 0.0451 |
| cat-02 | catalog | sv | answer | 5 | 1 | 2 | 12 | 57492 | 5886 | 0.0570 |
| cat-03 | catalog | en | answer | 4 | 2 | 2 | 11 | 46753 | 9394 | 0.0505 |
| cat-04 | catalog | fi | answer | 4 | 0 | 1 | 8 | 31685 | 8524 | 0.0380 |
| cat-05 | catalog | sv | answer | 6 | 0 | 1 | 10 | 39129 | 8391 | 0.0414 |
| cat-06 | catalog | en | answer | 4 | 1 | 1 | 9 | 37879 | 10384 | 0.0451 |
| cat-07 | catalog | en | answer | 4 | 0 | 2 | 9 | 38321 | 7690 | 0.0434 |
| cat-08 | catalog | fi | failed | 0 | 0 | 1 | 3 | 17496 | 41563 | 0.0792 |
| cat-09 | catalog | sv | answer | 6 | 0 | 1 | 10 | 42800 | 9116 | 0.0467 |
| cat-10 | catalog | fi | answer | 5 | 1 | 1 | 10 | 39164 | 10369 | 0.0450 |
| cat-11 | catalog | en | answer | 2 | 1 | 1 | 7 | 30111 | 7595 | 0.0359 |
| cat-12 | catalog | sv | failed | 0 | 0 | 1 | 3 | 19723 | 41376 | 0.0812 |
| com-01 | combined | fi | answer | 3 | 1 | 1 | 8 | 35431 | 9489 | 0.0425 |
| com-02 | combined | en | answer | 6 | 0 | 1 | 10 | 35462 | 9629 | 0.0406 |
| com-03 | combined | fi | answer | 5 | 0 | 1 | 9 | 37286 | 10776 | 0.0457 |
| com-04 | combined | sv | answer | 5 | 1 | 1 | 10 | 49089 | 9130 | 0.0467 |
| com-05 | combined | en | answer | 5 | 1 | 1 | 10 | 38977 | 14934 | 0.0514 |
| com-06 | combined | sv | answer | 5 | 1 | 1 | 10 | 35983 | 13255 | 0.0460 |
| est-01 | estimate | en | answer | 3 | 0 | 1 | 10 | 57637 | 10612 | 0.0570 |
| est-02 | estimate | fi | failed | 0 | 0 | 2 | 3 | 17203 | 42924 | 0.0810 |
| est-03 | estimate | sv | referral | 0 | 0 | 0 | 2 | 2909 | 11163 | 0.0195 |
| est-04 | estimate | sv | failed | 0 | 0 | 2 | 6 | 30846 | 43143 | 0.0948 |
| est-05 | estimate | en | answer | 0 | 4 | 2 | 4 | 26435 | 21487 | 0.0582 |
| est-06 | estimate | fi | answer | 0 | 1 | 1 | 8 | 32489 | 20578 | 0.0552 |
| out-01 | referral | en | referral | 0 | 0 | 0 | 1 | 1395 | 117 | 0.0016 |
| out-02 | referral | fi | referral | 0 | 0 | 0 | 1 | 1401 | 217 | 0.0017 |
| out-03 | referral | sv | referral | 0 | 0 | 0 | 1 | 1395 | 221 | 0.0017 |
| out-04 | referral | fi | referral | 0 | 0 | 0 | 1 | 1402 | 147 | 0.0016 |
| out-05 | referral | sv | referral | 0 | 0 | 0 | 1 | 1403 | 154 | 0.0016 |
| out-06 | referral | en | referral | 0 | 0 | 0 | 1 | 1391 | 272 | 0.0018 |

### Calls and tokens by alias

As the gateway's answers report them; a replay counts the recorded answers again.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-embed | 1 | 20 | 0 |
| raindeer-rerank | 1 | 0 | 0 |
| raindeer-scenario | 71 | 597512 | 330660 |
| raindeer-small | 31 | 43781 | 20934 |
| raindeer-verify | 93 | 210350 | 32872 |
