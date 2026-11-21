"""The sourced deadline rules table (ADR-0018): when a decision counts as served, how long
the appeal window is, and how long an authority has to answer a submitted draft (task 4.11).

Python data, not YAML, so the engine stays pure and every change shows in a reviewed diff. Each
rule has an id, its parameters and the statute sections it follows (`sources.py`, read on Finlex
2026-10-16 and EUR-Lex 2026-10-17). A deadline stores its rule id with `TABLE_VERSION`; a later
version doesn't change stored deadlines. The table is listed under "Needs owner review" in
`STATUS.md` until signed off; a lawyer's review comes before staging.

One rule isn't from a statute: the study aid's return date, as Kela's page states it
(`FIXED_DATE_RULES`, ADR-0034, 5).

Kela's own instructions agree: an appeal within 37 days of posting a decision or sending it
electronically (kela.fi/paatoksesta-valittaminen; kela.fi/paatoksesta-valittaminen-toimeentulotuki,
updated 26.8.2026), i.e. served on the 7th day plus 30 days.
"""

from datetime import date
from typing import Annotated

from pydantic import Field

from raindeer.domain.base import DomainModel
from raindeer.domain.drafts import DraftType
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeadlineKind, DeliveryMethod
from raindeer.engines.deadlines import sources
from raindeer.engines.deadlines.sources import LegalSource

# 2026-11-21: the study aid's return date (`FIXED_DATE_RULES`, ADR-0034, 5).
TABLE_VERSION = "2026-11-21"

# The rule id of a window taken from the letter because the table has no row for the decision.
LETTER_PERIOD_RULE_ID = "appeal.letter_period"


class DeliveryRule(DomainModel):
    """The deemed day of service for decisions delivered by `method`: `authority`'s own rule, or
    the general one (`authority` None) for any authority without one."""

    id: str
    authority: Authority | None
    method: DeliveryMethod
    # Days after sending; 0 is the day itself. Not rolled forward (only a period's last day is).
    days_after_sending: Annotated[int, Field(ge=0)]
    sources: Annotated[tuple[LegalSource, ...], Field(min_length=1)]


class AppealWindow(DomainModel):
    """The period for an appeal of `appeal_type` against `authority`'s decision on `benefit`,
    counted from the day of service."""

    id: str
    authority: Authority
    benefit: BenefitCode
    appeal_type: AppealType
    days: Annotated[int, Field(ge=1)]
    sources: Annotated[tuple[LegalSource, ...], Field(min_length=1)]


class ReplyRule(DomainModel):
    """The period an authority has to answer a draft of `draft_type`, in months from the day it
    was received (`replies.py` counts from the day the user sent it)."""

    id: str
    draft_type: DraftType
    months: Annotated[int, Field(ge=1)]
    sources: Annotated[tuple[LegalSource, ...], Field(min_length=1)]


class FixedDateRule(DomainModel):
    """A deadline the authority gives as a calendar date in a later year than the one it is
    about (`years_after`). Not rolled to a business day: the date is the authority's own."""

    id: str
    kind: DeadlineKind
    month: Annotated[int, Field(ge=1, le=12)]
    day: Annotated[int, Field(ge=1, le=31)]
    years_after: Annotated[int, Field(ge=0)]
    sources: Annotated[tuple[LegalSource, ...], Field(min_length=1)]


DELIVERY_RULES: tuple[DeliveryRule, ...] = (
    DeliveryRule(
        id="delivery.post",
        authority=None,
        method=DeliveryMethod.POST,
        days_after_sending=7,
        sources=(sources.ORDINARY_SERVICE,),
    ),
    DeliveryRule(
        id="delivery.electronic",
        authority=None,
        method=DeliveryMethod.ELECTRONIC,
        days_after_sending=3,
        sources=(sources.ELECTRONIC_SERVICE,),
    ),
    DeliveryRule(
        id="delivery.in_person",
        authority=None,
        method=DeliveryMethod.IN_PERSON,
        days_after_sending=0,
        sources=(sources.HANDED_OVER,),
    ),
    # Kela's act sets the 7th day for a benefit decision by post and, departing from 13/2003
    # § 19, electronically too. A decision handed over follows the general rule.
    DeliveryRule(
        id="delivery.kela.post",
        authority=Authority.KELA,
        method=DeliveryMethod.POST,
        days_after_sending=7,
        sources=(sources.KELA_POSTED_DECISION,),
    ),
    DeliveryRule(
        id="delivery.kela.electronic",
        authority=Authority.KELA,
        method=DeliveryMethod.ELECTRONIC,
        days_after_sending=7,
        sources=(sources.KELA_ELECTRONIC_DECISION,),
    ),
)

