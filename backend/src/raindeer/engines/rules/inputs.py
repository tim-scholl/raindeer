"""What the rules compute from: one month of a household (ADR-0028, "Inputs from the case file").

`MonthInputs` holds the values of one calendar month, each with its provenance and the case-file
objects behind it (facts, decisions, extractions), so a trace can show where every number comes
from. Mapping the case file to it is `case_inputs`' job (task 6.6); the assumptions that mapping
makes travel with the inputs. Amounts are gross unless named otherwise.
"""

import re
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import Money

_MUNICIPALITY_CODE = re.compile(r"^\d{3}$")


class Assumption(StrEnum):
    """A documented assumption (owner, 2026-11-10; D9, D10, D11, D15, D16, D17), listed in every
    trace it applies to. Each code is an i18n key; each is a candidate fact key later."""

    # D10: no electricity deduction from the rent.
    ELECTRICITY_PAID_SEPARATELY = "electricity_paid_separately"
    # D16: `housing.utilities_monthly` > 0 means water is paid separately and heating is in the
    # rent.
    WATER_AND_HEATING_FROM_UTILITIES = "water_and_heating_from_utilities"
    # D16: no assets above the limits, no disabled household member, no subtenant.
    NO_ASSETS = "no_assets"
    NO_DISABLED_MEMBER = "no_disabled_member"
    NO_SUBTENANT = "no_subtenant"
    # D16: children's ages are unknown; toimeentulotuki counts them as under 10.
    CHILDREN_UNDER_10 = "children_under_10"
    # D17: `income.other_monthly` of a person receiving yleistuki is the yleistuki payment.
    OTHER_INCOME_IS_YLEISTUKI = "other_income_is_yleistuki"
    # D17 (amended 2026-11-10): yleistuki's means test counts the applicant's other income as
    # recorded; 48/2026 § 16 2 mom's exclusions (child benefit and the like) aren't applied, nor
    # § 17 3 mom (the cap under 1290/2002 4 luku 7 § 1 mom) or § 17 4 mom (no means test during
    # employment-promoting services).
    MEANS_TEST_INCOME_AS_RECORDED = "means_test_income_as_recorded"
    # 48/2026 § 18 (partial yleistuki for a person living in the parents' household) isn't
    # modelled.
    NOT_LIVING_WITH_PARENTS = "not_living_with_parents"
    # Toimeentulotuki counts rent and utilities as recorded, not household electricity or home
    # insurance (1412/1997 § 7 a 1 mom 4 and 5 kohta).
    ELECTRICITY_AND_INSURANCE_NOT_COUNTED = "electricity_and_insurance_not_counted"
    # Toimeentulotuki: every adult at 86 % and every member's income counted, as one family
    # (1412/1997 § 9 1 mom 2 kohta applied to every adult, 3 kohta and 2 mom's first sentence not
    # applied; § 11 1 mom).
    HOUSEHOLD_IS_ONE_FAMILY = "household_is_one_family"
    # Toimeentulotuki counts child benefit as income (1412/1997 § 11; § 11 2 mom doesn't exclude
    # it), but the case file has no key for it: it counts only as far as the recorded other
    # income holds it, so toimeentulotuki for a family may be overstated (task 6.6).
    CHILD_BENEFIT_AS_RECORDED = "child_benefit_as_recorded"
    # D17: no income recorded for the month; the latest month with income is carried forward.
    INCOME_CARRIED_FORWARD = "income_carried_forward"
    # D11: net income from the latest reviewed payslip's withholding rate, or gross as net.
    NET_FROM_PAYSLIP_RATE = "net_from_payslip_rate"
    GROSS_AS_NET = "gross_as_net"
    # D9: rent above the municipality's toimeentulotuki norm is counted in full.
    RENT_ABOVE_NORM = "rent_above_norm"
    # D15: a month after a parameter's period uses its last known value.
    PARAMETERS_ASSUMED_UNCHANGED = "parameters_assumed_unchanged"
    # A scenario's full-time work for a person receiving yleistuki (task 6.10): whether
    # full-time work ends yleistuki isn't modelled; the earnings adjustment is applied.
    FULL_TIME_WORK_ADJUSTED = "full_time_work_adjusted"


class InputValue[T](DomainModel):
    """One input with its provenance and the case-file objects it comes from."""

    value: T
    provenance: ProvenanceKind
    sources: tuple[ObjectRef, ...] = ()


class IncomeKind(StrEnum):
    """`wages`: `income.earned_monthly_gross`; `yleistuki`: the yleistuki payment (D17);
    `other`: other gross income."""

    WAGES = "wages"
    YLEISTUKI = "yleistuki"
    OTHER = "other"


class Earner(StrEnum):
    """Whose income: the user's, or the other household members' together."""

    APPLICANT = "applicant"
    OTHER_MEMBERS = "other_members"


class IncomeComponent(DomainModel):
    """One gross monthly income item."""

    kind: IncomeKind
    earner: Earner
    amount: Money
    provenance: ProvenanceKind
    sources: tuple[ObjectRef, ...] = ()

    @property
    def name(self) -> str:
        """The trace's input name: `income.applicant.wages`."""
        return f"income.{self.earner}.{self.kind}"

    @model_validator(mode="after")
    def _not_negative(self) -> Self:
        if self.amount.cents < 0:
            raise ValueError(f"{self.name} is negative")
        return self


class MonthInputs(DomainModel):
    """One calendar month of a household, as the rules read it.

    `rent` is the monthly rent and `utilities` the charges paid on top of it (their actual
    amount, for toimeentulotuki); whether water and heating are paid separately decides housing
    allowance's flat amounts. `health_expense` is the month's health care or dental expense and
    `withholding_rate` the latest reviewed payslip's withholding tax / gross (a ratio), both for
    toimeentulotuki.
    """

    month: date
    # Statistics Finland's three-digit municipality number.
    municipality: InputValue[str]
    adults: InputValue[int]
    children: InputValue[int]
    rent: InputValue[Money]
    utilities: InputValue[Money]
    water_paid_separately: InputValue[bool]
    heating_paid_separately: InputValue[bool]
    income: tuple[IncomeComponent, ...] = ()
    health_expense: InputValue[Money] | None = None
    withholding_rate: InputValue[Decimal] | None = None
    # The assumptions the mapping from the case file made.
    assumptions: frozenset[Assumption] = frozenset()

    @property
    def persons(self) -> int:
        return self.adults.value + self.children.value

    @model_validator(mode="after")
    def _possible(self) -> Self:
        if self.month.day != 1:
            raise ValueError("month is the first day of a month")
        if _MUNICIPALITY_CODE.match(self.municipality.value) is None:
            raise ValueError("municipality is a three-digit code")
        # The user is an adult of the household (938/2014 § 16 2 mom counts at least one).
        if self.adults.value < 1:
            raise ValueError("a household has at least one adult")
        if self.children.value < 0:
            raise ValueError("children can't be negative")
        amounts = [self.rent, self.utilities, self.health_expense]
        if any(a is not None and a.value.cents < 0 for a in amounts):
            raise ValueError("rent, utilities and expenses can't be negative")
        rate = self.withholding_rate
        if rate is not None and not 0 <= rate.value < 1:
            raise ValueError("the withholding rate is a ratio from 0 up to 1")
        return self
