"""The study grant's annual income limit for one calendar year (ADR-0034; phase 12, D8-D11).

1. Aid months: the year's months with recorded aid above zero (`benefits.study_aid_monthly`, the
   study grant and housing supplement together), less the months a preview gives up. A month up
   to the clock's is paid, a later one planned.
2. The limit (Kela's formula): 1 118 EUR per aid month + 3 355 EUR per other month.
3. Income counted per payment month (D10): earned income + (other income - the month's aid, not
   below zero), since the Incomes Register's Kela rows hold the aid and Kela leaves it out. A
   month before the clock's without earned income counts none; the clock's month and later ones
   without it are estimated at the latest confirmed month's earned income, or at the preview's
   expected pay.
4. Headroom: the limit + the 374 EUR tolerance - the income counted so far (the recorded months up
   to the clock's).
5. Excess: the year's projected income - the limit, not below zero.
6. Recovery (Kela's table): above the tolerance, one month per started 2 237 EUR (3 355 - 1 118)
   of excess, at most the aid months, from the last aid month backwards; their aid plus the
   7,5 % surcharge, rounded once to the cent, halves up.
7. Months to give up (D11): the fewest that bring the excess to the tolerance or below, each
   lifting the limit by 2 237 EUR; the smallest months first, among equal ones planned months
   first (cancel), then the latest paid (return). The income counted stays as it is (Kela's
   worked example keeps Aleksi's 23 500).

Pure: the command loads the facts and the served parameters. The parameters are those in force on
the year's first day; a year after their period uses the last values, marked as assumed
unchanged. No aid month, or a missing parameter, is a reason, not an exception. The special rules
of the years studies start or end and income from abroad aren't modelled (assumption codes).
"""

from collections.abc import Iterable
from datetime import date
from enum import StrEnum
from typing import Final, Self

from pydantic import JsonValue, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import ExternalParameterSource, ServedParameter
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import IntegerValue, Money, MoneyValue
from raindeer.engines.rules.case_inputs import EARNED, OTHER, CaseFile, valid_fact
from raindeer.engines.rules.inputs import InputValue
from raindeer.engines.rules.params import MissingParameterError, RuleParameter, RuleParameters
from raindeer.engines.rules.rounding import euros, to_cents
from raindeer.engines.rules.trace import RuleCitation, TraceInput, TraceStep, TraceValue

# The parameter rows and Kela's pages the rules were written and tested against (read 2026-11-21).
VERSION: Final = "2026-11-21"
AID: Final = "benefits.study_aid_monthly"
_P = "study_aid"

KELA_INCOME_PAGE: Final = ExternalParameterSource(
    title="Kela: Tulojen vaikutus korkeakoulussa",
    url="https://www.kela.fi/tulojen-vaikutus-korkeakoulussa",
    published=date(2026, 9, 26),
    read_on=date(2026, 11, 21),
    snapshot="kela/opintotuki-tulot-korkeakoulu.txt",
)
KELA_RETURN_PAGE: Final = ExternalParameterSource(
    title="Kela: Opintotuen peruminen ja palauttaminen korkeakoulussa",
    url="https://www.kela.fi/opintotuen-peruminen-ja-palauttaminen-korkeakoulussa",
    published=date(2026, 9, 29),
    read_on=date(2026, 11, 21),
    snapshot="kela/opintotuki-palautus-korkeakoulu.txt",
)


class StudyAidReason(StrEnum):
    """Why the year's limit wasn't computed."""

    # No month of the year has aid above zero.
    NO_AID_MONTHS = "no_aid_months"
    # No reviewed parameter for the year, e.g. before Kela's first published period.
    MISSING_PARAMETER = "missing_parameter"


class StudyAidAssumption(StrEnum):
    """A documented assumption listed in the trace; each code is an i18n key."""

    # D10: the clock's month and later ones without earned income are estimated.
    EARNED_INCOME_ESTIMATED = "earned_income_estimated"
    # D10: a month before the clock's without earned income counts none.
    MISSING_EARNED_INCOME_COUNTED_AS_NONE = "missing_earned_income_counted_as_none"
    # ADR-0034: income from abroad isn't added (Kela adds it).
    NO_INCOME_FROM_ABROAD = "no_income_from_abroad"
    # A year after the parameters' period uses their last values.
    PARAMETERS_ASSUMED_UNCHANGED = "parameters_assumed_unchanged"
    # ADR-0034: the special rules of the year studies start or end aren't applied.
    STUDIES_ALL_YEAR = "studies_all_year"


