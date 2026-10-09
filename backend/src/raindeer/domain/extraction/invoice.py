"""Invoice: what is owed to whom, by when, and what kind of expense it is."""

from datetime import date
from enum import StrEnum

from raindeer.domain.base import DomainModel
from raindeer.domain.values import Money


class InvoiceCategory(StrEnum):
    """The codes of the `expenses.large_recent_kind` fact key."""

    HEALTH_CARE = "health_care"
    DENTAL = "dental"
    HOUSING = "housing"
    OTHER = "other"


class InvoiceExtraction(DomainModel):
    issuer: str | None
    invoice_date: date | None
    due_date: date | None
    amount_due: Money | None
    category: InvoiceCategory | None
