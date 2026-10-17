"""GET /v1/decisions/{id}: one decision as read from its document, its letter's deadlines and
the verified citations about it.

Only verified citations are shown: every claim shown to users must pass the verifier
(AGENTS.md rule 7). Decisions arrive with intake in phase 3.
"""

from datetime import date
from uuid import UUID

from raindeer.db.repositories import CitationRepository, DecisionRepository
from raindeer.domain.kinds import Authority, BenefitCode, DecisionField, DeliveryMethod
from raindeer.domain.models import AppealInstructions
from raindeer.domain.refs import ObjectType
from raindeer.domain.statuses import CitationStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.queries._items import (
    DeadlineEntry,
    deadline_entries,
    decision_date,
    decision_provenance,
    entry_order,
    shown_deadlines,
)
from raindeer.queries._view import Sourced, ViewContext, ViewModel, ViewNotFoundError


class CitationItem(ViewModel):
    id: UUID
    section_version_id: UUID
    claim: str


class DecisionDetail(ViewModel):
    id: UUID
    document_id: UUID
    # Empty only on a proposed decision whose value the review asks for (ADR-0016).
    authority: Authority | None
    benefit: BenefitCode | None
    decision_date: Sourced[date] | None
    sent_date: Sourced[date] | None
    delivery_method: DeliveryMethod | None
    period: Sourced[DatePeriod] | None
    amount: Sourced[Money] | None
    legal_basis: list[str]
    appeal: AppealInstructions | None
    income_basis_monthly: Sourced[Money] | None
    # Fields the user corrected in the review; their values are the user's, not the document's.
    corrected_fields: list[DecisionField]
    status: DecisionStatus
    deadlines: list[DeadlineEntry]
    citations: list[CitationItem]


async def load_decision(ctx: ViewContext, decision_id: UUID) -> DecisionDetail:
    decision = await ctx.repo(DecisionRepository).get(decision_id)
    # A dismissed decision is gone from every view (task 3.12); provenance still traces it.
    if decision is None or decision.status is DecisionStatus.DISMISSED:
        raise ViewNotFoundError(f"no decision {decision_id} for this user")
    # The rows of one letter share its deadline, sourced from one of them (task 4.5).
    rows = {
        row.id
        for row in await ctx.repo(DecisionRepository).list()
        if row.document_id == decision.document_id
    }
    deadlines = await deadline_entries(
        ctx, [d for d in await shown_deadlines(ctx) if d.source_decision_id in rows]
    )
    citations = [
        CitationItem(id=c.id, section_version_id=c.section_version_id, claim=c.claim)
        for c in await ctx.repo(CitationRepository).list(status=CitationStatus.VERIFIED)
        if c.owner.type is ObjectType.DECISION and c.owner.id == decision_id
    ]
    sent_date = period = amount = income_basis = None
    if decision.sent_date is not None:
        sent_date = Sourced[date](
            value=decision.sent_date,
            provenance=decision_provenance(decision, DecisionField.SENT_DATE),
        )
    if decision.period is not None:
        period = Sourced[DatePeriod](
            value=decision.period, provenance=decision_provenance(decision, DecisionField.PERIOD)
        )
    if decision.amount is not None:
        amount = Sourced[Money](
            value=decision.amount, provenance=decision_provenance(decision, DecisionField.AMOUNT)
        )
    if decision.income_basis_monthly is not None:
        income_basis = Sourced[Money](
            value=decision.income_basis_monthly,
            provenance=decision_provenance(decision, DecisionField.INCOME_BASIS_MONTHLY),
        )
    return DecisionDetail(
        id=decision.id,
        document_id=decision.document_id,
        authority=decision.authority,
        benefit=decision.benefit,
        decision_date=decision_date(decision),
        sent_date=sent_date,
        delivery_method=decision.delivery_method,
        period=period,
        amount=amount,
        legal_basis=list(decision.legal_basis),
        appeal=decision.appeal,
        income_basis_monthly=income_basis,
        corrected_fields=list(decision.corrected_fields),
        status=decision.status,
        deadlines=sorted(deadlines, key=entry_order),
        citations=citations,
    )