class AidStatus(StrEnum):
    """An aid month up to the clock's is paid, a later one planned (D9)."""

    PAID = "paid"
    PLANNED = "planned"


class IncomeBasis(StrEnum):
    """Where a month's earned income comes from (D10)."""

    # A confirmed `income.earned_monthly_gross` fact of the month.
    CONFIRMED = "confirmed"
    # A month before the clock's without one: none counted.
    NOT_RECORDED = "not_recorded"
    # The clock's month or a later one without one: the latest confirmed month's.
    ESTIMATED = "estimated"
    # As ESTIMATED, at the preview's expected pay.
    EXPECTED = "expected"


class GiveUpAction(StrEnum):
    """A planned month is cancelled in advance; a paid one returned by 30 April next year."""

    CANCEL = "cancel"
    RETURN = "return"


class StudyAidOverrideError(ValueError):
    """A preview gives up months that aren't aid months of the year."""

    def __init__(self, months: list[date], year: int) -> None:
        self.months = tuple(months)
        listed = ", ".join(f"{m:%Y-%m}" for m in months)
        super().__init__(f"{listed}: not an aid month of {year}")


class StudyAidOverride(DomainModel):
    """A preview's what-if: the expected monthly pay for the estimated months, and aid months
    given up (cancelled or returned)."""

    expected_earned: Money | None = None
    given_up: tuple[date, ...] = ()

    @model_validator(mode="after")
    def _possible(self) -> Self:
        if self.expected_earned is not None and self.expected_earned < Money.zero():
            raise ValueError("the expected pay can't be negative")
        if any(m.day != 1 for m in self.given_up):
            raise ValueError("a month given up is the first day of a month")
        if len(set(self.given_up)) != len(self.given_up):
            raise ValueError("a month is given up once")
        return self


class StudyAidMonth(DomainModel):
    """One payment month: earned and other income and the aid with their provenance and facts,
    and the income counted (provenance `calculated`, or `estimated` for an estimated month)."""

    month: date
    earned: InputValue[Money]
    earned_basis: IncomeBasis
    other: InputValue[Money]
    aid: InputValue[Money]
    # None: no aid that month.
    aid_status: AidStatus | None
    # Given up in a preview: no longer an aid month.
    given_up: bool = False
    counted: InputValue[Money]

    @property
    def is_aid_month(self) -> bool:
        return self.aid_status is not None and not self.given_up


class Recovery(DomainModel):
    """What Kela would recover: the months, latest first, their aid and the surcharge."""

    months: tuple[date, ...]
    aid: Money
    surcharge: Money
    total: Money


class GiveUpMonth(DomainModel):
    month: date
    aid: Money
    action: GiveUpAction


class GiveUp(DomainModel):
    """The fewest months to cancel or return, in the order to pick them, and the limit after."""

    months: tuple[GiveUpMonth, ...]
    aid: Money
    limit_after: Money


class StudyAidTrace(DomainModel):
    """The year's steps, inputs -> rule -> result (ADR-0028's `TraceStep`, citing Kela's two
    pages), and the assumptions that applied; no steps on a refusal."""

    year: int
    month: date
    rules_version: str
    steps: tuple[TraceStep, ...]
    # Sorted, each once.
    assumptions: tuple[StudyAidAssumption, ...] = ()
    reason: StudyAidReason | None = None

    @model_validator(mode="after")
    def _assumptions_sorted(self) -> Self:
        if list(self.assumptions) != sorted(set(self.assumptions)):
            raise ValueError("assumptions are sorted, each once")
        return self

    def step(self, code: str) -> TraceStep:
        """The step `code`; KeyError if the trace has none."""
        for step in self.steps:
            if step.code == code:
                return step
        raise KeyError(code)

    def to_json(self) -> dict[str, JsonValue]:
        return self.model_dump(mode="json")


