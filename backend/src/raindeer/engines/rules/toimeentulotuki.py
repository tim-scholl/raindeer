"""Basic toimeentulotuki for one month, an estimate (1412/1997; ADR-0028, D6, task 6.5).

1. Basic amounts (§ 9): a person living alone 100 % of the basic amount; a single parent +15 %
   (2 mom); in a household of two or more adults each 86 %; children as under 10 (D16) at 65 %,
   the second five and the third and later ten percentage points lower (3 mom). Each person's
   amount to the cent, halves up (Kela's table).
2. Housing norm (§ 7 a 2 mom): the municipality's limit for the household's size from decree
   144/2024's annex of the month's year (the latest year's, assumed unchanged, after it), cited
   with the annex's committed snapshot.
3. Housing costs (§ 7 2 mom, § 7 a 1 mom): rent and utilities as recorded. Rent above the norm is
   counted in full with a note: Kela may direct the person to cheaper housing after three months
   (§ 7 a 4 mom; D9).
4. Health expense (§ 7 b 1 mom): the month's recorded health care or dental expense.
5. Income (§ 11 1 mom): the household's gross income net of the latest payslip's withholding
   rate, or gross as net without one (D11), plus the housing allowance as paid (tax-free).
6. Amount (§ 6 1 mom): expenses less income, when positive.

Supplementary, preventive and other discretionary parts aren't estimated (D6). Household
electricity and home insurance (§ 7 a 1 mom 4 and 5 kohta) aren't counted, and a household of
two or more adults, or with other members' income, is one family (§ 9, § 11): both are assumption
codes in the trace. An Åland or unknown municipality is refused with a reason code (D16), and so
is a month before 1.3.2026: 26/2026 applies the earlier § 9 and § 11, which aren't modelled.
"""

from datetime import date
from decimal import Decimal

from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.inputs import Assumption, Earner, InputValue, MonthInputs
from raindeer.engines.rules.params import (
    MissingParameterError,
    RuleParameter,
    RuleParameters,
    RuleTables,
)
from raindeer.engines.rules.reference import HousingNorm
from raindeer.engines.rules.rounding import euros, fraction, to_cents
from raindeer.engines.rules.trace import (
    RateValue,
    ReasonCode,
    Result,
    RuleCitation,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
    TraceValue,
)

STATUTE = "1412/1997"
_P = "toimeentulotuki"

# The name a missing housing norm table is reported under.
HOUSING_NORM = f"{_P}.housing_norm"

# The first month the rules model: 26/2026's transitional provision applies the earlier § 9 and
# § 11 to applications for time before 1.3.2026 (decision log, tasks 6.1 and 6.5).
SUPPORTED_FROM = date(2026, 3, 1)

# Decree 144/2024's annex per year of the housing norm table (`reference`), as committed under
# `evals/fixtures/reference/` (its README); the date is Finlex's consolidation date.
_NORM_SOURCES = {
    year: ExternalParameterSource(
        title=(
            "Valtioneuvoston asetus toimeentulotuen tarpeellisen suuruisten asumismenojen "
            f"määrästä 144/2024 (Finlex, ajantasainen versio {amended})"
        ),
        url=(
            "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated/"
            f"2024/144/fin@{version}"
        ),
        published=date(2026, 8, 27),
        read_on=date(2026, 11, 10),
        snapshot=f"finlex/2024-144/fin@{version}.xml.gz",
    )
    for year, amended, version in ((2026, "965/2025", "20250965"), (2027, "765/2026", "20260765"))
}

