# Retrieval eval 2026-10-29

TEST: synthetic questions over the recorded Finlex fixtures. Suite v1, questions 2026-10-29, mode record, gateway localhost:4000, started 2026-10-29T20:32:53+02:00.

A hit is the wording of an accepted section in force on the question's `as_of`. Recall@n: the share of questions with a hit in the top n; MRR over each stage's whole list, a miss counting 0. The reranked stage is the rerank window in served order.

## Gate

**The gate passes.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| recall@5, Finnish, reranked | 0.967 | ≥ 0.9 | pass |

## Reranked

Every question was reranked.

## Stages, fin

| Stage | Questions | recall@1 | recall@5 | recall@10 | MRR |
| --- | --- | --- | --- | --- | --- |
| fts | 30 | 0.067 | 0.267 | 0.467 | 0.166 |
| vector | 30 | 0.700 | 0.933 | 0.967 | 0.795 |
| fused | 30 | 0.300 | 0.767 | 0.933 | 0.488 |
| reranked | 30 | 0.833 | 0.967 | 0.967 | 0.892 |

## Stages, swe

| Stage | Questions | recall@1 | recall@5 | recall@10 | MRR |
| --- | --- | --- | --- | --- | --- |
| fts | 7 | 0.000 | 0.286 | 0.286 | 0.095 |
| vector | 7 | 0.429 | 1.000 | 1.000 | 0.600 |
| fused | 7 | 0.000 | 0.714 | 1.000 | 0.283 |
| reranked | 7 | 0.714 | 1.000 | 1.000 | 0.833 |

## Questions

Rank of the first accepted wording at each stage; `-` where the stage missed it.

| Question | fts | vector | fused | reranked | Reranked |
| --- | --- | --- | --- | --- | --- |
| fi-01 | - | 1 | 1 | 1 | yes |
| fi-02 | - | 16 | 20 | 18 | yes |
| fi-03 | - | 1 | 4 | 1 | yes |
| fi-04 | 6 | 1 | 2 | 1 | yes |
| fi-05 | - | 1 | 6 | 2 | yes |
| fi-06 | 3 | 1 | 1 | 1 | yes |
| fi-07 | - | 1 | 4 | 1 | yes |
| fi-08 | - | 1 | 5 | 2 | yes |
| fi-09 | 3 | 1 | 1 | 1 | yes |
| fi-10 | 2 | 3 | 2 | 1 | yes |
| fi-11 | 9 | 1 | 3 | 1 | yes |
| fi-12 | 6 | 1 | 1 | 1 | yes |
| fi-13 | 1 | 1 | 1 | 1 | yes |
| fi-14 | 1 | 2 | 1 | 1 | yes |
| fi-15 | - | 3 | 7 | 1 | yes |
| fi-16 | - | 10 | 19 | 5 | yes |
| fi-17 | - | 1 | 6 | 1 | yes |
| fi-18 | 4 | 1 | 1 | 1 | yes |
| fi-19 | - | 2 | 5 | 1 | yes |
| fi-20 | - | 1 | 5 | 1 | yes |
| fi-21 | - | 1 | 4 | 1 | yes |
| fi-22 | - | 1 | 2 | 1 | yes |
| fi-23 | 5 | 1 | 2 | 1 | yes |
| fi-24 | - | 3 | 6 | 2 | yes |
| fi-25 | - | 1 | 6 | 1 | yes |
| fi-26 | 7 | 1 | 1 | 1 | yes |
| fi-27 | - | 1 | 3 | 1 | yes |
| fi-28 | 2 | 1 | 1 | 1 | yes |
| fi-29 | 7 | 2 | 2 | 1 | yes |
| fi-30 | 8 | 5 | 5 | 1 | yes |
| sv-01 | - | 1 | 5 | 1 | yes |
| sv-02 | - | 1 | 4 | 1 | yes |
| sv-03 | - | 1 | 6 | 2 | yes |
| sv-04 | - | 4 | 9 | 1 | yes |
| sv-05 | 3 | 5 | 2 | 3 | yes |
| sv-06 | - | 2 | 4 | 1 | yes |
| sv-07 | 3 | 4 | 2 | 1 | yes |

## Misses

Questions without an accepted wording in the reranked top 5: each accepted section's rank at every stage; `-` where the stage missed it (FTS keeps its top 10, vector its top 50, the reranked stage the rerank window of 20).

| Question | Section | fts | vector | fused | reranked |
| --- | --- | --- | --- | --- | --- |
| fi-02 | 938/2014 § 4 | - | 16 | 20 | 18 |
