"""Proposed decisions from a Kela decision's extraction (ADR-0016, amendment 2026-10-09).

Pure: no I/O, no models. One proposed decision per period row, each with the shared fields.
A field that failed validation is already null in the extraction, so it stays empty on the
decision. Appeal instructions and the period are all-or-nothing: empty when any part is
missing (owner, 2026-10-09, task 3.12); the extraction keeps what was read.
"""

from dataclasses import dataclass
from datetime import date

from raindeer.domain.extraction.common import ExtractedPeriod
from raindeer.domain.extraction.kela_decision import KelaDecisionAppeal, KelaDecisionExtraction
from raindeer.domain.kinds import Authority, BenefitCode, DeliveryMethod
from raindeer.domain.models import AppealInstructions
from raindeer.domain.values import DatePeriod, Money


@dataclass(frozen=True, slots=True)
class ProposedDecision:
    authority: Authority | None
    benefit: BenefitCode | None
    decision_date: date | None
    sent_date: date | None
    delivery_method: DeliveryMethod | None
    legal_basis: tuple[str, ...]
    appeal: AppealInstructions | None
    period: DatePeriod | None
    amount: Money | None
    income_basis_monthly: Money | None


def proposed_decisions(extraction: KelaDecisionExtraction) -> list[ProposedDecision]:
    """One decision per period row, in the extraction's order."""
    appeal = _appeal(extraction.appeal)
    return [
        ProposedDecision(
            authority=extraction.authority,
            benefit=extraction.benefit,
            decision_date=extraction.decision_date,
            sent_date=extraction.sent_date,
            delivery_method=extraction.delivery_method,
            legal_basis=extraction.legal_basis,
            appeal=appeal,
            period=_period(row.period),
            amount=row.amount,
            income_basis_monthly=row.income_basis_monthly,
        )
        for row in extraction.periods
    ]


def _appeal(appeal: KelaDecisionAppeal) -> AppealInstructions | None:
    if appeal.type is None or appeal.recipient is None or appeal.period_days is None:
        return None
    if appeal.period_days < 1:
        return None
    return AppealInstructions(
        type=appeal.type, recipient=appeal.recipient, period_days=appeal.period_days
    )


def _period(period: ExtractedPeriod | None) -> DatePeriod | None:
    """The row's period; None without a start, or with an end before it (validation marks that
    field, but an unchecked payload must not fail here)."""
    if period is None or period.start is None:
        return None
    if period.end is not None and period.end < period.start:
        return None
    return DatePeriod(start=period.start, end=period.end)
