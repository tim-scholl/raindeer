"""recompute_benefits: benefit status, amounts and the rules' findings (system only, ADR-0028).

Runs the pure assessment (`engines.rules.assess`) for the current month by the clock over the
confirmed facts, the decisions, the latest reviewed payslip's withholding rate and every
reviewed parameter period (D14, D15), then in one transaction:
- one `Benefit` row per benefit code, with its status, amount, period, basis, rules version and
  the stored assessment as its encrypted trace (`_benefits.write_benefits`);
- a `calculation_differs` finding (info, D20) per decision row whose first month doesn't follow
  from its own basis (D13; decision log 6.6), and a `possible_entitlement` finding (info) per
  benefit the user may be eligible for, with the cross-check's rules (ADR-0016 amendment
  2026-10-13): no second one while one is open, none again once the user answered it, and an
  open one the system dismisses when it no longer holds;
- for a student, an `income_limit_at_risk` finding (attention) per year whose projected income
  is above the study grant's limit and tolerance, with the proposed return deadline it points to
  (`_settle_income_limit`; ADR-0034, 4 and 5; phase 12 D12).

Two findings are the same when they rest on the same objects, as in `record_crosscheck`: a
decision's finding by the objects of the calculation and the month, a possible entitlement by
the objects of the estimate and the benefit. The amounts aren't part of it: when a parameter
changes but the objects don't, the open finding's payload is updated in place, and one the user
answered isn't raised again. A correction makes a new fact, so it gives a new key; a key withdrawn
by the system stays answered.

The study aid's finding is one per calendar year (the year is its key), so its payload is brought
up to date in place and keeps its deadline; the year is looked at this year and, until its return
date (30 April), last year. This year's needs a student (the confirmed main situation); last
year's needs only the aid months recorded in it, so a student who graduates in January still gets
the finding and its deadline. Withdrawn when the excess falls to the tolerance, when the year is
no longer looked at or this year's student stops being one: a deadline still proposed is
dismissed with it, a tracked one stays. Only a year the user answered (track or dismiss) isn't
raised again: a year the system withdrew itself is raised afresh, with a new deadline, when the
projected excess is above the tolerance again (D12), told apart by the actor of the events
that touched the finding.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from datetime import date

import structlog

from raindeer.commands._benefits import (
    is_student,
    load_case_file,
    study_aid_result,
    study_aid_years,
    write_benefits,
)
from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._deadlines import (
    DISMISS_DEADLINE,
    deadline_ref,
    propose_study_aid_return,
    settle,
)
from raindeer.commands._findings import finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import DeadlineRepository, FindingRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.db.repositories.users import EventRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import ServedParameter
from raindeer.domain.findings import (
    CalculationDiffersPayload,
    FindingKind,
    IncomeLimitAtRiskPayload,
    PossibleEntitlementPayload,
    Severity,
    StudyAidGiveUpAction,
    StudyAidGiveUpMonth,
)
from raindeer.domain.ids import new_id
from raindeer.domain.lifecycles import DEADLINE_LIFECYCLE
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import BenefitStatus, DeadlineStatus, FindingStatus
from raindeer.engines.deadlines.rules import STUDY_AID_RETURN, fixed_due_date
from raindeer.engines.rules import study_aid
from raindeer.engines.rules.assess import Assessment, Reproduction, assess, trace_sources
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.params import REFERENCE_TABLES

logger = structlog.get_logger(__name__)

type _Payload = CalculationDiffersPayload | PossibleEntitlementPayload


class RecomputeBenefits(CommandInput):
    """No input: the command reads the whole case file."""


@dataclass(frozen=True, slots=True)
class _Raised:
    payload: _Payload
    related: tuple[ObjectRef, ...]


@command("recompute_benefits", input=RecomputeBenefits, actors={ActorKind.SYSTEM})
async def recompute_benefits(ctx: CommandContext, input: RecomputeBenefits) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    case = await load_case_file(ctx)
    parameters = await CorpusRepository(ctx.session).reviewed_parameter_periods()
    assessment = assess(case, ctx.today.replace(day=1), parameters, REFERENCE_TABLES)

    refs = await write_benefits(ctx, assessment)
    refs += await _settle(ctx, FindingKind.CALCULATION_DIFFERS, _differences(assessment))
    refs += await _settle(ctx, FindingKind.POSSIBLE_ENTITLEMENT, _entitlements(assessment))
    refs += await _settle_income_limit(ctx, case, parameters)
    return refs


def _differences(assessment: Assessment) -> list[_Raised]:
    raised: list[_Raised] = []
    for reproduction in assessment.differing():
        # Only a calculated amount differs (`Reproduction`'s validator); skip a row without one
        # rather than raise a finding with nothing to compare.
        if reproduction.calculated_amount is None:
            logger.error(
                "reproduction_differs_without_amount", decision_id=str(reproduction.decision.id)
            )
            continue
        payload = CalculationDiffersPayload(
            decision=reproduction.decision,
            benefit_code=reproduction.benefit,
            decision_amount=reproduction.decision_amount,
            calculated_amount=reproduction.calculated_amount,
            per_day=reproduction.per_day,
            month=reproduction.month,
            rules_version=assessment.rules_version,
        )
        raised.append(_Raised(payload, _calculated_from(reproduction)))
    return raised


def _calculated_from(reproduction: Reproduction) -> tuple[ObjectRef, ...]:
    """The decision first, then the facts its first month was calculated from."""
    facts = [r for r in trace_sources(reproduction.trace) if r.type is ObjectType.FACT]
    return tuple(dict.fromkeys([reproduction.decision, *facts]))


def _entitlements(assessment: Assessment) -> list[_Raised]:
    raised: list[_Raised] = []
    for item in assessment.benefits:
        if item.status is not BenefitStatus.MAYBE_ELIGIBLE:
            continue
        payload = PossibleEntitlementPayload(
            benefit_code=item.benefit,
            estimated_monthly=item.amount,
            rules_version=assessment.rules_version,
        )
        raised.append(_Raised(payload, item.basis))
    return raised


def _key(payload: object, related: Sequence[ObjectRef]) -> Hashable:
    """What makes two findings of a kind the same (module docstring)."""
    objects = frozenset(related)
    if isinstance(payload, CalculationDiffersPayload):
        return objects, payload.month
    if isinstance(payload, PossibleEntitlementPayload):
        return objects, payload.benefit_code
    raise TypeError(f"no key for a {type(payload).__name__}")


def _finding_key(finding: Finding) -> Hashable:
    return _key(finding.payload, finding.related_objects)


async def _settle(ctx: CommandContext, kind: FindingKind, raised: list[_Raised]) -> list[ResultRef]:
    """Withdraw the open findings of `kind` that no longer hold, bring those that still hold up
    to date (a new amount or rules version), then add those that are new."""
    findings = FindingRepository(ctx.session, ctx.cipher)
    current = {_key(r.payload, r.related): r for r in raised}
    refs: list[ResultRef] = []
    still_open: set[Hashable] = set()
    for finding in await findings.list_new_of_kind_for_update(kind):
        key = _finding_key(finding)
        if key in current and key not in still_open:
            still_open.add(key)
            payload = current[key].payload
            if finding.payload != payload:
                updated = finding.evolve(payload=payload, updated_at=touched_at(ctx, finding))
                await findings.update(updated)
                refs.append(finding_ref(updated))
            continue
        withdrawn = await resolve_finding(ctx, finding, FindingStatus.DISMISSED)
        refs.append(finding_ref(withdrawn))
    answered = {
        _finding_key(finding)
        for finding in await findings.list_of_kind(kind)
        if finding.status is not FindingStatus.NEW
    }
    for key, item in current.items():
        if key in still_open or key in answered:
            continue
        added = _finding(ctx, item)
        await findings.add(added)
        refs.append(finding_ref(added))
    return refs


def _finding(ctx: CommandContext, raised: _Raised) -> Finding:
    """Info: an estimate or a difference to look at, nothing due (ADR-0028, D20)."""
    return Finding(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=raised.payload.kind,
        severity=Severity.INFO,
        payload=raised.payload,
        related_objects=raised.related,
        status=FindingStatus.NEW,
    )


def _years_at_risk(
    case: CaseFile, parameters: list[ServedParameter], today: date
) -> dict[int, study_aid.StudyAidResult]:
    """The years the projected income is above the limit and the tolerance, with the engine's
    result. This year needs a student; last year needs only its aid months, which the engine
    refuses a year without (as it does without parameters)."""
    student = is_student(case, today)
    results = (
        study_aid_result(case, parameters, today, y)
        for y in study_aid_years(today)
        if student or y < today.year
    )
    return {
        r.year: r
        for r in results
        if r.excess is not None and r.tolerance is not None and r.excess > r.tolerance
    }


def _at_risk_payload(
    result: study_aid.StudyAidResult, deadline: ObjectRef
) -> IncomeLimitAtRiskPayload:
    if (
        result.limit is None
        or result.excess is None
        or result.recovery is None
        or result.give_up is None
    ):
        raise ValueError("a refused year has no figures to raise a finding with")
    return IncomeLimitAtRiskPayload(
        year=result.year,
        counted_total=result.projection,
        limit=result.limit,
        excess=result.excess,
        recovered_months=result.recovery.months,
        recovery_total=result.recovery.total,
        give_up=tuple(
            StudyAidGiveUpMonth(
                month=m.month, aid=m.aid, action=StudyAidGiveUpAction(m.action.value)
            )
            for m in result.give_up.months
        ),
        return_by=fixed_due_date(STUDY_AID_RETURN, result.year),
        deadline=deadline,
        rules_version=study_aid.VERSION,
        provenance=result.provenance,
    )


async def _settle_income_limit(
    ctx: CommandContext, case: CaseFile, parameters: list[ServedParameter]
) -> list[ResultRef]:
    """One open `income_limit_at_risk` finding per year at risk, each with its proposed return
    deadline: an open one is brought up to date (keeping its deadline) or withdrawn, a year the
    user already answered is left alone, a new year gets a deadline and a finding."""
    risks = _years_at_risk(case, parameters, ctx.today)
    findings = FindingRepository(ctx.session, ctx.cipher)
    kind = FindingKind.INCOME_LIMIT_AT_RISK
    refs: list[ResultRef] = []
    kept: set[int] = set()
    for finding in await findings.list_new_of_kind_for_update(kind):
        payload = finding.payload
        if not isinstance(payload, IncomeLimitAtRiskPayload):
            continue
        result = risks.get(payload.year)
        if result is None or payload.year in kept:
            refs += await _withdraw(ctx, finding, payload)
            continue
        kept.add(payload.year)
        current = _at_risk_payload(result, payload.deadline)
        if payload != current:
            updated = finding.evolve(payload=current, updated_at=touched_at(ctx, finding))
            await findings.update(updated)
            refs.append(finding_ref(updated))
    answered = await _answered_years(ctx, findings)
    for year, result in risks.items():
        if year in kept or year in answered:
            continue
        deadline = await propose_study_aid_return(ctx, year)
        about = ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)
        added = Finding(
            id=new_id(),
            user_id=ctx.user_id,
            origin_event_id=ctx.event_id,
            created_at=ctx.now,
            updated_at=ctx.now,
            kind=kind,
            # A date to act on, like a deadline found.
            severity=Severity.ATTENTION,
            payload=_at_risk_payload(result, about),
            related_objects=(about,),
            status=FindingStatus.NEW,
        )
        await findings.add(added)
        refs += [deadline_ref(deadline), finding_ref(added)]
    return refs


async def _answered_years(ctx: CommandContext, findings: FindingRepository) -> set[int]:
    """The years whose finding the user resolved. A finding the system withdrew itself (the
    excess fell) is no answer: its year is raised again when the excess rises."""
    events = EventRepository(ctx.session, ctx.user_id)
    years: set[int] = set()
    for finding in await findings.list_of_kind(FindingKind.INCOME_LIMIT_AT_RISK):
        if finding.status is FindingStatus.NEW or not isinstance(
            finding.payload, IncomeLimitAtRiskPayload
        ):
            continue
        about = await events.list_about(ObjectType.FINDING, finding.id)
        if any(e.actor_kind is ActorKind.USER for e in about):
            years.add(finding.payload.year)
    return years


async def _withdraw(
    ctx: CommandContext, finding: Finding, payload: IncomeLimitAtRiskPayload
) -> list[ResultRef]:
    """Take a finding that no longer holds out of the inbox. Its deadline, if still proposed, is
    dismissed with it (dismissing the deadline clears the card); a tracked one is the user's."""
    deadline = await DeadlineRepository(ctx.session, ctx.cipher).get_for_update(payload.deadline.id)
    if deadline is not None and deadline.status is DeadlineStatus.PROPOSED:
        status = DEADLINE_LIFECYCLE.transition(deadline.status, DeadlineStatus.DISMISSED)
        return await settle(ctx, DISMISS_DEADLINE, deadline, status)
    return [finding_ref(await resolve_finding(ctx, finding, FindingStatus.DISMISSED))]
