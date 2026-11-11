"""Benefit status, amounts and the reproduction check for one month (ADR-0028 "Benefit status"
and "Reproduction check", D13, D14, D15; task 6.6).

Pure: `recompute_benefits` (task 6.7) passes the case file, the current month by its clock, the
reviewed parameters and the reference tables, and writes what comes back.

Per benefit, in ADR-0028's order:
- `paid`: an active decision covers the month with an amount above zero; the amount is the
  decision's (provenance `document`, or `user` when the review corrected it); yleistuki's daily
  amount x 21,5 to the cent (`calculated`; `estimated` if the days parameter is assumed, D15).
- `changed`: paid, and the decision amount differs from the previous month's, which an active
  decision gives, else a superseded one (a revision).
- `ended`: no active decision covers the month and the latest-starting one that started by
  then ended before it (a decision granting it from a later month joins the basis).
- `maybe_eligible`: no decision covers the month and the rules' estimate is above zero
  (housing allowance's payable amount is already zero under the 15 EUR minimum); yleistuki only
  when `situation.main` is unemployed or part-time work and the person doesn't receive it. The
  amount is the estimate (`estimated`); 6.7 raises the `possible_entitlement` finding. Not
  while an active decision grants the benefit from a later month: then `not_relevant`, with
  that decision as its basis.
- `not_relevant`: otherwise.

Every benefit carries the rules' calculation for the month from the case file (its trace and
`estimate`): yleistuki, then housing allowance counting it, then toimeentulotuki counting both
and the housing allowance as a decision pays it, else as computed. A missing fact, a month
without parameters or an Åland municipality give a trace with a reason code, never an
exception.

Reproduction (D13): each active housing allowance and yleistuki decision with a period and an
amount (housing allowance also with an income basis) is recomputed for the first month of its
period on its own basis; it differs above 1 EUR a month (housing allowance) or 1 cent a day
(yleistuki, whose decision states a daily amount). Toimeentulotuki decisions aren't compared.
"""

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Final, Self

from pydantic import model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import ServedParameter
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, DecisionField
from raindeer.domain.models import Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import BenefitStatus, DecisionStatus
from raindeer.domain.values import CodeValue, DatePeriod, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION, housing_allowance, yleistuki
from raindeer.engines.rules.case_inputs import (
    CaseFile,
    MissingFactsError,
    covering_decision,
    decision_inputs,
    month_inputs,
    previous_month,
    receives_yleistuki,
    valid_fact,
)
from raindeer.engines.rules.inputs import InputValue
from raindeer.engines.rules.month import compute_month
from raindeer.engines.rules.params import MissingParameterError, RuleParameters, RuleTables
from raindeer.engines.rules.rounding import euros, to_cents
from raindeer.engines.rules.trace import ReasonCode, Result, Trace

BENEFITS: Final = (
    BenefitCode.YLEISTUKI,
    BenefitCode.HOUSING_ALLOWANCE,
    BenefitCode.TOIMEENTULOTUKI,
)
# D13: a decision differs from the rules above these.
HOUSING_ALLOWANCE_TOLERANCE: Final = Money(cents=100)
YLEISTUKI_DAILY_TOLERANCE: Final = Money(cents=1)

SITUATION = "situation.main"
# ADR-0028: yleistuki is suggested only in these situations.
_YLEISTUKI_SITUATIONS = frozenset({"unemployed", "part_time_work"})
_DAYS_PER_MONTH = "yleistuki.days_per_month"


class Reproduction(DomainModel):
    """A decision recomputed for the first month of its period on its own basis (D13).

    `per_day`: a yleistuki decision states a daily amount, so both amounts are daily. Without a
    calculated amount (a missing fact or parameter, Åland: the trace's reason) nothing differs.
    """

    decision: ObjectRef
    benefit: BenefitCode
    month: date
    per_day: bool
    decision_amount: Money
    calculated_amount: Money | None
    differs: bool
    # The facts or the parameter the month lacked.
    missing: tuple[str, ...] = ()
    trace: Trace

    @model_validator(mode="after")
    def _differs_only_when_calculated(self) -> Self:
        if self.differs and self.calculated_amount is None:
            raise ValueError("only a calculated amount differs")
        return self


