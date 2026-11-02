# Student demo 2 documents (TEST)

The same case as [student-demo](../student-demo/README.md), except that this student also worked
alongside studies in January–April. By the end of September 2026 the annual income limit is nearly
used up, so the part-time job offered in the autumn would cut the study grant. The story is in
[STORY.md](STORY.md).

Everything is fictional and marked TEST on every page (red band, footer, watermark). Organisations
are fictional or marked "(TEST)". Business IDs and IBANs carry valid check digits; bank code 9999 is
fictional.

**Persona:** Iida Testilä, 150503A927C (individual number 927, test range 900–999), living in a
student flat in Helsinki (Opiskelijakatu 5 B 18, rent 500 €/month).

As in the first demo, housing support in 2026 is the study grant's housing supplement
(opintotuen asumislisä), not general housing allowance.

## Documents

Already received by the demo date:

| # | File | Document | Key facts |
| --- | --- | --- | --- |
| 01 | `01-vuokrasopimus-opiskelijakatu-5b18.pdf` | Current lease (student flat) | From 1.8.2024; 500,00 €/month incl. water; tenant's notice 1 calendar month, counted from the end of the month |
| 02 | `02-vero-verokortti-2026.pdf` | Basic 2026 tax card (2 pages, the 2nd for the employer) | 22.11.2025; base rate 0,5 %, income limit 9 500 €, additional rate 20,0 %; valid 1.1.2026–31.1.2027 |
| 03 | `03-kela-opintotukipaatos-2025-12-10.pdf` | Kela study grant decision, spring | Sent by letter 10.12.2025; 1.1.–30.4.2026; opintoraha 279,38 €, housing supplement 296,00 €, loan guarantee 850,00 €/month; 2026 income limit with 4 support months: 31 312 € |
| 04 | `04-tyosopimus-osa-aikatyo-kirjakauppa-2026.pdf` | Term-time job contract (bookshop) | Fixed term 2.1.–30.4.2026, 16,00 €/h, 15–30 h/week, signed 15.12.2025 |
| 05–08 | `05-…08-palkkalaskelma-2026-0X-kirjakauppa.pdf` | Payslips January–April | 95 / 100 / 105 / 100 h → 1 520 / 1 600 / 1 680 / 1 600 € gross (6 400 € in total); tax 0,5 % (basic card) |
| 09 | `09-tyosopimus-kesatyo-datatiimi-2026.pdf` | Summer job contract | Fixed term 1.5.–31.8.2026, 3 000 €/month, signed 12.3.2026 |
| 10 | `10-vero-muutosverokortti-2026-04-14.pdf` | Revised tax card for the summer job | 14.4.2026; base rate 2,0 %, income limit 20 700 €, additional rate 20,0 % |
| 11–14 | `11-…14-palkkalaskelma-2026-0X-datatiimi.pdf` | Payslips May–August | 3 000,00 € gross; tax 60,00 (2,0 %), TyEL 219,00, unemployment insurance 26,70; net 2 694,30 € |
| 15 | `15-kela-opintotukipaatos-2026-08-12.pdf` | Kela study grant decision, autumn | Sent to OmaKela 12.8.2026; 1.9.–31.12.2026; same amounts; 2026 income limit with 8 support months: **22 364 €** |
| 16 | `16-tulorekisteriote-2026-01-09.pdf` | Incomes Register extract 1.1.–28.9.2026 | Wages 6 400 + 12 000 = **18 400 €**, 272,00 € withheld; opintoraha and housing supplement for 1–4 and 9/2026 |
| 16b | `16b-tulorekisteriote-raportti-2026-01-08.pdf` | Incomes Register report in the layout of the real "Raportti tulonsaajalle" (`../register.pdf`), 1.1.–31.8.2026 (cover + 5 pages) | Payers Kirjakauppa Esimerkki Oy (January–April: 1 520 / 1 600 / 1 680 / 1 600 €, tax 0,5 %) and Datatiimi Oy (May–August: 3 000 €, tax 60,00); each payment with the 8 income-type rows and a month total. "Maksetut etuudet": Kela's spring payments 2.1., 2.2., 2.3. and 1.4. (opintoraha 279,38, tax 1,40; asumislisä 296,00); the layout of this section is assumed, the template only shows wages |

