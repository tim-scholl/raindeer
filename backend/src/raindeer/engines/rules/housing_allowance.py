"""General housing allowance for one month (938/2014; ADR-0028, task 6.4).

1. Household: adults and children; the municipality's group (§ 10 3 mom) and heating region
   (§ 9 2 mom). An Åland or unknown municipality is refused with a reason code (D16).
2. Housing costs (§ 9): rent, plus the flat water amount per person and the flat heating amount
   by region when they are paid separately (Kela's 2026 amounts).
3. Accepted costs (§ 10): at most the group's maximum for the household's size, plus a further
   amount per person above four.
4. Income (§ 12): the household's gross income of the month, the total to full euros (§ 52).
5. Basic deductible (§ 16): 50 % of the income above the full-support income (a base, per adult,
   per child, to full euros), ignored under 10 EUR.
6. Support (§ 8): 70 % of accepted costs less the deductible, to the cent (§ 52), not below zero;
   not paid under 15 EUR (§ 24 3 mom).

Assumptions (D10, D16): electricity paid separately, no subtenant (§ 9 3 mom), no disabled member
(§ 11), no assets above the limits (§ 13).
"""

from decimal import Decimal

from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import BooleanValue, CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.inputs import Assumption, InputValue, MonthInputs
from raindeer.engines.rules.params import RuleParameter, RuleParameters, RuleTables
from raindeer.engines.rules.reference import HeatingRegion
from raindeer.engines.rules.rounding import euros, to_cents, to_full_euros
from raindeer.engines.rules.trace import (
    ReasonCode,
    Result,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
    TraceValue,
)

STATUTE = "938/2014"
_P = "housing_allowance"

# Always assumed: the case file holds none of these.
_OWN_ASSUMPTIONS = frozenset(
    {
        Assumption.ELECTRICITY_PAID_SEPARATELY,
        Assumption.NO_SUBTENANT,
        Assumption.NO_DISABLED_MEMBER,
        Assumption.NO_ASSETS,
    }
)
# The case-file mapping's assumptions that bear on housing allowance.
_MAPPING_ASSUMPTIONS = frozenset(
    {
        Assumption.WATER_AND_HEATING_FROM_UTILITIES,
        Assumption.INCOME_CARRIED_FORWARD,
        Assumption.OTHER_INCOME_IS_YLEISTUKI,
    }
)

_HEATING_SUFFIX = {
    HeatingRegion.STANDARD: "",
    HeatingRegion.EAST: "_east",
    HeatingRegion.NORTH: "_north",
}


def _cite(section: str, subsection: int | None = None) -> StatuteCitation:
    return StatuteCitation(statute_id=STATUTE, section_key=section, subsection=subsection)


def _given[T](name: str, value: TraceValue, source: InputValue[T]) -> TraceInput:
    return TraceInput(name=name, value=value, provenance=source.provenance, sources=source.sources)


def _derived(name: str, value: TraceValue) -> TraceInput:
    return TraceInput(name=name, value=value, provenance=ProvenanceKind.CALCULATED)


def _money(amount: Money) -> MoneyValue:
    return MoneyValue(value=amount)


def _refused(inputs: MonthInputs, reason: ReasonCode, tables: RuleTables) -> Result:
    trace = Trace(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=(),
        reason=reason,
    )
    return Result(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=inputs.month,
        amount=None,
        reason=reason,
        provenance=ProvenanceKind.CALCULATED,
        trace=trace,
    )


def _times(parameter: RuleParameter, count: int) -> Decimal:
    return euros(parameter.money) * count


