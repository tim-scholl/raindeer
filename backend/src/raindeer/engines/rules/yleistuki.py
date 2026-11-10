"""Yleistuki for one month (48/2026, with the Unemployment Security Act 1290/2002; ADR-0028,
task 6.5).

1. Full amount (§ 15 1 mom): the basic part of the earnings-related allowance, a daily amount
   (Kela's 2026 figure).
2. Earnings adjustment (§ 15 2 mom, 1290/2002 4 luku 5 §): 50 % of the applicant's gross wages
   of the month, spread over 21,5 days (1290/2002 6 luku 2 §), comes off the daily amount.
3. Means test (§ 16 1 mom, § 17 1 mom; the D17 amendment of 2026-11-10): the applicant's other
   income, each item rounded down to full euros, reduces the month by 50 % of its part above
   311 EUR. The yleistuki payment itself isn't income; § 16 2 mom's exclusions aren't applied,
   nor § 17 3 mom (the cap under 1290/2002 4 luku 7 § 1 mom) or § 17 4 mom (no means test
   during employment-promoting services).
4. Daily amount: the full amount less the adjustment and the means test reduction over 21,5
   days, rounded once to the cent, not below zero (Kela's calculator).
5. Monthly amount: the daily amount x 21,5, to the cent, halves up (Kela's calculator).

An Åland or unknown municipality is refused with a reason code (D16), as in the other rules. The
other household members' income doesn't change the amount (§ 16: the recipient's income); partial
yleistuki for a person living with the parents (§ 18) isn't modelled.
"""

from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import RULES_VERSION
from raindeer.engines.rules.inputs import (
    Assumption,
    Earner,
    IncomeComponent,
    IncomeKind,
    MonthInputs,
)
from raindeer.engines.rules.params import RuleParameter, RuleParameters, RuleTables
from raindeer.engines.rules.rounding import euros, to_cents
from raindeer.engines.rules.trace import (
    ReasonCode,
    Result,
    RuleCitation,
    StatuteCitation,
    Trace,
    TraceInput,
    TraceStep,
)

STATUTE = "48/2026"
_P = "yleistuki"

_OWN_ASSUMPTIONS = frozenset(
    {Assumption.MEANS_TEST_INCOME_AS_RECORDED, Assumption.NOT_LIVING_WITH_PARENTS}
)
# The case-file mapping's assumptions that bear on yleistuki.
_MAPPING_ASSUMPTIONS = frozenset(
    {Assumption.INCOME_CARRIED_FORWARD, Assumption.OTHER_INCOME_IS_YLEISTUKI}
)


def _cite(section: str, subsection: int | None = None) -> StatuteCitation:
    return StatuteCitation(statute_id=STATUTE, section_key=section, subsection=subsection)


def _with_sources(
    citations: tuple[StatuteCitation, ...], *parameters: RuleParameter
) -> tuple[RuleCitation, ...]:
    """The statute sections a step applies, then the external sources (1290/2002 outside the
    corpus, Kela's page) its parameters come from, each once."""
    external: list[ExternalParameterSource] = []
    for parameter in parameters:
        source = parameter.source
        if isinstance(source, ExternalParameterSource) and source not in external:
            external.append(source)
    return (*citations, *external)


def _derived(name: str, amount: Money) -> TraceInput:
    return TraceInput(
        name=name, value=MoneyValue(value=amount), provenance=ProvenanceKind.CALCULATED
    )


def _component(component: IncomeComponent) -> TraceInput:
    return TraceInput(
        name=component.name,
        value=MoneyValue(value=component.amount),
        provenance=component.provenance,
        sources=component.sources,
    )