Arriving now (the demo's decision points):

| # | File | Document | Key facts |
| --- | --- | --- | --- |
| 17 | `17-tyotarjous-ja-sopimusluonnos-koodipaja-2026-09-24.pdf` | Job offer and unsigned contract (2 pages) | From 1.10.2026, 20,00 €/h, 10–25 h/week; reply by 2.10.2026 |
| 18 | `18-vuokrasopimusluonnos-esimerkkitie-8a12.pdf` | Rental offer and unsigned lease (2 pages) | From 1.11.2026, 750,00 €/month incl. water, deposit 1 500 €; offer valid until 5.10.2026 |
| 19 | `19-vero-muutosverokortti-2026-09-29.pdf` | New revised tax card for the part-time job | 29.9.2026; estimate 1 700 €/month for Oct–Dec; base rate **17,0 %**, income limit 25 800 €, additional rate 26,5 % |

The bookshop kept using the basic card for the April pay. The summer employer and Kela used the
April card from May. 283,19 € of tax had been withheld by 29.9.2026 (272,00 from wages, 11,19 from the
opintoraha).

## What the demo should compute (not written in any document)

**Income limit and room:** the 2026 limit is 8 × 1 118 + 4 × 3 355 = 22 364 €. Wages paid by the end
of September are 18 400 €, which leaves **3 964 €** for October–December. At 20 €/h that is about
198 hours, roughly **15 h/week**.

Monthly pay above 1 118 € in January–April did not cost anything on its own. The limit is checked
for the whole year.

**When the study grant starts to shrink:**

| Hours a week | Pay Oct–Dec | 2026 wages | Over the limit | Support months lost | Support lost |
| --- | --- | --- | --- | --- | --- |
| 10 | 2 600 € | 21 000 € | — (1 364 € left) | 0 | 0 € |
| 15 | 3 900 € | 22 300 € | — (64 € left) | 0 | 0 € |
| about 20 (plan, 1 700 €/month) | 5 100 € | 23 500 € | 1 136 € | 1 (December) | 575,38 € |
| 25 (offer maximum) | 6 500 € | 24 900 € | 2 536 € | 2 (November, December) | 1 150,76 € |

**Months lost:** each support month the student cancels or returns raises the limit by
3 355 − 1 118 = **2 237 €**. So one month covers an excess of up to 2 237 €, and two months up to
4 474 €.

**If the student does nothing,** Kela recovers the support after the 2026 taxation:
- Recovery starts from the year's last support month.
- The recovered amount carries a 7,5 % surcharge: 575,38 € → 618,53 € for one month.
- A recovered month is not given back for later use.

**Three ways to handle the 1 700 €/month plan.** Each figure is October–December pay after TyEL and
unemployment insurance, plus December support if kept, minus the year's income tax. `make_student_documents.py`
prints them; only the differences matter.

| Option | Relative result | Support month |
| --- | --- | --- |
| A: cut hours to about 15 h/week, keep all support | baseline (3 150 €) | — |
| **B: work 1 700 €/month and cancel December's support** (or return it by 30.4.2027) | **about 316 € more than A** | kept for later |
| C: work 1 700 €/month and do nothing; Kela recovers December | about 198 € more than A (118 € less than B) | lost |

**Take-home pay with the new tax card (17,0 %):**

| Item | € |
| --- | --- |
| Gross pay | 1 700,00 |
| Tax withholding 17,0 % | −289,00 |
| TyEL 7,30 % | −124,10 |
| Unemployment insurance 0,89 % | −15,13 |
| **Net pay** | **1 271,77** |

The rate jumps from 2 % to 17 % for four reasons:
- The work income deduction is at its maximum (3 430 €, reached at about 19 060 € of wages).
- Taxable income passes 22 000 €, where the state tax's 19 % bracket starts.
- The daily allowance fee applies because wages are above 17 255 €.
- The Yle tax reaches its 160 € cap.

The 2026 tax rises from about 290 € (April estimate) to about 1 291 €.

**Moving to the 750 € flat:** the same as in the first demo. The housing supplement stays 296 €
(the Helsinki cap is 370 €), the student's own share rises from 204 € to 454 €, and notice must be given by
**30.9.2026**. If December's support is cancelled (option B), December has no housing supplement
either, so the whole 750 € is the student's own cost that month.

## Parameters and sources

The same 2026 parameters as [student-demo](../student-demo/README.md#parameters-and-sources), plus:

| Rule | Value | Source |
| --- | --- | --- |
| Recovery for excess income | Each started 2 080 € of excess recovers one support month's opintoraha and housing supplement, starting from the year's last support month. No recovery if the excess is at most 348 €. 7,5 % surcharge | Opintotukilaki (65/1994) 27 § 4–5 mom ([Finlex, version 26.6.2026](https://www.finlex.fi/fi/laki/ajantasa/1994/19940065)) |
| Voluntary return | Restores the support month; recovery does not | Opintotukilaki 7 b § ([Finlex](https://www.finlex.fi/fi/laki/ajantasa/1994/19940065)) |
| Cancelling or returning | Raises the limit; return 2026 support by 30.4.2027 | [Kela](https://www.kela.fi/web/selkokieli/tulot-vaikuttavat-opintotukeen) |
| 2026 basic tax cards | In effect from the start of January; first in OmaVero 22.11.2025 | [Vero press release](https://vero.fi/tietoa-verohallinnosta/uutishuone/lehdist%C3%B6tiedotteet/2025/ensi-vuoden-verokortit-ensimm%C3%A4isill%C3%A4-omaverossa-lauantaina--omaveron-k%C3%A4ytt%C3%A4j%C3%A4t-saavat-paperisen-verokortin-viimeist%C3%A4-kertaa/) |

## Needs owner review

Everything listed for [student-demo](../student-demo/README.md#needs-owner-review), plus:

- **The 2026 recovery amounts.** The law's euro amounts (2 080 € per month, 348 € margin) are base
  amounts that 17 a § revises by the earnings index, like the income limits. The 2026 values were not
  found in a primary source. Secondary sources give 374 € for the margin (2025–2026), which matches
  the same index factor as 1 118 €; the divisor would then be about 2 236 €. The demo's examples
  (excess 1 136 € and 2 536 €) give the same number of months with either set of values.
- **When cancelling has to happen.** The demo says December can be cancelled before it is paid, or
  returned by 30.4.2027. The exact cancellation cut-off in OmaKela was not checked.
- **Tax treatment of recovered or returned opintoraha.** It is not modelled in the option comparison.
- **The basic tax card.** It is a plausible mock: the 9 500 € income limit is made up and stands for
  the 2024 taxation.
- **A ~17 % card on a ~26 000 € year.** Check against Vero's calculator. It depends on the
  withholding catching up within the year.

## English translations

`en/` holds unofficial English translations of the same documents, one for each Finnish file, with the
same numbering, footer IDs and figures. Amounts use English number format (1,234.56); dates stay in
the Finnish day.month.year form. Each page is marked "UNOFFICIAL ENGLISH TRANSLATION" in the TEST band.
Names of people, companies, streets and Finnish services (Kela, OmaKela, OmaVero) are not translated.

## Alternative layout

`alt-layout/` and `alt-layout/en/` hold the same documents again, file for file and with the same names,
in other templates. Texts, amounts, dates and footer IDs are unchanged. The templates, what differs in
extracted text and how the copies are made are described in
[student-demo](../student-demo/README.md#alternative-layout).

## Regenerating

```sh
uv run make_student_documents.py
```

Renders both languages: the Finnish files here and the English ones in `en/`.
A standalone script with its own inline dependency (`reportlab`), not a backend dependency. Output is
byte-reproducible. It also prints the income-limit table and the option comparison above. Then rerun
`../make_alt_layouts.py` in `evals/fixtures/documents` to update `alt-layout/`.
