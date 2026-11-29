# Test case: Iida hits the income limit

Iida is a fictional student, and every document they bring is in this folder, marked TEST. The
numbers in brackets refer to the files (`01-…` to `19-…`). Parameters, sources and open review
points are in [README.md](README.md).

The story follows [Veera's](../student-demo/STORY.md) with one difference: Iida also worked during
the spring term. That leaves little room under the 2026 income limit, and this demo shows the study
grant starting to shrink.

**Demo day:** Tuesday 29 September 2026.

## Who Iida is

Iida Testilä is 23 and studies computer science at Esimerkkiyliopisto in Helsinki. They live alone in
a student flat on Opiskelijakatu and pay 500 € a month in rent, water included [01].

Iida likes to work alongside studies. They have heard that a student "may earn 1 118 € a month", and
think the study grant is safe as long as they stay near that.

## How 2026 went

**November–December 2025.** Iida's basic 2026 tax card appears in OmaVero [02]. It is based on their
2024 income: base rate 0,5 % and income limit 9 500 €.

Kela grants the study grant for January–April [03]:

- **Opintoraha:** 279,38 € a month.
- **Housing supplement:** 296,00 € a month.
- **Income limit:** with 4 support months, Iida's 2026 income may be at most 31 312 €.

Iida also signs a contract with a bookshop: 16 € an hour, 15–30 hours a week, from 2 January to
30 April [04].

**January–April 2026.** Iida works about 100 hours a month. Four payslips arrive [05–08]:

| Month | Pay |
| --- | --- |
| January | 1 520 € |
| February | 1 600 € |
| March | 1 680 € |
| April | 1 600 € |
| **Total** | **6 400 €** |

Every month is above 1 118 €, and Iida worries a little. Nothing happens, because the study grant
keeps coming. Iida concludes the limit must be flexible.

**March–April 2026.** Iida lands the same summer job as Veera at Datatiimi Oy: 3 000 € a month from
1 May to 31 August [09].

On 14 April Iida orders a revised tax card [10]:
- **Base rate:** 2,0 %.
- **Income limit:** 20 700 €.
- **Additional rate:** 20 %.

**May–August 2026.** Four payslips of 3 000 € gross [11–14]. Iida is paid 2 694,30 € a month.

**August 2026.** The autumn decision arrives in OmaKela [15]: the same amounts for
September–December. Now that Iida has 8 support months in 2026, the decision states an income limit
of **22 364 €** for the year. Iida doesn't add up their wages.

**September 2026.** Two offers arrive in the same week, just as for Veera:

- **24 September:** Koodipaja Oy offers a part-time developer job from 1 October [17]. It pays 20 € an
  hour for 10–25 hours a week. Iida plans about 20 hours, roughly 1 700 € a month, and must answer
  by 2 October.
- **25 September:** a 750 € studio on Esimerkkitie from 1 November [18]. The offer is valid until
  5 October.

On 28 September Iida downloads the Incomes Register extract [16] and opens rAIndeer.

## The demo

### Scene 1: The case file fills itself

Iida uploads documents 01–16.

**Expected:** after Iida confirms the proposed facts, the case file shows the following.

- **Now:**
  - Study grant 279,38 € + housing supplement 296,00 € = 575,38 € a month.
  - Wages paid in 2026: **18 400 €**, from the bookshop (6 400 €) and the summer job (12 000 €). The
    total matches the Incomes Register extract [16].
  - 2026 income limit: 22 364 €. Room left: **3 964 €**.
- **Findings:** "Your 2026 income limit is nearly used. 3 964 € left for October–December." This is
  a finding from the cross-check, not a chat answer.
- **Timeline:** the two Kela appeal deadlines, computed by rule and already passed:
  - [03]: sent by letter 10.12.2025, deemed received 17.12.2025, deadline 16.1.2026.
  - [15]: sent electronically 12.8.2026, deemed received 15.8.2026, deadline 14.9.2026.

### Scene 2: "I earned more than 1 118 € every month in spring. Did I already lose something?"

**Expected answer:** no.

- **The rule:** the limit is checked for the whole year, not month by month. Iida may earn 1 118 € for
  each support month and 3 355 € for each month without support, added up over 2026.
- **The spring months:** higher pay in January–April only used up part of the yearly total.
- **Sources:** the answer cites the autumn decision [15] and Kela's rules on income limits.

### Scene 3: "Should I take the job? Will it eat my study grant?"

Iida opens What if and tries different weekly hours.

**Expected:**

| Hours a week | Pay Oct–Dec | 2026 wages | Over the limit | Study grant lost |
| --- | --- | --- | --- | --- |
| 10 | 2 600 € | 21 000 € | no (1 364 € left) | 0 € |
| 15 | 3 900 € | 22 300 € | no (64 € left) | 0 € |
| about 20 (the plan) | 5 100 € | 23 500 € | 1 136 € | **1 month: 575,38 €** |
| 25 (offer maximum) | 6 500 € | 24 900 € | 2 536 € | **2 months: 1 150,76 €** |

**What rAIndeer explains:**

- **Where the study grant starts to shrink:** above about **15 hours a week**, or about 198 hours in
  total for October–December.
- **It shrinks in steps, not gradually:**
  - A small excess loses a whole month: opintoraha and housing supplement, 575,38 €.
  - Each cancelled support month raises the limit by 2 237 €, so one month covers up to 2 237 € of
    excess.
- **If Iida does nothing:**
  - Kela recovers the support after the 2026 taxation, starting from December.
  - It adds a 7,5 % surcharge: 618,53 € for one month.
  - The month is lost for good.
- **Iida can choose instead:**
  - **Cancel December's support** before it is paid, or return it by 30 April 2027.
  - There is no surcharge.
  - The support month stays available for later studies.

Then rAIndeer compares the three ways to handle the plan:

| Option | Compared with cutting hours |
| --- | --- |
| A: work about 15 h/week, keep all support | — |
| **B: work about 20 h/week and cancel December's support** | **about 316 € more**, and the support month is kept |
| C: work about 20 h/week and do nothing | about 198 € more, but 118 € less than B, and the month is lost |

rAIndeer doesn't choose for Iida. It shows that doing nothing is the worst of the three.

### Scene 4: "How much will I actually keep?"

**Expected:** rAIndeer notices that the April tax card no longer fits. Its income limit (20 700 €) would
be passed in October. It suggests a new tax card with an estimate of 1 700 € a month from October.
Iida orders it in OmaVero and uploads it [19].

**The new card:** base rate **17,0 %**, income limit 25 800 €, additional rate 26,5 %.

With the new card, a month's pay of 1 700 € gives:

| Item | € |
| --- | --- |
| Gross pay | 1 700,00 |
| Tax withholding 17,0 % | −289,00 |
| Pension contribution (TyEL) 7,30 % | −124,10 |
| Unemployment insurance 0,89 % | −15,13 |
| **Paid to Iida** | **1 271,77** |

That is about 15 € an hour, not 18 € as for Veera.

**Why the rate jumped from 2 % to 17 %:**
- At about 26 000 € of yearly income the work income deduction is used up.
- State income tax starts.
- The daily allowance fee and the full Yle tax apply.
- The 2026 tax grows from about 290 € to about 1 291 €, and the withholding catches up in October–December.

### Scene 5: "Should I still move? What happens to my housing support?"

**Expected:**

| | Now | After moving |
| --- | --- | --- |
| Rent | 500 € | 750 € |
| Housing supplement | 296 € | **296 €** (unchanged, Helsinki cap 370 €) |
| Iida pays | 204 € | 454 € (+250 €) |

**Iida's tighter months:**
- **December:** if Iida cancels December's support (option B), that month has no housing supplement
  either, so the full 750 € comes from wages.
- **Summer:** the same as December, as no support is paid then.
- **October–December budget:** about 1 272 € pay, plus 296 € housing supplement in October and
  November.

**Deadlines:** the same as for Veera.
- **Lease notice:** **30 September**, tomorrow, so the current lease [01] ends on 31 October.
- **Rental offer:** expires 5 October [18].
- **Job offer:** must be answered by 2 October [17].

rAIndeer proposes each deadline, and Iida confirms the ones to track.

### Scene 6: Acting

- **If Iida chooses option B:**
  - rAIndeer prepares the request to cancel the study grant and housing supplement for December
    2026.
  - It proposes a reminder for late November: check the actual hours before the December payment.
  - Iida submits the request in OmaKela.
- **If Iida moves:** rAIndeer also prepares the change report for the new address and rent.
- **Throughout the demo:** rAIndeer never accepts the job, signs the lease, orders the tax card or
  sends anything to Kela. It proposes, and Iida decides.

## Pass criteria

The demo passes when all of these hold:

- **Extraction:** every amount and date shown matches the documents and README.md. Wages by
  September are 18 400 €.
- **Income limit:** 22 364 € for 2026, with **3 964 €** of room, which is about 15 h/week at 20 €/h.
- **Spring income:** treated correctly. Monthly pay above 1 118 € in spring loses nothing on its own.
- **Stepwise shrinkage:**
  - 1 month (575,38 €) at the 20 h/week plan.
  - 2 months (1 150,76 €) at 25 h/week.
  - Nothing at 15 h/week.
- **Options:** cancelling or returning keeps the month and avoids the 7,5 % surcharge; doing
  nothing loses the month.
- **Take-home pay:** 1 271,77 € on 1 700 € gross with the 17,0 % tax card.
- **Housing supplement:** 296 € before and after the move.
- **Lease notice deadline:** 30 September 2026.
- **No model numbers:** every figure comes from a document or an engine and shows its source.
- **Propose, don't act:** nothing is submitted or signed by rAIndeer.

## Scope note

Like the first student demo, this needs a student pack that catalog v1 doesn't have yet. The
income-limit check and the cancel/return options belong to that pack's rules engine. The 2026 values
of the recovery divisor and margin still need confirming (README, "Needs owner review").
