# Retrieval eval questions

`questions.yaml` holds the golden questions for the retrieval eval (task 5.6, ADR-0021). Each one
is an everyday question with the sections of the corpus that answer it. Task 5.13's runner asks
each question at every stage (FTS, vector, fused, reranked) and scores recall@1/5/10 and MRR per
stage and language. The gate is recall@5 ≥ 0.9 on the 30 Finnish questions with the reranked
pipeline. The Swedish questions are reported separately and are not part of the gate.

The agent drafted the questions from the recorded Finlex fixtures
(`evals/fixtures/corpus/finlex/`). The owner signs them off before the search is tuned (task
5.13). After that they are not changed to fit results. Status: **signed off by the owner on
2026-10-29**, version 2026-10-29, after the review below.

## Format

```yaml
version: "2026-10-27"          # the question set's version, cited by the report
questions:
  - id: fi-09                  # fi-NN for Finnish, sv-NN for Swedish
    language: fin              # fin | swe: the language asked in and searched
    as_of: 2026-10-27          # the date the question is asked on; search filters by it
    question: Asumistukipäätös tuli kirjeenä. Mistä päivästä valitusaika alkaa kulua?
    tags: [cross_act]          # optional: definition, cross_act, past
    reason: One line on why these sections answer it.
    accepted:                  # any one of these in the results is a hit
      - statute: 938/2014
        section: "35"          # the section key: "35", "20a"; put keys in quotation marks (YAML reads 35 as an int)
        quote: seitsemäntenä päivänä sen päivän jälkeen, jona päätös on postitettu
```

`quote` holds words of the accepted section's heading or text as it read on `as_of`, in the
question's language. These are the words that decide the mapping. The reason paraphrases them in
English.

## Rules

- Questions use a user's everyday words, not the statute's wording. Most are on the four benefit
  and procedure acts (434/2003, 938/2014, 1412/1997, 48/2026). Every act in the corpus gets at
  least one.
- `past` questions are asked on an earlier date, when an accepted section read differently from
  today. Only `past` questions use an earlier `as_of`; the others use the set's current date.
- `cross_act` questions accept sections of more than one act. Among them is an appeal under
  938/2014 whose start hallintolaki also governs (fi-09).
- `definition` questions ask what a word in the act means.
- An accepted section must answer the question correctly on its own. A section that only points
  to another act, or gives a rule another section overrides, is not accepted.

`backend/tests/evals/test_eval_retrieval_questions.py` checks all of this against the fixtures.
It builds 5.4's section history (`corpus.history`) and requires each accepted section to be in
force and not repealed on `as_of`, with the quote among its words. Each `past` question needs an
accepted section whose wording on `as_of` differs from the current one. The test also checks the
counts, the act spread and the tags.

## The set (version 2026-10-29)

| Act | Finnish | Swedish |
| --- | --- | --- |
| 938/2014 laki yleisestä asumistuesta | fi-01–fi-09 (fi-09 cross-act) | sv-01–sv-03 |
| 1412/1997 laki toimeentulotuesta | fi-10–fi-16 | sv-04 |
| 48/2026 yleistukilaki | fi-17–fi-21 | sv-05 |
| 434/2003 hallintolaki | fi-22–fi-26, also in fi-09; fi-16 is answered here | sv-06 |
| 13/2003 laki sähköisestä asioinnista viranomaistoiminnassa | fi-27, fi-28 | |
| 731/2001 laki Kansaneläkelaitoksesta | fi-29, also in fi-09, fi-23 | |
| 150/1930 laki säädettyjen määräaikain laskemisesta | fi-30 | sv-07 |

- **Past:** fi-07 (938/2014 § 18 on 1.6.2024, before the "erityisestä syystä" exception), fi-08
  and sv-03 (938/2014 § 13 on 1.6.2023, when the key held the 300 € earned-income deduction; today
  it holds income from assets), fi-15 (1412/1997 § 14 on 1.6.2016, when the municipality granted
  toimeentulotuki), fi-27 (13/2003 § 19 on 1.6.2025, when electronic delivery needed consent).
- **Definition:** fi-02 (ruokakunta), fi-03 and sv-02 (avopuoliso), fi-11 (perhe), fi-12 (perusosa).
- **Cross-act:** fi-09.

## Review decisions (2026-10-29)

Reviewed by Olli (Finnish speaker, not a lawyer) against the fixture text. These are retrieval
mappings, not legal interpretation.

The Finnish questions read as everyday questions. Changes:

1. **fi-29 is narrowed to 731/2001 § 20 a** and loses its `cross_act` tag. 13/2003 § 19 alone
   gives the third day, which is wrong for Kela's decisions. The question now asks "Monentenako
   päivänä sen katsotaan tulleen perille?" instead of the legal "katsotaan saaduksi".
2. **fi-16 drops 1412/1997 § 24** and loses its `cross_act` tag. § 24 says the decision can be
   contested under hallintolaki but has no time limit; only 434/2003 § 49 c answers "how long".
3. **fi-09 is kept as is.** All three sections give the seventh day for a letter.
4. **fi-23 is kept as is.** § 22 a makes hallintolaki § 45 apply to Kela's decisions, which
   answers whether a decision without reasons is allowed.
5. **fi-13 is kept as is.** § 2 a says the basic amount is reduced under § 10, which answers the
   yes/no question.
6. **fi-01 is kept to § 35 only.** § 40 is about annulling a final decision and § 37 about a late
   appeal; neither has the 30 days. The reranker ranking § 40 first is a finding for 5.13b's misses.
7. **150/1930 § 5 is kept as is.**
8. **938/2014 § 34: no change to the set.** The outdated reference to 586/1996 matters for the
   explanation step, not for retrieval.
9. **fi-19 is rewritten to ask about rental income and accepts only 48/2026 § 17.** § 15 applies
   the unemployment security act's adjustment to pay from work, so the 311 € in § 17 may be the
   wrong answer for "tienata"; the old question was ambiguous.
10. **731/2001 § 20 a: no change to the set.** The fixture confirms 13/2003 § 19's third-day rule
    is now in its third subsection, so "19 §:n 2 momentissa" is an outdated reference in the
    statute itself. Handled like item 8.