class StudyAidResult(DomainModel):
    """One year at the clock's month. The months, income counted so far, the estimate and the
    projection are always there; the limit and what follows from it unless `reason` says why
    not. `provenance` is `estimated` when a month is estimated or a parameter assumed
    unchanged."""

    year: int
    month: date
    months: tuple[StudyAidMonth, ...]
    aid_months: int
    counted_so_far: Money
    # The monthly earned income of the estimated months; None when no month is estimated.
    estimate: InputValue[Money] | None
    projection: Money
    limit: Money | None = None
    tolerance: Money | None = None
    headroom: Money | None = None
    excess: Money | None = None
    recovery: Recovery | None = None
    give_up: GiveUp | None = None
    reason: StudyAidReason | None = None
    provenance: ProvenanceKind
    trace: StudyAidTrace

    @model_validator(mode="after")
    def _figures_or_reason(self) -> Self:
        figures = (self.limit, self.tolerance, self.headroom, self.excess)
        computed = (*figures, self.recovery, self.give_up)
        if self.reason is None and any(f is None for f in computed):
            raise ValueError("a computed year has its limit, recovery and months to give up")
        if self.reason is not None and any(f is not None for f in computed):
            raise ValueError("a refused year has no limit")
        if self.trace.reason is not self.reason:
            raise ValueError("the trace's reason is the result's")
        if len(self.months) != 12:
            raise ValueError("a year has twelve months")
        return self


def _first_days(year: int) -> list[date]:
    return [date(year, m, 1) for m in range(1, 13)]


def _name(prefix: str, month: date) -> str:
    """A month's trace input name: `aid.2026_09`."""
    return f"{prefix}.{month.year}_{month.month:02d}"


def _fact_money(fact: Fact) -> Money:
    if not isinstance(fact.value, MoneyValue):
        raise TypeError(f"{fact.key} is not money")
    return fact.value.value


def _of_fact(fact: Fact | None) -> InputValue[Money]:
    if fact is None:
        return InputValue[Money](value=Money.zero(), provenance=ProvenanceKind.UNKNOWN)
    return InputValue[Money](
        value=_fact_money(fact),
        provenance=fact.source_type,
        sources=(ObjectRef(type=ObjectType.FACT, id=fact.id),),
    )


def _latest_earned(case: CaseFile, month: date) -> InputValue[Money]:
    """The latest confirmed month's earned income up to the clock's month (D10); none recorded
    is zero, of unknown provenance."""
    months = {
        f.valid_from.replace(day=1)
        for f in case.facts
        if f.key == EARNED and f.status is FactStatus.CONFIRMED and f.valid_from is not None
    }
    earlier = [m for m in months if m <= month]
    if not earlier:
        return InputValue[Money](value=Money.zero(), provenance=ProvenanceKind.UNKNOWN)
    return _of_fact(valid_fact(case, EARNED, max(earlier)))


def _estimate(
    case: CaseFile, year: int, month: date, override: StudyAidOverride
) -> InputValue[Money] | None:
    """The monthly earned income of the estimated months, None when no month is estimated."""
    estimated = [m for m in _first_days(year) if m >= month and valid_fact(case, EARNED, m) is None]
    if not estimated:
        return None
    if override.expected_earned is not None:
        return InputValue[Money](value=override.expected_earned, provenance=ProvenanceKind.USER)
    return _latest_earned(case, month)


def _row(
    case: CaseFile,
    month: date,
    clock: date,
    estimate: InputValue[Money] | None,
    *,
    expected: bool,
    given_up: bool,
) -> StudyAidMonth:
    earned_fact = valid_fact(case, EARNED, month)
    if earned_fact is not None:
        earned, basis = _of_fact(earned_fact), IncomeBasis.CONFIRMED
    elif month < clock or estimate is None:
        earned, basis = _of_fact(None), IncomeBasis.NOT_RECORDED
    else:
        earned = InputValue[Money](
            value=estimate.value, provenance=ProvenanceKind.ESTIMATED, sources=estimate.sources
        )
        basis = IncomeBasis.EXPECTED if expected else IncomeBasis.ESTIMATED
    other = _of_fact(valid_fact(case, OTHER, month))
    aid = _of_fact(valid_fact(case, AID, month))
    status = None
    if aid.value > Money.zero():
        status = AidStatus.PAID if month <= clock else AidStatus.PLANNED
    # D10: the aid comes off the other income (the Kela rows), never off the wages.
    counted = earned.value + max(other.value - aid.value, Money.zero())
    estimated = basis in (IncomeBasis.ESTIMATED, IncomeBasis.EXPECTED)
    return StudyAidMonth(
        month=month,
        earned=earned,
        earned_basis=basis,
        other=other,
        aid=aid,
        aid_status=status,
        given_up=given_up,
        counted=InputValue[Money](
            value=counted,
            provenance=ProvenanceKind.ESTIMATED if estimated else ProvenanceKind.CALCULATED,
            sources=tuple(dict.fromkeys((*earned.sources, *other.sources, *aid.sources))),
        ),
    )


