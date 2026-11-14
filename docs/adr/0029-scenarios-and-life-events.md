# ADR-0029: Scenarios and life events — catalog specs, month-by-month results, save and confirm

- Status: Accepted (owner, 2026-11-10)
- Date: 2026-11-10

## Context

The What if view lets a person see what a change would do to their benefits before it happens,
save it, and, once it happens, confirm it so the case file follows (concept: "life changes
explored in What if and turned into obligations once confirmed"). The `scenarios` table and the
`ScenarioType` enum (take a job, job ends, move or rent change, household change) exist since
phase 1; `save_scenario` and `confirm_life_event` were deferred to phase 6 (ADR-0008). The owner
chose all four types for phase 6 (2026-11-10). Results come from the rules engine (ADR-0028).

## Decision

**Catalog specs.** One YAML per type in `docs/catalog/scenarios/<type>.yaml`, loaded and checked
at start-up by `raindeer.scenarios.catalog` (like the draft specs, ADR-0025) and served by
`GET /v1/catalog` without working texts. A spec has `type`, `version`, `description`;
`inputs` (name, kind `money` | `month` | `integer` | `choice` | `boolean` | `municipality`,
limits, required, and the fact key whose current value is the default); `changes` (which fact
keys the inputs set, from which month and for how long); `what_changes` (items of kind
`calculated`, `your_action` or `reminder`, each with a condition and its legal source: a corpus
statute and section, or none for a calculated item that the trace already sources); `on_confirm`
(the facts to create and any obligations; an obligation needs a legal source); `golden_cases`.
Adding a type is a spec, its i18n texts and tests.

The four v1 types (inputs; on confirm):
- `take_job`: gross monthly pay, work time (part-time or full-time), start month (this or one of
  the next three months), duration (1, 3 or 6 months or until further notice), whether it
  replaces the current job; confirm sets `income.earned_monthly_gross` for each month of the
  duration (until further notice: 6 months) and `situation.main` from the start.
- `job_ends`: the last month with pay; confirm sets `situation.main` to `unemployed` from the
  next month and the earned income of the following months to zero (6 months).
- `move_or_rent_change`: from month, rent, utilities, municipality (default: the current one);
  confirm sets the housing facts from that month.
- `household_change`: from month, adults, children, the other adults' gross monthly income;
  confirm sets `household.adults`, `household.children` and a new fact key
  `household.others_income_monthly_gross` (money, not periodic) from that month.

No v1 spec creates an obligation: none of the recurring duties these changes bring is in the
corpus with a recurrence (ADR-0019's derived obligations wait for one). One-off actions (report
the change to Kela, tell employment services) are `your_action` items with their source.

**Results.** `engines.scenarios` (pure) takes the baseline monthly inputs (ADR-0028) and the
scenario's inputs and computes six months from the current month: per month and benefit the
baseline and the scenario amount, both calculated by the engine on the same assumptions (the
baseline is not the decisions' amounts: like is compared with like; where a decision pays a
different amount, the result says so), the gross wages, a total before tax, the difference, the
`what_changes` items that apply, and a trace per benefit for the first month that changes.
Stored with `rules_version` as computed when saved; a later recomputation doesn't change a
saved scenario, its view shows when it was computed.

**Commands and queries.**
- `POST /v1/scenarios/preview`: computes a result from inputs without storing anything (a query
  endpoint with a body; no command, no event), for the form's live result.
- `save_scenario` (user): validates the inputs against the spec, computes and stores inputs and
  results (encrypted) with status `saved`. Agents get it later (ADR-0028: agents unchanged).
- `confirm_life_event` (user only): `saved` → `confirmed`; creates the spec's facts as confirmed
  and told by the user (provenance `user`), superseding the facts they replace as onboarding
  answers do; enqueues the recomputation. A confirmed scenario can't be confirmed again.
- `GET /v1/scenarios` lists them with their type, status, inputs and headline result;
  `GET /v1/scenarios/{id}` returns one with its results and traces.

## Consequences

The What if form is generated from the specs, so a new type needs no frontend code beyond texts.
Confirming writes facts for future months that later documents (a payslip) will supersede
through the usual review. Results are estimates on the documented assumptions and say so; there
is no tax calculation, so totals are before tax. Partner income becomes a fact key the
onboarding doesn't ask for yet.

## Alternatives considered

- Hard-coded scenario forms: faster for four types, but breaks the catalog principle and makes
  the chat's later access (generated tools) harder.
- Storing results as recomputed views: always current, but a saved scenario should say what it
  showed when it was saved.
- Obligations for every life event (e.g. monthly income reporting): no sourced recurring duty
  fits these changes in the corpus; inventing one would be a legal rule without a source.

## Amendments

**2026-11-14 — Free-form changes for the What if assistant (owner, ADR-0033).** `engines.scenarios`
gains a pure entry point that applies changes to the eight fact keys directly, without a spec,
for the assistant's `simulate_changes`; its results aren't saved or confirmed. "Agents get
[`save_scenario`] later" doesn't happen in phase 11: the assistant opens the form prefilled
instead.
