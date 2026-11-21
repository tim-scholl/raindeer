# ADR-0034: The study grant's annual income limit

- Status: Accepted (owner, 2026-11-21)
- Date: 2026-11-21

## Context

Students are the product concept's second vertical ("a student pack", `docs/product-concept.md`,
"One life situation for the MVP"). Their most common money problem is the study grant's annual
income limit: a student who earns more in a calendar year than the limit for the months they
took aid has aid recovered with a 7,5 % surcharge two years later, unless they cancel months in
advance or return them by 30 April of the following year. Kela publishes the rule, the limits for
2025 and 2026, the recovery table and worked examples (snapshots in
`evals/fixtures/reference/kela/opintotuki-*.txt`, read 2026-11-21).

The case file already has what the calculation needs except the aid itself: confirmed income per
payment month (`income.earned_monthly_gross`, `income.other_monthly`, from payslips and the
Incomes Register extract), external parameter sources with snapshots (ADR-0021 amendment
2026-11-10), traces whose steps may cite an external source (ADR-0028), findings as kind and
payload (ADR-0011) and proposed deadlines with a Track flow (ADR-0018). The Incomes Register
extract records Kela's payments as `benefit` rows without naming the benefit, so the study grant
can't be told from other Kela payments by extraction alone; changing the extraction schema would
change every recorded intake request.

Phase 12 must reach a demoable state quickly, with no model call and no recorded request changed.

## Decision

1. **A pure engine module outside the benefit list.** `engines/rules/study_aid.py` computes, for
   one calendar year: the annual income limit (1 118 EUR per aid month, 3 355 EUR per month
   without aid), the income counted, the excess, the months Kela would recover (one per started
   2 237 EUR over the limit once the excess is above the 374 EUR tolerance, from the last aid
   month backwards) and their amount with the 7,5 % surcharge, and the fewest months to give up
   to stay within the limit, the smallest months first. It reuses `TraceStep` with external
   citations. The study grant does not become a `BenefitCode`: that enum is part of the
   extraction schema, so extending it would change recorded intake requests.
2. **The aid is the student's own entry.** A new periodic fact `benefits.study_aid_monthly` (EUR
   a month: study grant and housing supplement together, per month) is written by a new user
   command `record_study_aid` for the months of one year. A month with an amount above zero is an
   aid month. A month up to the current one counts as paid; a later month as planned.
3. **Income counted per payment month:** confirmed `income.earned_monthly_gross` plus
   `income.other_monthly` less the aid recorded for that month (not below zero), since the
   extract's Kela rows include the aid and Kela leaves the study grant and the housing supplement
   out. A month before the current one without an earned-income fact counts as zero; the current
   month and later months without one are an estimate at the latest month's confirmed earned
   income, shown as such, which the preview lets the student change.
4. **Computed on read, no new table.** `GET /v1/study-aid` serves the year's result and
   `POST /v1/study-aid/preview` a hypothetical one (expected pay for the remaining months, months
   given up); neither writes. `recompute_benefits` also settles a finding of a new kind,
   `income_limit_at_risk`, when the projected excess is above the tolerance, and proposes the
   return deadline it points to.
5. **The return deadline in the deadline table,** as a fixed date (30 April of the following
   year, as Kela states it, not rolled to a business day), rule id `study_aid.voluntary_return`,
   kind `other`, with Kela's page as its `LegalSource` (no corpus anchor). `LegalSource` then
   covers an authority's published instruction as well as a statute section.
6. **Parameters from Kela's page,** as external entries in `corpus/parameters.yaml`, valid
   2025-01-01 to 2027-01-01 as the page states. Opintotukilaki isn't added to the corpus in this
   phase, so retrieval and the agents' recorded requests stay as they are.

## Consequences

- Students get the calculation, a Now finding with a deadline to track, and a what-if on their
  pay, with every amount from an engine and every rule cited.
- The aid months are typed in by the student; a study grant decision as a document type
  (extraction, prompts, golden cases) is a later step.
- The citations point at Kela's pages, not the act; adding opintotukilaki to the corpus later
  means new chunks, a retrieval eval run and possibly new agent recordings.
- The limits change in 2027 (an amendment is proposed from 1.8.2027); a new period needs a new
  snapshot and parameter rows.
- The engine ignores the special rules for the year studies start or end, months with only a
  student loan, and income from abroad; the card says so.

## Alternatives considered

- A `BenefitCode` for the study grant on the Benefits list: changes the extraction schema and
  every recorded intake request.
- Extracting the aid from the Incomes Register's benefit label: a prompt and schema change,
  recorded again with an eval run.
- Opintotukilaki in the corpus with chunks: embeddings, a retrieval eval run and a risk to the
  agents' recordings, for citations Kela's pages already give.
- Storing the result in a table: a migration for a value the engine computes in milliseconds.
