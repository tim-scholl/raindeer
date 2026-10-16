# Extraction eval 2026-10-16

TEST: every document is synthetic and fictional. Suite v1, mode record, gateway localhost:4000, started 2026-10-16T00:18:55+03:00; all documents and paths. Default image path: `ocr_hosted` (hosted OCR + text).

Extraction always uses the golden type, so field results don't depend on classification. A field is `ok`, `review` (flagged `needs_review`, not proposed), `wrong` (proposed with another value) or `missing` (left out, not flagged). Correct counts `ok` and the correct nulls: flagged fields the document doesn't have.

## Gates

**All gates pass.**

| Gate | Value | Threshold | Result |
| --- | --- | --- | --- |
| Classification, PDFs and scans (ocr_hosted text) | 1.000 | ≥ 0.95 | pass |
| Critical fields correct, born-digital PDFs (text_layer) | 0.980 | ≥ 0.95 | pass |
| Critical fields correct, scans on the default path (ocr_hosted) | 0.980 | ≥ 0.9 | pass |
| Critical fields proposed wrong (text_layer and ocr_hosted) | 0 | ≤ 0 | pass |

## Paths

The text layer runs on the born-digital PDFs, the image paths on the scans.

| Path | Documents | Failed | Critical correct | Critical wrong | All correct | Review | Wrong | Missing | End to end, median (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| text layer (PDFs) | 24 | 0 | 296/302 (0.980) | 0 | 456/462 (0.987) | 14 (8 correct null) | 0 | 0 | 4.1 |
| hosted OCR + text (default) | 24 | 0 | 296/302 (0.980) | 0 | 456/462 (0.987) | 14 (8 correct null) | 0 | 0 | 9.0 |
| vision transcription + text | 24 | 0 | 294/302 (0.974) | 0 | 454/462 (0.983) | 16 (8 correct null) | 0 | 0 | 27.0 |
| direct vision, hosted OCR grounding | 24 | 0 | 295/302 (0.977) | 0 | 447/462 (0.968) | 15 (8 correct null) | 8 | 0 | 20.0 |
| direct vision, vision transcription grounding | 24 | 0 | 293/302 (0.970) | 0 | 445/462 (0.963) | 17 (8 correct null) | 8 | 0 | 38.3 |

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
| incomes_register_extract | 182/182 | 182/182 | 180/182 | 182/182 | 180/182 |
| invoice | 12/12 | 12/12 | 12/12 | 11/12 | 11/12 |
| kela_decision | 53/53 | 53/53 | 53/53 | 53/53 | 53/53 |
| payslip | 34/40 | 34/40 | 34/40 | 34/40 | 34/40 |
| rental_agreement | 15/15 | 15/15 | 15/15 | 15/15 | 15/15 |

## Register extracts per design

Plain and restyled design (task 3.3d) on the same golden values: all fields correct / total, wrong ones in brackets. The PDF on the text layer, the scan on each image path.

| Document | Design | text_layer | ocr_hosted | ocr_vision | vision_hosted | vision_vision |
| --- | --- | --- | --- | --- | --- | --- |
| aleksi-incomes-register | plain | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| aleksi-incomes-register | restyled | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| iida-incomes-register | plain | 96/96 | 96/96 | 96/96 | 88/96 (8) | 88/96 (8) |
| iida-incomes-register | restyled | 96/96 | 96/96 | 96/96 | 96/96 | 96/96 |
| jari-incomes-register | plain | 31/31 | 31/31 | 31/31 | 31/31 | 31/31 |
| jari-incomes-register | restyled | 31/31 | 31/31 | 29/31 | 31/31 | 29/31 |
| sanna-incomes-register | plain | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |
| sanna-incomes-register | restyled | 11/11 | 11/11 | 11/11 | 11/11 | 11/11 |

## Fields not always ok

Per field over its list items: ok / total, then review (r), wrong (w), missing (m).

| Type | Field | text_layer | ocr_hosted | ocr_vision | vision_hosted | vision_vision |
| --- | --- | --- | --- | --- | --- | --- |
| incomes_register_extract | `entries[].earning_period` | 58/58 | 58/58 | 58/58 | 50/58 8w | 50/58 8w |
| incomes_register_extract | `entries[].income_type` | 58/58 | 58/58 | 56/58 2r | 58/58 | 56/58 2r |
| invoice | `amount_due` | 3/3 | 3/3 | 3/3 | 2/3 1r | 2/3 1r |
| kela_decision | `delivery_method` | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r | 4/5 1r |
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
| jari-payslip-misprint | text_layer | ! `deductions[0].amount` | review | sum_mismatch | `{"cents": 7680, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[1].amount` | review | sum_mismatch | `{"cents": 3738, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[2].amount` | review | sum_mismatch | `{"cents": 456, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `deductions[3].amount` | review | sum_mismatch | `{"cents": 451, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `gross` | review | sum_mismatch | `{"cents": 51200, "currency": "EUR"}` | — |
| jari-payslip-misprint | text_layer | ! `net` | review | sum_mismatch | `{"cents": 38857, "currency": "EUR"}` | — |
| aleksi-dental-invoice.scan | vision_hosted | ! `amount_due` | review | not_in_text | `{"cents": 124560, "currency": "EUR"}` | — |
| aleksi-dental-invoice.scan | vision_vision | ! `amount_due` | review | not_in_text | `{"cents": 124560, "currency": "EUR"}` | — |
| iida-incomes-register.scan | vision_hosted | `entries[11].earning_period` | wrong | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | `{"start": "2026-01-02", "end": "2026-02-28"}` |
| iida-incomes-register.scan | vision_hosted | `entries[12].earning_period` | wrong | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | `{"start": "2026-01-02", "end": "2026-02-28"}` |
| iida-incomes-register.scan | vision_hosted | `entries[13].earning_period` | wrong | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | `{"start": "2026-01-03", "end": "2026-03-31"}` |
| iida-incomes-register.scan | vision_hosted | `entries[14].earning_period` | wrong | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | `{"start": "2026-01-03", "end": "2026-03-31"}` |
| iida-incomes-register.scan | vision_hosted | `entries[15].earning_period` | wrong | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | `{"start": "2026-01-04", "end": "2026-04-30"}` |
| iida-incomes-register.scan | vision_hosted | `entries[16].earning_period` | wrong | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | `{"start": "2026-01-04", "end": "2026-04-30"}` |
| iida-incomes-register.scan | vision_hosted | `entries[17].earning_period` | wrong | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | `{"start": "2026-01-09", "end": "2026-09-30"}` |
| iida-incomes-register.scan | vision_hosted | `entries[18].earning_period` | wrong | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | `{"start": "2026-01-09", "end": "2026-09-30"}` |
| iida-incomes-register.scan | vision_vision | `entries[11].earning_period` | wrong | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | `{"start": "2026-01-02", "end": "2026-02-28"}` |
| iida-incomes-register.scan | vision_vision | `entries[12].earning_period` | wrong | — | `{"start": "2026-02-01", "end": "2026-02-28"}` | `{"start": "2026-01-02", "end": "2026-02-28"}` |
| iida-incomes-register.scan | vision_vision | `entries[13].earning_period` | wrong | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | `{"start": "2026-01-03", "end": "2026-03-31"}` |
| iida-incomes-register.scan | vision_vision | `entries[14].earning_period` | wrong | — | `{"start": "2026-03-01", "end": "2026-03-31"}` | `{"start": "2026-01-03", "end": "2026-03-31"}` |
| iida-incomes-register.scan | vision_vision | `entries[15].earning_period` | wrong | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | `{"start": "2026-01-04", "end": "2026-04-30"}` |
| iida-incomes-register.scan | vision_vision | `entries[16].earning_period` | wrong | — | `{"start": "2026-04-01", "end": "2026-04-30"}` | `{"start": "2026-01-04", "end": "2026-04-30"}` |
| iida-incomes-register.scan | vision_vision | `entries[17].earning_period` | wrong | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | `{"start": "2026-01-09", "end": "2026-09-30"}` |
| iida-incomes-register.scan | vision_vision | `entries[18].earning_period` | wrong | — | `{"start": "2026-09-01", "end": "2026-09-30"}` | `{"start": "2026-01-09", "end": "2026-09-30"}` |
| jari-incomes-register.restyled.scan | ocr_vision | ! `entries[0].income_type` | review | not_in_text | `wages` | — |
| jari-incomes-register.restyled.scan | ocr_vision | ! `entries[1].income_type` | review | not_in_text | `wages` | — |
| jari-incomes-register.restyled.scan | vision_vision | ! `entries[0].income_type` | review | not_in_text | `wages` | — |
| jari-incomes-register.restyled.scan | vision_vision | ! `entries[1].income_type` | review | not_in_text | `wages` | — |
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
| ocr_vision | address | full | 25 | 24 | 0.960 | 0 |
| ocr_vision | email | identifiers | 9 | 9 | 1.000 | 0 |
| ocr_vision | hetu | identifiers | 28 | 28 | 1.000 | 0 |
| ocr_vision | iban | identifiers | 12 | 12 | 1.000 | 0 |
| ocr_vision | name | full | 37 | 36 | 0.973 | 0 |
| ocr_vision | phone | identifiers | 11 | 11 | 1.000 | 0 |

Left after redaction:

- text_layer address: mikael-rental-agreement, `Kauppapuistikko 18 B 9`
- ocr_hosted address: mikael-bostadsbidrag.scan, `Handelsesplanaden 18 B 9`
- ocr_hosted address: mikael-rental-agreement.scan, `Kauppapuistikko 18 B 9`
- ocr_vision address: mikael-rental-agreement.scan, `Kauppapuistikko 18 B 9`
- ocr_vision name: iida-tax-card-2026.scan, `Iida Testilä`

## Latency

Seconds per document. OCR covers every page of a scan; end to end is OCR, classification and extraction. The two direct vision paths share one vision answer.

| Stage | Count | Median | p90 | Max |
| --- | --- | --- | --- | --- |
| classify ocr_hosted | 32 | 0.6 | 0.7 | 0.8 |
| classify ocr_vision | 32 | 0.5 | 0.7 | 1.3 |
| classify text_layer | 32 | 0.4 | 0.5 | 9.2 |
| end to end ocr_hosted | 24 | 9.0 | 18.0 | 40.8 |
| end to end ocr_vision | 24 | 27.0 | 47.1 | 108.2 |
| end to end text_layer | 24 | 4.1 | 19.7 | 21.0 |
| end to end vision_hosted | 24 | 20.0 | 34.7 | 67.4 |
| end to end vision_vision | 24 | 38.3 | 63.6 | 134.9 |
| extract ocr_hosted | 24 | 3.7 | 7.6 | 21.9 |
| extract ocr_vision | 24 | 3.6 | 7.8 | 21.7 |
| extract text_layer | 24 | 3.6 | 10.5 | 20.4 |
| extract vision_hosted | 24 | 14.4 | 24.2 | 48.5 |
| extract vision_vision | 24 | 14.4 | 24.2 | 48.5 |
| ocr ocr_hosted | 32 | 5.1 | 8.4 | 18.4 |
| ocr ocr_vision | 32 | 22.8 | 38.6 | 85.9 |

## Prompts

`classify/v2`, `extract_incomes_register_extract/v1`, `extract_incomes_register_extract_vision/v1`, `extract_invoice/v1`, `extract_invoice_vision/v1`, `extract_kela_decision/v1`, `extract_kela_decision_vision/v1`, `extract_payslip/v1`, `extract_payslip_vision/v1`, `extract_rental_agreement/v1`, `extract_rental_agreement_vision/v1`
