"""Payslip: one pay period's gross pay, deductions and net pay."""

from datetime import date
from enum import StrEnum

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.values import Money


class DeductionKind(StrEnum):
    WITHHOLDING_TAX = "withholding_tax"
    PENSION = "pension"
    UNEMPLOYMENT_INSURANCE = "unemployment_insurance"
    HEALTH_INSURANCE = "health_insurance"
    OTHER = "other"


class PayslipDeduction(DomainModel):
    kind: DeductionKind | None
    amount: Money | None


class PayslipExtraction(DomainModel):
    employer: str | None
    pay_period: ExtractedPeriod | None
    payment_date: date | None
    gross: Money | None
    deductions: tuple[PayslipDeduction, ...]
    net: Money | None