def _is_so_far(row: StudyAidMonth, clock: date) -> bool:
    recorded = row.earned_basis in (IncomeBasis.CONFIRMED, IncomeBasis.NOT_RECORDED)
    return row.month <= clock and recorded


def _total(amounts: Iterable[Money]) -> Money:
    return sum(amounts, Money.zero())


def _calculated(name: str, value: TraceValue) -> TraceInput:
    return TraceInput(name=name, value=value, provenance=ProvenanceKind.CALCULATED)


def _money(name: str, amount: Money) -> TraceInput:
    return _calculated(name, MoneyValue(value=amount))


def _month_input(prefix: str, row: StudyAidMonth, value: InputValue[Money]) -> TraceInput:
    return TraceInput(
        name=_name(prefix, row.month),
        value=MoneyValue(value=value.value),
        provenance=value.provenance,
        sources=value.sources,
    )


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def _give_up_order(row: StudyAidMonth) -> tuple[int, int, int]:
    """D11: the smallest first; among equal ones planned first, then the latest paid."""
    planned = 0 if row.aid_status is AidStatus.PLANNED else 1
    return (row.aid.value.cents, planned, -row.month.toordinal())


class _Parameters:
    """The four parameters of the year, read typed; MissingParameterError names a missing one."""

    def __init__(self, params: RuleParameters) -> None:
        self.aid_month = params.eur(f"{_P}.aid_month_limit")
        self.other_month = params.eur(f"{_P}.other_month_limit")
        self.tolerance = params.eur(f"{_P}.limit_tolerance")
        self.surcharge = params.percent(f"{_P}.recovery_surcharge")

    @property
    def all(self) -> tuple[RuleParameter, ...]:
        return (self.aid_month, self.other_month, self.tolerance, self.surcharge)

    @property
    def limits(self) -> tuple[RuleParameter, RuleParameter]:
        return (self.aid_month, self.other_month)

    @property
    def step(self) -> Money:
        """What one month given up adds to the limit, and the excess per month recovered."""
        return self.other_month.money - self.aid_month.money

    def limit(self, aid_months: int) -> Money:
        aid, other = self.aid_month.money, self.other_month.money
        return Money(cents=aid_months * aid.cents + (12 - aid_months) * other.cents)


def compute(
    year: int,
    month: date,
    facts: Iterable[Fact],
    served: Iterable[ServedParameter],
    *,
    override: StudyAidOverride | None = None,
) -> StudyAidResult:
    """The year's income limit at the clock's `month` (its first day) from the confirmed facts
    and the served parameters, with its trace; `override` for a preview. Raises
    StudyAidOverrideError when the override gives up a month that isn't an aid month."""
    if month.day != 1:
        raise ValueError("month is the first day of a month")
    wanted = override or StudyAidOverride()
    case = CaseFile(facts=tuple(facts))
    estimate = _estimate(case, year, month, wanted)
    rows = tuple(
        _row(
            case,
            m,
            month,
            estimate,
            expected=wanted.expected_earned is not None,
            given_up=m in wanted.given_up,
        )
        for m in _first_days(year)
    )
    recorded = {row.month for row in rows if row.aid_status is not None}
    not_aid = [m for m in wanted.given_up if m not in recorded]
    if not_aid:
        raise StudyAidOverrideError(not_aid, year)
    aid_rows = [row for row in rows if row.is_aid_month]
    so_far = _total(row.counted.value for row in rows if _is_so_far(row, month))
    projection = _total(row.counted.value for row in rows)
    estimated = any(row.counted.provenance is ProvenanceKind.ESTIMATED for row in rows)

    def refused(reason: StudyAidReason) -> StudyAidResult:
        return StudyAidResult(
            year=year,
            month=month,
            months=rows,
            aid_months=len(aid_rows),
            counted_so_far=so_far,
            estimate=estimate,
            projection=projection,
            reason=reason,
            provenance=ProvenanceKind.ESTIMATED if estimated else ProvenanceKind.CALCULATED,
            trace=StudyAidTrace(
                year=year, month=month, rules_version=VERSION, steps=(), reason=reason
            ),
        )

    if not recorded:
        return refused(StudyAidReason.NO_AID_MONTHS)
    try:
        params = _Parameters(RuleParameters.for_month(date(year, 1, 1), served))
    except MissingParameterError:
        return refused(StudyAidReason.MISSING_PARAMETER)
    return _computed(year, month, rows, aid_rows, estimate, so_far, projection, params)


