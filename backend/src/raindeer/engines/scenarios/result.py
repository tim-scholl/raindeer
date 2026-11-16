"""A scenario's result: six months of baseline and scenario per benefit (ADR-0029, D21, D22;
task 6.10); `ChangesResult` the same for free-form changes (ADR-0033, task 11.2).

Both sides are the rules' amounts on the same assumptions: like is compared with like. So
toimeentulotuki counts the housing allowance as the rules compute it on that side, not as a
decision pays it. The amount an active decision pays is carried next to the baseline (`paid`,
every benefit); for housing allowance the result says when it differs (`paid_differs`). Totals
are before tax: the applicant's gross wages and the three benefits (D22). Stored as a snapshot
with the rules version when saved (task 6.11).
"""

from datetime import date
from typing import Self

from pydantic import JsonValue, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, ScenarioType
from raindeer.domain.scenarios import ResolvedChange
from raindeer.domain.values import Money
from raindeer.engines.rules.trace import ReasonCode, Trace
from raindeer.engines.scenarios.baseline import PaidAmount


class Side(DomainModel):
    """A benefit's amount for one month on one side, or the rules' reason for none (`missing`
    names the facts or the parameter that were lacking).

    `applies`: yleistuki only for a person receiving it or whose main situation is unemployed or
    part-time work (ADR-0028); otherwise its amount is zero and `applies` false."""

    amount: Money | None
    provenance: ProvenanceKind | None
    reason: ReasonCode | None = None
    missing: tuple[str, ...] = ()
    applies: bool = True

    @model_validator(mode="after")
    def _amount_or_reason(self) -> Self:
        if (self.amount is None) == (self.reason is None):
            raise ValueError("a side has an amount or a reason, not both")
        if (self.amount is None) != (self.provenance is None):
            raise ValueError("an amount has a provenance, and only an amount")
        if not self.applies and self.amount != Money.zero():
            raise ValueError("a benefit that doesn't apply is zero")
        return self


class BenefitMonth(DomainModel):
    """One benefit in one month: both sides, the difference (scenario - baseline, None unless
    both have an amount), and the amount an active decision pays in the month."""

    benefit: BenefitCode
    baseline: Side
    scenario: Side
    difference: Money | None
    paid: PaidAmount | None = None
    # Housing allowance only: the decision pays more than 1 EUR more or less than the baseline
    # (D13's monthly tolerance). A yleistuki decision states the full daily rate, adjusted by the
    # month's wages when paid; toimeentulotuki decisions aren't compared (ADR-0028).
    paid_differs: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.paid_differs and self.benefit is not BenefitCode.HOUSING_ALLOWANCE:
            raise ValueError("only a housing allowance decision is compared")
        if self.paid is not None and self.paid.benefit is not self.benefit:
            raise ValueError("the paid amount is of the benefit")
        if self.paid is None and self.paid_differs:
            raise ValueError("only a paid amount differs")
        return self


class MonthResult(DomainModel):
    """One month: the three benefits in `BENEFITS` order, the applicant's gross wages and the
    totals before tax (None when a side lacks an amount)."""

    month: date
    benefits: tuple[BenefitMonth, ...]
    baseline_wages: Money | None
    scenario_wages: Money | None
    # Where the wages come from: a fact's provenance, `user` for the scenario's own, `estimated`
    # when carried forward from an earlier month (D17), `calculated` for a sum of several
    # sources. None with the wages; also in results saved before task 6.11's review.
    baseline_wages_provenance: ProvenanceKind | None = None
    scenario_wages_provenance: ProvenanceKind | None = None
    baseline_total: Money | None
    scenario_total: Money | None
    total_difference: Money | None

    def benefit(self, code: BenefitCode) -> BenefitMonth:
        for item in self.benefits:
            if item.benefit is code:
                return item
        raise KeyError(code)


class BenefitTrace(DomainModel):
    """How a benefit was calculated on both sides in the first month its amount changes; when
    it doesn't change (`amount_changes` false), the first month whose inputs change."""

    benefit: BenefitCode
    month: date
    amount_changes: bool
    baseline: Trace
    scenario: Trace

    @model_validator(mode="after")
    def _of_the_benefit_and_month(self) -> Self:
        for trace in (self.baseline, self.scenario):
            if trace.benefit is not self.benefit or trace.month != self.month:
                raise ValueError("the traces are of the benefit and month")
        return self


class ChangesResult(DomainModel):
    """The six months of changes given directly (`run_changes`; ADR-0033, task 11.2): the
    months, totals, differences and traces as a `ScenarioResult` has them, without a spec's type,
    version or what-changes items. Not stored and served by no route in task 11.2; the What if
    assistant's simulations hold it."""

    rules_version: str
    current_month: date
    # The changes applied, in the order given.
    changes: tuple[ResolvedChange, ...]
    months: tuple[MonthResult, ...]
    # The sum of the months' total differences; None when a month has none.
    total_difference: Money | None
    # One per benefit, in `BENEFITS` order.
    traces: tuple[BenefitTrace, ...]

    def trace(self, code: BenefitCode) -> BenefitTrace:
        for item in self.traces:
            if item.benefit is code:
                return item
        raise KeyError(code)

    def to_json(self) -> dict[str, JsonValue]:
        return self.model_dump(mode="json")


class ScenarioResult(DomainModel):
    type: ScenarioType
    spec_version: int
    rules_version: str
    current_month: date
    # The facts the scenario sets, as resolved from its inputs.
    changes: tuple[ResolvedChange, ...]
    months: tuple[MonthResult, ...]
    # The sum of the months' total differences; None when a month has none.
    total_difference: Money | None
    # The codes of the spec's what-changes items that apply, in the spec's order.
    what_changes: tuple[str, ...]
    # One per benefit, in `BENEFITS` order.
    traces: tuple[BenefitTrace, ...]

    def trace(self, code: BenefitCode) -> BenefitTrace:
        for item in self.traces:
            if item.benefit is code:
                return item
        raise KeyError(code)

    def to_json(self) -> dict[str, JsonValue]:
        """The result as stored (encrypted) on a saved scenario and served by the API."""
        return self.model_dump(mode="json")