# Always assumed: the case file holds no assets (§ 12), no household electricity or home
# insurance (§ 7 a 1 mom 4 and 5 kohta).
_OWN_ASSUMPTIONS = frozenset(
    {Assumption.NO_ASSETS, Assumption.ELECTRICITY_AND_INSURANCE_NOT_COUNTED}
)
# The case-file mapping's assumptions that bear on toimeentulotuki.
_MAPPING_ASSUMPTIONS = frozenset(
    {
        Assumption.WATER_AND_HEATING_FROM_UTILITIES,
        Assumption.INCOME_CARRIED_FORWARD,
        Assumption.OTHER_INCOME_IS_YLEISTUKI,
        Assumption.CHILD_BENEFIT_AS_RECORDED,
    }
)


def _cite(section: str, subsection: int | None = None) -> StatuteCitation:
    return StatuteCitation(statute_id=STATUTE, section_key=section, subsection=subsection)


def _with_sources(
    citations: tuple[StatuteCitation, ...], *parameters: RuleParameter
) -> tuple[RuleCitation, ...]:
    """The statute sections a step applies, then the external sources (Kela's guideline) its
    parameters come from, each once."""
    external: list[ExternalParameterSource] = []
    for parameter in parameters:
        source = parameter.source
        if isinstance(source, ExternalParameterSource) and source not in external:
            external.append(source)
    return (*citations, *external)


def _given[T](name: str, value: TraceValue, source: InputValue[T]) -> TraceInput:
    return TraceInput(name=name, value=value, provenance=source.provenance, sources=source.sources)


def _derived(name: str, value: TraceValue) -> TraceInput:
    return TraceInput(name=name, value=value, provenance=ProvenanceKind.CALCULATED)


def _money(amount: Money) -> MoneyValue:
    return MoneyValue(value=amount)


def _share_of(base: RuleParameter, percent: Decimal) -> Money:
    """`percent` of the basic amount of a person living alone, to the cent."""
    return to_cents(euros(base.money) * fraction(percent))


def _refused(inputs: MonthInputs, reason: ReasonCode, tables: RuleTables) -> Result:
    trace = Trace(
        benefit=BenefitCode.TOIMEENTULOTUKI,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=(),
        reason=reason,
    )
    return Result(
        benefit=BenefitCode.TOIMEENTULOTUKI,
        month=inputs.month,
        amount=None,
        reason=reason,
        provenance=ProvenanceKind.CALCULATED,
        trace=trace,
    )


def _norm_table(month: date, tables: RuleTables) -> tuple[int, bool]:
    """The norm table's year for `month`: its own year, else the latest earlier one, carried
    forward (D15). Raises MissingParameterError if there is none."""
    years = [year for year in tables.housing_norms if year <= month.year]
    if not years:
        raise MissingParameterError(HOUSING_NORM, month)
    year = max(years)
    return year, year != month.year


def _norm_for(norm: HousingNorm, persons: int) -> Money:
    up_to_four = (norm.one_person, norm.two_persons, norm.three_persons, norm.four_persons)
    euros_ = up_to_four[min(persons, 4) - 1] + norm.per_further_person * max(persons - 4, 0)
    return Money(cents=euros_ * 100)


def _adults_step(inputs: MonthInputs, params: RuleParameters) -> TraceStep:
    adults = inputs.adults.value
    children = inputs.children.value
    base = params.eur(f"{_P}.basic_amount_single")
    used: tuple[RuleParameter, ...]
    rules: tuple[StatuteCitation, ...]
    if adults >= 2:
        share = params.percent(f"{_P}.other_adult_share")
        used = (base, share)
        total = Money(cents=_share_of(base, share.value).cents * adults)
        rules = (_cite("9", 1),)
    elif children > 0:
        increase = params.percent(f"{_P}.single_parent_increase")
        used = (base, increase)
        total = _share_of(base, Decimal(100) + increase.value)
        rules = (_cite("9", 1), _cite("9", 2))
    else:
        used = (base,)
        total = base.money
        rules = (_cite("9", 1),)
    return TraceStep(
        code=f"{_P}.basic_amount_adults",
        inputs=(
            _given("adults", IntegerValue(value=adults), inputs.adults),
            _given("children", IntegerValue(value=children), inputs.children),
        ),
        parameters=used,
        rules=_with_sources(rules, *used),
        result=_money(total),
    )


