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
  open one the system dismisses when it no longer holds.

Two findings are the same when they rest on the same objects, as in `record_crosscheck`: a
decision's finding by the objects of the calculation and the month, a possible entitlement by
the objects of the estimate and the benefit. The amounts aren't part of it: when a parameter
changes but the objects don't, the open finding's payload is updated in place, and one the user
answered isn't raised again. A correction makes a new fact, so it gives a new key; a key withdrawn
by the system stays answered.
"""

from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import structlog

from raindeer.commands._benefits import load_case_file, write_benefits
from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._findings import finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import FindingRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import (
    CalculationDiffersPayload,
    FindingKind,
    PossibleEntitlementPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import BenefitStatus, FindingStatus
from raindeer.engines.rules.assess import Assessment, Reproduction, assess, trace_sources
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
