# Test case: Veera's autumn decision

 Veera is a fictional student, and every document they bring is in
this folder, marked TEST. The numbers in brackets refer to the files (`01-…` to `13-…`). Parameters,
sources and open review points are in [README.md](README.md).

**Demo day:** Tuesday 29 September 2026.

## Who Veera is

Veera Testilä is 22 and studies computer science at Esimerkkiyliopisto in Helsinki. They live alone
in a small student flat on Opiskelijakatu and pay 500 € a month in rent, water included [01].

Veera lives on the study grant during term time and works in the summer. They have never read a
Kela decision to the end. They know there is "some income limit", but not what it is.

## How 2026 went

**December 2025.** Veera applies for the study grant for the spring term. Kela's decision arrives by
letter on 10 December [02]. For January–April Veera gets:

- **Opintoraha:** 279,38 € a month.
- **Housing supplement (asumislisä):** 296,00 € a month.
- **Student loan guarantee:** 850 € a month, which Veera doesn't use.

The decision also says, in a paragraph Veera skips, that with 4 support months in 2026, Veera's
income for the year may be at most 31 312 €.

**March 2026.** Veera lands a summer job at Datatiimi Oy: a fixed-term contract from 1 May to
31 August at 3 000 € a month [03].

**April 2026.** The employer asks for a tax card. Veera orders a revised one in OmaVero and gets:

- **Base rate:** 0,5 %.
- **Income limit:** 14 300 €.
- **Additional rate:** 20 % [04].

Veera is surprised by how low the rate is, but doesn't ask why.

**May–August 2026.** Four payslips arrive, each 3 000 € gross [05–08]. Each month 15,00 € goes to tax,
and 245,70 € to the pension and unemployment insurance contributions. Veera is paid 2 739,30 € a month.

**August 2026.** Veera applies for the study grant for the autumn term. The decision arrives in
OmaKela on 12 August [09], with the same amounts for September–December.

One line has changed without Veera noticing. With 8 support months in 2026, the income limit for the
year has dropped to **22 364 €**.

**September 2026.** The study grant is paid again on 1 September. Then, in the last week of the
month, two things happen at once:

- **24 September:** Koodipaja Oy offers Veera a part-time developer job from 1 October [11]. It pays
  20 € an hour for 10–25 hours a week. Veera must answer by 2 October.
- **25 September:** a landlord offers a nicer studio on Esimerkkitie from 1 November [12]. It costs
  750 € a month and needs a 1 500 € deposit. The offer is valid until 5 October.

Veera wants both, but is afraid of two things:

- the job could cost them the study grant;
- the flat could cost more than they can afford.

On 28 September Veera downloads an Incomes Register extract from OmaVero [10] and opens rAIndeer.

## The demo

### Scene 1: The case file fills itself

Veera uploads documents 01–10.

**Expected:** each document is classified and extracted, and Veera reviews the proposed facts and
confirms them. The case file then shows:

- **Now:**
  - Study grant 279,38 € + housing supplement 296,00 € = 575,38 € a month, from decisions [02] and [09].
  - Income in 2026 so far: 12 000 €, from the payslips and the Incomes Register extract.
  - The 2026 income limit: 22 364 €.
- **Timeline:** one past appeal deadline per Kela decision, computed by rule and shown as passed:
  - [02]: sent by letter 10.12.2025, deemed received 17.12.2025, deadline 16.1.2026.
  - [09]: sent electronically 12.8.2026, deemed received 15.8.2026, deadline 14.9.2026.
- **Your file:** rent 500 €, Helsinki, living alone, studying full time. Each value shows its source.

### Scene 2: "Should I take the job, or will it eat my study grant?"

Veera asks in chat, scoped to the autumn decision.

**Expected answer.** Taking the job doesn't affect the 2026 study grant at the offered hours:

- **The limit:** Veera's 2026 income limit is 8 × 1 118 € + 4 × 3 355 € = 22 364 €. The summer
  months were not support months, so each of them allows 3 355 €.
- **Room left:** Veera has earned 12 000 €. Pay received in October–December can therefore be up
  to 10 364 € before the limit is exceeded.
- **Not counted:** the study grant and the housing supplement are not counted as income.
- **If it were exceeded:** Kela would recover support for the excess months, housing supplement
  included, with a 7,5 % surcharge. Veera could avoid that by cancelling months or returning support
  by 30 April 2027.

The answer cites the decision [09] and Kela's rules on income limits. The amounts come from the rules
engine, not from the model.