def _children_step(inputs: MonthInputs, params: RuleParameters) -> TraceStep:
    """Every child as under 10 (D16): 65 %, then 5 and 10 percentage points lower for the second
    and the third and later child (§ 9 3 mom)."""
    children = inputs.children.value
    base = params.eur(f"{_P}.basic_amount_single")
    share = params.percent(f"{_P}.child_under_10_share")
    used = [base, share]
    reductions = [Decimal(0)]
    if children >= 2:
        second = params.percent(f"{_P}.second_child_reduction")
        used.append(second)
        reductions.append(second.value)
    if children >= 3:
        third = params.percent(f"{_P}.third_child_reduction")
        used.append(third)
        reductions.extend([third.value] * (children - 2))
    total = sum((_share_of(base, share.value - r) for r in reductions), Money.zero())
    return TraceStep(
        code=f"{_P}.basic_amount_children",
        inputs=(_given("children", IntegerValue(value=children), inputs.children),),
        parameters=tuple(used),
        rules=_with_sources((_cite("9", 1), _cite("9", 3)), *used),
        result=_money(total),
    )


def compute(
    inputs: MonthInputs,
    params: RuleParameters,
    tables: RuleTables,
    *,
    housing_allowance: InputValue[Money] | None = None,
) -> Result:
    """The month's basic toimeentulotuki estimate with its trace; `housing_allowance` is the
    month's housing allowance as paid or computed (income, tax-free). A refusal with a reason
    code for an Åland or unknown municipality. Raises MissingParameterError naming a missing
    parameter (e.g. the § 9 shares before 1.3.2026)."""
    code = inputs.municipality.value
    municipality = tables.municipalities.get(code)
    if municipality is None:
        return _refused(inputs, ReasonCode.UNKNOWN_MUNICIPALITY, tables)
    if municipality.aland:
        return _refused(inputs, ReasonCode.ALAND_MUNICIPALITY, tables)
    if inputs.month < SUPPORTED_FROM:
        return _refused(inputs, ReasonCode.MONTH_BEFORE_SUPPORTED_PERIOD, tables)
    persons = inputs.persons
    assumptions = set(_OWN_ASSUMPTIONS | (inputs.assumptions & _MAPPING_ASSUMPTIONS))
    if inputs.adults.value >= 2 or any(c.earner is Earner.OTHER_MEMBERS for c in inputs.income):
        assumptions.add(Assumption.HOUSEHOLD_IS_ONE_FAMILY)
    steps: list[TraceStep] = []

    # 1. Basic amounts.
    adults_step = _adults_step(inputs, params)
    steps.append(adults_step)
    basic = _result_money(adults_step)
    if inputs.children.value > 0:
        children_step = _children_step(inputs, params)
        steps.append(children_step)
        basic += _result_money(children_step)
        assumptions.add(Assumption.CHILDREN_UNDER_10)

    # 2. The municipality's housing norm for the household's size.
    year, norm_carried = _norm_table(inputs.month, tables)
    norm = _norm_for(tables.housing_norms[year][code], persons)
    decree = _NORM_SOURCES.get(year)
    steps.append(
        TraceStep(
            code=f"{_P}.housing_norm",
            inputs=(
                _given("municipality", CodeValue(value=code), inputs.municipality),
                _derived("persons", IntegerValue(value=persons)),
            ),
            rules=(_cite("7a", 2), *(() if decree is None else (decree,))),
            result=_money(norm),
        )
    )

    # 3. Housing costs as recorded; rent above the norm counted in full, with the note.
    rent = inputs.rent.value
    utilities = inputs.utilities.value
    housing_costs = rent + utilities
    housing_rules = [_cite("7", 2), _cite("7a", 1)]
    if rent > norm:
        assumptions.add(Assumption.RENT_ABOVE_NORM)
        housing_rules.append(_cite("7a", 4))
    steps.append(
        TraceStep(
            code=f"{_P}.housing_costs",
            inputs=(
                _given("rent", _money(rent), inputs.rent),
                _given("utilities", _money(utilities), inputs.utilities),
                _derived("housing_norm", _money(norm)),
            ),
            rules=tuple(housing_rules),
            result=_money(housing_costs),
        )
    )

    # 4. The month's health expense.
    health = Money.zero()
    if inputs.health_expense is not None and inputs.health_expense.value > Money.zero():
        health = inputs.health_expense.value
        steps.append(
            TraceStep(
                code=f"{_P}.health_expense",
                inputs=(_given("health_expense", _money(health), inputs.health_expense),),
                rules=(_cite("7", 2), _cite("7b", 1)),
                result=_money(health),
            )
        )

    expenses = basic + housing_costs + health
    expense_inputs = [
        _derived("basic_amounts", _money(basic)),
        _derived("housing_costs", _money(housing_costs)),
    ]
    if health > Money.zero():
        expense_inputs.append(_derived("health_expense", _money(health)))
    steps.append(
        TraceStep(
            code=f"{_P}.expenses",
            inputs=tuple(expense_inputs),
            rules=(_cite("7", 1), _cite("7", 2)),
            result=_money(expenses),
        )
    )

    # 5. Net income: the gross at the payslip's withholding rate, else gross as net (D11).
    gross = sum((c.amount for c in inputs.income), Money.zero())
    income_inputs = [
        TraceInput(name=c.name, value=_money(c.amount), provenance=c.provenance, sources=c.sources)
        for c in inputs.income
    ]
    rate = inputs.withholding_rate
    if rate is None:
        net = gross
        if gross > Money.zero():
            assumptions.add(Assumption.GROSS_AS_NET)
    else:
        net = to_cents(euros(gross) * (1 - rate.value))
        income_inputs.append(_given("withholding_rate", RateValue(value=rate.value), rate))
        if gross > Money.zero():
            assumptions.add(Assumption.NET_FROM_PAYSLIP_RATE)
    steps.append(
        TraceStep(
            code=f"{_P}.net_income",
            inputs=tuple(income_inputs),
            rules=(_cite("11", 1),),
            result=_money(net),
        )
    )
    income = net
    total_inputs = [_derived("net_income", _money(net))]
    if housing_allowance is not None:
        income += housing_allowance.value
        total_inputs.append(
            _given("housing_allowance", _money(housing_allowance.value), housing_allowance)
        )
    steps.append(
        TraceStep(
            code=f"{_P}.income",
            inputs=tuple(total_inputs),
            rules=(_cite("11", 1),),
            result=_money(income),
        )
    )

    # 6. The amount: expenses less income, when positive.
    amount = max(expenses - income, Money.zero())
    steps.append(
        TraceStep(
            code=f"{_P}.amount",
            inputs=(_derived("expenses", _money(expenses)), _derived("income", _money(income))),
            rules=(_cite("6", 1),),
            result=_money(amount),
        )
    )

    assumed = norm_carried or any(p.assumed_unchanged for step in steps for p in step.parameters)
    if assumed:
        assumptions.add(Assumption.PARAMETERS_ASSUMED_UNCHANGED)
    trace = Trace(
        benefit=BenefitCode.TOIMEENTULOTUKI,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=tuple(steps),
        assumptions=tuple(sorted(assumptions)),
    )
    return Result(
        benefit=BenefitCode.TOIMEENTULOTUKI,
        month=inputs.month,
        amount=amount,
        provenance=ProvenanceKind.ESTIMATED if assumed else ProvenanceKind.CALCULATED,
        trace=trace,
    )


def _result_money(step: TraceStep) -> Money:
    if not isinstance(step.result, MoneyValue):
        raise TypeError(f"{step.code} is an amount")
    return step.result.value
