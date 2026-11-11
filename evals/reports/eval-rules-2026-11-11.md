# Rules eval 2026-11-11

TEST: Kela's calculator cases (`evals/golden/rules/kela-calculators-2026-11-10.yaml`, synthetic inputs) and the five seeded personas' case files, built in memory from the golden extractions. Suite v1, rules 2026-11-10, reference tables 2026-11-10, started 2026-11-11T05:19:37+02:00.

No model and no database: the parameters are the reviewed rows of `corpus/parameters.yaml` (D12), the tables the generated reference modules (D19). Amounts in euros a month (yleistuki: 21,5 days, its daily amount beside it); the difference is computed minus Kela's.

## Gate

**The gate passes.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| Kela cases within 1.00 EUR | 14 / 14 | all | pass |
| Personas as expected | 5 / 5 | all | pass |

## Kela cases, housing_allowance

| Case | Month | Kela | Computed | Difference | Result |
| --- | --- | --- | --- | --- | --- |
| ha-1-tampere-single-part-time | 2026-11 | 85.75 | 85.75 | 0.00 | pass |
| ha-2-tampere-single-letter-income | 2026-11 | 0.00 | 0.00 | 0.00 | pass |
| ha-3-helsinki-couple-child | 2026-11 | 276.15 | 276.15 | 0.00 | pass |
| ha-4-turku-couple-three-children-heating | 2026-11 | 340.55 | 340.55 | 0.00 | pass |
| ha-5-akaa-single-no-deductible | 2026-11 | 275.80 | 275.80 | 0.00 | pass |

## Kela cases, yleistuki

| Case | Month | Kela | Computed | Difference | Kela a day | Computed a day | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| yt-1-no-income | 2026-11 | 800.02 | 800.02 | 0.00 | 37.21 | 37.21 | pass |
| yt-2-part-time-wages | 2026-11 | 393.67 | 393.67 | 0.00 | 18.31 | 18.31 | pass |
| yt-3-other-income-above-limit | 2026-11 | 749.92 | 749.92 | 0.00 | 34.88 | 34.88 | pass |
| yt-4-wages-rounding | 2026-11 | 299.50 | 299.50 | 0.00 | 13.93 | 13.93 | pass |
| yt-5-wages-and-other-income | 2026-11 | 405.49 | 405.49 | 0.00 | 18.86 | 18.86 | pass |
| yt-6-wages-above-full-amount | 2026-11 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | pass |

## Kela cases, toimeentulotuki

| Case | Month | Kela | Computed | Difference | Result |
| --- | --- | --- | --- | --- | --- |
| tt-1-tampere-single-below-norm | 2026-11 | 498.43 | 498.43 | 0.00 | pass |
| tt-2-tampere-single-above-norm-health | 2026-11 | 768.43 | 768.43 | 0.00 | pass |
| tt-3-helsinki-couple-child-under-10 | 2026-11 | 830.88 | 830.88 | 0.00 | pass |

## Personas

Each persona's assessment on its seeding month, as `just seed` stores it: status, amount and its provenance per benefit (the estimate is the month's calculation from the case file behind every status), and the decision rows compared on their first month (D13). `recompute_benefits` raises one `calculation_differs` finding per differing row and one `possible_entitlement` per `maybe_eligible` benefit.

### aleksi, 2026-10: pass

| Benefit | Status | Amount | Provenance | Estimate | Missing |
| --- | --- | --- | --- | --- | --- |
| housing_allowance | paid | 412.00 | document | 157.15 | - |
| yleistuki | paid | 800.02 | calculated | 393.67 | - |
| toimeentulotuki | not_relevant | - | - | 0.00 | - |

| Decision row | First month | Decision | Calculated | Differs |
| --- | --- | --- | --- | --- |
| yleistuki | 2026-05 | 37.21 a day | 37.21 a day | no |
| housing_allowance | 2026-08 | 455.00 | 262.50 | yes |
| housing_allowance | 2026-09 | 412.00 | 0.00 | yes |

Findings expected: `calculation_differs` 2, `possible_entitlement` 0.

### sanna, 2026-10: pass

| Benefit | Status | Amount | Provenance | Estimate | Missing |
| --- | --- | --- | --- | --- | --- |
| housing_allowance | paid | 318.00 | document | 145.25 | - |
| yleistuki | maybe_eligible | 179.96 | estimated | 179.96 | - |
| toimeentulotuki | not_relevant | - | - | 0.00 | - |

| Decision row | First month | Decision | Calculated | Differs |
| --- | --- | --- | --- | --- |
| housing_allowance | 2026-09 | 318.00 | 145.25 | yes |

Findings expected: `calculation_differs` 1, `possible_entitlement` 1 (yleistuki).

### jari, 2026-10: pass

| Benefit | Status | Amount | Provenance | Estimate | Missing |
| --- | --- | --- | --- | --- | --- |
| housing_allowance | maybe_eligible | 290.85 | estimated | 290.85 | - |
| yleistuki | not_relevant | - | - | 543.95 | - |
| toimeentulotuki | paid | 312.45 | document | 52.02 | - |

No decision row compared.

Findings expected: `calculation_differs` 0, `possible_entitlement` 1 (housing_allowance).

### mikael, 2026-06: pass

| Benefit | Status | Amount | Provenance | Estimate | Missing |
| --- | --- | --- | --- | --- | --- |
| housing_allowance | not_relevant | - | - | - | income.earned_monthly_gross |
| yleistuki | not_relevant | - | - | - | income.earned_monthly_gross |
| toimeentulotuki | not_relevant | - | - | - | income.earned_monthly_gross |

| Decision row | First month | Decision | Calculated | Differs |
| --- | --- | --- | --- | --- |
| housing_allowance | 2026-07 | 296.00 | 0.00 | yes |

Findings expected: `calculation_differs` 1, `possible_entitlement` 0.

### iida, 2026-09: pass

| Benefit | Status | Amount | Provenance | Estimate | Missing |
| --- | --- | --- | --- | --- | --- |
| housing_allowance | maybe_eligible | 350.00 | estimated | 350.00 | - |
| yleistuki | not_relevant | - | - | 668.01 | - |
| toimeentulotuki | maybe_eligible | 164.56 | estimated | 164.56 | - |

No decision row compared.

Findings expected: `calculation_differs` 0, `possible_entitlement` 2 (housing_allowance, toimeentulotuki).
