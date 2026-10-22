"""Decisions for the deadline engine tests, with only the fields the engine reads set. TEST
values."""

from datetime import UTC, date, datetime

from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeliveryMethod
from raindeer.domain.models import REQUIRED_IN_FORCE, AppealInstructions, Decision
from raindeer.domain.statuses import DecisionStatus

USER = new_id()
EVENT = new_id()
AT = datetime(2026, 10, 16, 12, 0, tzinfo=UTC)
RECIPIENT = "Kela, PL 10, 00056 KELA"


def appeal(
    type_: AppealType = AppealType.RECONSIDERATION, period_days: int = 30
) -> AppealInstructions:
    return AppealInstructions(type=type_, recipient=RECIPIENT, period_days=period_days)


def decision(
    *,
    authority: Authority | None = Authority.KELA,
    benefit: BenefitCode | None = BenefitCode.TOIMEENTULOTUKI,
    decision_date: date | None,
    sent_date: date | None = None,
    delivery_method: DeliveryMethod | None = None,
    appeal: AppealInstructions | None,
) -> Decision:
    """A decision in force, or a proposed one when it lacks a field a decision in force needs
    (the engine reads either)."""
    fields = {"authority": authority, "benefit": benefit, "decision_date": decision_date}
    in_force = all(fields[name] is not None for name in REQUIRED_IN_FORCE)
    return Decision(
        id=new_id(),
        user_id=USER,
        origin_event_id=EVENT,
        created_at=AT,
        updated_at=AT,
        document_id=new_id(),
        authority=authority,
        benefit=benefit,
        decision_date=decision_date,
        sent_date=sent_date,
        delivery_method=delivery_method,
        appeal=appeal,
        status=DecisionStatus.ACTIVE if in_force else DecisionStatus.PROPOSED,
    )
