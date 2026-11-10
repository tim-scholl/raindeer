"""The case file as the rules read it (ADR-0028 "Inputs from the case file", D11, D13, D16, D17;
task 6.6).

Pure: the command running the rules (`recompute_benefits`, task 6.7) loads the objects; this
module maps them to `MonthInputs` for one month, each value with its provenance and the fact,
decision or extraction behind it.

- Facts: the confirmed ones whose validity overlaps the month; of two, the later-starting one.
  Household, rent and municipality are needed: missing, or unusable (no adult, no municipality
  number), they raise `MissingFactsError` naming the keys. Utilities left out are none
  (onboarding: "leave this out if these are included in your rent").
- Utilities above zero mean water paid separately and heating in the rent (D16).
- Income (D17): the applicant's earned and other income of the month, else of the latest earlier
  month with either, carried forward; none recorded up to the month is a missing fact. The other
  members' income (`household.others_income_monthly_gross`) counts as their other income.
- A yleistuki recipient (a decision paying it in the month, or the user's answer) has the other
  income taken as the yleistuki payment (D17), which the rules replace by the computed amount.
- The month's health expense: the large recent expense of kind health care or dental dated in
  the month (toimeentulotuki, 1412/1997 § 7 b).
- The withholding rate (D11): the latest reviewed payslip's withholding tax over its gross
  (`withholding_rate`), passed in on the case file.
- A decision's first month (D13, `decision_inputs`): the facts valid then, with the decision's
  own income basis as the only income.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from pydantic import ValidationError

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.payslip import DeductionKind, PayslipExtraction
from raindeer.domain.fact_keys import ProvenanceKind, fact_month
from raindeer.domain.kinds import BenefitCode, DecisionField, DocumentType
from raindeer.domain.models import Decision, Extraction, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DecisionStatus, FactStatus
from raindeer.domain.values import BooleanValue, CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules.inputs import (
    Assumption,
    Earner,
    IncomeComponent,
    IncomeKind,
    InputValue,
    MonthInputs,
)

ADULTS = "household.adults"
CHILDREN = "household.children"
OTHERS_INCOME = "household.others_income_monthly_gross"
MUNICIPALITY = "housing.municipality"
RENT = "housing.rent_monthly"
UTILITIES = "housing.utilities_monthly"
EARNED = "income.earned_monthly_gross"
OTHER = "income.other_monthly"
RECEIVES_YLEISTUKI = "benefits.receives_yleistuki"
EXPENSE_AMOUNT = "expenses.large_recent_amount"
EXPENSE_KIND = "expenses.large_recent_kind"

_REQUIRED = (ADULTS, CHILDREN, MUNICIPALITY, RENT)
_HEALTH_KINDS = frozenset({"health_care", "dental"})
_MUNICIPALITY_CODE = re.compile(r"^\d{3}$")


class CaseFile(DomainModel):
    """What the rules read of one case file: its facts (only confirmed ones count), its
    decisions (statuses as stored) and the latest reviewed payslip's withholding rate."""

    facts: tuple[Fact, ...] = ()
    decisions: tuple[Decision, ...] = ()
    withholding_rate: InputValue[Decimal] | None = None


class MissingFactsError(LookupError):
    """The case file lacks facts the month needs; `keys` names them, sorted."""

    def __init__(self, keys: list[str], month: date) -> None:
        self.keys = tuple(sorted(set(keys)))
        self.month = month
        super().__init__(f"{month:%Y-%m} misses {', '.join(self.keys)}")


def _check_month(month: date) -> None:
    if month.day != 1:
        raise ValueError("month is the first day of a month")


def _last_day(month: date) -> date:
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])


def _overlaps(start: date | None, end: date | None, month: date) -> bool:
    return (start is None or start <= _last_day(month)) and (end is None or end >= month)


def _fact_ref(fact: Fact) -> ObjectRef:
    return ObjectRef(type=ObjectType.FACT, id=fact.id)


def _decision_ref(decision: Decision) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=decision.id)