def compute(inputs: MonthInputs, params: RuleParameters, tables: RuleTables) -> Result:
    """The month's general housing allowance with its trace; a refusal with a reason code for an
    Åland or unknown municipality. Raises MissingParameterError naming a missing parameter."""
    code = inputs.municipality.value
    municipality = tables.municipalities.get(code)
    if municipality is None:
        return _refused(inputs, ReasonCode.UNKNOWN_MUNICIPALITY, tables)
    if municipality.aland:
        return _refused(inputs, ReasonCode.ALAND_MUNICIPALITY, tables)
    group = tables.housing_allowance_groups[code]
    region = tables.heating_regions[code]
    persons = inputs.persons
    steps: list[TraceStep] = []

    # 1. Household and municipality group.
    persons_value = IntegerValue(value=persons)
    steps.append(
        TraceStep(
            code=f"{_P}.household",
            inputs=(
                _given("adults", IntegerValue(value=inputs.adults.value), inputs.adults),
                _given("children", IntegerValue(value=inputs.children.value), inputs.children),
            ),
            rules=(_cite("10", 1), _cite("10", 2)),
            result=persons_value,
        )
    )
    group_value = CodeValue(value=group.value)
    steps.append(
        TraceStep(
            code=f"{_P}.municipality_group",
            inputs=(_given("municipality", CodeValue(value=code), inputs.municipality),),
            rules=(_cite("10", 3),),
            result=group_value,
        )
    )

    # 2. Housing costs: rent and the flat water and heating amounts.
    water = Money.zero()
    if inputs.water_paid_separately.value:
        per_person = params.eur(f"{_P}.water_per_person")
        water = to_cents(_times(per_person, persons))
        steps.append(
            TraceStep(
                code=f"{_P}.water",
                inputs=(
                    _given(
                        "water_paid_separately",
                        BooleanValue(value=True),
                        inputs.water_paid_separately,
                    ),
                    _derived("persons", persons_value),
                ),
                parameters=(per_person,),
                rules=(_cite("9", 1),),
                result=_money(water),
            )
        )
    heating = Money.zero()
    if inputs.heating_paid_separately.value:
        suffix = _HEATING_SUFFIX[region]
        first = params.eur(f"{_P}.heating_first_person{suffix}")
        further = params.eur(f"{_P}.heating_additional_person{suffix}")
        heating = to_cents(euros(first.money) + _times(further, persons - 1))
        steps.append(
            TraceStep(
                code=f"{_P}.heating",
                inputs=(
                    _given(
                        "heating_paid_separately",
                        BooleanValue(value=True),
                        inputs.heating_paid_separately,
                    ),
                    _derived("persons", persons_value),
                    _derived("heating_region", CodeValue(value=region.value)),
                ),
                parameters=(first, further),
                rules=(_cite("9", 1), _cite("9", 2)),
                result=_money(heating),
            )
        )
    rent = inputs.rent.value
    housing_costs = rent + water + heating
    steps.append(
        TraceStep(
            code=f"{_P}.housing_costs",
            inputs=(
                _given("rent", _money(rent), inputs.rent),
                _derived("water", _money(water)),
                _derived("heating", _money(heating)),
            ),
            rules=(_cite("9", 1), _cite("52")),
            result=_money(housing_costs),
        )
    )

    # 3. Accepted costs: capped at the group's maximum for the household's size.
    group_prefix = f"{_P}.max_costs.{group.value}"
    up_to_four = params.eur(f"{group_prefix}.persons_{min(persons, 4)}")
    cap_parameters = [up_to_four]
    cap = euros(up_to_four.money)
    if persons > 4:
        further_person = params.eur(f"{group_prefix}.additional_person")
        cap_parameters.append(further_person)
        cap += _times(further_person, persons - 4)
    max_costs = to_full_euros(cap)
    steps.append(
        TraceStep(
            code=f"{_P}.max_costs",
            inputs=(
                _derived("persons", persons_value),
                _derived("municipality_group", group_value),
            ),
            parameters=tuple(cap_parameters),
            rules=(_cite("10", 1), _cite("10", 2), _cite("52")),
            result=_money(max_costs),
        )
    )
    accepted = min(housing_costs, max_costs)
    steps.append(
        TraceStep(
            code=f"{_P}.accepted_costs",
            inputs=(
                _derived("housing_costs", _money(housing_costs)),
                _derived("max_costs", _money(max_costs)),
            ),
            rules=(_cite("8", 1), _cite("10", 1)),
            result=_money(accepted),
        )
    )

    # 4. The household's income, the total to full euros.
    total = sum((c.amount for c in inputs.income), Money.zero())
    income = to_full_euros(euros(total))
    steps.append(
        TraceStep(
            code=f"{_P}.income",
            inputs=tuple(
                TraceInput(
                    name=c.name,
                    value=_money(c.amount),
                    provenance=c.provenance,
                    sources=c.sources,
                )
                for c in inputs.income
            ),
            rules=(_cite("12", 1), _cite("52")),
            result=_money(income),
        )
    )

    # 5. The basic deductible above the full-support income.
    base = params.eur(f"{_P}.full_support_income_base")
    per_adult = params.eur(f"{_P}.full_support_income_per_adult")
    per_child = params.eur(f"{_P}.full_support_income_per_child")
    full_support_income = to_full_euros(
        euros(base.money)
        + _times(per_adult, inputs.adults.value)
        + _times(per_child, inputs.children.value)
    )
    steps.append(
        TraceStep(
            code=f"{_P}.full_support_income",
            inputs=(
                _given("adults", IntegerValue(value=inputs.adults.value), inputs.adults),
                _given("children", IntegerValue(value=inputs.children.value), inputs.children),
            ),
            parameters=(base, per_adult, per_child),
            rules=(_cite("16", 1), _cite("52")),
            result=_money(full_support_income),
        )
    )
    deductible_rate = params.percent(f"{_P}.deductible_rate")
    deductible_minimum = params.eur(f"{_P}.deductible_minimum")
    deductible = to_cents(deductible_rate.fraction * euros(income - full_support_income))
    if deductible < deductible_minimum.money:
        deductible = Money.zero()
    steps.append(
        TraceStep(
            code=f"{_P}.basic_deductible",
            inputs=(
                _derived("income", _money(income)),
                _derived("full_support_income", _money(full_support_income)),
            ),
            parameters=(deductible_rate, deductible_minimum),
            rules=(_cite("16", 1), _cite("52")),
            result=_money(deductible),
        )
    )

    # 6. The support, and the minimum payable.
    support_rate = params.percent(f"{_P}.support_rate")
    support = max(to_cents(support_rate.fraction * euros(accepted - deductible)), Money.zero())
    steps.append(
        TraceStep(
            code=f"{_P}.support",
            inputs=(
                _derived("accepted_costs", _money(accepted)),
                _derived("basic_deductible", _money(deductible)),
            ),
            parameters=(support_rate,),
            rules=(_cite("8", 1), _cite("52")),
            result=_money(support),
        )
    )
    minimum_payable = params.eur(f"{_P}.minimum_payable")
    payable = support if support >= minimum_payable.money else Money.zero()
    steps.append(
        TraceStep(
            code=f"{_P}.payable",
            inputs=(_derived("support", _money(support)),),
            parameters=(minimum_payable,),
            rules=(_cite("24", 3), _cite("52")),
            result=_money(payable),
        )
    )

    assumed = any(p.assumed_unchanged for step in steps for p in step.parameters)
    assumptions = _OWN_ASSUMPTIONS | (inputs.assumptions & _MAPPING_ASSUMPTIONS)
    if assumed:
        assumptions |= {Assumption.PARAMETERS_ASSUMED_UNCHANGED}
    trace = Trace(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=tuple(steps),
        assumptions=tuple(sorted(assumptions)),
    )
    return Result(
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=inputs.month,
        amount=payable,
        provenance=ProvenanceKind.ESTIMATED if assumed else ProvenanceKind.CALCULATED,
        trace=trace,
    )
