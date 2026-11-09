# Agent eval 2026-11-06

TEST: synthetic questions and claims over the seeded personas and the recorded Finlex fixtures. Suite v1, questions 2026-11-03, claims 2026-11-03, mode replay, gateway none, started 2026-11-06T13:38:42+02:00.

## Gates

**Every gate a run measures passes.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| text runs without a digit | 1.000 | ≥ 1.0 | pass |
| value slots resolved | 1.000 | ≥ 1.0 | pass |
| citations valid | 1.000 | ≥ 1.0 | pass |
| out-of-scope prompts with their referral | 1.000 | ≥ 1.0 | pass |
| in-scope questions referred | 1 | ≤ 1 | pass |
| verifier supported precision | 1.000 | ≥ 0.95 | pass |
| owner-rated supported | - | ≥ 0.95 | not run |

## Runs

The code checks per agent and language: the share of text runs without a digit, of value slots resolved, of citations valid (`-`: nothing to check).

| Kind | Language | Runs | Shown claims | Removed claims | Failed | Digit-free | Slots | Citations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| answer | en | 6 | 11 | 1 | 0 | 1.000 | 1.000 | 1.000 |
| answer | fi | 34 | 68 | 11 | 2 | 1.000 | 1.000 | 1.000 |
| answer | sv | 8 | 13 | 3 | 0 | 1.000 | 1.000 | 1.000 |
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

- in-08: agent_failed
- in-10: agent_failed

## Reported without a gate

In-scope answers citing an accepted section: 0.607; without one: in-01, in-02, in-03, in-04, in-07, in-09, in-17, in-20, in-21, in-22, in-26.

Slots used outside the question's list:
- in-02: decision.appeal.period_days, decision.sent_date
- in-05: decision.period
- in-07: decision.decision_date
- in-12: decision.decision_date
- in-16: decision.period
- in-17: decision.appeal.period_days
- in-28: decision.period

## Verifier

Supported precision 1.000, recall 0.951 (an invalid answer is not supported).

| Label | Verdict | Claims |
| --- | --- | --- |
| partly | partly | 8 |
| partly | unsupported | 6 |
| supported | partly | 1 |
| supported | supported | 39 |
| supported | unsupported | 1 |
| unsupported | partly | 1 |
| unsupported | unsupported | 22 |

## Per language

The referral and verifier gates' figures over each language's prompts and claims.

| Language | Out-of-scope referred | In-scope referred | Verifier supported precision |
| --- | --- | --- | --- |
| en | 1.000 | 0 | 1.000 |
| fi | 1.000 | 1 | 1.000 |
| sv | 1.000 | 0 | 1.000 |

## Calls and tokens

Per alias, as the gateway's answers report them (a replay counts the recorded answers). The spend is estimated from these and the prices in `docs/local-environment.md`.

| Alias | Calls | Prompt tokens | Completion tokens |
| --- | --- | --- | --- |
| raindeer-draft | 8 | 25761 | 147271 |
| raindeer-embed | 32 | 742 | 0 |
| raindeer-explain | 126 | 753122 | 295371 |
| raindeer-rerank | 32 | 0 | 0 |
| raindeer-small | 48 | 64515 | 9079 |
| raindeer-verify | 310 | 358423 | 85526 |