def valid_fact(case: CaseFile, key: str, month: date) -> Fact | None:
    """The key's confirmed fact valid in the month; of several, the later-starting one."""
    found = [
        f
        for f in case.facts
        if f.key == key
        and f.status is FactStatus.CONFIRMED
        and _overlaps(f.valid_from, f.valid_to, month)
    ]
    if not found:
        return None
    return max(found, key=lambda f: (f.valid_from or date.min, f.created_at, f.id))


def _given[T](fact: Fact, value: T) -> InputValue[T]:
    return InputValue[T](value=value, provenance=fact.source_type, sources=(_fact_ref(fact),))


# The fact registry fixes each key's value type; these narrow it for the type checker.
def _money(fact: Fact) -> Money:
    if not isinstance(fact.value, MoneyValue):
        raise TypeError(f"{fact.key} is not money")
    return fact.value.value


def _integer(fact: Fact) -> int:
    if not isinstance(fact.value, IntegerValue):
        raise TypeError(f"{fact.key} is not an integer")
    return fact.value.value


def _code(fact: Fact) -> str:
    if not isinstance(fact.value, CodeValue):
        raise TypeError(f"{fact.key} is not a code")
    return fact.value.value


def _boolean(fact: Fact) -> bool:
    if not isinstance(fact.value, BooleanValue):
        raise TypeError(f"{fact.key} is not a boolean")
    return fact.value.value


def covering_decision(
    case: CaseFile,
    benefit: BenefitCode,
    month: date,
    status: DecisionStatus = DecisionStatus.ACTIVE,
) -> Decision | None:
    """The decision of `status` about `benefit` whose period overlaps the month; of several,
    the latest-starting one (in force at the month's end)."""
    found = [
        d
        for d in case.decisions
        if d.benefit is benefit
        and d.status is status
        and d.period is not None
        and _overlaps(d.period.start, d.period.end, month)
    ]
    if not found:
        return None
    return max(found, key=_start)


def _start(decision: Decision) -> tuple[date, date, str]:
    assert decision.period is not None
    return (decision.period.start, decision.decision_date or date.min, str(decision.id))


def receives_yleistuki(case: CaseFile, month: date) -> bool:
    """A decision pays yleistuki in the month, or the user says they receive it."""
    paying = covering_decision(case, BenefitCode.YLEISTUKI, month)
    if paying is not None and paying.amount is not None and paying.amount > Money.zero():
        return True
    answer = valid_fact(case, RECEIVES_YLEISTUKI, month)
    return answer is not None and _boolean(answer)


@dataclass(frozen=True, slots=True)
class _Home:
    municipality: InputValue[str]
    adults: InputValue[int]
    children: InputValue[int]
    rent: InputValue[Money]
    utilities: InputValue[Money]

    def inputs(
        self,
        month: date,
        income: tuple[IncomeComponent, ...],
        assumptions: set[Assumption],
        *,
        health_expense: InputValue[Money] | None = None,
        withholding_rate: InputValue[Decimal] | None = None,
    ) -> MonthInputs:
        utilities = self.utilities
        separately = utilities.value > Money.zero()
        found = {Assumption.WATER_AND_HEATING_FROM_UTILITIES, *assumptions}
        if self.children.value > 0:
            found.add(Assumption.CHILD_BENEFIT_AS_RECORDED)
        return MonthInputs(
            month=month,
            municipality=self.municipality,
            adults=self.adults,
            children=self.children,
            rent=self.rent,
            utilities=self.utilities,
            # D16: utilities paid on top of the rent are water; heating is in the rent.
            water_paid_separately=InputValue[bool](
                value=separately, provenance=utilities.provenance, sources=utilities.sources
            ),
            heating_paid_separately=InputValue[bool](
                value=False, provenance=utilities.provenance, sources=utilities.sources
            ),
            income=income,
            health_expense=health_expense,
            withholding_rate=withholding_rate,
            assumptions=frozenset(found),
        )


