# Phase 6 — Rules and scenarios

Execution: orchestrated
Branch: phase-6/rules-scenarios

Goal: the case file computes. A rules engine in plain Python works out general housing
allowance, yleistuki and basic toimeentulotuki from the confirmed facts and decisions, with
parameters that each cite a corpus section version or a committed external source, and every
result carries a trace (inputs → rule → result). Benefit status (paid, changed, maybe eligible,
ended, not relevant) is recomputed when facts or decisions change; a decision that doesn't follow
from its own stated basis is flagged. The What if view runs four scenario types month by month
from catalog specs, saves them and, once confirmed, turns them into facts. No model is called and
no agent changes. 
Spec: `docs/implementation-plan.md` → Phase 6, Data model v1 (`benefits`, `scenarios`,
`parameters`), Command layer (`save_scenario`, `confirm_life_event`), Catalog specs;
`docs/product-concept.md` → Design principles, User flow (first Now view, ongoing loop), Object
model (Benefit, Scenario), Adaptations ("Accuracy by construction"). Prototype:
`docs/design/prototype/Benefits.dc.html`, `WhatIf.dc.html`, `M_WhatIf.dc.html`, `Main.dc.html`
(the "maybe eligible" and "housing allowance revised" cards). Amounts in the prototype are
illustrative and never rendered.
Decisions: ADR-0006, ADR-0008, ADR-0009, ADR-0011, ADR-0016 (cross-check amendments), ADR-0018,
ADR-0019, ADR-0020, ADR-0021 (and its amendment 2026-11-10), ADR-0024, ADR-0026, ADR-0027, and the
new ADR-0028 (rules engine, parameters, traces, benefit status) and ADR-0029 (scenarios and life
events), accepted 2026-11-10.
Branch: `phase-6/rules-scenarios`, from `alignment/mvp` (the MVP checkpoint, pull request to
`main` opened by the owner 2026-11-10), carrying the orchestrated workflow. Any developer can run
it: no model calls, no secrets beyond the usual `.env`.
Reference data: `evals/fixtures/reference/` (Finlex decree 144/2024 and the Unemployment Security
Act 1290/2002, Statistics Finland's municipalities, Kela page excerpts; README there), fetched in
the planning session. Reference calculations: `evals/golden/rules/kela-calculators-2026-11-10.yaml`
(14 cases from Kela's own calculators, run in the planning session).

Phase done when:
- [x] The engine reproduces every case in `evals/golden/rules/kela-calculators-2026-11-10.yaml`
  within 1 EUR (5 housing allowance, 6 yleistuki, 3 toimeentulotuki; expected to the cent), as
  table-driven tests and in `just eval rules`'s report (`evals/reports/eval-rules-<date>.md`)
  — 14 / 14 to the cent in `evals/reports/eval-rules-2026-11-11.md`; table-driven in 6.4 and 6.5
- [x] Every parameter the rules use is in `parameters` with its source: a corpus section version
  (resolved as of `valid_from`, quote found) or an external snapshot under
  `evals/fixtures/reference/` (quote found); the seed refuses a wrong quote or a value not in the
  quote; `get_parameter` serves only reviewed rows (tests; 5.11's criteria) — 6.1: all 42 D12
  rows seed, refusal and serving tests; the owner seeds the dev database with
  `just corpus-sync --parameters`
- [x] Every benefit row and every scenario result carries a trace: inputs with their provenance
  and source objects → the rule (statute and section, or external source) with the parameters
  used → the result, plus the assumption codes; `GET /v1/benefits` serves it, and the Benefits
  view shows it ("how it was calculated") (tests) — 6.6, 6.8 (`GET /v1/benefits` with traces),
  6.10 (scenario traces), 6.12 (Vitest with a trace open); `test_phase6_flow.py`
- [x] Benefit status follows ADR-0028 and is recomputed after the fact, review and decision
  commands (a worker job running `recompute_benefits`); on Aleksi's seeded file: housing
  allowance and yleistuki `paid` from their decisions, toimeentulotuki assessed from his facts,
  a `calculation_differs` finding on the housing allowance decision (its synthetic 412 EUR on a
  1 650 EUR income basis; ADR-0028) and none on the yleistuki decision, which reproduces
  (37,21 EUR a day) (`test_phase6_flow.py`) — passes; recompute after the commands in 6.7
- [x] The four scenario types have catalog specs, are served by `GET /v1/catalog`, preview month
  by month (six months, baseline and scenario per benefit, totals before tax, what changes),
  save (`save_scenario`) and confirm (`confirm_life_event`: facts created, scenario confirmed,
  benefits recomputed), over HTTP; the What if view runs each type from its spec (tests) — 6.9,
  6.10, 6.11 (each type over HTTP), 6.13 (Vitest per type); `test_phase6_flow.py` (take_job and
  household_change confirmed); Playwright `what-if.spec.ts` on the demo stack
- [x] Every Finlex source of the deadline table resolves to a section version in force on its
  `checked_on` date containing its quote, or each mismatch is listed under "Needs owner review";
  a deadline's provenance lists those section versions (tests; 5.12's criteria) — 6.3: all 13
  resolve, no mismatch
- [x] No model call and no agent change: no prompt, tool list, tool output or chat context
  changes; every replay test passes unchanged (`just test`, `just eval agents` replay); purity
  test and mypy strict cover `raindeer.engines.rules.*` and `raindeer.engines.scenarios.*` —
  `just eval agents` replay 2026-11-11 identical to the 2026-11-07 baseline at every check (the
  owner-rated gate fails at 0.938 as in the baseline); `just e2e aleksi` on the demo stack: 0
  cassette misses, `evals/fixtures/llm/` unchanged; purity and mypy strict in 6.4 and 6.10
- [x] New UI texts in fi, sv and en; axe clean at 1280 and 360 px on Benefits (with a trace
  open), Now (the new cards) and What if (form, result, saved, confirm dialog) (Vitest) — Vitest
  in 6.12 and 6.13 (DOM rules); Playwright at 1280 and 360 px in 6.14 (layout and contrast) after
  two fixes (Notes of 6.14)
- [x] ADR-0028, ADR-0029 and the ADR-0021 amendment accepted; `just lint test` green; migration
  0011 run on the dev database by the owner; the owner signs off the new texts and the run's
  logged decisions — ADRs accepted 2026-11-10, `just lint test` green (backend 8177, frontend
  384), 0011 migrated by the owner 2026-11-11; the texts and the decision log closed by the
  owner on 2026-11-16 as approved, for now, with the phase considered done (merged as PR #14)

Who runs what: the run needs no model, no network and no owner presence. The owner, before the
run: accepts the ADRs and answers the up-front decisions (this session). After the run: `just
migrate` (0011), the fi and sv texts, the decision log, push and the pull request.

Not in this phase:
- explaining a benefit or a scenario in chat, value slots for calculated amounts (ADR-0024's
  "comparisons and estimates wait for phase 6's engine"), agent access to `save_scenario` →
  the "agent quality" task or later (ADR-0028: agents unchanged);
- correcting the synthetic Kela letters' amounts and re-recording extraction, agent and demo
  cassettes → the "agent quality" task (up-front decision D3);
- the Now view's "expected this month" total, `rule_change` findings when parameters change,
  recomputing saved scenarios → later;
- assets, subtenants, disabled members, electricity in rent, children's ages, other adults'
  benefits, tax calculation → documented assumptions (ADR-0028), each a candidate fact key later;
- toimeentulotuki's supplementary and preventive parts, any discretionary part ("Kela decides
  case by case");
- the Swedish municipality and decree texts, Åland's rules (the engine refuses an Åland
  municipality with a reason code);
- obligations created by life events (ADR-0029: none sourced).

Order: 6.1, 6.2 and 6.3 in parallel (group A) → 6.4 (needs 6.2) → 6.5 and 6.9 in parallel
(group B; 6.9 needs 6.4's input kinds) → 6.6 (needs 6.5) → 6.7 (needs 6.1, 6.6) → 6.8 (needs 6.7)
→ 6.10 (needs 6.6, 6.9) → 6.11 (needs 6.8, 6.10) → 6.12 (needs 6.8) and 6.13 (needs 6.11, 6.12)
→ 6.14. Tasks that regenerate `backend/openapi.json` and `frontend/src/lib/api/schema.d.ts`
(6.8, 6.9, 6.11) never run at the same time.

---

## Up-front decisions

All answered by the owner in the planning session (2026-11-10); ADR-0028, ADR-0029 and the
ADR-0021 amendment accepted the same day. The run applies them; anything not covered is decided
by the orchestrator's recommendation and logged below.

- [x] D1 Rules engine framework — OpenFisca after a spike / plain Python now — recommended: plain
  Python, no spike task (ADR-0028) — **plain Python now** (owner, 2026-11-10)
- [x] D2 Amounts not in the corpus (index-reviewed amounts, decree 144/2024, Act 1290/2002) —
  parameters may cite an external committed snapshot / ingest them into the corpus — recommended:
  external sources (ADR-0021 amendment 2026-11-10) — **external sources**; the values researched
  in this session (D12) (owner, 2026-11-10)
- [x] D3 The synthetic Kela letters' amounts can't come out of the law — flag now and fix the
  letters later / no comparison in v1 / fix them in phase 6 with live re-recording — recommended:
  flag now (`calculation_differs`), the letters corrected in the "agent quality" task, which
  re-records the extraction, agent and demo cassettes once — **flag now, fix later** (owner,
  2026-11-10)
- [x] D4 Frontend in this phase — include Benefits trace, Now cards and What if / API only —
  **include** (owner, 2026-11-10)
- [x] D5 Scenario types — take a job and rent change (the plan) / all four — **all four**:
  `take_job`, `job_ends`, `move_or_rent_change`, `household_change` (owner, 2026-11-10)
- [x] D6 Toimeentulotuki depth — an estimate with an amount / eligibility only — **estimate**:
  basic amounts + rent and water + the month's recorded health expense − net income, `maybe
  eligible` with an estimated amount; discretionary parts not estimated (owner, 2026-11-10)
- [x] D7 Reference calculations — Kela's calculators / hand derivations / the owner's own —
  **Kela's calculators**, run in this session with synthetic inputs: 14 cases in
  `evals/golden/rules/kela-calculators-2026-11-10.yaml`, every one consistent with the sourced
  parameters (owner, 2026-11-10)
- [x] D8 Task 5.12 (deadline sources linked to the corpus) — include / keep deferred — **include**
  as task 6.3 (owner, 2026-11-10)
- [x] D9 Toimeentulotuki rent above the municipality's norm — full rent with a note / cap at the
  norm — **full rent with a note**, as Kela's calculator (1412/1997 § 7 a; Tampere's norm 589 EUR
  for one person) (owner, 2026-11-10)
- [x] D10 Electricity included in rent (Kela deducts it by floor area) — assume paid separately /
  add two fact keys — **assume paid separately**, an assumption code in the trace (owner,
  2026-11-10)
- [x] D11 Net income for toimeentulotuki — the latest reviewed payslip's withholding rate, else
  gross as net / ask in the form — **payslip rate, else gross as net, labelled** (owner,
  2026-11-10)
- [x] D12 The parameter seed (values, periods, sources, quotes) below — sign off as written so the
  seed is written reviewed (`reviewed_by: owner`, `reviewed_on: 2026-11-10`) — recommended:
  approve — owner's answer: **approved as written**; the seed is written reviewed (2026-11-10)
- [x] D13 Reproduction check — recompute the first month of each active housing allowance and
  yleistuki decision on the decision's own income basis (household, rent, municipality from the
  facts valid then); tolerance 1 EUR a month (housing allowance), 1 cent a day (yleistuki);
  toimeentulotuki decisions not compared — recommended as written (ADR-0028) — owner's answer: **approved as written** (2026-11-10)
- [x] D14 Benefit status rules and amounts as in ADR-0028 ("Benefit status"): decision amounts
  for paid and changed (yleistuki × 21,5, `calculated`), the estimate for maybe eligible
  (`estimated`) with a `possible_entitlement` finding; current month by the clock — recommended
  as written — owner's answer: **approved as written** (2026-11-10)
- [x] D15 Months after a parameter's period (the next index review, e.g. 2027) — use the last
  known value, trace says "assumed unchanged", provenance `estimated` / refuse to compute —
  recommended: last known value — owner's answer: **approved as written** (2026-11-10)
- [x] D16 Case-file mapping assumptions as in ADR-0028 ("Inputs from the case file"): utilities
  > 0 means water paid separately and heating in the rent; children counted as under 10 for
  toimeentulotuki; no assets, subtenant or disabled member; Åland refused — recommended as
  written — owner's answer: **approved as written** (2026-11-10)
- [x] D17 Income definitions — housing allowance: the household's gross earned + other income
  of the month (else the latest month, marked carried forward); for a person receiving
  yleistuki, `income.other_monthly` is taken as the yleistuki payment and replaced by the
  computed amount; yleistuki from wages only (its means test of other income out of scope) —
  recommended as written — owner's answer: **approved as written** (2026-11-10). Amended
  2026-11-10 during the run (owner, task 6.5): yleistuki applies the 48/2026 § 17 means test to the
  applicant's other income (not yleistuki), so Kela's cases yt-3 and yt-5 reproduce; the case-file
  mapping is unchanged (ADR-0028 amendment 2026-11-10)
- [x] D18 Agents and cassettes — no prompt, tool list, tool output or context change; `save_scenario`
  user-only for now; `just seed` and the demo seed recompute benefits, the seeds of the agents'
  replay tests and the agent eval don't (a seed option), so every recorded request stays
  identical; if the demo's replay (`just demo-up`, A.4's story) misses because of phase 6, the
  run logs it for the agent quality task's re-recording and doesn't call a model — recommended as
  written — owner's answer: **approved as written** (2026-11-10)
- [x] D19 Where amounts live — scalar parameters in `parameters` (DB, reviewed, loaded into a typed
  `RuleParameters` by the command); tables (municipality groups, regions, housing norms) as
  generated Python data in `engines/rules/reference/` with `TABLE_VERSION` and source;
  `RULES_VERSION = "2026-11-10"` — recommended as written — owner's answer: **approved as written** (2026-11-10)
- [x] D20 New `FindingKind.CALCULATION_DIFFERS` (severity `info`, payload: decision, its amount,
  the calculated amount, month, rules version), calm texts drafted by the run in fi, sv, en for
  the owner's sign-off — recommended as written — owner's answer: **approved as written** (2026-11-10)
- [x] D21 Scenario details as in ADR-0029: inputs per type; six months from the current month,
  the start within this or the next three months; "until further notice" confirms six months of
  income facts; a new fact key `household.others_income_monthly_gross` (money, not periodic); no
  obligations created; saved results are a snapshot — recommended as written — owner's answer: **approved as written** (2026-11-10)
- [x] D22 Scenario totals — gross wages + benefits, labelled "before tax" / net via the payslip
  rate — recommended: before tax (no tax engine; the payslip rate is only an estimate for
  toimeentulotuki) — owner's answer: **approved as written** (2026-11-10)
- [x] D23 Dependencies and migrations — no new dependency; one migration, 0011 (task 6.1:
  `parameters` external source columns and constraint, `benefits.trace` encrypted, the new
  finding kind if the kind is constrained in the database); the owner runs `just migrate` after
  the run — recommended as written — owner's answer: **approved as written** (2026-11-10)

### D12 — the parameter seed

Units: `eur` (euros, two decimals), `percent`, `days`. Periods are `[valid_from, valid_to)`. A
corpus source is resolved in Finnish as of `valid_from` (938/2014, 48/2026, 1412/1997); an
external source names its snapshot. The seed's value check reads Finnish number formats (space
as thousands separator, decimal comma) and percent signs.

Housing allowance (938/2014):

| Name | Value | Unit | Valid | Source | Quote |
| --- | --- | --- | --- | --- | --- |
| `housing_allowance.support_rate` | 70 | percent | 2026-01-01– | 938/2014 § 8 | "Ruokakunnalla on oikeus saada asumistukea 70 prosenttia" |
| `housing_allowance.deductible_rate` | 50 | percent | 2026-01-01– | 938/2014 § 16 | "Perusomavastuuosuus on 50 prosenttia asumistuessa huomioon otettavista tuloista" |
| `housing_allowance.deductible_minimum` | 10 | eur | 2026-01-01– | 938/2014 § 16 | "Jos perusomavastuuosuus on vähemmän kuin 10 euroa, sitä ei oteta huomioon." |
| `housing_allowance.minimum_payable` | 15 | eur | 2026-01-01– | 938/2014 § 24 | "Jos maksettava asumistuen määrä olisi pienempi kuin 15 euroa, tukea ei makseta." |
| `housing_allowance.full_support_income_base` | 667 | eur | 2026-01-01–2027-01-01 | Kela `asumismenojen-ylarajat.txt` | "Perusomavastuu = 0,5 x [T – (667 + 94 x A + 296 x L)]" |
| `housing_allowance.full_support_income_per_adult` | 94 | eur | same | same | same |
| `housing_allowance.full_support_income_per_child` | 296 | eur | same | same | same |
| `housing_allowance.water_per_person` | 20 | eur | same | same | "Vesimaksuksi hyväksytään 20 e/kk henkilöä kohti." |
| `housing_allowance.heating_first_person` | 46 | eur | same | same | "Jos ruokakunnassa on 1 henkilö, lämmityskuluiksi hyväksytään 46 e/kk." |
| `housing_allowance.heating_additional_person` | 16 | eur | same | same | "lämmityskuluihin lisätään 16 e/kk jokaista seuraavaa henkilöä kohti." |
| `housing_allowance.heating_first_person_east` | 48 | eur | same | same | "Etelä-Savon, Pohjois-Savon ja Pohjois-Karjalan maakunnissa hyväksytään lämmityskuluiksi 1 henkilön ruokakunnassa 48 e /kk" |
| `housing_allowance.heating_additional_person_east` | 17 | eur | same | same | "...48 e /kk ja jokaista seuraavaa henkilöä kohti 17 e/kk." (the Etelä-Savo line) |
| `housing_allowance.heating_first_person_north` | 50 | eur | same | same | "Pohjois-Pohjanmaan, Kainuun ja Lapin maakunnissa hyväksytään lämmityskuluiksi 1 henkilön ruokakunnassa 50 e/kk" |
| `housing_allowance.heating_additional_person_north` | 17 | eur | same | same | "...50 e/kk ja jokaista seuraavaa henkilöä kohti 17 e/kk." (the Pohjois-Pohjanmaa line) |
| `housing_allowance.max_costs.group_1.persons_1`–`_4` | 563, 808, 1 019, 1 188 | eur | same | same, under "Espoo, Helsinki, Kauniainen ja Vantaa" | "1 henkilö, asumismenoiksi hyväksytään enintään 563 e/kk" … "4 henkilöä, … 1 188 e/kk" |
| `housing_allowance.max_costs.group_1.additional_person` | 148 | eur | same | same | "yli 4 henkilöä, … 1 188 e/kk + 148 e/kk jokaista seuraavaa henkilöä kohti." |
| `housing_allowance.max_costs.group_2.persons_1`–`_4`, `.additional_person` | 447, 652, 828, 981; 134 | eur | same | same, under the 24 named towns (Tampere, Turku, …) | the group's lines |
| `housing_allowance.max_costs.group_3.persons_1`–`_4`, `.additional_person` | 394, 574, 734, 875; 129 | eur | same | same, under "Muut kunnat" | the group's lines |

The max-cost lines repeat per group with the same wording; the seed checks the quote against the
lines under the group's heading (the snapshot keeps the order). Heating regions: Etelä-Savo,
Pohjois-Savo, Pohjois-Karjala ("east"); Pohjois-Pohjanmaa, Kainuu, Lappi ("north") (938/2014 § 9
2 mom; the municipality's region from `statfi/municipalities-2026.json`).

Yleistuki (48/2026, 1290/2002):

| Name | Value | Unit | Valid | Source | Quote |
| --- | --- | --- | --- | --- | --- |
| `yleistuki.full_daily` | 37.21 | eur | 2026-05-01–2027-01-01 | Kela `yleistuki.txt` (3.11.2026) | "37,21 e/pv" |
| `yleistuki.days_per_month` | 21.5 | days | 2026-05-01– | 1290/2002 6 luku 2 § 3 mom, Finlex snapshot `fin@20260629` | "katsotaan kuukauteen sisältyvän 21,5 työpäivää" |
| `yleistuki.earned_income_rate` | 50 | percent | 2026-05-01– | 1290/2002 4 luku 5 § (applied by 48/2026 § 15), Finlex snapshot | "Soviteltu työttömyysetuus lasketaan siten, että etuus ja 50 prosenttia saadusta tulosta" (the wording until 31.12.2026; the 2027 wording also deducts 50 per cent) |
| `yleistuki.means_test_limit` | 311 | eur | 2026-05-01– | 48/2026 § 17 | "joka ylittää 311 euroa kuukaudessa" |
| `yleistuki.means_test_rate` | 50 | percent | 2026-05-01– | 48/2026 § 17 | "vähennetään 50 prosenttia siitä 16 §:ssä säädetyn mukaisesti määrätystä tulojen osasta" |

`means_test_*` are seeded for completeness and sourced, but v1 computes yleistuki from wages only
(D17).

Toimeentulotuki (1412/1997):

| Name | Value | Unit | Valid | Source | Quote |
| --- | --- | --- | --- | --- | --- |
| `toimeentulotuki.basic_amount_single` | 596.32 | eur | 2026-01-01–2026-03-01 | Kela `toimeentulotuki-ohje.txt` (30.10.2026) | "1.1. - 28.2.2026 596,32 euroa" |
| `toimeentulotuki.basic_amount_single` | 578.43 | eur | 2026-03-01–2027-01-01 | same | "Yksin asuvan henkilön perusosan määrä on 1.3.2026 alkaen 578,43 euroa" |
| `toimeentulotuki.other_adult_share` | 86 | percent | 2026-01-01– | 1412/1997 § 9 | "muulla kuin 1 kohdassa tarkoitetulla 18 vuotta täyttäneellä henkilöllä 86 prosenttia" |
| `toimeentulotuki.single_parent_increase` | 15 | percent | 2026-01-01– | 1412/1997 § 9 | "Yksinhuoltajalle maksetaan yksin asuvan henkilön perusosa 15 prosentilla korotettuna." |
| `toimeentulotuki.child_10_17_share` | 72.2 | percent | 2026-01-01– | 1412/1997 § 9 | "10–17-vuotiaalla lapsella 72,2 prosenttia" |
| `toimeentulotuki.child_under_10_share` | 65 | percent | 2026-01-01– | 1412/1997 § 9 | "alle 10-vuotiaalla lapsella 65 prosenttia" |
| `toimeentulotuki.second_child_reduction` | 5 | percent | 2026-03-01– | Kela `toimeentulotuki-ohje.txt` | "perusosa toisesta lapsesta on 5 % ja kolmannesta ja sitä useammasta lapsesta 10 % alempi" (the act says it in words: "viisi prosenttiyksikköä") |
| `toimeentulotuki.third_child_reduction` | 10 | percent | 2026-03-01– | same | same |

Housing norms per municipality: the annex of decree 144/2024 for 2026 (`fin@20250965`) and for
2027 (`fin@20260765`), a generated table (D19), e.g. Tampere 589 / 743 / 853 / 925 EUR for one
to four persons, +107 per further person (2026). Rounding: basic amounts to the cent, halves up
(Kela's table: 578,43 × 65 % = 375,98).

---

## Decision log

(filled during the run: date, task, question, options, choice, reason, reversible, owner to
confirm)

Closed 2026-11-16 (owner): every entry marked "Owner to confirm: yes" stands as chosen, for
now; the phase is considered done. One wording item stays open in `STATUS.md` (two English
texts that say "yleistuki"), and the limitations still in the code are parked there.

- 2026-11-10, 6.1 — D12 dates four 1412/1997 § 9 rows (`toimeentulotuki.other_adult_share` 86,
  `single_parent_increase` 15, `child_10_17_share` 72.2, `child_under_10_share` 65) from
  2026-01-01, but the corpus's § 9 wording on that date is the older one (85 / 14 / 70 / 63 %), so
  the seed refuses them. Options: valid_from 2026-02-01 (26/2026 in force) / 2026-03-01 (26/2026's
  transitional provision: applications for time before 1.3.2026 use the old § 9) / also seed the
  old values for January–February. Choice: **2026-03-01**, values unchanged, no rows for
  January–February. Reason: the amendment's own provision ("Toimeentulotukea koskevaan
  hakemukseen, joka koskee 1 päivää maaliskuuta 2026 edeltävää aikaa, sovelletaan … 9 … §:ää",
  `fin@20260026`), matching Kela's table and the child-reduction rows. Reversible: yes. Owner to
  confirm: yes (a parameter period).
- 2026-11-10, 6.1 — `benefits.trace` needs a domain field: `Benefit` forbids extra fields.
  Choice: `Benefit.trace: dict[str, JsonValue] | None`, encrypted; the export bundle carries it,
  so the export schema goes to "7" (its rule: bump on any added field), `openapi.json` and the
  frontend schema regenerated. Reason: ADR-0028 (every benefit row carries a trace); 6.7 may
  type it. Reversible: yes. Owner to confirm: no.
- 2026-11-10, 6.1 — `findings.kind` has no database constraint, so migration 0011 adds none for
  `CALCULATION_DIFFERS` (D20, D23); the enum value comes with 6.7. "A second run writes nothing"
  read literally: an unchanged run writes no `corpus_events` row. Reversible: yes. Owner to
  confirm: no.
- 2026-11-10, 6.5 — Kela's yleistuki cases yt-3 (other income 411 EUR) and yt-5 (wages and
  other income) need the 48/2026 § 17 means test, which D17 and ADR-0028 left out, but the phase
  criterion asks for all six. Options: apply § 17 with the seeded `means_test_*` parameters
  (amends D17 and ADR-0028) / narrow the criterion to the four wage-only cases. Choice: **apply
  § 17**, decided by the owner when asked during the run. Reason: the parameters are sourced and
  signed off (D12); yt-3 then gives Kela's 34.88 EUR a day; the case-file mapping doesn't change.
  Reversible: yes. Owner to confirm: no (the owner's own answer).
- 2026-11-10, 6.5 — the review found simplifications the traces didn't disclose. Choice: new
  assumption codes, no change to the computation: `electricity_and_insurance_not_counted`
  (toimeentulotuki; 1412/1997 § 7 a 1 mom 4 and 5 kohta), `household_is_one_family` (every adult
  at 86 % and every member's income counted; § 9 1 mom 3 kohta, § 9 2 mom, § 11 1 mom),
  `not_living_with_parents` (yleistuki; 48/2026 § 18 not modelled); toimeentulotuki refuses
  months before 2026-03-01 (the pre-reform § 9 and § 11 aren't modelled). Reason: ADR-0028's
  assumptions are documented in the trace. Reversible: yes. Owner to confirm: yes (the codes and
  their wording).
- 2026-11-10, 6.6 — which decisions the reproduction check (D13) compares. In the domain,
  `DecisionStatus.ACTIVE` is a review status, and a letter becomes one decision row per period.
  Options: every active row, ended periods included / only rows in force on the current month /
  one comparison per letter. Choice: **every active row with a period and amount, on its first
  month**; 6.7 raises one `calculation_differs` per row. So Aleksi's housing allowance letter
  gives two findings: August (455 EUR on 905 EUR, calculated 262.50) and September (412 EUR on
  1 650 EUR, calculated 0); the yleistuki decision reproduces. Reason: D13 reads per row; per letter
  the 412 EUR row would never be compared; rows in force only would dismiss the finding once the
  period ends although the letter's amounts still stand. Reversible: yes (6.7 can group by
  `document_id`). Owner to confirm: yes.
- 2026-11-10, 6.6 — no income recorded up to the month is a missing fact
  (`income.earned_monthly_gross`), so the estimates are refused with a reason code instead of
  assuming zero income (which would raise a `possible_entitlement` on an unknown income, e.g.
  Mikael). `ended` comes before `maybe_eligible` and doesn't expire, as ADR-0028 words it, though
  a monthly toimeentulotuki decision that ended then hides a new estimate. Reversible: yes. Owner
  to confirm: yes (both).
- 2026-11-10, run (from 6.7) — test runs: the full `just lint test` takes about 12 minutes.
  Choice (owner, asked during the run): one full `just lint test` per task, on the final state
  after the review and its fixes, right before the commit; while implementing and in fix rounds
  only `just lint` and the tests of the touched areas. Every commit still has one green full run.
  Faster tests (`pytest-xdist`, per-worker test databases) wait for a task after the phase.
  Reversible: yes. Owner to confirm: no (the owner's own answer).
- 2026-11-10, 6.7 — finding keys. The first version keyed findings on the amount, so a moved
  estimate (a new month, a new parameter period, the 2027 norms) would bring back a finding the
  user had dismissed. Choice: `calculation_differs` keyed on the decision row's objects and month,
  `possible_entitlement` on its objects and benefit code, like the cross-check (objects + month);
  an open finding whose amount or rules version changes is updated in place; a key the user
  answered isn't raised again. Reason: ADR-0028 and the cross-check's rule ("not raised again once
  resolved"). Reversible: yes. Owner to confirm: yes.
- 2026-11-10, 6.7 — the seed option of D18 is `seed_persona(..., benefits=False)` by default; only
  `just seed` (`_seed_dev`, also the demo's) passes True, so every agent test, eval and phase 7
  seed stays as recorded. The agent eval replay is unchanged (no misses). Agent-visible views
  don't include findings and the demo's cassettes never call `list_benefits`, so the demo replay
  shouldn't miss (inferred from the cassettes, `just demo-up` not run). Reversible: yes. Owner to
  confirm: no.
- 2026-11-10, 6.10 — review choices in the scenario engine. (1) take_job's `situation.main`
  change counts only in the months of the job's income change, so a short job doesn't end
  yleistuki after it (the spec still sets the situation from the start on confirm, ADR-0029).
  (2) `paid_differs` only for housing allowance (1 EUR a month): a yleistuki decision states the
  full daily rate while the payment is adjusted by wages, and toimeentulotuki decisions aren't
  compared (ADR-0028). (3) `your_action` items need a decision paying the benefit (the duties are
  the recipient's); `calculated` items show when either side computes it. (4) A yleistuki
  recipient taking full-time work keeps the earnings-adjusted amount, disclosed with an assumption
  code; whether full-time work ends yleistuki is a legal rule for the owner. (5) Toimeentulotuki in
  a scenario counts the computed housing allowance on both sides (like with like, ADR-0029), so
  What if can show an estimate where the Benefits view, which counts the paid amount (ADR-0028),
  shows none. (6) Totals are the applicant's gross wages plus the three benefits (D22 doesn't say
  whose wages); a partner's income lowers the benefits but isn't in the total, labelled "your
  wages + benefits". Reversible: yes. Owner to confirm: yes ((4)–(6)).
- 2026-11-10, 6.8 — no `GET /v1/benefits/{id}`: the list is at most one row per benefit code
  and the whole Benefits view (about 43 kB for Aleksi). `BenefitItem` extends a new `BenefitCard`
  (the old fields), and the agent tool `list_benefits` reads `load_benefit_cards`, so its output
  stays byte-identical (D18). The reproduction shown is the latest decision's; rows of one letter
  sharing a date are ordered by period start. Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.12 — "axe clean at 1280 and 360 px (Vitest)": jsdom has no layout and the
  views don't render differently by width, so Vitest's axe covers the DOM rules at both widths;
  layout and contrast at 1280 and 360 px are checked in a real browser by 6.14's Playwright pass,
  as earlier phases did (8.8–8.14, A.2, A.3). Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.11 — confirming a non-periodic change that starts in a later month (rent,
  municipality, household). The first version kept the old fact until the day before and added
  the new one, against ADR-0008's one confirmed fact per key, and a later `correct_fact` lost one
  of them. Options: confirm once it starts / one confirmed fact per key per day (ADR amendments,
  validity-aware fact commands). Choice: **confirm once it starts** (owner, asked during the run):
  `confirm_life_event` refuses while a non-periodic change starts after the current month, then
  supersedes as onboarding answers do; future monthly income stays allowed. Reason: ADR-0029's
  "confirm once it happens", no ADR change. Reversible: yes. Owner to confirm: no (the owner's own
  answer).
- 2026-11-11, 6.11 — after a limited job, D17's carry-forward would read the job's pay into the
  following months. Choice: **confirm also writes the month after the job** with the pre-job income
  the rules read (owner, asked during the run), so the facts match what the scenario showed.
  Reversible: yes. Owner to confirm: no (the owner's own answer).
- 2026-11-11, 6.11 — review choices: confirm doesn't supersede a document's pending proposed income
  (documents supersede life-event facts, ADR-0029); a saved result whose current month has passed
  is refused at confirm ("preview again"); wages and totals built on carried-forward income are
  `estimated`. Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.11 — with "confirm once it starts", a stale rule on the result's month made
  `job_ends` unconfirmable (its situation changes next month at the earliest). Choice: `stale_result`
  only when a change would write a fact for a month before the current one; `not_started` while a
  non-periodic change starts later. So a saved change is confirmable in its start month without
  saving again. A limited take_job's restore month is a spec field, `restore_after` (periodic
  changes only, unless "until further notice"). Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.11 — known limitation: a confirmed non-periodic change (rent, municipality,
  household) replaces the fact without validity, as onboarding answers do (ADR-0008), so earlier
  months, and a past decision's reproduction, read the new value. A yleistuki recipient's
  `income.other_monthly` isn't written into a job's months, so the rules don't read it there.
  After a limited job, take_job's `situation.main` stays at the job's working time (written as an
  onboarding answer, no end), while the scenario applied it only during the job; and with no
  income recorded before the job, nothing is written for the month after, so D17 carries the
  job's pay forward. Reversible: yes. Owner to confirm: yes.
- 2026-11-11, 6.13 — What if's what-changes sources had no section version, so they showed as
  plain text (AGENTS.md rule 7). Choice: `ScenarioResultView` gains an additive
  `what_changes_sources` (code, statute, section, section version id or none), resolved in the same
  `resolve_citations` call as the traces, at the result's month, so a saved snapshot cites the
  wording of its month; the frontend opens the citation sheet for each. Reversible: yes. Owner to
  confirm: no.
- 2026-11-11, phase review — Benefits and the Now summary labelled a paid or changed benefit's
  amount and period `calculated`; ADR-0028 says the decision's (`document`; only yleistuki's daily
  amount × 21,5 is `calculated`). Fixed in `queries/benefits.py` and `queries/now.py` from the stored
  assessment. The agents' `list_benefits` card keeps the old label (D18: no tool output change),
  for the agent quality task. Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.14 — the Playwright pass at 360 px found two layout faults in What if: the month
  tables' sideways-scrolling box wasn't keyboard-focusable (axe `scrollable-region-focusable`) and
  the trace buttons' long labels didn't wrap. Fixed outside 6.14's `Owns:` in
  `what-if/result.tsx` (the box is a focusable `role="group"` named by the table caption; a
  `region` collided with the wages and total landmarks' names) and `components/trace/trace.tsx`
  (`whitespace-normal`). Reversible: yes. Owner to confirm: no.
- 2026-11-11, 6.14 — `what-if.spec.ts` seeds Aleksi itself (`just seed aleksi --user aino.testi`),
  because earlier specs of a full run empty aino.testi's file, and pins the browser clock to the
  demo instant: the form offers months from the browser's today while the demo API's month is
  2026-10. The same mismatch exists in the demo for a person (Later in `STATUS.md`). Reversible:
  yes. Owner to confirm: no.

---

## 6.1 Parameter sources, migration 0011 and the seed
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/db/migrations/versions/0011_rules.py,
backend/src/raindeer/db/models/corpus.py, backend/src/raindeer/db/models/case_file.py (the `benefits`
trace column only), backend/src/raindeer/domain/corpus.py (parameters only),
backend/src/raindeer/db/repositories/corpus.py (parameters only),
backend/src/raindeer/commands/corpus/seed_parameters.py, backend/src/raindeer/corpus/parameters.yaml,
backend/src/raindeer/corpus/tools.py (`get_parameter` only), backend/tests/corpus/test_corpus_parameters*.py,
backend/tests/db/test_migration_0011*.py
Depends on: owner: ADR-0021 amendment 2026-11-10 accepted, D12 signed off (both 2026-11-10)
Parallel: A
Checks: `just lint test`; the migration upgrades and downgrades on the test database

What was task 5.11, with external sources (ADR-0021 amendment 2026-11-10):
- Migration 0011: `parameters.source_section_version_id` nullable; `source_kind`, `source_title`,
  `source_url`, `source_published`, `source_read_on`, `source_snapshot`; a check that a row is
  exactly one kind; `benefits.trace` (encrypted, nullable); the new finding kind if `findings.kind`
  is constrained in the database (D20, D23). Downgrade tested.
- Domain `Parameter` and `ServedParameter` carry the source as a tagged union (corpus section
  version id, or external title, URL, dates and snapshot path).
- `corpus/parameters.yaml`: exactly D12's table, reviewed by the owner on 2026-11-10. Corpus
  command `seed_parameters`: resolves a corpus source as of `valid_from` in Finnish and checks the
  quote in that section version's text; checks an external quote in its snapshot (and for the
  max-cost lines, under the group's heading); refuses a value not in the quote (Finnish number
  formats); upserts by name and period; writes a `corpus_events` row; a second run writes nothing.
- `get_parameter(name, as_of)` in `corpus/tools.py`: reviewed rows only, `NotFound` otherwise;
  and a repository read of all reviewed parameters in force on a date, for 6.7.

Done when:
- [x] The seed refuses a wrong quote, a quote outside its snapshot or group, and a value not in
  its quote, for both source kinds (tests) — `test_an_external_entry_is_refused`,
  `test_a_corpus_entry_is_refused`, `test_a_line_of_a_later_group_is_refused_whatever_the_seed_names`
- [x] Every row of D12 seeds from the corpus fixtures and the reference snapshots; a second run
  writes nothing (test on the test database) — all 42 rows, with the four § 9 rows from
  2026-03-01 (decision log); `test_d12_seeds_from_the_fixtures_and_a_second_run_writes_nothing`
- [x] An unreviewed parameter is stored but not served; a reviewed one is served for dates in its
  period only (tests) — `test_unreviewed_rows_are_stored_but_not_served`,
  `test_a_reviewed_external_row_is_served_in_its_period_only`
- [x] Migration 0011 upgrades and downgrades; `just lint test` green — `test_migration_0011.py`
  on the test database; `just lint test` 7334 passed, 4 skipped, frontend 338 (before the review
  fixes; after them `just lint` and `tests/corpus`, `tests/db` and the touched tests, 1504 passed)

Notes:
- Implemented by an `implementer` (opus, high). Decisions in the log: the four § 9 rows from
  2026-03-01 (owner to confirm); `Benefit.trace` as a domain field, export schema "7",
  `openapi.json` and the frontend schema regenerated; no finding-kind migration (`findings.kind`
  is not constrained).
- Review fixes: a max-cost group ends at the first line that isn't one of its "N henkilö(ä),
  asumismenoiksi …" lines, whatever the seed names; a stored reviewed row's value, unit, source or
  quote is refused ("a newer source is a new period", ADR-0021 amendment); notes, review fields and
  `valid_to` may change.
- The owner seeds the dev database with `just corpus-sync --parameters` after `just migrate`
  (exit 5 when refused, nothing written); the flag is in `raindeer/corpus/__main__.py`, outside
  Owns.
- For 6.7: `reviewed_parameters` returns nothing after a row's `valid_to`; D15 (last known value,
  "assumed unchanged") needs a "latest on or before" read there. A corpus quote is checked only as
  of `valid_from`; an open-ended row isn't re-checked when its section changes later.
- Not verified: a real `just corpus-sync --parameters` against the dev database (the owner's
  step after `just migrate`).

---

## 6.2 Reference tables from the committed sources
Status: done (2026-11-10)
Model: sonnet high
Owns: backend/src/raindeer/engines/rules/reference/ (generated modules and `__init__.py`),
backend/src/raindeer/evals/rules_tables.py (the generator; it reads files, so it stays outside
the pure `engines/`),
backend/tests/engines/rules/test_rules_reference*.py, justfile (one recipe `rules-tables`)
Depends on: —
Parallel: A
Checks: `just lint test`; regenerating the tables changes nothing

- A generator (not run at import) reads `evals/fixtures/reference/` and writes pure Python data
  modules with `TABLE_VERSION = "2026-11-10"` and their source in the docstring:
  - `municipalities`: code → Finnish name, region code and name (308 codes; Åland marked);
  - `housing_allowance_groups`: code → group I, II or III (938/2014 § 10 3 mom: the named towns,
    the rest group III);
  - `heating_regions`: code → `standard`, `east` or `north` (§ 9 2 mom's regions);
  - `toimeentulotuki_housing_norms`: per year (2026 from `fin@20250965`, 2027 from
    `fin@20260765`) code → one to four persons and per further person, from the decree's annex.
- `just rules-tables` regenerates them.

Done when:
- [x] Every mainland municipality (292) has exactly one housing allowance group, region and a
  housing norm for 2026 and 2027; Åland's are marked and have none (tests) — 292 mainland codes,
  16 Åland codes `aland=True` in `MUNICIPALITIES` only (`test_rules_reference.py`)
- [x] The group I and II names in the table equal the list in 938/2014 § 10's section version in
  force on 2026-11-10 in the corpus fixtures, and the group II heading in
  `kela/asumismenojen-ylarajat.txt` (tests) — 4 in group I, 24 in group II, 264 in group III
- [x] Spot values: Tampere (837) group II, `standard`, norms 2026 589/743/853/925/+107 and 2027
  589/765/853/971/+107; Helsinki (091) group I; Akaa (020) group III; a Lapland municipality
  `north` (tests) — and re-parsed from the sources by the reviewer
- [x] Regenerating gives a byte-identical result; the modules pass the engine purity test;
  `just lint test` green — `just rules-tables --check` "up to date"; `just lint test` 7396
  passed, 4 skipped, frontend 338

Notes:
- Implemented by an `implementer` (sonnet, high) in a worktree. Types in a hand-written
  `reference/model.py` (`HousingAllowanceGroup` group_1–group_3 as in D12's names,
  `HeatingRegion`, `Municipality`, `HousingNorm`); norms are whole euros. The 2027 annex is chosen
  by its "1.1.–31.12.<year>" title (`fin@20260765` also carries the 2026 annex); exactly one match
  is required. Groups read from § 10 through the corpus history as of 2026-11-10; a test ties the
  six heating-region provinces to § 9 2 mom's wording.
- The tables' values come only from committed sources (decree 144/2024 annexes, 938/2014 § 9 and
  § 10, Statistics Finland); nothing new for the owner beyond D12/D19.

---

## 6.3 Deadline sources linked to the corpus (was 5.12)
Status: done (2026-11-10)
Model: sonnet medium
Owns: backend/src/raindeer/engines/deadlines/sources.py,
backend/src/raindeer/queries/provenance.py, backend/tests/engines/deadlines/test_deadline_sources*.py,
backend/tests/corpus/test_corpus_deadline_sources.py, backend/tests/queries/test_queries_provenance*.py
Depends on: —
Parallel: A
Checks: `just lint test`; if `/v1/provenance` changes shape, `backend/openapi.json` and the
frontend schema are regenerated (`just openapi`, `pnpm gen:api`)

As 5.12 was specified (`docs/tasks/phase-5.md`):
- Each Finlex `LegalSource` gets an anchor (statute id, section key, subsection where the quote is
  one), plain data in the pure engine.
- A test over every Finlex source: `get_section(anchor, as_of=checked_on, "fin")` returns a section
  version whose text contains the quoted words (whitespace-normalised). EU sources stay text.
- `/v1/provenance/deadline/{id}` lists the section versions of its rule's sources as of the
  deadline's computation date, resolved at read time.

Done when:
- [x] Every Finlex source resolves and contains its quote, or each mismatch is listed under
  "Needs owner review" with the corpus wording (a signed-off quote is not edited) — all 13
  resolve and contain their quotes, no mismatch, no quote edited
  (`test_corpus_deadline_sources.py::test_every_finlex_source_resolves_and_contains_its_quote` on
  the test database; the same check offline in `test_deadline_sources.py`)
- [x] A deadline's provenance shows its sources' section version ids (test) —
  `test_queries_provenance_sources.py`
- [x] The engine purity test still passes; `just lint test` green — 7432 passed, 4 skipped,
  frontend 338

Notes:
- Implemented by an `implementer` (sonnet, medium) in a worktree. `CorpusAnchor` (statute, section
  key, subsection where the quote is one) on each Finlex `LegalSource`; 434/2003 59 § has no
  subsection (its quote spans 1 and 2 mom). `DeadlineRule.sources` (new `RuleSource`) in
  `/v1/provenance/deadline/{id}`; `openapi.json` and the frontend schema regenerated.
- Decisions: the computation date is the deadline's `created_at` in Helsinki (commands set it to
  `ctx.now`; nothing rewrites a deadline's rule); sources come from the current table, not the
  deadline's `table_version` (one version so far; a rule id in two tables fails at import); a
  Finlex source without wording that day is listed with `section_version_id: null`.
- Review fix: 150/1930 2 § and 5 § (the counting rule and holidays every Finnish deadline uses)
  are listed after the rule's own and the delivery rule's sources when one of those is Finlex.
- Check fix: the endpoint tests lacked the module's `user_id` fixture (setup errors in the full
  run).

---

## 6.4 Rules engine core and housing allowance
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/engines/rules/{__init__,inputs,params,trace,housing_allowance,rounding}.py,
backend/tests/engines/rules/test_rules_core*.py, backend/tests/engines/rules/test_rules_housing_allowance*.py,
backend/tests/engines/rules/cases/housing_allowance.yaml, backend/pyproject.toml (mypy strict list
only, if `raindeer.engines.*` isn't covered yet)
Depends on: 6.2; owner: ADR-0028 accepted (2026-11-10)
Checks: `just lint test`

- `inputs`: a typed `MonthInputs` (month, municipality code, adults, children, rent, utilities and
  whether water and heating are paid separately, income components with their provenance and
  source refs) and `Assumption` codes (D10, D16, D17).
- `params`: `RuleParameters`, a typed set built from served parameters by name for one month
  (missing → a clear error naming the parameter), with each value's source for the trace; and a
  test helper building it from `corpus/parameters.yaml` without a database.
- `trace`: `Trace` and `TraceStep` (step code, inputs, parameters used, rule citation: corpus
  statute and section key or external source, result) and assumptions; JSON-serialisable for the
  encrypted column and the API.
- `rounding`: the rules of ADR-0028 (938/2014 § 52: income and caps to full euros, amounts to the
  cent; halves up).
- `housing_allowance.compute(inputs, params, tables) -> Result` (amount, trace): accepted costs
  (rent + flat water per person + flat heating by region when paid separately), the cap by group
  and size (+ per further person), the basic deductible (not below the 10 EUR minimum), 70 %,
  the 15 EUR minimum; Åland refused with a reason code.
- Table-driven cases (`cases/housing_allowance.yaml`, at least 20): every `housing_allowance` case
  of `evals/golden/rules/kela-calculators-2026-11-10.yaml` read directly, plus edges: deductible
  just under 10 EUR, result just under 15 EUR, five and seven persons, each region's heating, no
  income, income rounding, a month in 2027 (parameters carried forward with the assumption).

Done when:
- [x] The five Kela calculator cases give their amount, accepted costs and deductible to the cent
  (tests) — 85.75, 0.00, 276.15, 340.55, 275.80, read from the golden file
  (`test_rules_housing_allowance.py`)
- [x] At least 20 table-driven cases pass; each result's trace names 938/2014 §§ 8, 9, 10, 16, 24
  and 52 or the Kela snapshot for each step, with the parameters used (tests) — 24 cases in
  `cases/housing_allowance.yaml` plus the 5 Kela cases;
  `test_each_step_cites_its_rule_and_the_parameters_used` (§ 12 cited as well)
- [x] `engines.rules` passes the purity test and mypy strict; `just lint test` green — 7550
  passed, 4 skipped, frontend 338 (the two review fixes after it: `tests/engines/rules` 124
  passed, ruff and mypy clean)

Notes:
- Implemented by an `implementer` (opus, high) in a worktree. `RULES_VERSION = "2026-11-10"` in
  `engines/rules/__init__.py`. `RuleParameters` is a container with unit-checked getters (`eur`,
  `percent`, `days`) built by `for_month(month, served)`: the period in force on the 1st, else the
  latest ended one marked `assumed_unchanged` (D15; result provenance `estimated`); two periods
  in force at once are refused; a missing name raises `MissingParameterError` (6.6 catches it).
  Åland and an unknown municipality give `amount=None` with a reason code.
- `inputs.py` already holds every assumption code of ADR-0028 and D9–D17 and the fields 6.5
  needs (`health_expense`, `withholding_rate`, income by `IncomeKind` and `Earner`); the housing
  allowance amount toimeentulotuki needs is passed to 6.5's rule as an argument.
- `tests/engines/rules/rules_support.py` (outside Owns, like `deadline_support.py`) builds
  `RuleParameters` from `corpus/parameters.yaml` with uuid5 section version ids, tests only.
- Review fixes: a computed trace round-trips through JSON (test); the full-support income step
  cites § 16 1 mom (and § 52) only.
- Needs owner review: the assumption codes `no_subtenant` (938/2014 § 9 3 mom),
  `no_disabled_member` (§ 11) and `no_assets` (§ 13) in every housing allowance trace (D16).

---

## 6.5 Yleistuki and toimeentulotuki rules
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/engines/rules/{yleistuki,toimeentulotuki}.py,
backend/tests/engines/rules/test_rules_yleistuki*.py, backend/tests/engines/rules/test_rules_toimeentulotuki*.py,
backend/tests/engines/rules/cases/{yleistuki,toimeentulotuki}.yaml
Depends on: 6.4
Parallel: B
Checks: `just lint test`

- `yleistuki.compute`: daily = full daily − 50 % of the month's gross wages / 21,5, to the cent,
  not below zero; monthly = daily × 21,5 to the cent, halves up (the Kela calculator's rule,
  recorded cases); from wages only (D17), with the assumption code.
- `toimeentulotuki.compute`: basic amounts by household (one adult alone; two or more adults at
  86 % each; one adult with children as single parent +15 %; children as under 10 with the
  sibling reductions, D16), rent and water as recorded (rent above the 2026/2027 norm counted in
  full with the norm and a note, D9), the month's health expense (`expenses.large_recent_*` of
  kind `health_care` or `dental` dated in the month), minus net income (wages and yleistuki at
  the withholding rate, housing allowance as computed, D11); amount = expenses − income when
  positive.
- Interactions in one month: yleistuki → housing allowance (counts gross yleistuki, D17) →
  toimeentulotuki (counts both, net); a function computing all three for a `MonthInputs` with
  their traces.
- Table-driven cases (at least 15 each): every yleistuki and toimeentulotuki case of the Kela
  file, plus edges (wages above the full amount, the rounding half-up case, no payslip → gross as
  net, rent above the norm, a single parent, three children, 2027 norms).

Done when:
- [x] The six yleistuki and three toimeentulotuki Kela cases give their amounts to the cent
  (tests) — yt-3 and yt-5 with the § 17 means test (owner, decision log); read from the golden
  file (`test_rules_yleistuki.py`, `test_rules_toimeentulotuki.py`)
- [x] At least 15 table-driven cases per benefit pass, and the combined month (all three with
  their interactions) is tested on an Aleksi-like household (tests) — yleistuki 6 Kela + over 16
  table cases, toimeentulotuki 3 Kela + over 20; `test_rules_toimeentulotuki_month.py`
  (393.67 / 157.15 / 277.22)
- [x] Traces cite 48/2026 § 15 and § 17, 1290/2002 (external), 1412/1997 §§ 7, 7 a, 9 and 11 or the
  Kela snapshots, with each assumption code that applied (tests) — also 48/2026 § 16, 1412/1997
  §§ 6 and 7 b, decree 144/2024's annex (external)
- [x] `just lint test` green — 7801 passed, 4 skipped, frontend 338 (with 6.9)

Notes:
- Implemented by an `implementer` (opus, high) in a worktree. The combined month is
  `engines/rules/month.py` (`compute_month`, outside Owns, the task's "function computing all
  three"); minimal additions to `inputs.py` (assumption codes) and `trace.py` (one reason code).
- The owner decided the § 17 means test during the run (ADR-0028 amendment, D17 amendment,
  decision log): the applicant's other income (not yleistuki), each item rounded down to full
  euros (§ 17 1 mom), above 311 EUR reduces the monthly amount by 50 %. Not modelled and
  disclosed: § 16 2 mom's exclusions, § 17 3 and 4 mom, § 18 (`not_living_with_parents`).
- Review: new assumption codes `means_test_income_as_recorded` (replaces
  `yleistuki_from_wages_only`), `not_living_with_parents`, `electricity_and_insurance_not_counted`,
  `household_is_one_family`; toimeentulotuki refuses months before 2026-03-01
  (`month_before_supported_period`); the norm step cites decree 144/2024's annex snapshot.
  Decisions: the housing norm is compared with rent only (§ 7 a 2 mom); the payslip withholding
  rate applies to every earner's gross income (D11 names one rate); the computed yleistuki counts
  as income only when the inputs carry a yleistuki payment.
- For 6.6: child benefit isn't excluded by 1412/1997 § 11 2 mom, so it counts as income; if the
  case file's `income.other_monthly` leaves it out, toimeentulotuki for families is overstated.

---

## 6.6 Benefit assessment and the reproduction check
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/engines/rules/{assess,case_inputs}.py,
backend/tests/engines/rules/test_rules_assess*.py, backend/tests/engines/rules/test_rules_case_inputs*.py
Depends on: 6.5
Checks: `just lint test`

- `case_inputs`: pure mapping from domain objects (confirmed facts, active decisions, the
  withholding rate) to `MonthInputs` for a month (ADR-0028 "Inputs from the case file", D16, D17),
  each value keeping its provenance and source object; the latest month with income carried
  forward with its assumption code.
- `assess(case, month, params, tables) -> Assessment`: per benefit code the status, amount with
  provenance, period, basis refs and trace (D14); the maybe-eligible estimates; and the
  reproduction results for each active housing allowance and yleistuki decision (D13): computed
  amount, decision amount, differs or not.
- Tests on table cases and on each seeded persona's golden extraction-derived objects (no
  database): Aleksi, Jari, Mikael, Sanna, Iida.

Done when:
- [x] Each status rule of ADR-0028 has a test, including `changed` and `ended` (tests) —
  `test_rules_assess.py` (paid, corrected amount, yleistuki × 21,5, changed, ended, ended with a
  future decision, maybe eligible per benefit, not relevant)
- [x] On Aleksi's objects: housing allowance and yleistuki `paid` from the decisions; the housing
  allowance decision's second period differs (calculated 0 EUR on 1 650 EUR against 412 EUR), the
  yleistuki decision reproduces (37,21 a day); toimeentulotuki assessed with the payslip's
  withholding rate (tests) — `test_rules_assess_personas.py`; the first period differs too (455
  against 262.50; decision log)
- [x] An Åland municipality, a missing fact (no rent, no municipality) and a month without
  parameters give a status with a reason code, not an exception (tests) — `test_rules_assess.py`
  (also no income)
- [x] `just lint test` green — 7915 passed, 4 skipped, frontend 338; the review fixes after it
  (pure engine modules nothing else imports yet): `tests/engines` 902 passed, `just lint` clean

Notes:
- Implemented by an `implementer` (opus, high) in this checkout. `assess(case, month, parameters,
  tables)` takes every reviewed `ServedParameter` and builds `RuleParameters` per month needed;
  `CaseFile(facts, decisions, withholding_rate)` and a `withholding_rate(extraction)` helper for
  6.7. Outside Owns, minimal: `inputs.py` (`CHILD_BENEFIT_AS_RECORDED`), `toimeentulotuki.py`,
  `trace.py` (`MISSING_FACT`, `MISSING_PARAMETER`), `month.py` (`housing_allowance_paid`), and
  `tests/engines/rules/case_support.py` (in-memory facts and decisions).
- Decisions (log): every active decision row compared on its first month (Aleksi: two differing
  rows); no income recorded is a missing fact; `ended` before `maybe_eligible`. Also: the trace is
  the month's estimate from the case file for every status, the paid yleistuki × 21,5 conversion
  isn't a trace step; toimeentulotuki counts housing allowance as a decision pays it, else as
  computed (so Aleksi's October toimeentulotuki is `not_relevant`, estimate 0); only confirmed
  facts count, utilities left out are 0; `household.others_income_monthly_gross` is
  `IncomeKind.OTHER` of `OTHER_MEMBERS`; a housing allowance row without an income basis isn't
  compared, a yleistuki row without one counts as no wages; a "receives yleistuki" answer
  without a decision gives `not_relevant`.
- Review fixes: rows starting after the month don't count as the latest; a future active decision
  holds back `maybe_eligible` (`ended` with it as basis, or `not_relevant` while none has started);
  the yleistuki reproduction doesn't need a rent fact.
- Persona estimates (golden objects, in memory): Sanna yleistuki maybe eligible 179.96; Jari
  housing allowance 290.85; Iida housing allowance 350 and toimeentulotuki 164.56. Sanna's
  (145.25 vs 318) and Mikael's (0 vs 296) decisions differ as well (D3). Not verified: that the
  in-memory build matches the database seed (it skips intake validation; Jari's misprinted payslip
  counts here) — 6.7's seed tests show it.

---

## 6.7 `recompute_benefits`, findings, the job and the seeds
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/commands/recompute_benefits.py, backend/src/raindeer/commands/_facts.py
(the recomputation hook), backend/src/raindeer/commands/_benefits.py,
backend/src/raindeer/domain/findings.py, backend/src/raindeer/domain/kinds.py (if needed),
backend/src/raindeer/worker/ (the job registration), backend/src/raindeer/evals/seed.py,
backend/tests/commands/test_commands_recompute_benefits*.py, backend/tests/evals/test_seed*.py,
frontend/src/messages/{fi,sv,en}/objects.json (the new kind's texts)
Depends on: 6.1, 6.6
Checks: `just lint test`; `just eval agents` (replay) through `eval-runner`: unchanged result

- System command `recompute_benefits` (ADR-0008, system only): loads the confirmed facts, active
  decisions, the latest reviewed payslip extraction's withholding rate and the reviewed
  parameters for the months needed, runs `assess` for the current month (the clock), upserts one
  `Benefit` row per benefit code with status, amount, period, basis, `rules_version` and the
  encrypted trace; raises, keeps or dismisses `calculation_differs` (D20) and
  `possible_entitlement` findings with the cross-check's rules (no duplicate while open; not
  raised again once resolved; dismissed by the system when it no longer holds).
- `request_recomputation` enqueues a worker job running it (like the cross-check), called after
  commit by the fact commands, `review_document`, `record_extraction` and `confirm_life_event`.
- The seed: `just seed` and the demo seed dispatch `recompute_benefits` on `seeded_on`; the
  seeds of the agents' replay tests and the agent eval pass the option that skips it (D18).
- `FindingKind.CALCULATION_DIFFERS` and its payload; fi, sv and en texts (calm, no blame: "Our
  calculation differs from the decision") for the owner's sign-off.

Done when:
- [x] Recompute writes one row per benefit with its trace, is idempotent (a second run changes
  nothing and raises no finding twice), and follows the finding rules above (tests) —
  `test_commands_recompute_benefits.py` (incl. updates in place, a dismissed key stays dismissed)
- [x] Confirming, correcting and dismissing a fact, reviewing a document and recording an
  extraction each enqueue the job after commit (tests) — a failed command queues nothing
- [x] `just seed aleksi` yields Aleksi's benefits and the `calculation_differs` finding of 6.6;
  the phase 7 integration test, the agent tests and `just eval agents` replay unchanged
  (tests, eval report) — `test_seed_benefits.py` (Aleksi's two findings, see the 6.6 decision);
  `eval-agents-2026-11-10.replay.local` equals the 2026-11-07 baseline
- [x] `just lint test` green — 7959 passed, 4 skipped, frontend 342

Notes:
- Implemented by `implementer`s (opus, high) in this checkout: the first was stopped at the
  owner's session limit (wip commit `a6d1de6`), a second finished it. Outside Owns, minimal:
  `queries/now.py` (`CalculationDiffersPayload` in Now's payload union, needed to serialise the
  new kind), `openapi.json` and the frontend schema, `components/objects/finding-card.tsx` with
  its test and fixtures, `db/repositories/corpus.py` (`reviewed_parameter_periods`, every
  reviewed period, for D15), `engines/rules/assess.py` (`StoredAssessment`, public
  `trace_sources`), `tests/commands/conftest.py`, `tests/integration/integration_support.py`
  (`run_jobs(..., benefits=False)`; 6.14 opts in), `tests/corpus_support.py`, and two existing
  command tests (the cross-check's job filter, the registry entry).
- Decisions (log): finding keys without the amount, open findings updated in place; the seed
  option `benefits=False` by default, only `just seed` passes True. Also: `review_document`
  always queues the job; `answer_onboarding` queues it too; jobs dedupe per user, four attempts
  with exponential wait like the cross-check.
- `just eval agents` (replay): unchanged against `eval-agents-2026-11-07` (only the dates differ,
  no cassette misses; the owner-rated gate 0.938 fails as in the baseline).
- On the test database, `just seed`'s Aleksi: housing allowance paid 412.00, yleistuki paid
  800.02, toimeentulotuki not relevant, two `calculation_differs` (Aug 455 vs 262.50, Sep 412 vs
  0.00), none for yleistuki; Sanna, Jari and Iida get 6.6's estimates (`test_seed_benefits.py`).
- Not verified: `just seed` and `just demo-up` against the dev database (they need migration 0011
  and `just corpus-sync --parameters` first, else the rows say `missing_parameter`); the demo
  replay is expected to hold (the cassettes never call `list_benefits`; findings aren't in
  agent-visible views). In fi, `{month}` starts the sentence in lower case ("syyskuu 2026: …").
- Needs owner review: the `finding.calculation_differs` texts in fi, sv and en.

---

## 6.8 Benefits API with traces
Status: done (2026-11-10)
Model: sonnet high
Owns: backend/src/raindeer/queries/{benefits,now}.py, backend/src/raindeer/api/ (benefit routes
only), backend/openapi.json, frontend/src/lib/api/schema.d.ts, docs/api/examples/ (benefit
examples), backend/tests/queries/test_queries_benefits*.py, backend/tests/queries/test_queries_now*.py
Depends on: 6.7
Checks: `just lint test` (the frontend schema check included)

- `BenefitItem` gains `trace` (typed view models: steps, values as `Sourced`, parameter sources as
  a corpus section version id or an external source, assumption codes) and the reproduction
  result when the latest decision was compared; `GET /v1/benefits/{id}` if the list gets heavy
  (the run decides, logged).
- The Now view: the `calculation_differs` and `possible_entitlement` cards follow the existing
  finding card shape; a benefit summary lists only what exists.
- Examples under `docs/api/examples/` for a benefits view with a trace, validated by the existing
  examples test; `just openapi`, `pnpm gen:api`.

Done when:
- [x] `GET /v1/benefits` on Aleksi's seeded file returns three benefits with traces whose
  citations resolve through `GET /v1/corpus/section-versions/{id}` (test over HTTP) —
  `test_queries_benefits_http.py` (September's reproduction, 412 against 0)
- [x] No personal value leaves through anything but the authenticated views (existing tests
  extended); the examples validate; `just lint test` green — `test_another_users_data_never_appears`
  extended to traces; `just lint test`: backend 8053 passed, 4 skipped, with one failure, the
  committed `openapi.json` stale after merging over 6.10 (a new assumption code); regenerated
  (`just openapi`, `pnpm gen:api`), then `test_openapi.py` passed, `just lint` clean, frontend 342
  passed

Notes:
- Implemented by an `implementer` (sonnet, high) in a worktree; the review fixes were made there
  too (the worktree can't write to the main checkout) and taken over the squash. Outside Owns,
  minimal: `agents/tools.py` (`list_benefits` reads `load_benefit_cards`, output unchanged, D18),
  `db/repositories/corpus.py` (`stored_wordings`, one batched query for the trace's statute
  citations), `frontend/src/app/(app)/benefits/benefits.test.tsx` (fixtures get the new fields),
  `tests/engines/rules/test_rules_benefits_view.py` (rebuilds the example).
- `BenefitItem` adds `trace` (typed steps, `Sourced` values, parameter sources as a corpus
  section version id or an external source without its snapshot path, assumption codes),
  `missing` and `reproduction` (the latest decision's: decision date, then period start, then id).
  A step is an estimate when it reads an assumed-unchanged parameter, follows an estimated step,
  is the last step of a trace assuming unchanged parameters, or is toimeentulotuki's housing norm
  carried from an earlier year's table. Statute rules resolve to the Finnish section version in
  force on the trace's month; an overlapping wording resolves to none (logged), not a 500. A
  stored trace that doesn't parse gives `trace: null` and logs the benefit id only.
- Review choice: a reproduction whose decision has been corrected since (its amount no longer the
  stored one) is left out until the recompute job replaces it.
- `docs/api/examples/benefits-seeded.json`: computed from Aleksi's in-memory case file with uuid5
  ids, rebuilt and compared by a test (`WRITE_EXAMPLES=1` rewrites it).

---

## 6.9 Scenario specs, loader and catalog
Status: done (2026-11-10)
Model: sonnet high
Owns: docs/catalog/scenarios/{take_job,job_ends,move_or_rent_change,household_change}.yaml,
docs/catalog/README.md (the scenario specs section), backend/src/raindeer/scenarios/
(`__init__`, `catalog.py`), backend/src/raindeer/domain/scenarios.py, backend/src/raindeer/domain/fact_keys.py
(the new key only), backend/src/raindeer/queries/catalog.py, backend/openapi.json,
frontend/src/lib/api/schema.d.ts, backend/tests/scenarios/test_scenarios_catalog*.py
Depends on: 6.4
Parallel: B
Checks: `just lint test` (the frontend schema check included)

- The spec format of ADR-0029 written into `docs/catalog/README.md`; four specs with their inputs,
  changes, what-changes items (each `your_action` with its corpus source, e.g. 938/2014 § 20 for
  reporting to Kela), `on_confirm` facts, and two golden cases each.
- Loader `raindeer.scenarios.catalog`: refuses a spec whose fact keys aren't registered, whose
  sources aren't in the corpus registry, whose inputs break the kinds' limits or whose
  `on_confirm` doesn't match `changes`; loaded at start-up.
- Fact key `household.others_income_monthly_gross` (D21).
- `GET /v1/catalog` serves `ScenarioSpecView` per type (inputs with kinds, limits and defaults'
  fact keys; what-changes codes), without working texts.

Done when:
- [x] The four specs load; each refusal rule has a test with a broken spec (tests) —
  `tests/scenarios/test_scenarios_catalog.py` (42 refusal cases, each checked by the reviewer to
  fail for its intended reason)
- [x] `GET /v1/catalog` lists the four types with their inputs (test over HTTP); `just lint test`
  green — `tests/queries/test_queries_catalog.py`; 7801 passed, 4 skipped, frontend 338 (with 6.5)

Notes:
- Implemented by an `implementer` (sonnet, high) in this checkout. Outside Owns:
  `scenarios/citations.py`, `tests/corpus/test_corpus_scenario_citations.py` (the citation DB
  test lives in `tests/corpus` for its `sync` helper), and the scenario tests in
  `tests/queries/test_queries_catalog.py` and `tests/commands/test_commands_onboarding_catalog.py`
  (the onboarding list grows by the new key). The tests were written alongside the code, not
  seen failing first; the review fixes' tests were.
- Spec format in `docs/catalog/README.md`: `changes` with `mode: set|add`, `value`,
  `from_month`, `months`, `when`; `check_inputs` and `resolve_changes` in `domain/scenarios.py`
  for 6.10 and 6.11; "until further notice" is six months; `ScenarioTypeEntry.spec` nullable;
  `WhatChangesView` serves benefit and input conditions.
- Review fixes (legal content following the cited sections): 938/2014 § 20 4 kohta only for a
  move (new input `moves`); a rent change without a move gets § 20 5 kohta's item, whose text
  names the 50 EUR decrease threshold; § 20 6 kohta's item names the 400 EUR rise threshold;
  `situation.main` is set only when the new job replaces the current one.
- For 6.10: the `IncomeKind` of `household.others_income_monthly_gross` is open;
  `situation.main` has no `MonthInputs` field. For 6.13: `gross_monthly_pay`'s default
  (current earned income, may be 0) is below its minimum 1.
- Needs owner review: the what-changes items and their sections (938/2014 § 20 4, 5 and 6 kohta
  and § 27; 48/2026 § 22, whose reference to 1290/2002 11 luku 4 § can't be checked in the corpus;
  1412/1997 §§ 17 and 18) and which items go on which type.

---

## 6.10 Scenario engine
Status: done (2026-11-10)
Model: opus high
Owns: backend/src/raindeer/engines/scenarios/ (all modules), backend/tests/engines/scenarios/
Depends on: 6.6, 6.9
Checks: `just lint test`

- `engines.scenarios.run(spec, inputs, baseline, months, params, tables) -> ScenarioResult`
  (pure): applies the spec's `changes` to the baseline's monthly inputs, computes six months
  from the current month for baseline and scenario (ADR-0029), per month and benefit the two
  amounts and their difference, gross wages, totals before tax (D22), the applicable
  what-changes items, and a trace per benefit for the first month that changes; where a decision
  pays a different amount than the baseline, the result says so.
- Golden cases from the specs, plus Aleksi-like runs of each type (a job at 1 600 EUR from next
  month for three months; his job ending; a move to Helsinki at 950 EUR; a partner with 2 000 EUR
  moving in).

Done when:
- [x] Each spec's golden cases and the four Aleksi-like runs give the expected month-by-month
  amounts, derived from the Kela-checked rules (tests with the derivation in the case file) —
  `tests/engines/scenarios/cases/scenarios.yaml` (8 golden cases, 4 Aleksi-like runs, 3 more;
  the reviewer re-derived six of them)
- [x] Inputs outside the spec's limits are refused with the input's name (tests) — 18
  parametrised refusals check `input_name`, incl. a municipality not in the reference tables
- [x] `engines.scenarios` passes the purity test and mypy strict; `just lint test` green — 8021
  passed, 4 skipped, frontend 342

Notes:
- Implemented by an `implementer` (opus, high) in a worktree. `run(spec, inputs, baseline,
  parameters, tables)` and a pure `baseline_from_case(case, current_month, parameters, tables)`;
  `Baseline` holds exactly the six months from the current month. The baseline is computed, not
  the decisions' amounts (ADR-0029; the orchestrator's prompt said otherwise and was wrong): each
  month carries `paid` (assess's paid or changed amount) and, for housing allowance only,
  `paid_differs` (1 EUR). Aleksi's baseline: yleistuki 393.67, housing allowance 157.15,
  toimeentulotuki 243.25, next to paid 800.02 and 412 (D3).
- `situation.main` decides whether yleistuki applies (ADR-0028's rule) and counts only in the
  months of the scenario's earned-income change. Outside Owns, minimal: `Assumption.
  FULL_TIME_WORK_ADJUSTED` (engines/rules/inputs.py) and `ReasonCode.YLEISTUKI_NOT_APPLICABLE`
  (engines/rules/trace.py). Reminder items keep the either-side rule.
- Review decisions in the log (6.10): situation per job months, `paid_differs` for housing
  allowance only, `your_action` items need a paying decision, full-time work while receiving
  yleistuki disclosed, toimeentulotuki like with like, totals = your wages + benefits.
- Needs owner review: the wording of `full_time_work_adjusted` and `yleistuki_not_applicable`
  (texts in 6.12 and 6.13); the log items (4)–(6).

---

## 6.11 `save_scenario`, `confirm_life_event`, preview and the scenario views
Status: done (2026-11-11)
Model: opus high
Owns: backend/src/raindeer/commands/{save_scenario,confirm_life_event}.py,
backend/src/raindeer/commands/_scenarios.py, backend/src/raindeer/queries/scenarios.py,
backend/src/raindeer/api/ (scenario routes only), backend/openapi.json,
frontend/src/lib/api/schema.d.ts, docs/api/examples/ (scenario examples),
backend/tests/commands/test_commands_scenarios*.py, backend/tests/queries/test_queries_scenarios*.py
Depends on: 6.8, 6.10
Checks: `just lint test`; `just eval agents` (replay) unchanged

- `POST /v1/scenarios/preview`: inputs → result, no write, no event (ADR-0029).
- `save_scenario` (user only, D18): validates against the spec, computes, stores inputs and
  results encrypted with `rules_version`, status `saved`.
- `confirm_life_event` (user only): `saved` → `confirmed`, creates the spec's facts as confirmed
  `user` facts with their validity (superseding as onboarding answers do), enqueues the
  recomputation; refuses a confirmed scenario (409).
- `GET /v1/scenarios` (type, status, inputs, headline, computed at) and `GET /v1/scenarios/{id}`
  (results and traces); examples; `just openapi`, `pnpm gen:api`.

Done when:
- [x] Preview, save, list, detail and confirm work over HTTP for each type; confirm creates the
  facts and the recomputed benefits follow them (tests) —
  `test_preview_save_list_detail_and_confirm_each_type`, `test_the_benefits_follow_a_confirmed_move`,
  the command tests in `test_commands_scenarios.py`
- [x] An agent can't call either command (permission tests); every command writes one event;
  the agents' tool list is unchanged (test) — `test_an_agent_cant_call_either_command`, the
  command matrix, `test_the_agents_tool_list_is_unchanged`
- [x] `just lint test` green; the agent replay unchanged — 8130 passed, 4 skipped, frontend 361
  (before the last restore-month fix, which touched `_scenarios.py` and its tests only: those 41
  tests and `just lint` after it); `just eval agents` replay equal to the 2026-11-07 baseline

Notes:
- Implemented by an `implementer` (opus, high) in this checkout, stopped once at the usage limit
  and resumed. `POST /v1/scenarios/preview` (no write, no event), `save_scenario` and
  `confirm_life_event` (user only, FORBIDDEN for agents), `GET /v1/scenarios` (headline
  `total_difference`) and `GET /v1/scenarios/{id}`; money inputs in cents, refusals 422 with the
  input named; confirm writes the stored changes (what the user saw), queues the recomputation and,
  for income, the cross-check. Examples `scenario-preview.json` and `scenario-saved.json`, rebuilt
  by a test.
- Owner decisions during the run (log): a non-periodic change is confirmed once it starts
  (409 `not_started` before) and supersedes as onboarding answers do; a limited take_job also
  writes the month after with the income the scenario showed then (new spec field
  `restore_after`; skipped when that month has its own confirmed income or no income came before).
  Orchestrator: 409 `stale_result` only when a change would write a past month; monthly income
  doesn't supersede a document's pending proposal; wages and totals carry the wage's provenance
  (carried forward → estimated).
- Outside Owns, minimal: `commands/_benefits.py` (`read_case_file`), `commands/_framework/errors.py`
  and `__init__.py`, `api/commands.py` (the two 409s), `engines/rules/case_inputs.py`
  (`income_month_of`), `engines/scenarios/{result,engine}.py` (wage provenance),
  `domain/scenarios.py`, `scenarios/catalog.py`, `docs/catalog/scenarios/take_job.yaml` and
  `docs/catalog/README.md` (`restore_after`), `queries/benefits.py` (`resolve_citations`), test
  support and matrix files, `frontend/.../what-if/what-if.test.tsx` (fixture fields).
- For 6.13: texts for the 409 codes `not_started` and `stale_result`; the confirm dialog should say
  what confirming writes. Known limitations (log, owner to confirm): non-periodic facts without
  validity; a recipient's `income.other_monthly` not written into a job's months; the situation
  after a limited job; nothing restored when no income came before.

---

## 6.12 Benefits view with the trace, and the Now cards
Status: done (2026-11-11)
Model: sonnet high
Owns: frontend/src/app/(app)/benefits/, frontend/src/app/(app)/now/ (the new cards only),
frontend/src/components/trace/, frontend/src/messages/{fi,sv,en}/{benefits,now}.json
Depends on: 6.8
Parallel: C
Checks: `just lint test`

- Benefits after `Benefits.dc.html`: each benefit with status, amount and its provenance badge,
  and "How this was calculated": the trace's steps as inputs → rule → result, each value with its
  provenance, each rule linking to the citation sheet (corpus) or showing the external source
  (title, date, link), the assumptions in plain words; the reproduction result for a compared
  decision.
- Now: the `calculation_differs` and `possible_entitlement` cards, linking to the benefit.
- A shared trace component in `components/trace/` for What if (6.13).
- Texts in fi, sv and en (ADR-0026); nothing rendered from the prototype's numbers.

Done when:
- [x] Vitest covers the three benefits with a trace open, each card, each assumption text, and
  that every value shown comes from the response (`expectOnlyValues`) (tests) — `benefits.test.tsx`
  (the seeded three, fi/sv/en, `expectOnlyValues` over them), `now.test.tsx`, `trace.test.tsx`
  (18 assumption and 6 reason texts in every language)
- [x] axe clean at 1280 and 360 px with a trace open and with each card (tests) — in Vitest
  (jsdom: the DOM rules; the views don't render differently by width); layout and contrast at
  both widths are left to 6.14's Playwright pass (decision log)
- [x] `just lint test` green — 6.12 changes only frontend files: `just lint-frontend` clean,
  `just test-frontend` 37 files, 361 tests (backend unaffected; its run is 6.11's)

Notes:
- Implemented by an `implementer` (sonnet, high) in a worktree. Shared `<Trace trace level?>` and
  `<TraceDisclosure trace label? level?>` in `components/trace/`; texts in `benefits.trace.*` for
  6.13 too; keys flat. Outside Owns, minimal: `components/objects/finding-card.tsx` (the Now
  cards' link to `/benefits#benefit-<code>`; Benefits scrolls to and focuses that card once
  loaded). A refused trace shows its reason; parameters show "valid from" only (`valid_to` is
  exclusive); prototype filter chips not built.
- Review fixes: the means-test assumption text said the opposite in fi (now: other income counted
  as recorded, including income the law leaves out, such as child benefit or housing allowance);
  `yleistuki_not_applicable` worded as the estimate's scope, not a rule of law; the reproduction
  text no longer calls our calculation an estimate next to a "Calculated" badge; heading levels.
- Needs owner review: every new text in `messages/{fi,sv,en}/{benefits,now}.json` (18 assumption
  and 6 reason texts, the reproduction block, the trace's step, input and parameter labels; fi and
  sv drafted by the implementer). The Now card's `finding.calculation_differs` body (6.7) still
  says "our calculation is an estimate", unlike the Benefits wording; settle at sign-off. The
  English name "general support" (objects.json) differs from older texts that say "yleistuki".

---

## 6.13 What if
Status: done (2026-11-11)
Model: sonnet high
Owns: frontend/src/app/(app)/what-if/, frontend/src/messages/{fi,sv,en}/whatIf.json
Depends on: 6.11, 6.12
Parallel: C (after 6.12's component exists)
Checks: `just lint test`

- After `WhatIf.dc.html` and `M_WhatIf.dc.html`: pick a type; the form generated from the spec
  (`GET /v1/catalog`), defaults from the case file; live result from the preview (debounced);
  month table (baseline, scenario, difference per benefit; wages; total before tax) and bars;
  what changes, with sources; the trace component per benefit.
- Save; saved scenarios listed with when they were computed; open one; confirm with a
  confirmation dialog that lists the facts it will create; confirmed state.
- Texts in fi, sv and en.

Done when:
- [x] Vitest: each of the four types renders its form from a spec fixture, previews, saves and
  confirms (mocked API); values only from responses (tests) — `what-if.test.tsx` (`it.each` over
  the four types, `expectOnlyFrom` with the confirm dialog open in each; the saved list and
  detail), `inputs.test.ts`
- [x] axe clean at 1280 and 360 px on the form, a result, the saved list and the confirm dialog
  (tests) — in Vitest at innerWidth 1280 and 360 (jsdom: DOM rules); layout and contrast in 6.14's
  Playwright pass (decision log)
- [x] `just lint test` green — lint clean; backend 8173 passed with two failures in 6.14's new
  code (fixed there); frontend 38 files, 384 tests

Notes:
- Implemented by an `implementer` (sonnet, high) in a worktree (it started at `main`'s alignment
  merge and was reset onto the phase branch); review fixes in this checkout. Form generated from
  `GET /v1/catalog`, defaults from `GET /v1/file` (the newest confirmed fact started by today;
  money, integer and municipality inputs only; a default outside the limits isn't used), month
  options from today in Helsinki plus the spec's offsets (the API validates again); debounced
  preview; month table and bars; what changes with sources; the shared trace component; save,
  saved list, open, confirm dialog listing the facts from `result.changes` with the owner's
  notes (confirmed once it starts; the month after a limited job); 409 texts.
- Review fix (decision log): `ScenarioResultView.what_changes_sources` with section version ids
  resolved at the result's month, so every source opens the citation sheet (backend
  `queries/scenarios.py`, openapi, schema, examples regenerated). The § 18 item no longer names
  Kela (spec `text_en` aligned in `job_ends.yaml`).
- Needs owner review: every new text in `messages/{fi,sv,en}/whatIf.json` (fi and sv drafted by
  agents); "400 euros" and "50 euros" come from 938/2014 § 20's quotes.

---

## 6.14 Rules eval, phase integration test and wrap-up
Status: done (2026-11-11)
Model: opus high
Owns: backend/src/raindeer/evals/rules/, backend/src/raindeer/evals/__main__.py (the `rules`
suite), evals/rules/suite.yaml, evals/reports/eval-rules-<date>.md,
backend/tests/integration/test_phase6_flow.py, frontend/e2e/what-if.spec.ts (if the demo stack
runs), docs/tasks/phase-6.md, docs/implementation-plan.md (Phase 6 outcome), STATUS.md
Depends on: 6.1–6.13
Checks: `just lint test`; `just eval rules`; `just eval agents` (replay) unchanged; `just e2e` on
the demo stack if it can be started (otherwise logged as not verified)

- `just eval rules`: every Kela calculator case and each persona's benefit assessment, a report
  with per-case expected and computed amounts and the persona results; exits 1 on a case off by
  more than 1 EUR.
- `test_phase6_flow.py` over HTTP: Aleksi seeded → benefits with traces → the
  `calculation_differs` finding → a `take_job` preview, save and confirm → facts created →
  benefits recomputed; and a `household_change` confirm.
- Playwright: the What if story on the demo stack (pick take a job, save, confirm), axe at both
  widths, if the stack runs; the A.4 demo story replayed once to see whether phase 6 changed any
  agent request (D18: a miss is logged for the agent quality task, not re-recorded).
- Each phase criterion ticked with evidence or left open with the reason; the "Run summary".

Done when:
- [x] `just eval rules` passes with its report committed (eval report) —
  `evals/reports/eval-rules-2026-11-11.md`: 14 / 14 Kela cases to the cent, 5 / 5 personas;
  `test_eval_rules.py` (exit 1 on a case off by more than 1 EUR, exactly 1 EUR passes)
- [x] `test_phase6_flow.py` passes (test) — Aleksi seeded → three benefits with traces → the
  `calculation_differs` findings → take_job preview, save, confirm → facts → benefits recomputed;
  a household_change confirm; amounts labelled `document` for paid benefits
- [x] Every phase criterion has its evidence or its reason (this file) — eight ticked; the last
  is open for the owner's sign-off
- [x] `just lint test` green — backend 8177 passed, 4 skipped; frontend 38 files, 384 tests; after
  the two Playwright fixes `just lint-frontend test-frontend` again clean, 384 passed

Notes:
- Implemented by `implementer`s (opus, high) in this checkout: the rules eval and the flow test,
  then the Playwright pass. `just eval rules` reads the reviewed rows of `corpus/parameters.yaml`
  and the generated tables; no model, no database. The personas' expectations: the housing
  allowance `calculation_differs` (Aleksi: August 455 vs 262.50 and September 412 vs 0, decision
  log 6.6) and yleistuki reproducing at 37.21 EUR a day.
- Phase review (Opus): one blocker, the provenance labels of paid benefits (decision log), fixed
  in `queries/benefits.py` and `queries/now.py`; `recompute_benefits` skips and logs a benefit
  with no assessment instead of a bare assert. `docs/api/examples/benefits-seeded.json` rebuilt.
- Changed outside `Owns:`: `engines/rules/assess.py` (`Assessment.differing()`, used by the eval
  and by `recompute_benefits`), `commands/recompute_benefits.py`, `queries/benefits.py`,
  `queries/now.py`, their tests, `tests/llm/test_no_model_names.py` (the eval's `raindeer-test`
  stub alias is not a model name), `tests/evals/test_eval_extraction_report.py` (the unknown suite
  name), the `justfile` comment of `just eval`, and the two frontend fixes (decision log).
- Checks on the demo stack (`just demo-up`): `just e2e what-if` passed twice after the fixes;
  axe at 1280 and 360 px clean on What if (form, result, saved list, confirm dialog), Benefits
  with a trace open and Now with the `calculation_differs` cards. `just e2e aleksi` (A.4, D18)
  passed with 0 cassette misses and no POST to the gateway; `evals/fixtures/llm/` unchanged.
  `just eval agents` replay identical to the 2026-11-07 baseline (owner-rated 0.938 fails there
  too).
- Not verified: the full `just e2e` (documents, sign-in, your-file specs). The dev database's
  aino.testi now holds Aleksi's seed with a confirmed take_job.

---

## Run summary

Run 2026-11-10 to 2026-11-11 on `phase-6/rules-scenarios`, one orchestrator session (Opus 5.5)
with two pauses at the owner's usage limit (the `wip:` commit `a6d1de6`). All 14 tasks done.

| Task | Commit | Implementer |
| --- | --- | --- |
| 6.1 parameter sources, 0011, the seed | `0ce431a` | opus high |
| 6.2 reference tables | `6a292d7` | sonnet high |
| 6.3 deadline sources and the corpus | `1d579b5` | sonnet medium |
| 6.4 engine core, housing allowance | `f2b6f9c` | opus high |
| 6.5 yleistuki, toimeentulotuki | `6835a33` | opus high |
| 6.9 scenario specs, catalog | `557ccf1` | sonnet high |
| 6.6 assessment, reproduction check | `725c69e` | opus high |
| 6.7 `recompute_benefits`, findings, job | `a6d1de6` (wip), `a81748b` | opus high |
| 6.10 scenario engine | `aeda9cb` | opus high |
| 6.8 benefits API with traces | `5306b62` | sonnet high |
| 6.12 Benefits trace, Now cards | `f3b376e` | sonnet high |
| 6.11 save, confirm, preview | `fa67d90` (+ `bc65230` STATUS) | opus high |
| 6.13 What if | `2834548` | sonnet high |
| 6.14 rules eval, flow test, wrap-up | this commit | opus high |

Every task had a `reviewer` (Opus) pass and one full `just lint test` after its fixes (owner's
choice from 6.7; before that, a full run before and after review). One whole-phase review at the
end.

Results: 14 / 14 Kela calculator cases to the cent; 5 / 5 personas; `just lint test` green
(backend 8177, frontend 384); the agent replay and the A.4 demo story unchanged (D18); axe clean
at 1280 and 360 px in Vitest and Playwright.

Decisions: 22 in the decision log. Asked of the owner during the run: the § 17 means test (6.5,
ADR-0028 amendment), one full run per task, "confirm once it starts" and "write the month after"
(6.11). Owner to confirm: the trace disclosures (6.5), which decisions the reproduction check
compares (6.6), finding keys (6.7), the scenario engine's review choices (4)–(6) (6.10), and 6.11's
known limitations.

Needs owner review (`STATUS.md`): the parameter values and quotes (6.1), the engine's legal
readings and assumption texts (6.4, 6.5), status and
reproduction rules (6.6, 6.7), scenario specs and their texts (6.9, 6.10, 6.11), and every new UI
text in fi, sv and en (6.12, 6.13; fi and sv drafted by agents).

Owner actions left: sign off the texts and the decision log (the last phase criterion); seed the
parameters on the dev database with `just corpus-sync --parameters` if not done after the
migration; push and open the pull request.

Not verified: the full `just e2e` (only `what-if` and `aleksi` ran); the Swedish texts by a
native speaker; the engine against Kela's calculators beyond the 14 cases.
