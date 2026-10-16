"""Kela decision: the fields of `Decision`, with one row per period the decision covers.

A revised decision often lists several periods with their own amounts; each row becomes one
proposed decision with the shared fields (owner, 2026-10-09, task 3.2).
"""

from datetime import date

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeliveryMethod
from raindeer.domain.values import Money


class KelaDecisionAppeal(DomainModel):
    type: AppealType | None
    recipient: str | None
    period_days: int | None


class KelaDecisionPeriod(DomainModel):
    period: ExtractedPeriod | None
    amount: Money | None
    income_basis_monthly: Money | None


class KelaDecisionExtraction(DomainModel):
    authority: Authority | None
    benefit: BenefitCode | None
    decision_date: date | None
    sent_date: date | None
    delivery_method: DeliveryMethod | None
    legal_basis: tuple[str, ...]
    appeal: KelaDecisionAppeal
    periods: tuple[KelaDecisionPeriod, ...]