def _home(
    case: CaseFile, month: date, missing: list[str], *, needs_rent: bool = True
) -> _Home | None:
    """The household, rent, utilities and municipality of the month; None with the missing keys
    added to `missing`. Without `needs_rent`, a missing rent is zero of unknown provenance."""
    required = _REQUIRED if needs_rent else tuple(k for k in _REQUIRED if k != RENT)
    found = {key: valid_fact(case, key, month) for key in required}
    missing.extend(key for key, fact in found.items() if fact is None)
    adults, children, municipality = found[ADULTS], found[CHILDREN], found[MUNICIPALITY]
    rent_fact = valid_fact(case, RENT, month)
    if adults is not None and _integer(adults) < 1:
        missing.append(ADULTS)
    if municipality is not None and _MUNICIPALITY_CODE.match(_code(municipality)) is None:
        missing.append(MUNICIPALITY)
    if adults is None or children is None or municipality is None or missing:
        return None
    rent = (
        InputValue[Money](value=Money.zero(), provenance=ProvenanceKind.UNKNOWN)
        if rent_fact is None
        else _given(rent_fact, _money(rent_fact))
    )
    utilities_fact = valid_fact(case, UTILITIES, month)
    utilities = (
        InputValue[Money](value=Money.zero(), provenance=ProvenanceKind.UNKNOWN)
        if utilities_fact is None
        else _given(utilities_fact, _money(utilities_fact))
    )
    return _Home(
        municipality=_given(municipality, _code(municipality)),
        adults=_given(adults, _integer(adults)),
        children=_given(children, _integer(children)),
        rent=rent,
        utilities=utilities,
    )


def _component(fact: Fact, kind: IncomeKind, earner: Earner) -> IncomeComponent:
    return IncomeComponent(
        kind=kind,
        earner=earner,
        amount=_money(fact),
        provenance=fact.source_type,
        sources=(_fact_ref(fact),),
    )


def income_month_of(case: CaseFile, month: date) -> date | None:
    """The month itself if it has income, else the latest earlier month with income."""
    months = [
        fact_month(f.key, f.valid_from)
        for f in case.facts
        if f.key in (EARNED, OTHER) and f.status is FactStatus.CONFIRMED
    ]
    earlier = [m for m in months if m is not None and m <= month]
    return max(earlier) if earlier else None


def _applicant_income(
    case: CaseFile, month: date, income_month: date, receives: bool
) -> tuple[list[IncomeComponent], set[Assumption]]:
    components: list[IncomeComponent] = []
    assumptions: set[Assumption] = set()
    if income_month != month:
        assumptions.add(Assumption.INCOME_CARRIED_FORWARD)
    earned = valid_fact(case, EARNED, income_month)
    if earned is not None:
        components.append(_component(earned, IncomeKind.WAGES, Earner.APPLICANT))
    other = valid_fact(case, OTHER, income_month)
    if other is not None:
        kind = IncomeKind.YLEISTUKI if receives else IncomeKind.OTHER
        components.append(_component(other, kind, Earner.APPLICANT))
        if receives:
            assumptions.add(Assumption.OTHER_INCOME_IS_YLEISTUKI)
    return components, assumptions


def _dated_in(case: CaseFile, key: str, month: date) -> Fact | None:
    found = [
        f
        for f in case.facts
        if f.key == key
        and f.status is FactStatus.CONFIRMED
        and f.valid_from is not None
        and month <= f.valid_from <= _last_day(month)
    ]
    return max(found, key=lambda f: (f.valid_from, f.created_at, f.id)) if found else None


def _health_expense(case: CaseFile, month: date) -> InputValue[Money] | None:
    """The large recent expense dated in the month, when its kind (of the same date) is health
    care or dental."""
    amount = _dated_in(case, EXPENSE_AMOUNT, month)
    kind = _dated_in(case, EXPENSE_KIND, month)
    if amount is None or kind is None or kind.valid_from != amount.valid_from:
        return None
    if _code(kind) not in _HEALTH_KINDS:
        return None
    return InputValue[Money](
        value=_money(amount),
        provenance=amount.source_type,
        sources=(_fact_ref(amount), _fact_ref(kind)),
    )