def _computed(
    year: int,
    month: date,
    rows: tuple[StudyAidMonth, ...],
    aid_rows: list[StudyAidMonth],
    estimate: InputValue[Money] | None,
    so_far: Money,
    projection: Money,
    params: _Parameters,
) -> StudyAidResult:
    income: tuple[RuleCitation, ...] = (KELA_INCOME_PAGE,)
    steps: list[TraceStep] = []
    given_up = [row for row in rows if row.given_up]

    # 1. Aid months and 2. the limit.
    n = len(aid_rows)
    steps.append(
        TraceStep(
            code=f"{_P}.aid_months",
            inputs=tuple(_month_input("aid", row, row.aid) for row in aid_rows),
            rules=(*income, KELA_RETURN_PAGE) if given_up else income,
            result=IntegerValue(value=n),
        )
    )
    limit = params.limit(n)
    steps.append(
        TraceStep(
            code=f"{_P}.limit",
            inputs=(_calculated("aid_months", IntegerValue(value=n)),),
            parameters=params.limits,
            rules=income,
            result=MoneyValue(value=limit),
        )
    )

    # 3. Income counted: so far, the estimate, the projection.
    recorded = [row for row in rows if _is_so_far(row, month)]
    steps.append(
        TraceStep(
            code=f"{_P}.counted_so_far",
            inputs=tuple(_month_input("counted", row, row.counted) for row in recorded),
            rules=income,
            result=MoneyValue(value=so_far),
        )
    )
    if estimate is not None:
        expected = any(row.earned_basis is IncomeBasis.EXPECTED for row in rows)
        named = "expected_earned" if expected else EARNED
        steps.append(
            TraceStep(
                code=f"{_P}.estimate",
                inputs=(
                    TraceInput(
                        name=named,
                        value=MoneyValue(value=estimate.value),
                        provenance=estimate.provenance,
                        sources=estimate.sources,
                    ),
                ),
                rules=income,
                result=MoneyValue(value=estimate.value),
            )
        )
    rest = [row for row in rows if not _is_so_far(row, month)]
    steps.append(
        TraceStep(
            code=f"{_P}.projection",
            inputs=(
                _money("counted_so_far", so_far),
                *(_month_input("counted", row, row.counted) for row in rest),
            ),
            rules=income,
            result=MoneyValue(value=projection),
        )
    )

    # 4. Headroom and 5. excess.
    tolerance = params.tolerance.money
    headroom = limit + tolerance - so_far
    steps.append(
        TraceStep(
            code=f"{_P}.headroom",
            inputs=(_money("limit", limit), _money("counted_so_far", so_far)),
            parameters=(params.tolerance,),
            rules=income,
            result=MoneyValue(value=headroom),
        )
    )
    excess = max(projection - limit, Money.zero())
    steps.append(
        TraceStep(
            code=f"{_P}.excess",
            inputs=(_money("projection", projection), _money("limit", limit)),
            rules=income,
            result=MoneyValue(value=excess),
        )
    )

    # 6. Recovery: one month per started step of excess above the tolerance, from the last.
    over = excess > tolerance
    count = min(_ceil_div(excess.cents, params.step.cents), n) if over else 0
    recovered = sorted(aid_rows, key=lambda row: row.month, reverse=True)[:count]
    steps.append(
        TraceStep(
            code=f"{_P}.months_recovered",
            inputs=(
                _money("excess", excess),
                _calculated("aid_months", IntegerValue(value=n)),
            ),
            parameters=(params.tolerance, *params.limits),
            rules=income,
            result=IntegerValue(value=count),
        )
    )
    recovered_aid = _total(row.aid.value for row in recovered)
    steps.append(
        TraceStep(
            code=f"{_P}.recovered_aid",
            inputs=tuple(_month_input("aid", row, row.aid) for row in recovered),
            rules=income,
            result=MoneyValue(value=recovered_aid),
        )
    )
    surcharge = to_cents(params.surcharge.fraction * euros(recovered_aid))
    steps.append(
        TraceStep(
            code=f"{_P}.surcharge",
            inputs=(_money("recovered_aid", recovered_aid),),
            parameters=(params.surcharge,),
            rules=income,
            result=MoneyValue(value=surcharge),
        )
    )
    total = recovered_aid + surcharge
    steps.append(
        TraceStep(
            code=f"{_P}.recovery_total",
            inputs=(_money("recovered_aid", recovered_aid), _money("surcharge", surcharge)),
            rules=income,
            result=MoneyValue(value=total),
        )
    )

    # 7. Months to give up: the fewest that bring the excess to the tolerance or below.
    needed = _ceil_div((excess - tolerance).cents, params.step.cents) if over else 0
    chosen = sorted(aid_rows, key=_give_up_order)[: min(needed, n)]
    steps.append(
        TraceStep(
            code=f"{_P}.months_to_give_up",
            inputs=(
                _money("excess", excess),
                *(_month_input("aid", row, row.aid) for row in chosen),
            ),
            parameters=(params.tolerance, *params.limits),
            rules=(KELA_RETURN_PAGE,),
            result=IntegerValue(value=len(chosen)),
        )
    )
    limit_after = params.limit(n - len(chosen))
    steps.append(
        TraceStep(
            code=f"{_P}.limit_after",
            inputs=(
                _calculated("aid_months", IntegerValue(value=n)),
                _calculated("months_to_give_up", IntegerValue(value=len(chosen))),
            ),
            parameters=params.limits,
            rules=(*income, KELA_RETURN_PAGE),
            result=MoneyValue(value=limit_after),
        )
    )

    assumed = any(p.assumed_unchanged for p in params.all)
    estimated = any(row.counted.provenance is ProvenanceKind.ESTIMATED for row in rows)
    assumptions = {StudyAidAssumption.NO_INCOME_FROM_ABROAD, StudyAidAssumption.STUDIES_ALL_YEAR}
    if estimated:
        assumptions.add(StudyAidAssumption.EARNED_INCOME_ESTIMATED)
    if any(row.earned_basis is IncomeBasis.NOT_RECORDED for row in rows):
        assumptions.add(StudyAidAssumption.MISSING_EARNED_INCOME_COUNTED_AS_NONE)
    if assumed:
        assumptions.add(StudyAidAssumption.PARAMETERS_ASSUMED_UNCHANGED)
    return StudyAidResult(
        year=year,
        month=month,
        months=rows,
        aid_months=n,
        counted_so_far=so_far,
        estimate=estimate,
        projection=projection,
        limit=limit,
        tolerance=tolerance,
        headroom=headroom,
        excess=excess,
        recovery=Recovery(
            months=tuple(row.month for row in recovered),
            aid=recovered_aid,
            surcharge=surcharge,
            total=total,
        ),
        give_up=GiveUp(
            months=tuple(
                GiveUpMonth(
                    month=row.month,
                    aid=row.aid.value,
                    action=GiveUpAction.CANCEL
                    if row.aid_status is AidStatus.PLANNED
                    else GiveUpAction.RETURN,
                )
                for row in chosen
            ),
            aid=_total(row.aid.value for row in chosen),
            limit_after=limit_after,
        ),
        provenance=ProvenanceKind.ESTIMATED if estimated or assumed else ProvenanceKind.CALCULATED,
        trace=StudyAidTrace(
            year=year,
            month=month,
            rules_version=VERSION,
            steps=tuple(steps),
            assumptions=tuple(sorted(assumptions)),
        ),
    )
