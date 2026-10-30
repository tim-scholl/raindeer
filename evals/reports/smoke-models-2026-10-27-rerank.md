# Model smoke report 2026-10-27

TEST: every input is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-10-27T12:55:29+02:00. Aliases: raindeer-rerank.

Required checks decide the exit code; informational ones inform the model choice. An error is a model call that failed (its class is shown), not a wrong answer.

## Summary

| Alias | Required | Informational |
| --- | --- | --- |
| raindeer-rerank | 2/2 pass | — |

## Checks

| Alias | Check | Level | Result | Reason | Latency (s) | Attempts | Retries |
| --- | --- | --- | --- | --- | --- | --- | --- |
| raindeer-rerank | rerank_finnish | required | pass | order [2, 0, 1], expected 2 first; 3 hit(s), expected 3; scores 2: 0.496, 0: 0.009, 1: 0.000 | 0.21 | 1 | 0 |
| raindeer-rerank | rerank_swedish | required | pass | order [1, 2], expected 1 first; 2 hit(s), expected 2; scores 1: 0.977, 2: 0.005 | 0.09 | 1 | 0 |