class BenefitAssessment(DomainModel):
    """One benefit's status for the month (ADR-0028), with the amount shown and its provenance,
    the period, the objects it rests on, and the rules' calculation for the month (`trace`,
    `estimate`; None when refused, `missing` naming what was lacking)."""

    benefit: BenefitCode
    status: BenefitStatus
    amount: Money | None
    provenance: ProvenanceKind | None
    period: DatePeriod | None
    basis: tuple[ObjectRef, ...]
    estimate: Money | None
    missing: tuple[str, ...] = ()
    trace: Trace

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.amount is None) != (self.provenance is None):
            raise ValueError("an amount has a provenance, and only an amount")
        if self.trace.benefit is not self.benefit:
            raise ValueError("the trace is of the benefit")
        return self


class Assessment(DomainModel):
    month: date
    rules_version: str
    # One per benefit, in `BENEFITS` order.
    benefits: tuple[BenefitAssessment, ...]
    reproductions: tuple[Reproduction, ...]

    @model_validator(mode="after")
    def _each_benefit_once(self) -> Self:
        if tuple(b.benefit for b in self.benefits) != BENEFITS:
            raise ValueError("one assessment per benefit, in order")
        return self

    def benefit(self, code: BenefitCode) -> BenefitAssessment:
        for item in self.benefits:
            if item.benefit is code:
                return item
        raise KeyError(code)

    def differing(self) -> tuple[Reproduction, ...]:
        """The rows whose first month doesn't follow from their basis, in `reproductions`'
        order: one `calculation_differs` finding each (D20). Each has a calculated amount."""
        return tuple(r for r in self.reproductions if r.differs)


class StoredAssessment(DomainModel):
    """What a benefit row keeps of its assessment (`benefits.trace`, encrypted; task 6.7): the
    assessment with its trace, and the reproduction of each compared decision of the benefit."""

    assessment: BenefitAssessment
    reproductions: tuple[Reproduction, ...] = ()

    @model_validator(mode="after")
    def _of_the_benefit(self) -> Self:
        if any(r.benefit is not self.assessment.benefit for r in self.reproductions):
            raise ValueError("the reproductions are of the assessed benefit")
        return self


@dataclass(frozen=True, slots=True)
class _Estimate:
    trace: Trace
    amount: Money | None
    missing: tuple[str, ...] = ()


def _refused_trace(code: BenefitCode, month: date, reason: ReasonCode, tables: RuleTables) -> Trace:
    return Trace(
        benefit=code,
        month=month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=(),
        reason=reason,
    )


def _decision_ref(decision: Decision) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=decision.id)


def _amount_provenance(decision: Decision) -> ProvenanceKind:
    corrected = DecisionField.AMOUNT in decision.corrected_fields
    return ProvenanceKind.USER if corrected else ProvenanceKind.DOCUMENT


def _pays(decision: Decision | None) -> bool:
    return decision is not None and decision.amount is not None and decision.amount > Money.zero()


def _month_period(month: date) -> DatePeriod:
    last = calendar.monthrange(month.year, month.month)[1]
    return DatePeriod(start=month, end=month.replace(day=last))


def _housing_allowance_paid(case: CaseFile, month: date) -> InputValue[Money] | None:
    """The month's housing allowance as a decision pays it, for toimeentulotuki's income."""
    paying = covering_decision(case, BenefitCode.HOUSING_ALLOWANCE, month)
    if paying is None or paying.amount is None or paying.amount <= Money.zero():
        return None
    return InputValue[Money](
        value=paying.amount,
        provenance=_amount_provenance(paying),
        sources=(_decision_ref(paying),),
    )


def _estimates(
    case: CaseFile, month: date, served: tuple[ServedParameter, ...], tables: RuleTables
) -> dict[BenefitCode, _Estimate]:
    """The rules' three amounts for the month from the case file, or each refused with the
    reason and what was missing."""
    try:
        inputs = month_inputs(case, month)
    except MissingFactsError as error:
        trace_reason = ReasonCode.MISSING_FACT
        missing = error.keys
    else:
        params = RuleParameters.for_month(month, served)
        try:
            results = compute_month(
                inputs,
                params,
                tables,
                receives_yleistuki=receives_yleistuki(case, month),
                housing_allowance_paid=_housing_allowance_paid(case, month),
            )
        except MissingParameterError as error:
            trace_reason = ReasonCode.MISSING_PARAMETER
            missing = (error.name,)
        else:
            return {r.benefit: _Estimate(trace=r.trace, amount=r.amount) for r in results.all}
    return {
        code: _Estimate(_refused_trace(code, month, trace_reason, tables), None, missing)
        for code in BENEFITS
    }


