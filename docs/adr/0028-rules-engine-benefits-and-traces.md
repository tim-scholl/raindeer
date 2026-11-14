# ADR-0028: Rules engine — plain Python rules, sourced parameters, traces and benefit status

- Status: Accepted (owner, 2026-11-10)
- Date: 2026-11-10

## Context

Phase 6 computes the MVP's three benefits: general housing allowance (938/2014), yleistuki
(48/2026, whose amount and earnings adjustment follow the Unemployment Security Act 1290/2002)
and basic toimeentulotuki (1412/1997). ADR-0006 says engines compute, from versioned parameters
with sources, as pure functions tested with tables of cases; it left OpenFisca against plain
Python to a spike. The product shows "inputs → rule → result" for every amount (concept,
"Accuracy by construction") and the Benefits view, the Now view's cards and the What if view
need status, amounts and that trace.

Found in the planning session (2026-11-10, `docs/tasks/phase-6.md`):
- The acts in the corpus hold base-year amounts; the amounts in force come from yearly index
  reviews and decrees that aren't in the corpus (ADR-0021 amendment 2026-11-10).
- Kela's own calculators reproduce from the sourced figures to the cent: 14 cases recorded in
  `evals/golden/rules/kela-calculators-2026-11-10.yaml`.
- The synthetic Kela letters' amounts were made up and can't come out of the law (Aleksi's
  412 EUR housing allowance on 1 650 EUR of income is below the 15 EUR minimum under the act).
- The case file holds gross income only, no floor area, no children's ages and one
  `housing.utilities_monthly` for water, heating and the like.
- The agents' recorded cassettes call `list_benefits` (24 recorded calls); benefit rows appearing in
  the seeded files would change those requests.

## Decision

