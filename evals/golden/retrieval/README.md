# Retrieval eval questions

`questions.yaml` holds the golden questions for the retrieval eval (task 5.6, ADR-0021). Each one
is an everyday question with the sections of the corpus that answer it. Task 5.13's runner asks
each question at every stage (FTS, vector, fused, reranked) and scores recall@1/5/10 and MRR per
stage and language. The gate is recall@5 ≥ 0.9 on the 30 Finnish questions with the reranked
pipeline. The Swedish questions are reported separately and are not part of the gate.

The agent drafted the questions from the recorded Finlex fixtures
(`evals/fixtures/corpus/finlex/`). The owner signs them off before the search is tuned (task
5.10). After that they are not changed to fit results. Status: **not signed off** (`STATUS.md`,
"Needs owner review").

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

`backend/tests/evals/test_eval_retrieval_questions.py` checks all of this against the fixtures.
It builds 5.4's section history (`corpus.history`) and requires each accepted section to be in
force and not repealed on `as_of`, with the quote among its words. Each `past` question needs an
accepted section whose wording on `as_of` differs from the current one. The test also checks the
counts, the act spread and the tags.

## The set (version 2026-10-27)

| Act | Finnish | Swedish |
| --- | --- | --- |
| 938/2014 laki yleisestä asumistuesta | fi-01–fi-09 (fi-09 cross-act) | sv-01–sv-03 |
| 1412/1997 laki toimeentulotuesta | fi-10–fi-16 (fi-16 cross-act) | sv-04 |
| 48/2026 yleistukilaki | fi-17–fi-21 | sv-05 |
| 434/2003 hallintolaki | fi-22–fi-26, also in fi-09, fi-16 | sv-06 |
| 13/2003 laki sähköisestä asioinnista viranomaistoiminnassa | fi-27, fi-28, also in fi-29 | |
| 731/2001 laki Kansaneläkelaitoksesta | fi-29, also in fi-09, fi-23 | |
| 150/1930 laki säädettyjen määräaikain laskemisesta | fi-30 | sv-07 |

- **Past:** fi-07 (938/2014 § 18 on 1.6.2024, before the "erityisestä syystä" exception), fi-08
  and sv-03 (938/2014 § 13 on 1.6.2023, when the key held the 300 € earned-income deduction; today
  it holds income from assets), fi-15 (1412/1997 § 14 on 1.6.2016, when the municipality granted
  toimeentulotuki), fi-27 (13/2003 § 19 on 1.6.2025, when electronic delivery needed consent).
- **Definition:** fi-02 (ruokakunta), fi-03 and sv-02 (avopuoliso), fi-11 (perhe), fi-12 (perusosa).
- **Cross-act:** fi-09, fi-16, fi-29.

## For the owner's review

These are mappings the agent chose. They are not legal interpretation; each needs a decision:

1. **fi-29 accepts 13/2003 § 19 (third day) next to 731/2001 § 20 a (seventh day).** For Kela's
   decisions, § 20 a overrides § 19, and a hit on § 19 alone would point at the wrong day. Is it
   kept as accepted, or is fi-29 narrowed to § 20 a (and lose its `cross_act` tag)?
2. **fi-16 accepts 1412/1997 § 24, which only points to hallintolaki.** The 30 days are in
   434/2003 § 49 c. Is a hit on § 24 alone enough?
3. **fi-09 accepts three sections for the delivery day.** These are 938/2014 § 35, 434/2003 § 59
   and 731/2001 § 20 a. § 35 is the act's own rule; the other two are the general rules for
   delivery.
4. **fi-23 is a general question ("my application was rejected").** It accepts 731/2001 § 22 a
   (Kela's decisions) next to 434/2003 § 45.
5. **fi-13 accepts 1412/1997 § 2 a next to § 10.** § 2 a's third subsection refers to § 10's
   reduction.
6. **fi-01 accepts only 938/2014 § 35.** It doesn't accept § 37 (a late appeal) or § 40. In
   5.5's live check the reranker put § 40 first for this question.
7. **150/1930 § 5 (fi-30, sv-07) is flagged `validity_uncertain` by 5.4.** The act has one
   consolidated version, so its wordings are dated from that version (9.3.2005). It is in force
   on `as_of` either way.
8. **938/2014 § 34 (not accepted anywhere) still names hallintolainkäyttölaki 586/1996.** That
   act was repealed by 808/2019. The fixtures hold only § 34's original wording, in force since
   1.1.2015 and never amended.
9. **fi-19 accepts 48/2026 § 15 next to § 17.** "Tienata" means pay from work. § 17's 311 €
   needs test counts all income, but § 15 applies the unemployment security act's adjustment
   (soviteltu työttömyysetuus) to yleistuki, and that may be what settles pay from work.
10. **731/2001 § 20 a (fi-29) departs from "19 §:n 2 momentissa" of 13/2003.** Since 14.4.2026
    the third-day rule is in 13/2003 § 19's third subsection, so the reference looks stale in
    the fixture text, like item 8.
