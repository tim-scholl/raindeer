"""Incomes Register extract: the income payments reported for a period, one entry each."""

from datetime import date
from enum import StrEnum

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.values import Money


class IncomeType(StrEnum):
    WAGES = "wages"
    BENEFIT = "benefit"
    OTHER = "other"


class IncomesRegisterEntry(DomainModel):
    payer: str | None
    income_type: IncomeType | None
    payment_date: date | None
    earning_period: ExtractedPeriod | None
    gross: Money | None


class IncomesRegisterExtraction(DomainModel):
    reporting_period: ExtractedPeriod | None
    entries: tuple[IncomesRegisterEntry, ...]
