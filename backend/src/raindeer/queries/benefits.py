"""GET /v1/benefits: every benefit the rules engine has assessed, grouped by status.

Amounts and periods are `calculated` by the rules engine, or `estimated` for a benefit the user
may be eligible for (task 1.9 rule, owner review in STATUS.md).
"""

from datetime import date
from uuid import UUID

from pydantic import AwareDatetime

from raindeer.db.repositories import BenefitRepository, DecisionRepository
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.models import Benefit, Decision
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import BenefitStatus, DecisionStatus
from raindeer.domain.values import DatePeriod, Money
from raindeer.queries._items import DecisionSummary, decision_summary
from raindeer.queries._view import Sourced, ViewContext, ViewModel

# Status groups in the order the Benefits view shows them.
_STATUS_ORDER = {status: index for index, status in enumerate(BenefitStatus)}
_CODE_ORDER = {code: index for index, code in enumerate(BenefitCode)}


class BenefitSummary(ViewModel):
    id: UUID
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Sourced[Money] | None


class BenefitItem(ViewModel):
    id: UUID
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Sourced[Money] | None
    period: Sourced[DatePeriod] | None
    # Facts and decisions the rules engine used.
    basis: list[ObjectRef]
    rules_version: str
    # The newest active decision about this benefit, if the file holds one.
    latest_decision: DecisionSummary | None
    updated_at: AwareDatetime


class BenefitsView(ViewModel):
    benefits: list[BenefitItem]


def _provenance(benefit: Benefit) -> ProvenanceKind:
    if benefit.status is BenefitStatus.MAYBE_ELIGIBLE:
        return ProvenanceKind.ESTIMATED
    return ProvenanceKind.CALCULATED


def amount_monthly(benefit: Benefit) -> Sourced[Money] | None:
    if benefit.amount_monthly is None:
        return None
    return Sourced[Money](value=benefit.amount_monthly, provenance=_provenance(benefit))


async def sorted_benefits(ctx: ViewContext) -> list[Benefit]:
    benefits = await ctx.repo(BenefitRepository).list()
    return sorted(
        benefits, key=lambda b: (_STATUS_ORDER[b.status], _CODE_ORDER[b.benefit_code], b.id)
    )


def _latest_decisions(decisions: list[Decision]) -> dict[BenefitCode, Decision]:
    latest: dict[BenefitCode, Decision] = {}
    active = [d for d in decisions if d.status is DecisionStatus.ACTIVE]
    for decision in sorted(active, key=lambda d: (d.decision_date or date.min, d.id)):
        # An active decision always has its benefit and date (domain/models.py).
        if decision.benefit is not None:
            latest[decision.benefit] = decision
    return latest


def _benefit_item(benefit: Benefit, decision: Decision | None) -> BenefitItem:
    period = None
    if benefit.period is not None:
        period = Sourced[DatePeriod](value=benefit.period, provenance=_provenance(benefit))
    return BenefitItem(
        id=benefit.id,
        benefit_code=benefit.benefit_code,
        status=benefit.status,
        amount_monthly=amount_monthly(benefit),
        period=period,
        basis=list(benefit.basis),
        rules_version=benefit.rules_version,
        latest_decision=None if decision is None else decision_summary(decision),
        updated_at=benefit.updated_at,
    )


async def load_benefits(ctx: ViewContext) -> BenefitsView:
    latest = _latest_decisions(await ctx.repo(DecisionRepository).list())
    benefits = await sorted_benefits(ctx)
    return BenefitsView(benefits=[_benefit_item(b, latest.get(b.benefit_code)) for b in benefits])