**Plain Python, no spike (owner, 2026-11-10).** `raindeer.engines.rules` is a pure package like
the deadline engine: one module per benefit (`housing_allowance`, `yleistuki`,
`toimeentulotuki`), shared `inputs`, `params`, `trace` and `assess` modules, and generated
reference tables under `engines/rules/reference/`. Money is integer cents with `Decimal` for
rates; every rounding follows its source: housing allowance income and caps to full euros and
amounts to the cent (938/2014 § 52); yleistuki a daily amount to the cent, then × 21,5 to the
cent, halves up (Kela's calculator, 14 cases); toimeentulotuki basic amounts to the cent.
No new dependency. mypy strict and the purity test cover `engines.rules` and
`engines.scenarios`.

**Parameters.** Scalar amounts and rates live in the `parameters` table, each with its source: a
corpus section version, or an external source with a committed snapshot (ADR-0021 amendment
2026-11-10). The command that runs the engine loads the reviewed parameters in force for each
month into a typed `RuleParameters` and passes it in; the engine never reads the database. A
month after a parameter's `valid_to` (the next index review) uses the last known value and the
trace says "assumed unchanged" (provenance `estimated`). Tables — municipality → housing
allowance group (938/2014 § 10 3 mom, checked against the corpus text), municipality → region
(heating, § 9 2 mom), municipality → toimeentulotuki housing norm (decree 144/2024's annexes for
2026 and 2027) — are generated Python data with a `TABLE_VERSION` and their source, from
`evals/fixtures/reference/`. `RULES_VERSION` names the parameter seed and table versions; every
benefit and scenario stores it.

**Inputs from the case file.** Per month: confirmed facts valid in that month (household adults
and children, rent, utilities, municipality, earned and other gross income of that month, else
the latest month with income, marked as carried forward); active decisions; the withholding rate
of the latest reviewed payslip extraction (withholding tax / gross). Documented assumptions,
each a code in the trace (owner, 2026-11-10):
- household electricity is paid separately (no electricity deduction from rent);
- `housing.utilities_monthly` > 0 means water is paid separately and heating is in the rent:
  housing allowance takes the flat water amount per person, toimeentulotuki the actual amount;
- no assets above the limits; no disabled household member; no subtenant;
- children's ages are unknown: toimeentulotuki counts them as under 10 (the lower basic amount);
- a person receiving yleistuki: the month's `income.other_monthly` is taken to be the yleistuki
  payment and replaced by the computed yleistuki, so scenarios change it consistently; yleistuki
  itself is computed from wages only (its means test of other income is out of scope);
- net income for toimeentulotuki = gross × (1 − the payslip's withholding rate) for wages and
  yleistuki, housing allowance as paid (tax-free); with no reviewed payslip the gross is counted
  as net, which understates toimeentulotuki, and the trace says so;
- toimeentulotuki counts the actual rent even above the municipality's norm, with a note that
  Kela may direct the person to cheaper housing after three months (1412/1997 § 7 a; Kela's
  calculator does the same).

**Trace.** Every result carries a trace: ordered steps, each with a step code (an i18n key), its
inputs (values with provenance and the case-file objects behind them), the parameters used (name,
value, source), the rule it applies (statute and section key, or the external source) and its
result; plus the assumption codes. No model writes any of it. Stored encrypted on the benefit
(`benefits.trace`, migration 0011) and inside a scenario's results.

**Benefit status (one row per user and benefit, current month by the clock).**
- `paid`: an active decision covers the month with an amount above zero; the amount is the
  decision's (provenance `document`; yleistuki as daily amount × 21,5, `calculated`).
- `changed`: paid, and the month's amount differs from the previous month's by the decisions.
- `ended`: the latest decision's period ended before the month and none covers it.
- `maybe_eligible`: no decision covers the month and the engine's estimate is above zero
  (housing allowance at least the 15 EUR minimum; yleistuki only when `situation.main` is
  `unemployed` or `part_time_work` and the person doesn't receive it; toimeentulotuki when
  expenses exceed income); the amount is the estimate (provenance `estimated`) and a
  `possible_entitlement` finding is raised.
- `not_relevant`: otherwise.

**Reproduction check (owner, 2026-11-10: flag now, fix the letters later).** For each active
housing allowance and yleistuki decision, the engine recomputes the first month of the
decision's period on the decision's own basis (its stated income basis; household, rent and
municipality from the facts valid then). A difference above 1 EUR a month (housing allowance) or
1 cent a day (yleistuki) raises a `calculation_differs` finding (new `FindingKind`, severity
`info`) with both amounts and the trace; it is dismissed by the system when it no longer holds
and not raised again once the user resolved it (the cross-check's rules, ADR-0016 amendment
2026-10-13). Toimeentulotuki decisions aren't compared: the engine only estimates it. Until the
"agent quality" task corrects the synthetic letters, the demo personas show this finding.

**Recomputation.** A system command `recompute_benefits` runs the assessment and writes the
benefit rows and findings in one transaction (ADR-0008). The fact, document review and decision
commands enqueue it after commit (the `request_recomputation` hook, now a worker job like the
cross-check). `just seed` and the demo seed run it on the persona's `seeded_on`; the seeds used
by the agents' replay tests and the agent eval don't, until the agent quality task re-records
the agents with benefits present.

**Agents unchanged in phase 6.** No prompt, tool list, tool output shape or context builder
changes; no live model call. Explaining a benefit's trace in chat, value slots for calculated
amounts (ADR-0024) and agent access to scenario commands come with the agent quality task or
later.

## Consequences

Every amount on Benefits and What if is reproducible from committed sources and tested against
Kela's calculators. The parameters must be renewed each year (a new snapshot and period), and
until they are, later months are marked as assumed. The assumptions above are visible to the
user in every trace; each one is a candidate for a new fact key later. The demo shows
`calculation_differs` findings for the synthetic letters until they are corrected, and the
agents don't see benefits in their recorded tests until they are re-recorded. One migration
(0011) for the owner to run.

## Alternatives considered

- OpenFisca: a vectorised framework for whole populations with its own parameter files and
  periods; it would duplicate the sourced `parameters` table, adds numpy and a learning cost,
  and three benefits for one household don't need it.
- Catala: a statute-shaped DSL with a compiler toolchain outside the stack; more faithful to the
  text, but nobody on the team writes it and it doesn't solve the sourcing of indexed amounts.
- Parameters as Python data like the deadline table: simpler, but ADR-0021 already decided a
  served, reviewed parameter table that `get_parameter` reads; two homes for amounts would drift.
- Comparing decisions with the engine on current facts: that is the income cross-check's job;
  the reproduction check asks whether the letter follows from its own stated basis.

## Amendments

**2026-11-10 — The yleistuki means test (owner, during `/run-phase 6`, task 6.5).** Kela's
calculator cases yt-3 and yt-5 (`evals/golden/rules/kela-calculators-2026-11-10.yaml`) can't be
reproduced from wages alone. The engine applies 48/2026 § 17: the part of the applicant's other
income (not yleistuki itself) above `yleistuki.means_test_limit` (311 EUR a month) reduces the
monthly amount by `yleistuki.means_test_rate` (50 %), with the parameters already seeded (D12).
The case-file mapping above is unchanged: for a person receiving yleistuki, `income.other_monthly`
is still taken as the yleistuki payment, so on the case file the means test sees no other income
unless a scenario or input carries some. "Computed from wages only" in "Inputs from the case
file" reads accordingly.
