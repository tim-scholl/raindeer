"""Kela's calculator cases (`evals/golden/rules/kela-calculators-2026-11-10.yaml`, up-front
decision D7) as the rules engine's month inputs, and each case computed.

The cases are mapped as the rules tests map them (tasks 6.4, 6.5): housing allowance with the
applicant's gross income by kind; yleistuki for one adult in Tampere (household and rent don't
matter to it); toimeentulotuki with the net income entered in the calculator as other income (no
payslip rate, so taken as net) and water as the only utility. The amount compared is the month's:
housing allowance and toimeentulotuki as printed, yleistuki per month (21,5 days), its daily
amount shown beside it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Final, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from raindeer.domain.kinds import BenefitCode
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules import housing_allowance, toimeentulotuki, yleistuki
from raindeer.engines.rules.inputs import MonthInputs
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.rules.trace import Result
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.rules.support import given, money, month_inputs, month_of, rule_parameters

GOLDEN_FILE: Final = REPO_DIR / "evals" / "golden" / "rules" / "kela-calculators-2026-11-10.yaml"
TAMPERE: Final = "837"


class GoldenError(ValueError):
    """The golden file is missing or malformed."""


class _Case(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")


Euros = Annotated[Decimal, Field(decimal_places=2)]


class _KelaAmount(_Case):
    """The calculator's result; its breakdown (other keys) isn't compared."""

    amount: Euros


class _KelaYleistuki(_Case):
    daily: Euros
    monthly: Euros


class _HousingAllowanceCase(_Case):
    id: str
    month: str
    municipality: str
    adults: int
    children: int
    gross_income: Mapping[str, Euros]
    rent: Euros
    water_separately: bool
    heating_separately: bool
    kela: _KelaAmount


class _YleistukiCase(_Case):
    id: str
    month: str
    wages_monthly: Euros
    other_income_monthly: Euros
    kela: _KelaYleistuki


class _Family(_Case):
    adults: int
    children_under_10: int
    children_10_17: int


class _ToimeentulotukiCase(_Case):
    id: str
    month: str
    municipality: str
    family: _Family
    net_income: Euros
    rent: Euros
    water: Euros
    health_costs: Euros
    kela: _KelaAmount


class _Golden(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")
    # AGENTS.md rule 5: synthetic inputs, marked as test data.
    test: Literal[True]
    run_on: date
    housing_allowance: tuple[_HousingAllowanceCase, ...]
    yleistuki: tuple[_YleistukiCase, ...]
    toimeentulotuki: tuple[_ToimeentulotukiCase, ...]


@dataclass(frozen=True)
class KelaCase:
    """One calculator case: its inputs for the engine and Kela's amount for the month."""

    id: str
    benefit: BenefitCode
    month: date
    expected: Money
    # Yleistuki only: Kela's daily amount.
    expected_daily: Money | None
    inputs: MonthInputs


@dataclass(frozen=True)
class CaseRun:
    case: KelaCase
    result: Result

    @property
    def computed(self) -> Money | None:
        return self.result.amount

    @property
    def computed_daily(self) -> Money | None:
        if self.case.benefit is not BenefitCode.YLEISTUKI or self.result.amount is None:
            return None
        daily = self.result.trace.step("yleistuki.daily").result
        assert isinstance(daily, MoneyValue)
        return daily.value

    @property
    def difference(self) -> Money | None:
        """Computed minus Kela's; None when the engine refused the case."""
        return None if self.computed is None else self.computed - self.case.expected

    def within(self, tolerance: Money) -> bool:
        return self.difference is not None and abs(self.difference.cents) <= tolerance.cents


_COMPUTE: Final[Mapping[BenefitCode, Callable[..., Result]]] = {
    BenefitCode.HOUSING_ALLOWANCE: housing_allowance.compute,
    BenefitCode.YLEISTUKI: yleistuki.compute,
    BenefitCode.TOIMEENTULOTUKI: toimeentulotuki.compute,
}


def run_case(case: KelaCase) -> CaseRun:
    compute = _COMPUTE[case.benefit]
    result = compute(case.inputs, rule_parameters(case.inputs.month), REFERENCE_TABLES)
    return CaseRun(case=case, result=result)


def load_cases(path: Path = GOLDEN_FILE) -> list[KelaCase]:
    try:
        golden = _Golden.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError) as error:
        raise GoldenError(f"{path}: cannot read the cases ({type(error).__name__})") from None
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in error.errors(include_url=False, include_context=False)
        )
        raise GoldenError(f"{path}: {problems}") from None
    cases = [
        *(_housing_allowance(c) for c in golden.housing_allowance),
        *(_yleistuki(c) for c in golden.yleistuki),
        *(_toimeentulotuki(path, c) for c in golden.toimeentulotuki),
    ]
    ids = [case.id for case in cases]
    if len(set(ids)) != len(ids):
        raise GoldenError(f"{path}: a case id is used twice")
    return cases


def _housing_allowance(case: _HousingAllowanceCase) -> KelaCase:
    return KelaCase(
        id=case.id,
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        month=month_of(case.month),
        expected=money(case.kela.amount),
        expected_daily=None,
        inputs=month_inputs(
            month=case.month,
            municipality=case.municipality,
            adults=case.adults,
            children=case.children,
            rent=case.rent,
            water_separately=case.water_separately,
            heating_separately=case.heating_separately,
            gross_income=case.gross_income,
        ),
    )


def _yleistuki(case: _YleistukiCase) -> KelaCase:
    income = {
        kind: amount
        for kind, amount in (("wages", case.wages_monthly), ("other", case.other_income_monthly))
        if amount
    }
    return KelaCase(
        id=case.id,
        benefit=BenefitCode.YLEISTUKI,
        month=month_of(case.month),
        expected=money(case.kela.monthly),
        expected_daily=money(case.kela.daily),
        inputs=month_inputs(
            month=case.month,
            municipality=TAMPERE,
            adults=1,
            children=0,
            rent=Decimal(500),
            water_separately=True,
            heating_separately=False,
            gross_income=income,
        ),
    )


def _toimeentulotuki(path: Path, case: _ToimeentulotukiCase) -> KelaCase:
    if case.family.children_10_17:
        # The engine counts every child as under 10 (D16): such a case can't be entered.
        raise GoldenError(f"{path}: {case.id}: children aged 10-17 aren't modelled")
    inputs = month_inputs(
        month=case.month,
        municipality=case.municipality,
        adults=case.family.adults,
        children=case.family.children_under_10,
        rent=case.rent,
        water_separately=case.water > 0,
        heating_separately=False,
        gross_income={"other": case.net_income},
    ).evolve(
        utilities=given(money(case.water)),
        health_expense=given(money(case.health_costs)) if case.health_costs else None,
    )
    return KelaCase(
        id=case.id,
        benefit=BenefitCode.TOIMEENTULOTUKI,
        month=month_of(case.month),
        expected=money(case.kela.amount),
        expected_daily=None,
        inputs=inputs,
    )
