"""The baseline a scenario changes: six months of the case file as the rules read it (ADR-0029,
D21; task 6.10).

Per month from the current one: the rules' inputs from the confirmed facts (`case_inputs`, or
the facts that are missing), whether the person receives yleistuki, the main situation (which
decides whether yleistuki applies, ADR-0028) and the amounts the active decisions pay, as the
assessment shows them (D14: the decision's amount; yleistuki's daily amount x 21,5). Pure: the
command passes the case file, the clock's month, the reviewed parameters and the tables.
"""

from collections.abc import Iterable
from datetime import date
from typing import Self

from pydantic import model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import ServedParameter
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import SCENARIO_MONTHS, add_months
from raindeer.domain.statuses import BenefitStatus
from raindeer.domain.values import CodeValue, Money
from raindeer.engines.rules.assess import SITUATION, assess
from raindeer.engines.rules.case_inputs import (
    CaseFile,
    MissingFactsError,
    month_inputs,
    receives_yleistuki,
    valid_fact,
)
from raindeer.engines.rules.inputs import MonthInputs
from raindeer.engines.rules.params import RuleTables

_PAYING = frozenset({BenefitStatus.PAID, BenefitStatus.CHANGED})


class PaidAmount(DomainModel):
    """What an active decision pays for the month, as the assessment shows it (D14)."""

    benefit: BenefitCode
    amount: Money
    provenance: ProvenanceKind
    decision: ObjectRef

    @model_validator(mode="after")
    def _of_a_decision(self) -> Self:
        if self.decision.type is not ObjectType.DECISION:
            raise ValueError("a paid amount comes from a decision")
        return self


class BaselineMonth(DomainModel):
    """One month of the case file. `inputs` is None when facts are missing (`missing` names
    them); `situation` is the `situation.main` code valid in the month."""

    month: date
    inputs: MonthInputs | None
    missing: tuple[str, ...] = ()
    receives_yleistuki: bool
    situation: str | None
    paid: tuple[PaidAmount, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.month.day != 1:
            raise ValueError("month is the first day of a month")
        if (self.inputs is None) != bool(self.missing):
            raise ValueError("a month has its inputs, or the facts it misses")
        if self.inputs is not None and self.inputs.month != self.month:
            raise ValueError("the inputs are of the month")
        if len({p.benefit for p in self.paid}) != len(self.paid):
            raise ValueError("one paid amount per benefit")
        return self

    def paid_amount(self, benefit: BenefitCode) -> PaidAmount | None:
        return next((p for p in self.paid if p.benefit is benefit), None)


class Baseline(DomainModel):
    """The six months from the current month a scenario is computed for (D21)."""

    current_month: date
    months: tuple[BaselineMonth, ...]

    @model_validator(mode="after")
    def _six_months_from_the_current_one(self) -> Self:
        expected = tuple(add_months(self.current_month, i) for i in range(SCENARIO_MONTHS))
        if tuple(m.month for m in self.months) != expected:
            raise ValueError(
                f"a baseline is the six months from the current month {self.current_month}"
            )
        return self


def _situation(case: CaseFile, month: date) -> str | None:
    found = valid_fact(case, SITUATION, month)
    return found.value.value if found is not None and isinstance(found.value, CodeValue) else None


def _paid(
    case: CaseFile, month: date, served: tuple[ServedParameter, ...], tables: RuleTables
) -> tuple[PaidAmount, ...]:
    """The benefits a decision pays in the month; the assessment puts that decision first in
    the basis."""
    paid: list[PaidAmount] = []
    for item in assess(case, month, served, tables).benefits:
        if item.status not in _PAYING or item.amount is None or item.provenance is None:
            continue
        paid.append(
            PaidAmount(
                benefit=item.benefit,
                amount=item.amount,
                provenance=item.provenance,
                decision=item.basis[0],
            )
        )
    return tuple(paid)


def _month(
    case: CaseFile, month: date, served: tuple[ServedParameter, ...], tables: RuleTables
) -> BaselineMonth:
    inputs: MonthInputs | None
    missing: tuple[str, ...]
    try:
        inputs, missing = month_inputs(case, month), ()
    except MissingFactsError as error:
        inputs, missing = None, error.keys
    return BaselineMonth(
        month=month,
        inputs=inputs,
        missing=missing,
        receives_yleistuki=receives_yleistuki(case, month),
        situation=_situation(case, month),
        paid=_paid(case, month, served, tables),
    )


def baseline_from_case(
    case: CaseFile,
    current_month: date,
    parameters: Iterable[ServedParameter],
    tables: RuleTables,
) -> Baseline:
    """The six months from `current_month` (the first day of the clock's month).
    `parameters`: every reviewed parameter with all its periods, as `assess` takes them."""
    if current_month.day != 1:
        raise ValueError("current_month is the first day of a month")
    served = tuple(parameters)
    return Baseline(
        current_month=current_month,
        months=tuple(
            _month(case, add_months(current_month, i), served, tables)
            for i in range(SCENARIO_MONTHS)
        ),
    )