### Scene 3: "How much can I work without losing anything?"

Veera opens What if and tries different weekly hours.

**Expected:**

| Hours a week | Pay Oct–Dec | 2026 income | Room under the limit |
| --- | --- | --- | --- |
| 10 | about 2 600 € | 14 600 € | 7 764 € |
| 20 (the plan) | 5 100 € (1 700 €/month) | 17 100 € | 5 264 € |
| 25 (offer maximum) | about 6 500 € | 18 500 € | 3 864 € |
| about 40 | 10 364 € | 22 364 € | 0 € (518 hours in total) |

Even the offer's maximum hours stay under the limit.

The scenario also flags 2027. At 1 700 € a month all year, the job alone brings 20 400 €. With
9 support months the 2027 limit would be 20 127 €, so another summer job on top would exceed it. The
scenario suggests planning the 2027 support months early.

### Scene 4: "How much will I actually keep?"

**Expected:** rAIndeer notices that the summer tax card no longer fits. Its income limit of 14 300 €
would be passed in October, and above it 20 % would be withheld. It suggests ordering a new tax card
in OmaVero, with an estimate of 1 700 € a month from October. rAIndeer doesn't order it; Veera does.

Veera orders the card and uploads it [13]: base rate 1,5 %, income limit 19 400 €. The new rate takes
into account the 61,40 € already withheld this year.

With the new card, a month's pay of 1 700 € gives:

| Item | € |
| --- | --- |
| Gross pay | 1 700,00 |
| Tax withholding 1,5 % | −25,50 |
| Pension contribution (TyEL) 7,30 % | −124,10 |
| Unemployment insurance 0,89 % | −15,13 |
| **Paid to Veera** | **1 535,27** |

That's about 18 € an hour. rAIndeer also explains why the tax rate is so low: the work income
deduction cancels almost all income tax at this income level. What Veera really pays from wages is
the pension and unemployment insurance contributions, about 8 %.

### Scene 5: "Now that I earn more, should I move? What happens to my housing support?"

Veera starts a "move or rent change" scenario with the rental offer [12].

**Expected:**

| | Now | After moving |
| --- | --- | --- |
| Rent | 500 € | 750 € |
| Housing supplement | 296 € | **296 €** (unchanged) |
| Veera pays | 204 € | 454 € (+250 €) |

The housing supplement doesn't grow:

- It is 80 % of housing costs, but in Helsinki housing costs only count up to 370 € a month.
- Veera's current rent is already above that cap, so the whole 250 € increase falls on Veera.
- The supplement is paid only for support months, so from May to August Veera pays the full 750 €.

With the job, Veera's October–December month would look like this: 1 535,27 € pay, about 275 € study
grant after tax, and 296 € housing supplement. That is about 2 106 € before rent. The move is
affordable during term, but tight in a summer without work.

Finally, rAIndeer surfaces a **deadline for tomorrow**:

- **Why:** the current lease has a one-month notice period counted from the end of the month [01].
  To move on 1 November without paying two rents in November, Veera must give notice by
  **30 September**. The lease then ends on 31 October.
- **Also due:** the rental offer expires on 5 October [12], and the job offer must be answered by
  2 October [11].
- **What rAIndeer proposes:** these as deadlines to track. Veera confirms each one.

### Scene 6: Acting

**If Veera decides to move,** rAIndeer prepares a change report to Kela (new address and rent from
1 November 2026). Veera reviews it and submits it in OmaKela, then marks it as submitted.

**Throughout the demo:**
- **rAIndeer never acts on Veera's behalf:** it doesn't accept the job, sign the lease, give
  notice or order the tax card.
- **It proposes, and Veera decides.**

## Pass criteria

The demo passes when all of these hold:

- **Extraction:** every amount and date shown matches the documents and the table in README.md.
- **No model numbers:** no figure in an answer comes from the model; each comes from a document or
  an engine and shows its source.
- **Income limit:** 22 364 € for 2026, with 10 364 € of room after the summer job.
- **Housing supplement:** 296 € both before and after the move.
- **Take-home pay:** 1 535,27 € on 1 700 € gross with the new tax card.
- **Lease notice deadline:** 30 September 2026, shown as a proposed deadline that Veera confirms.
- **Propose, don't act:** nothing is submitted or signed by rAIndeer.

## Scope note

This scenario needs a student pack that the MVP catalog doesn't have yet: study grant and housing
supplement rules, and tax cards. The current catalog v1 covers the unemployed renter. Read this test
case as the target for that pack.
