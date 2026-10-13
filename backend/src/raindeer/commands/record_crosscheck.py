"""record_crosscheck: the income cross-check's findings (system only, ADR-0016).

Runs the pure engine (`engines.crosscheck`) over the user's active decisions and confirmed
income facts. Each mismatch, one per decision and month, becomes an `income_mismatch` finding
naming the decision and the facts behind the observed income, unless a finding about the same
objects and month is open or the user has already answered one. Open findings that no longer
hold (a corrected fact, a superseded decision, income now within the tolerance) are dismissed
(owner, task 3.13).
"""

from collections.abc import Sequence

from raindeer.commands._case import lock_case_file
from raindeer.commands._findings import add_system_finding, finding_ref, resolve_finding
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import DecisionRepository, FactRepository, FindingRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import FindingKind, IncomeMismatchPayload, Severity
from raindeer.domain.models import Finding
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus
from raindeer.domain.values import DatePeriod
from raindeer.engines.crosscheck import Mismatch, cross_check

type _Key = tuple[frozenset[ObjectRef], DatePeriod]


class RecordCrosscheck(CommandInput):
    """No input: the command reads everything the user has confirmed."""


@command("record_crosscheck", input=RecordCrosscheck, actors={ActorKind.SYSTEM})
async def record_crosscheck(ctx: CommandContext, input: RecordCrosscheck) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    decisions = await DecisionRepository(ctx.session, ctx.cipher).list_active_for_update()
    facts = await FactRepository(ctx.session, ctx.cipher).list(status=FactStatus.CONFIRMED)
    mismatches = [_payload(m) for m in cross_check(decisions, facts)]

    findings = FindingRepository(ctx.session, ctx.cipher)
    current = {_key(payload) for payload in mismatches}
    refs: list[ResultRef] = []
    for stale in await findings.list_new_of_kind_for_update(FindingKind.INCOME_MISMATCH):
        if _finding_key(stale) not in current:
            withdrawn = await resolve_finding(ctx, stale, FindingStatus.DISMISSED)
            refs.append(finding_ref(withdrawn))
    # A mismatch accepted or dismissed stays answered. Withdrawn ones are in here too; they
    # can't come back, as confirmed facts and active decisions are only ever superseded.
    answered = {
        _finding_key(finding)
        for finding in await findings.list_of_kind(FindingKind.INCOME_MISMATCH)
        if finding.status is not FindingStatus.NEW
    }
    for payload in mismatches:
        if _key(payload) in answered:
            continue
        related = (payload.expected_source, *payload.observed_sources)
        added = await add_system_finding(ctx, payload, Severity.ATTENTION, related)
        if added is not None:
            refs.append(finding_ref(added))
    return refs


def _payload(mismatch: Mismatch) -> IncomeMismatchPayload:
    return IncomeMismatchPayload(
        period=mismatch.month,
        expected=mismatch.expected,
        expected_source=ObjectRef(type=ObjectType.DECISION, id=mismatch.decision_id),
        observed=mismatch.observed,
        observed_sources=tuple(ObjectRef(type=ObjectType.FACT, id=i) for i in mismatch.fact_ids),
    )


def _key(payload: IncomeMismatchPayload) -> _Key:
    """What makes two mismatch findings the same: the related objects and the month, as in the
    no-duplicate rule (`add_system_finding`)."""
    return frozenset((payload.expected_source, *payload.observed_sources)), payload.period


def _finding_key(finding: Finding) -> _Key:
    if not isinstance(finding.payload, IncomeMismatchPayload):
        raise TypeError(f"finding {finding.id} has no income mismatch payload")
    return frozenset(finding.related_objects), finding.payload.period