def month_inputs(case: CaseFile, month: date) -> MonthInputs:
    """The month's inputs from the case file. Raises MissingFactsError naming every missing
    fact."""
    _check_month(month)
    missing: list[str] = []
    home = _home(case, month, missing)
    income_month = income_month_of(case, month)
    if income_month is None:
        missing.append(EARNED)
    if home is None or income_month is None:
        raise MissingFactsError(missing, month)
    receives = receives_yleistuki(case, month)
    income, assumptions = _applicant_income(case, month, income_month, receives)
    others = valid_fact(case, OTHERS_INCOME, month)
    if others is not None:
        income.append(_component(others, IncomeKind.OTHER, Earner.OTHER_MEMBERS))
    return home.inputs(
        month,
        tuple(income),
        assumptions,
        health_expense=_health_expense(case, month),
        withholding_rate=case.withholding_rate,
    )


def decision_inputs(case: CaseFile, decision: Decision) -> MonthInputs:
    """The first month of the decision's period on its own basis (D13): household, rent and
    municipality from the facts valid then (yleistuki doesn't read the rent, so it may be
    missing); the decision's income basis as the only income (housing allowance: the household's
    income; yleistuki: the applicant's wages; none when the decision states none). Raises
    MissingFactsError."""
    if decision.period is None:
        raise ValueError(f"decision {decision.id} has no period")
    month = decision.period.start.replace(day=1)
    missing: list[str] = []
    needs_rent = decision.benefit is not BenefitCode.YLEISTUKI
    home = _home(case, month, missing, needs_rent=needs_rent)
    if home is None:
        raise MissingFactsError(missing, month)
    income: tuple[IncomeComponent, ...] = ()
    basis = decision.income_basis_monthly
    if basis is not None:
        corrected = DecisionField.INCOME_BASIS_MONTHLY in decision.corrected_fields
        income = (
            IncomeComponent(
                kind=IncomeKind.WAGES
                if decision.benefit is BenefitCode.YLEISTUKI
                else IncomeKind.OTHER,
                earner=Earner.APPLICANT,
                amount=basis,
                provenance=ProvenanceKind.USER if corrected else ProvenanceKind.DOCUMENT,
                sources=(_decision_ref(decision),),
            ),
        )
    return home.inputs(month, income, set())


def withholding_rate(extraction: Extraction) -> InputValue[Decimal] | None:
    """A payslip extraction's withholding rate: its withholding tax lines over its gross (D11).
    None when it can't be read: no gross, an unread withholding amount, or all of it withheld."""
    if extraction.schema_type != DocumentType.PAYSLIP.value:
        raise ValueError(f"extraction {extraction.id} is not a payslip")
    try:
        payslip = PayslipExtraction.model_validate(extraction.payload)
    except ValidationError:
        # `from None`: pydantic's message quotes the decrypted values (AGENTS.md rule 6).
        raise ValueError(f"extraction {extraction.id} doesn't fit the payslip model") from None
    gross = payslip.gross
    if gross is None or gross.cents <= 0:
        return None
    withheld = [d.amount for d in payslip.deductions if d.kind is DeductionKind.WITHHOLDING_TAX]
    if any(amount is None or amount.cents < 0 for amount in withheld):
        return None
    total = sum(amount.cents for amount in withheld if amount is not None)
    rate = Decimal(total) / Decimal(gross.cents)
    if rate >= 1:
        return None
    return InputValue[Decimal](
        value=rate,
        provenance=ProvenanceKind.DOCUMENT,
        sources=(ObjectRef(type=ObjectType.EXTRACTION, id=extraction.id),),
    )


def previous_month(month: date) -> date:
    """The first day of the month before."""
    _check_month(month)
    return date(month.year - 1, 12, 1) if month.month == 1 else month.replace(month=month.month - 1)
