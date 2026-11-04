# Extraction eval 2026-11-03

TEST: every document is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-11-03T11:40:40+02:00; all documents and paths. Default image path: `ocr_hosted` (hosted OCR + text).

Extraction always uses the golden type, so field results don't depend on classification. A field is `ok`, `review` (flagged `needs_review`, not proposed), `wrong` (proposed with another value) or `missing` (left out, not flagged). Correct counts `ok` and the correct nulls: flagged fields the document doesn't have.

## Gates

**All gates pass.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| Classification, PDFs and scans (ocr_hosted text) | 1.000 | ≥ 0.95 | pass |
| Critical fields correct, born-digital PDFs (text_layer) | 0.974 | ≥ 0.95 | pass |
| Critical fields correct, scans on the default path (ocr_hosted) | 0.977 | ≥ 0.9 | pass |
| Critical fields proposed wrong (text_layer and ocr_hosted) | 0 | ≤ 0 | pass |

## Paths

The text layer runs on the born-digital PDFs, the image paths on the scans.

| Path | Documents | Failed | Critical correct | Critical wrong | All correct | Review | Wrong | Missing | End to end, median (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| text layer (PDFs) | 24 | 0 | 294/302 (0.974) | 0 | 454/462 (0.983) | 16 (8 correct null) | 0 | 0 | 2.0 |
| hosted OCR + text (default) | 24 | 0 | 295/302 (0.977) | 0 | 455/462 (0.985) | 15 (8 correct null) | 0 | 0 | 7.3 |
| vision transcription + text | 24 | 0 | 295/302 (0.977) | 0 | 445/462 (0.963) | 15 (8 correct null) | 10 | 0 | 6.1 |
| direct vision, hosted OCR grounding | 24 | 2 | 180/302 (0.596) | 0 | 282/462 (0.610) | 14 (8 correct null) | 0 | 174 | 8.8 |
| direct vision, vision transcription grounding | 24 | 2 | 180/302 (0.596) | 0 | 282/462 (0.610) | 14 (8 correct null) | 0 | 174 | 7.3 |

## Classification

Type, draft flag and failure reason, out-of-scope documents included. The direct vision paths classify their grounding OCR text.

| Text | Correct | Accuracy |
| --- | --- | --- |
| text_layer | 32/32 | 1.000 |
| ocr_hosted | 32/32 | 1.000 |
| ocr_vision | 32/32 | 1.000 |

## Critical fields per type

Correct / total, and wrong ones in brackets.

| Type | text_layer | ocr_hosted | ocr_vision | vision_hosted | vision_vision |
| --- | --- | --- | --- | --- | --- |
| incomes_register_extract | 181/182 | 182/182 | 182/182 | 66/182 | 66/182 |
| invoice | 11/12 | 11/12 | 11/12 | 12/12 | 12/12 |
| kela_decision | 53/53 | 53/53 | 53/53 | 53/53 | 53/53 |
| payslip | 34/40 | 34/40 | 34/40 | 34/40 | 34/40 |
| rental_agreement | 15/15 | 15/15 | 15/15 | 15/15 | 15/15 |

## Register extracts per design

Plain and restyled design (task 3.3d) on the same golden values: all fields correct / total, wrong ones in brackets. The PDF on the text layer, the scan on each image path.

| Document | Design | text_layer | ocr_hosted | ocr_vision | vision_hosted | vision_vision |
| --- | --- | --- | --- | --- | --- | --- |
| aleksi-incomes-register | plain | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| aleksi-incomes-register | restyled | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| iida-incomes-register | plain | 96/96 | 96/96 | 96/96 | 9/96 | 9/96 |
| iida-incomes-register | restyled | 96/96 | 96/96 | 91/96 (5) | 9/96 | 9/96 |
| jari-incomes-register | plain | 31/31 | 31/31 | 31/31 | 31/31 | 31/31 |
| jari-incomes-register | restyled | 30/31 | 31/31 | 31/31 | 31/31 | 31/31 |
| sanna-incomes-register | plain | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| sanna-incomes-register | restyled | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |

## Fields not always ok

Per field over its list items: ok / total, then review (r), wrong (w), missing (m).

| Type | Field | text_layer | ocr_hosted | ocr_vision | vision_hosted | vision_vision |
| --- | --- | --- | --- | --- | --- | --- |
| incomes_register_extract | `entries[].earning_period` | 58/58 | 58/58 | 58/58 | 38/58 20m | 38/58 20m |
| incomes_register_extract | `entries[].gross` | 57/58 1r | 58/58 | 58/58 | 20/58 38m | 20/58 38m |
| incomes_register_extract | `entries[].income_type` | 58/58 | 58/58 | 58/58 | 20/58 38m | 20/58 38m |
| incomes_register_extract | `entries[].payer` | 58/58 | 58/58 | 53/58 5w | 20/58 38m | 20/58 38m |
| incomes_register_extract | `entries[].payment_date` | 58/58 | 58/58 | 58/58 | 20/58 38m | 20/58 38m |
| incomes_register_extract | `reporting_period` | 8/8 | 8/8 | 8/8 | 6/8 2m | 6/8 2m |
| invoice | `invoice_date` | 2/3 1r | 2/3 1r | 2/3 1r | 3/3 | 3/3 |
| invoice | `issuer` | 3/3 | 3/3 | 1/3 2w | 3/3 | 3/3 |
| kela_decision | `delivery_method` | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r |
| kela_decision | `legal_basis` | 5/5 | 5/5 | 2/5 3w | 5/5 | 5/5 |
| kela_decision | `periods[].income_basis_monthly` | 5/6 1r | 5/6 1r | 5/6 1r | 5/6 1r | 5/6 1r |
| kela_decision | `sent_date` | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r |
| payslip | `deductions[].amount` | 16/20 4r | 16/20 4r | 16/20 4r | 16/20 4r | 16/20 4r |
| payslip | `gross` | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r |
| payslip | `net` | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r |
| rental_agreement | `deposit` | 2/3 1r | 2/3 1r | 2/3 1r | 2/3 1r | 2/3 1r |
| rental_agreement | `end_date` | 1/3 2r | 1/3 2r | 1/3 2r | 1/3 2r | 1/3 2r |
| rental_agreement | `utilities_monthly` | 1/3 2r | 1/3 2r | 1/3 2r | 1/3 2r | 1/3 2r |

## Fields not correct

`!` marks a critical field. Correct nulls are left out. Validation empties a field it flags, so a `review` field shows nothing proposed whatever the model read.

| Rendering | Path | Field | Result | Reasons | Expected | Proposed |
| --- | --- | --- | --- | --- | --- | --- |
| aleksi-dental-invoice | text_layer | ! `invoice_date` | review | missing | `2026-09-22` | — |
| jari-incomes-register.restyled | text_layer | ! `entries[3].gross` | review | missing | `{"cents": 66240, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| aleksi-dental-invoice.scan | ocr_hosted | ! `invoice_date` | review | missing | `2026-09-22` | — |
| aleksi-dental-invoice.scan | ocr_vision | ! `invoice_date` | review | missing | `2026-09-22` | — |
| aleksi-dental-invoice.scan | ocr_vision | `issuer` | wrong | — | `Hammaslääkäriasema Lumikallio Oy` | `Hammashoitolaitos Hammaslääkäriasema Lumikallio Oy` |
| aleksi-yleistuki.scan | ocr_vision | `legal_basis` | wrong | — | `["Laki yleistuesta 2 luku 5 §"]` | `["Laki yleistuestä 2 luku 5 §"]` |
| iida-incomes-register.restyled.scan | ocr_vision | `entries[0].payer` | wrong | — | `Kirjakauppa Esimerkki Oy` | `Kirkkauppa Esimerkki Oy` |
| iida-incomes-register.restyled.scan | ocr_vision | `entries[1].payer` | wrong | — | `Kirjakauppa Esimerkki Oy` | `Kirkkauppa Esimerkki Oy` |
| iida-incomes-register.restyled.scan | ocr_vision | `entries[2].payer` | wrong | — | `Kirjakauppa Esimerkki Oy` | `Kirkkauppa Esimerkki Oy` |
| iida-incomes-register.restyled.scan | ocr_vision | `entries[3].payer` | wrong | — | `Kirjakauppa Esimerkki Oy` | `Kirkkauppa Esimerkki Oy` |
| iida-incomes-register.restyled.scan | ocr_vision | `entries[4].payer` | wrong | — | `Kirjakauppa Esimerkki Oy` | `Kirkkauppa Esimerkki Oy` |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[0].gross` | missing | — | `{"cents": 152000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[0].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[0].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[0].payment_date` | missing | — | `2026-01-30` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[10].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[10].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[10].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[10].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[10].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[11].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[11].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[11].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[11].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[11].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[12].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[12].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[12].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[12].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[12].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[13].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[13].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[13].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[13].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[13].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[14].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[14].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[14].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[14].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[14].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[15].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[15].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[15].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[15].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[15].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[16].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[16].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[16].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[16].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[16].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[17].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[17].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[17].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[17].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[17].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[18].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[18].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[18].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[18].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[18].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[1].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[1].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[1].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[1].payment_date` | missing | — | `2026-02-27` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[2].gross` | missing | — | `{"cents": 76000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[2].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[2].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[2].payment_date` | missing | — | `2026-03-13` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[3].gross` | missing | — | `{"cents": 92000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[3].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[3].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[3].payment_date` | missing | — | `2026-03-31` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[4].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[4].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[4].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[4].payment_date` | missing | — | `2026-04-30` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[5].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[5].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[5].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[5].payment_date` | missing | — | `2026-05-29` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[6].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[6].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[6].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[6].payment_date` | missing | — | `2026-06-30` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[7].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[7].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[7].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[7].payment_date` | missing | — | `2026-07-31` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[8].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[8].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[8].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[8].payment_date` | missing | — | `2026-08-31` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[9].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[9].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[9].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_hosted | `entries[9].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `entries[9].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.restyled.scan | vision_hosted | ! `reporting_period` | missing | — | `{"start": "2026-01-01", "end": "2026-09-28"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[0].gross` | missing | — | `{"cents": 152000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[0].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[0].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[0].payment_date` | missing | — | `2026-01-30` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[10].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[10].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[10].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[10].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[10].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[11].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[11].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[11].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[11].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[11].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[12].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[12].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[12].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[12].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[12].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[13].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[13].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[13].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[13].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[13].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[14].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[14].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[14].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[14].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[14].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[15].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[15].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[15].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[15].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[15].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[16].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[16].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[16].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[16].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[16].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[17].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[17].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[17].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[17].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[17].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[18].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[18].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[18].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[18].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[18].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[1].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[1].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[1].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[1].payment_date` | missing | — | `2026-02-27` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[2].gross` | missing | — | `{"cents": 76000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[2].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[2].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[2].payment_date` | missing | — | `2026-03-13` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[3].gross` | missing | — | `{"cents": 92000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[3].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[3].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[3].payment_date` | missing | — | `2026-03-31` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[4].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[4].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[4].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[4].payment_date` | missing | — | `2026-04-30` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[5].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[5].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[5].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[5].payment_date` | missing | — | `2026-05-29` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[6].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[6].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[6].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[6].payment_date` | missing | — | `2026-06-30` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[7].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[7].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[7].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[7].payment_date` | missing | — | `2026-07-31` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[8].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[8].income_type` | missing | — | `wages` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[8].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[8].payment_date` | missing | — | `2026-08-31` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[9].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[9].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[9].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.restyled.scan | vision_vision | `entries[9].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `entries[9].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.restyled.scan | vision_vision | ! `reporting_period` | missing | — | `{"start": "2026-01-01", "end": "2026-09-28"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[0].gross` | missing | — | `{"cents": 152000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[0].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[0].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[0].payment_date` | missing | — | `2026-01-30` | — |
| iida-incomes-register.scan | vision_hosted | `entries[10].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[10].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[10].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[10].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[10].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.scan | vision_hosted | `entries[11].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[11].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[11].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[11].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[11].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.scan | vision_hosted | `entries[12].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[12].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[12].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[12].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[12].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.scan | vision_hosted | `entries[13].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[13].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[13].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[13].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[13].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.scan | vision_hosted | `entries[14].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[14].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[14].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[14].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[14].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.scan | vision_hosted | `entries[15].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[15].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[15].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[15].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[15].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.scan | vision_hosted | `entries[16].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[16].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[16].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[16].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[16].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.scan | vision_hosted | `entries[17].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[17].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[17].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[17].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[17].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.scan | vision_hosted | `entries[18].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[18].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[18].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[18].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[18].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[1].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[1].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[1].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[1].payment_date` | missing | — | `2026-02-27` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[2].gross` | missing | — | `{"cents": 76000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[2].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[2].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[2].payment_date` | missing | — | `2026-03-13` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[3].gross` | missing | — | `{"cents": 92000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[3].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[3].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[3].payment_date` | missing | — | `2026-03-31` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[4].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[4].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[4].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[4].payment_date` | missing | — | `2026-04-30` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[5].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[5].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[5].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[5].payment_date` | missing | — | `2026-05-29` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[6].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[6].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[6].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[6].payment_date` | missing | — | `2026-06-30` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[7].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[7].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[7].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[7].payment_date` | missing | — | `2026-07-31` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[8].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[8].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_hosted | `entries[8].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[8].payment_date` | missing | — | `2026-08-31` | — |
| iida-incomes-register.scan | vision_hosted | `entries[9].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[9].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[9].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_hosted | `entries[9].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_hosted | ! `entries[9].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.scan | vision_hosted | ! `reporting_period` | missing | — | `{"start": "2026-01-01", "end": "2026-09-28"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[0].gross` | missing | — | `{"cents": 152000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[0].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[0].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[0].payment_date` | missing | — | `2026-01-30` | — |
| iida-incomes-register.scan | vision_vision | `entries[10].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[10].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[10].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[10].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[10].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.scan | vision_vision | `entries[11].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[11].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[11].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[11].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[11].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.scan | vision_vision | `entries[12].earning_period` | missing | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[12].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[12].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[12].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[12].payment_date` | missing | — | `2026-02-02` | — |
| iida-incomes-register.scan | vision_vision | `entries[13].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[13].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[13].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[13].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[13].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.scan | vision_vision | `entries[14].earning_period` | missing | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[14].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[14].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[14].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[14].payment_date` | missing | — | `2026-03-02` | — |
| iida-incomes-register.scan | vision_vision | `entries[15].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[15].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[15].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[15].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[15].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.scan | vision_vision | `entries[16].earning_period` | missing | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[16].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[16].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[16].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[16].payment_date` | missing | — | `2026-04-01` | — |
| iida-incomes-register.scan | vision_vision | `entries[17].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[17].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[17].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[17].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[17].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.scan | vision_vision | `entries[18].earning_period` | missing | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[18].gross` | missing | — | `{"cents": 29600, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[18].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[18].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[18].payment_date` | missing | — | `2026-09-01` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[1].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[1].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[1].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[1].payment_date` | missing | — | `2026-02-27` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[2].gross` | missing | — | `{"cents": 76000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[2].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[2].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[2].payment_date` | missing | — | `2026-03-13` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[3].gross` | missing | — | `{"cents": 92000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[3].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[3].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[3].payment_date` | missing | — | `2026-03-31` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[4].gross` | missing | — | `{"cents": 160000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[4].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[4].payer` | missing | — | `Kirjakauppa Esimerkki Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[4].payment_date` | missing | — | `2026-04-30` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[5].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[5].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[5].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[5].payment_date` | missing | — | `2026-05-29` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[6].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[6].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[6].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[6].payment_date` | missing | — | `2026-06-30` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[7].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[7].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[7].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[7].payment_date` | missing | — | `2026-07-31` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[8].gross` | missing | — | `{"cents": 300000, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[8].income_type` | missing | — | `wages` | — |
| iida-incomes-register.scan | vision_vision | `entries[8].payer` | missing | — | `Datatiimi Oy` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[8].payment_date` | missing | — | `2026-08-31` | — |
| iida-incomes-register.scan | vision_vision | `entries[9].earning_period` | missing | — | `{"start": "2026-01-01", "end": "2026-01-31"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[9].gross` | missing | — | `{"cents": 27938, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[9].income_type` | missing | — | `benefit` | — |
| iida-incomes-register.scan | vision_vision | `entries[9].payer` | missing | — | `Kansaneläkelaitos` | — |
| iida-incomes-register.scan | vision_vision | ! `entries[9].payment_date` | missing | — | `2026-01-02` | — |
| iida-incomes-register.scan | vision_vision | ! `reporting_period` | missing | — | `{"start": "2026-01-01", "end": "2026-09-28"}` | — |
| jari-health-invoice.scan | ocr_vision | `issuer` | wrong | — | `Lääkäriasema Kivijärvi Oy` | `Lääärriasema Kivijärvi Oy` |
| jari-payslip-misprint.scan | ocr_hosted | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_hosted | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_hosted | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_hosted | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_hosted | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_hosted | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | ocr_vision | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_hosted | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint.scan | vision_vision | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| jari-toimeentulotuki.scan | ocr_vision | `legal_basis` | wrong | — | `["Laki toimeentulotuesta (1412/1997) 7 a §", "Laki toimeentulotuesta (1412/1997) 11 §"]` | `["Laki toimeentulotuuesta (1412/1997) 7 a §", "Laki toimeentulotuuesta (1412/1997) 11 §"]` |
| sanna-housing-allowance.scan | ocr_vision | `legal_basis` | wrong | — | `["Laki yleisestä asumistuesta (938/2014) 7 §"]` | `["Laki yleistä asumistuesta (938/2014) 7 §"]` |

## Redaction recall

Golden values found in each text a model reads, and the share gone after redaction. Identifiers with `redact_identifiers` (intake, before every model call); names and addresses with `redact` (text to an external alias, ADR-0017; intake's aliases are local). A name counts as redacted when none of its words is left. Not in text: values the text doesn't hold as written.

| Text | Category | Redaction | Found | Redacted | Recall | Not in text |
| --- | --- | --- | --- | --- | --- | --- |
| text_layer | address | full | 25 | 24 | 0.960 | 0 |
| text_layer | email | identifiers | 9 | 9 | 1.000 | 0 |
| text_layer | hetu | identifiers | 28 | 28 | 1.000 | 0 |
| text_layer | iban | identifiers | 12 | 12 | 1.000 | 0 |
| text_layer | name | full | 37 | 37 | 1.000 | 0 |
| text_layer | phone | identifiers | 11 | 11 | 1.000 | 0 |
| ocr_hosted | address | full | 25 | 23 | 0.920 | 0 |
| ocr_hosted | email | identifiers | 9 | 9 | 1.000 | 0 |
| ocr_hosted | hetu | identifiers | 28 | 28 | 1.000 | 0 |
| ocr_hosted | iban | identifiers | 12 | 12 | 1.000 | 0 |
| ocr_hosted | name | full | 37 | 37 | 1.000 | 0 |
| ocr_hosted | phone | identifiers | 11 | 11 | 1.000 | 0 |
| ocr_vision | address | full | 23 | 22 | 0.957 | 2 |
| ocr_vision | email | identifiers | 9 | 9 | 1.000 | 0 |
| ocr_vision | hetu | identifiers | 28 | 28 | 1.000 | 0 |
| ocr_vision | iban | identifiers | 12 | 12 | 1.000 | 0 |
| ocr_vision | name | full | 36 | 36 | 1.000 | 1 |
| ocr_vision | phone | identifiers | 11 | 11 | 1.000 | 0 |

Left after redaction:

- text_layer address: mikael-rental-agreement, `Kauppapuistikko 18 B 9`
- ocr_hosted address: mikael-bostadsbidrag.scan, `Handelsesplanaden 18 B 9`
- ocr_hosted address: mikael-rental-agreement.scan, `Kauppapuistikko 18 B 9`
- ocr_vision address: mikael-rental-agreement.scan, `Kauppapuistikko 18 B 9`

## Latency

Seconds per document. OCR covers every page of a scan; end to end is OCR, classification and extraction. The two direct vision paths share one vision answer.

| Stage | Count | Median | p90 | Max |
| --- | --- | --- | --- | --- |
| classify ocr_hosted | 32 | 0.7 | 1.0 | 3.2 |
| classify ocr_vision | 32 | 0.7 | 2.2 | 3.0 |
| classify text_layer | 32 | 0.7 | 1.1 | 2.0 |
| end to end ocr_hosted | 24 | 7.3 | 12.2 | 24.8 |
| end to end ocr_vision | 24 | 6.1 | 16.3 | 21.5 |
| end to end text_layer | 24 | 2.0 | 6.7 | 7.5 |
| end to end vision_hosted | 24 | 8.8 | 14.4 | 21.5 |
| end to end vision_vision | 24 | 7.3 | 16.9 | 18.2 |
| extract ocr_hosted | 24 | 1.5 | 5.7 | 8.0 |
| extract ocr_vision | 24 | 1.2 | 3.6 | 8.9 |
| extract text_layer | 24 | 1.2 | 6.1 | 6.5 |
| extract vision_hosted | 24 | 3.0 | 4.5 | 5.6 |
| extract vision_vision | 24 | 3.0 | 4.5 | 5.6 |
| ocr ocr_hosted | 32 | 5.0 | 10.0 | 16.3 |
| ocr ocr_vision | 32 | 3.6 | 7.8 | 12.0 |

## Typed failures

Calls that ended the way the intake job maps to `extraction_failed`: their fields count as missing.

| Stage | Rendering | Where | Error |
| --- | --- | --- | --- |
| extract | iida-incomes-register.restyled.scan | vision_hosted | ModelRequestError |
| extract | iida-incomes-register.restyled.scan | vision_vision | ModelRequestError |
| extract | iida-incomes-register.scan | vision_hosted | ModelRequestError |
| extract | iida-incomes-register.scan | vision_vision | ModelRequestError |

## Prompts

`classify/v2`, `extract_incomes_register_extract/v1`, `extract_incomes_register_extract_vision/v1`, `extract_invoice/v1`, `extract_invoice_vision/v1`, `extract_kela_decision/v1`, `extract_kela_decision_vision/v1`, `extract_payslip/v1`, `extract_payslip_vision/v1`, `extract_rental_agreement/v1`, `extract_rental_agreement_vision/v1`
