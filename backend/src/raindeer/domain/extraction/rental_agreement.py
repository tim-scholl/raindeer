"""Rental agreement: term, rent and the charges and deposit agreed with it."""

from datetime import date

from raindeer.domain.base import DomainModel
from raindeer.domain.values import Money


class RentalAgreementExtraction(DomainModel):
    signed_date: date | None
    start_date: date | None
    # None for an agreement until further notice.
    end_date: date | None
    rent_monthly: Money | None
    utilities_monthly: Money | None
    deposit: Money | None
    municipality: str | None