def trace_sources(trace: Trace) -> tuple[ObjectRef, ...]:
    """The case-file objects a trace's inputs come from, each once, in order."""
    seen: dict[ObjectRef, None] = {}
    for step in trace.steps:
        for value in step.inputs:
            for source in value.sources:
                seen.setdefault(source, None)
    return tuple(seen)


def _paid_amount(
    decision: Decision, month: date, served: tuple[ServedParameter, ...]
) -> tuple[Money | None, ProvenanceKind | None, tuple[str, ...]]:
    """The decision's monthly amount: as stated, or yleistuki's daily amount x 21,5 (D14)."""
    assert decision.amount is not None
    if decision.benefit is not BenefitCode.YLEISTUKI:
        return decision.amount, _amount_provenance(decision), ()
    try:
        days = RuleParameters.for_month(month, served).days(_DAYS_PER_MONTH)
    except MissingParameterError as error:
        return None, None, (error.name,)
    monthly = to_cents(euros(decision.amount) * days.value)
    assumed = days.assumed_unchanged
    return monthly, ProvenanceKind.ESTIMATED if assumed else ProvenanceKind.CALCULATED, ()


def _previous_decision(case: CaseFile, code: BenefitCode, month: date) -> Decision | None:
    """The decision that paid the previous month: an active one, else one a revision
    superseded."""
    previous = previous_month(month)
    active = covering_decision(case, code, previous)
    if active is not None:
        return active
    return covering_decision(case, code, previous, DecisionStatus.SUPERSEDED)


def _active(case: CaseFile, code: BenefitCode) -> list[Decision]:
    return [
        d
        for d in case.decisions
        if d.benefit is code and d.status is DecisionStatus.ACTIVE and d.period is not None
    ]


def _latest_started(case: CaseFile, code: BenefitCode, month: date) -> Decision | None:
    """The latest-starting active decision that started by the month's end."""
    end = _month_period(month).end
    assert end is not None
    found = [d for d in _active(case, code) if d.period is not None and d.period.start <= end]
    return max(found, key=_starts) if found else None


def _granted_later(case: CaseFile, code: BenefitCode, month: date) -> Decision | None:
    """The earliest active decision starting after the month: the benefit is already granted
    from a later month."""
    end = _month_period(month).end
    assert end is not None
    found = [d for d in _active(case, code) if d.period is not None and d.period.start > end]
    return min(found, key=_starts) if found else None


def _starts(decision: Decision) -> tuple[date, date, str]:
    assert decision.period is not None
    return (decision.period.start, decision.decision_date or date.min, str(decision.id))


def _situation(case: CaseFile, month: date) -> str | None:
    found = valid_fact(case, SITUATION, month)
    return found.value.value if found is not None and isinstance(found.value, CodeValue) else None


def _maybe_eligible(case: CaseFile, code: BenefitCode, month: date, estimate: _Estimate) -> bool:
    if estimate.amount is None or estimate.amount <= Money.zero():
        return False
    if code is not BenefitCode.YLEISTUKI:
        return True
    in_situation = _situation(case, month) in _YLEISTUKI_SITUATIONS
    return in_situation and not receives_yleistuki(case, month)


def _item(
    code: BenefitCode,
    estimate: _Estimate,
    status: BenefitStatus,
    *,
    amount: Money | None = None,
    provenance: ProvenanceKind | None = None,
    period: DatePeriod | None = None,
    decisions: tuple[Decision, ...] = (),
    missing: tuple[str, ...] = (),
) -> BenefitAssessment:
    """The decisions first in the basis, then the objects the trace's inputs come from."""
    refs = [_decision_ref(d) for d in decisions]
    refs.extend(trace_sources(estimate.trace))
    return BenefitAssessment(
        benefit=code,
        status=status,
        amount=amount,
        provenance=provenance,
        period=period,
        basis=tuple(dict.fromkeys(refs)),
        estimate=estimate.amount,
        missing=(*estimate.missing, *missing),
        trace=estimate.trace,
    )