def _full_euros_down(amount: Money) -> Money:
    """An income item rounded down to full euros (§ 17 1 mom)."""
    return Money(cents=amount.cents // 100 * 100)


def _applicants(inputs: MonthInputs, kind: IncomeKind) -> tuple[IncomeComponent, ...]:
    return tuple(c for c in inputs.income if c.earner is Earner.APPLICANT and c.kind is kind)


def _refused(inputs: MonthInputs, reason: ReasonCode, tables: RuleTables) -> Result:
    trace = Trace(
        benefit=BenefitCode.YLEISTUKI,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=(),
        reason=reason,
    )
    return Result(
        benefit=BenefitCode.YLEISTUKI,
        month=inputs.month,
        amount=None,
        reason=reason,
        provenance=ProvenanceKind.CALCULATED,
        trace=trace,
    )


def compute(inputs: MonthInputs, params: RuleParameters, tables: RuleTables) -> Result:
    """The month's yleistuki (the daily amount x 21,5) with its trace; the daily amount is the
    `yleistuki.daily` step's result. A refusal with a reason code for an Åland or unknown
    municipality. Raises MissingParameterError naming a missing parameter."""
    municipality = tables.municipalities.get(inputs.municipality.value)
    if municipality is None:
        return _refused(inputs, ReasonCode.UNKNOWN_MUNICIPALITY, tables)
    if municipality.aland:
        return _refused(inputs, ReasonCode.ALAND_MUNICIPALITY, tables)
    steps: list[TraceStep] = []

    # 1. The full daily amount.
    full_daily = params.eur(f"{_P}.full_daily")
    full = full_daily.money
    steps.append(
        TraceStep(
            code=f"{_P}.full_amount",
            inputs=(),
            parameters=(full_daily,),
            rules=_with_sources((_cite("15", 1),), full_daily),
            result=MoneyValue(value=full),
        )
    )

    # 2. The earnings adjustment: 50 % of the month's wages over 21,5 days. Shown to the cent;
    # the daily amount is rounded once, from the exact figure.
    wages = _applicants(inputs, IncomeKind.WAGES)
    wages_total = sum((c.amount for c in wages), Money.zero())
    rate = params.percent(f"{_P}.earned_income_rate")
    days = params.days(f"{_P}.days_per_month")
    adjustment = rate.fraction * euros(wages_total) / days.value
    steps.append(
        TraceStep(
            code=f"{_P}.earnings_adjustment",
            inputs=tuple(_component(c) for c in wages),
            parameters=(rate, days),
            rules=_with_sources((_cite("15", 2),), rate, days),
            result=MoneyValue(value=to_cents(adjustment)),
        )
    )

    # 3. The means test: 50 % of the other income above the limit, a monthly reduction.
    other = _applicants(inputs, IncomeKind.OTHER)
    other_total = sum((_full_euros_down(c.amount) for c in other), Money.zero())
    limit = params.eur(f"{_P}.means_test_limit")
    means_rate = params.percent(f"{_P}.means_test_rate")
    excess = max(other_total - limit.money, Money.zero())
    means_test = to_cents(means_rate.fraction * euros(excess))
    steps.append(
        TraceStep(
            code=f"{_P}.means_test",
            inputs=tuple(_component(c) for c in other),
            parameters=(limit, means_rate),
            rules=_with_sources((_cite("16", 1), _cite("17", 1)), limit, means_rate),
            result=MoneyValue(value=means_test),
        )
    )

    # 4. The daily amount, rounded once from the exact figures, not below zero.
    exact = euros(full) - adjustment - euros(means_test) / days.value
    daily = max(to_cents(exact), Money.zero())
    steps.append(
        TraceStep(
            code=f"{_P}.daily",
            inputs=(
                _derived("full_amount", full),
                _derived("earnings_adjustment", to_cents(adjustment)),
                _derived("means_test", means_test),
            ),
            parameters=(days,),
            rules=_with_sources((_cite("15", 1), _cite("15", 2), _cite("17", 1)), days),
            result=MoneyValue(value=daily),
        )
    )

    # 5. The month as 21,5 days.
    monthly = to_cents(euros(daily) * days.value)
    steps.append(
        TraceStep(
            code=f"{_P}.monthly",
            inputs=(_derived("daily", daily),),
            parameters=(days,),
            rules=_with_sources((_cite("15", 1),), days),
            result=MoneyValue(value=monthly),
        )
    )

    assumed = any(p.assumed_unchanged for step in steps for p in step.parameters)
    assumptions = _OWN_ASSUMPTIONS | (inputs.assumptions & _MAPPING_ASSUMPTIONS)
    if assumed:
        assumptions |= {Assumption.PARAMETERS_ASSUMED_UNCHANGED}
    trace = Trace(
        benefit=BenefitCode.YLEISTUKI,
        month=inputs.month,
        rules_version=RULES_VERSION,
        tables_version=tables.version,
        steps=tuple(steps),
        assumptions=tuple(sorted(assumptions)),
    )
    return Result(
        benefit=BenefitCode.YLEISTUKI,
        month=inputs.month,
        amount=monthly,
        provenance=ProvenanceKind.ESTIMATED if assumed else ProvenanceKind.CALCULATED,
        trace=trace,
    )