# A row per appeal the act gives. Housing allowance and yleistuki decisions are appealed
# (valitus) to the social security appeals board, through Kela; toimeentulotuki decisions get a
# reconsideration (oikaisuvaatimus). A letter naming another appeal type gets no row (owner,
# 2026-10-16, task 4.3).
APPEAL_WINDOWS: tuple[AppealWindow, ...] = (
    AppealWindow(
        id="appeal.kela.housing_allowance.appeal",
        authority=Authority.KELA,
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        appeal_type=AppealType.APPEAL,
        days=30,
        sources=(sources.HOUSING_ALLOWANCE_APPEAL, sources.HOUSING_ALLOWANCE_APPEAL_PERIOD),
    ),
    AppealWindow(
        id="appeal.kela.yleistuki.appeal",
        authority=Authority.KELA,
        benefit=BenefitCode.YLEISTUKI,
        appeal_type=AppealType.APPEAL,
        days=30,
        sources=(sources.YLEISTUKI_APPEAL, sources.YLEISTUKI_APPEAL_PERIOD),
    ),
    AppealWindow(
        id="appeal.kela.toimeentulotuki.reconsideration",
        authority=Authority.KELA,
        benefit=BenefitCode.TOIMEENTULOTUKI,
        appeal_type=AppealType.RECONSIDERATION,
        days=30,
        sources=(sources.TOIMEENTULOTUKI_RECONSIDERATION, sources.RECONSIDERATION_PERIOD),
    ),
)

# A data request (GDPR art. 15) is answered within a month of receipt, counted and rolled as
# 1182/71 art. 3 sets out. The extension by two months (art. 12(3)) is the controller's to give,
# so the table keeps the first month. Other draft types have no period the table knows.
REPLY_RULES: tuple[ReplyRule, ...] = (
    ReplyRule(
        id="reply.data_request",
        draft_type=DraftType.DATA_REQUEST,
        months=1,
        sources=(
            sources.GDPR_REPLY_PERIOD,
            sources.EU_MONTH_PERIOD,
            sources.EU_LAST_DAY,
            sources.EU_PUBLIC_HOLIDAYS,
        ),
    ),
)

# Study aid of a year is returned by 30 April of the next (Kela, read 2026-11-21): the student's
# own step to avoid a recovery, so a kind `other` deadline.
STUDY_AID_RETURN = FixedDateRule(
    id="study_aid.voluntary_return",
    kind=DeadlineKind.OTHER,
    month=4,
    day=30,
    years_after=1,
    sources=(sources.KELA_STUDY_AID_RETURN,),
)
FIXED_DATE_RULES: tuple[FixedDateRule, ...] = (STUDY_AID_RETURN,)

_DELIVERY = {(rule.authority, rule.method): rule for rule in DELIVERY_RULES}
_WINDOWS = {(w.authority, w.benefit, w.appeal_type): w for w in APPEAL_WINDOWS}
_REPLIES = {rule.draft_type: rule for rule in REPLY_RULES}


def delivery_rule(authority: Authority | None, method: DeliveryMethod) -> DeliveryRule:
    """`authority`'s rule for `method`, or the general one."""
    return _DELIVERY.get((authority, method)) or _DELIVERY[(None, method)]


def earliest_delivery_rule(authority: Authority | None) -> DeliveryRule:
    """The rule with the earliest service day among `authority`'s methods: the conservative
    choice when the method isn't known (ADR-0018 step 2). Ties go to the first method listed."""
    return min(
        (delivery_rule(authority, method) for method in DeliveryMethod),
        key=lambda rule: rule.days_after_sending,
    )


def appeal_window(
    authority: Authority | None, benefit: BenefitCode | None, appeal_type: AppealType
) -> AppealWindow | None:
    """The table's window for the decision, or None when the table has no row for it."""
    if authority is None or benefit is None:
        return None
    return _WINDOWS.get((authority, benefit, appeal_type))


def reply_rule(draft_type: DraftType) -> ReplyRule | None:
    """The table's reply period for `draft_type`, or None when it has none."""
    return _REPLIES.get(draft_type)


def fixed_due_date(rule: FixedDateRule, year: int) -> date:
    """The rule's date for what happened in `year`: 30 April of `year + 1` for the study aid.
    Raises ValueError for a date the calendar doesn't have."""
    return date(year + rule.years_after, rule.month, rule.day)