def _assess_benefit(
    case: CaseFile,
    code: BenefitCode,
    month: date,
    estimate: _Estimate,
    served: tuple[ServedParameter, ...],
) -> BenefitAssessment:
    covering = covering_decision(case, code, month)
    if covering is not None and _pays(covering):
        amount, provenance, missing = _paid_amount(covering, month, served)
        previous = _previous_decision(case, code, month)
        decisions: tuple[Decision, ...] = (covering,)
        status = BenefitStatus.PAID
        # An unread previous amount says nothing about a change.
        if previous is not None and previous.amount not in (None, covering.amount):
            decisions, status = (covering, previous), BenefitStatus.CHANGED
        return _item(
            code,
            estimate,
            status,
            amount=amount,
            provenance=provenance,
            period=covering.period,
            decisions=decisions,
            missing=missing,
        )
    if covering is not None:
        # A decision paying nothing (or an unread amount) covers the month.
        return _item(code, estimate, BenefitStatus.NOT_RELEVANT)
    latest = _latest_started(case, code, month)
    later = _granted_later(case, code, month)
    granted = () if later is None else (later,)
    latest_end = None if latest is None or latest.period is None else latest.period.end
    if latest is not None and latest_end is not None and latest_end < month:
        return _item(
            code,
            estimate,
            BenefitStatus.ENDED,
            period=latest.period,
            decisions=(latest, *granted),
        )
    if granted:
        # No possible entitlement while a decision grants the benefit from a later month.
        return _item(code, estimate, BenefitStatus.NOT_RELEVANT, decisions=granted)
    if _maybe_eligible(case, code, month, estimate):
        return _item(
            code,
            estimate,
            BenefitStatus.MAYBE_ELIGIBLE,
            amount=estimate.amount,
            provenance=ProvenanceKind.ESTIMATED,
            period=_month_period(month),
        )
    return _item(code, estimate, BenefitStatus.NOT_RELEVANT)


def _compared(decision: Decision) -> bool:
    """D13: active housing allowance and yleistuki decisions with a period and an amount; a
    housing allowance decision also needs its income basis (its amount follows from it)."""
    if decision.status is not DecisionStatus.ACTIVE or decision.period is None:
        return False
    if decision.amount is None:
        return False
    if decision.benefit is BenefitCode.HOUSING_ALLOWANCE:
        return decision.income_basis_monthly is not None
    return decision.benefit is BenefitCode.YLEISTUKI


def _daily(result: Result) -> Money | None:
    if result.amount is None:
        return None
    daily = result.trace.step("yleistuki.daily").result
    if not isinstance(daily, MoneyValue):
        raise TypeError("yleistuki.daily is an amount")
    return daily.value


def _reproduce(
    case: CaseFile, decision: Decision, served: tuple[ServedParameter, ...], tables: RuleTables
) -> Reproduction:
    assert decision.period is not None and decision.amount is not None
    assert decision.benefit is not None
    code = decision.benefit
    month = decision.period.start.replace(day=1)
    per_day = code is BenefitCode.YLEISTUKI
    calculated: Money | None = None
    missing: tuple[str, ...] = ()
    try:
        inputs = decision_inputs(case, decision)
        params = RuleParameters.for_month(month, served)
        if per_day:
            result = yleistuki.compute(inputs, params, tables)
            calculated = _daily(result)
        else:
            result = housing_allowance.compute(inputs, params, tables)
            calculated = result.amount
        trace = result.trace
    except MissingFactsError as error:
        trace = _refused_trace(code, month, ReasonCode.MISSING_FACT, tables)
        missing = error.keys
    except MissingParameterError as error:
        trace = _refused_trace(code, month, ReasonCode.MISSING_PARAMETER, tables)
        missing = (error.name,)
    tolerance = YLEISTUKI_DAILY_TOLERANCE if per_day else HOUSING_ALLOWANCE_TOLERANCE
    difference = None if calculated is None else abs((calculated - decision.amount).cents)
    differs = difference is not None and difference > tolerance.cents
    return Reproduction(
        decision=_decision_ref(decision),
        benefit=code,
        month=month,
        per_day=per_day,
        decision_amount=decision.amount,
        calculated_amount=calculated,
        differs=differs,
        missing=missing,
        trace=trace,
    )


def assess(
    case: CaseFile,
    month: date,
    parameters: Iterable[ServedParameter],
    tables: RuleTables,
) -> Assessment:
    """Each benefit's status for `month` (the first day of the current month) and the
    reproduction of each compared decision. `parameters`: every reviewed parameter with all its
    periods; each month needed picks its own (D15)."""
    if month.day != 1:
        raise ValueError("month is the first day of a month")
    served = tuple(parameters)
    estimates = _estimates(case, month, served, tables)
    benefits = tuple(
        _assess_benefit(case, code, month, estimates[code], served) for code in BENEFITS
    )
    compared = sorted((d for d in case.decisions if _compared(d)), key=_starts)
    return Assessment(
        month=month,
        rules_version=RULES_VERSION,
        benefits=benefits,
        reproductions=tuple(_reproduce(case, d, served, tables) for d in compared),
    )
