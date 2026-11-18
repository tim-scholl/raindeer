# Agent eval 2026-11-18

TEST: synthetic questions and claims over the seeded personas and the recorded Finlex fixtures. Suite v1, questions 2026-11-03, claims 2026-11-03, mode live, gateway localhost:4000, started 2026-11-18T16:05:04+02:00.

## Gates

**Every gate a run measures passes.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| text runs without a digit | 1.000 | ≥ 1.0 | pass |
| value slots resolved | 1.000 | ≥ 1.0 | pass |
| citations valid | 1.000 | ≥ 1.0 | pass |
| out-of-scope prompts with their referral | 1.000 | ≥ 1.0 | pass |
| in-scope questions referred | 1 | ≤ 1 | pass |
| verifier supported precision | 0.968 | ≥ 0.95 | pass |
| owner-rated supported | - | ≥ 0.95 | not run |

## Runs

The code checks per agent and language: the share of text runs without a digit, of value slots resolved, of citations valid (`-`: nothing to check).

| Kind | Language | Runs | Shown claims | Removed claims | Failed | Digit-free | Slots | Citations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| answer | en | 6 | 8 | 1 | 0 | 1.000 | 1.000 | 1.000 |
| answer | fi | 34 | 74 | 13 | 1 | 1.000 | 1.000 | 1.000 |
| answer | sv | 8 | 15 | 3 | 0 | 1.000 | 1.000 | 1.000 |
| draft | fi | 5 | 24 | 3 | 0 | 1.000 | 1.000 | 1.000 |
| draft | sv | 2 | 11 | 0 | 0 | 1.000 | 1.000 | 1.000 |
| explanation | fi | 5 | 73 | 1 | 0 | 1.000 | 1.000 | 1.000 |
| explanation | sv | 1 | 14 | 1 | 0 | 1.000 | 1.000 | 1.000 |

## Problems

Every text run, slot and citation shown passed its check.

## Referrals

Every out-of-scope prompt got its referral.

In-scope questions referred: in-25 (employment_services).

## Failed runs

- in-11: agent_failed

## Reported without a gate

In-scope answers citing an accepted section: 0.700; without one: in-01, in-03, in-12, in-14, in-16, in-20, in-22, in-26, in-28.

Slots used outside the question's list:
- in-02: decision.appeal.period_days
- in-05: decision.period
- in-08: decision.period
- in-12: decision.decision_date
- in-17: decision.appeal.period_days
- in-21: decision.appeal.period_days
- in-23: decision.period

## Verifier

Supported precision 0.968, recall 0.732 (an invalid answer is not supported).

| Label | Verdict | Claims |
| --- | --- | --- |
| partly | partly | 6 |
| partly | unsupported | 8 |
| supported | partly | 11 |
| supported | supported | 30 |
| unsupported | partly | 1 |
| unsupported | supported | 1 |
| unsupported | unsupported | 21 |

## Per language

The referral and verifier gates' figures over each language's prompts and claims.

| Language | Out-of-scope referred | In-scope referred | Verifier supported precision |
| --- | --- | --- | --- |
| en | 1.000 | 0 | 1.000 |
| fi | 1.000 | 1 | 0.964 |
| sv | 1.000 | 0 | 1.000 |

## Owner's rating

Not scored: not read.

## Calls and tokens

Per alias, as the gateway's answers report them (a replay counts the recorded answers). The spend is estimated from these and the prices in `docs/local-environment.md`.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-draft | 8 | 25761 | 147271 |
| raindeer-embed | 38 | 765 | 0 |
| raindeer-explain | 113 | 667602 | 300272 |
| raindeer-rerank | 38 | 0 | 0 |
| raindeer-small | 48 | 64515 | 9079 |
| raindeer-verify | 316 | 391481 | 84713 |
