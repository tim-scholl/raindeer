"""The three benefits of one month with their interactions (ADR-0028, D11, D17; task 6.5).

Yleistuki is computed first, from the applicant's wages and other income (48/2026 § 15 and
§ 17). For a person receiving it, the recorded
yleistuki payment (the month's `income.other_monthly`, D17) is replaced by the computed amount,
so a change of wages changes it consistently. Housing allowance then counts it gross with the
rest of the household's income, and toimeentulotuki counts both, net, with the housing allowance
as computed.
"""

from raindeer.domain.base import DomainModel
from raindeer.domain.values import Money
from raindeer.engines.rules import housing_allowance, toimeentulotuki, yleistuki
from raindeer.engines.rules.inputs import (
    Earner,
    IncomeComponent,
    IncomeKind,
    InputValue,
    MonthInputs,
)
from raindeer.engines.rules.params import RuleParameters, RuleTables
from raindeer.engines.rules.trace import Result


class MonthResults(DomainModel):
    yleistuki: Result
    housing_allowance: Result
    toimeentulotuki: Result

    @property
    def all(self) -> tuple[Result, Result, Result]:
        return (self.yleistuki, self.housing_allowance, self.toimeentulotuki)


def _is_applicants_yleistuki(component: IncomeComponent) -> bool:
    return component.earner is Earner.APPLICANT and component.kind is IncomeKind.YLEISTUKI


def _with_computed_yleistuki(inputs: MonthInputs, computed: Result) -> MonthInputs:
    """The inputs with the applicant's yleistuki income replaced by the computed amount (zero
    for a refusal, which the other rules refuse as well)."""
    kept = tuple(c for c in inputs.income if not _is_applicants_yleistuki(c))
    replacement = IncomeComponent(
        kind=IncomeKind.YLEISTUKI,
        earner=Earner.APPLICANT,
        amount=computed.amount if computed.amount is not None else Money.zero(),
        provenance=computed.provenance,
    )
    return inputs.evolve(income=(*kept, replacement))


def compute_month(
    inputs: MonthInputs,
    params: RuleParameters,
    tables: RuleTables,
    *,
    receives_yleistuki: bool | None = None,
    housing_allowance_paid: InputValue[Money] | None = None,
) -> MonthResults:
    """Yleistuki → housing allowance → toimeentulotuki for one month, each with its trace.

    `receives_yleistuki`: count the computed yleistuki as the applicant's income; by default
    when the inputs carry an applicant yleistuki payment. When False, the inputs' income is
    counted as recorded. `housing_allowance_paid`: the month's housing allowance as a decision
    pays it, which toimeentulotuki counts instead of the computed one (ADR-0028: "as paid").
    Raises MissingParameterError naming a missing parameter."""
    computed = yleistuki.compute(inputs, params, tables)
    receives = (
        any(_is_applicants_yleistuki(c) for c in inputs.income)
        if receives_yleistuki is None
        else receives_yleistuki
    )
    counted = _with_computed_yleistuki(inputs, computed) if receives else inputs
    allowance = housing_allowance.compute(counted, params, tables)
    allowance_income = housing_allowance_paid or (
        None
        if allowance.amount is None
        else InputValue[Money](value=allowance.amount, provenance=allowance.provenance)
    )
    social = toimeentulotuki.compute(counted, params, tables, housing_allowance=allowance_income)
    return MonthResults(yleistuki=computed, housing_allowance=allowance, toimeentulotuki=social)
