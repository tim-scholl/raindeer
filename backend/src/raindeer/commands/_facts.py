"""What the fact commands share: superseding, the agent's proposals and the recomputation hook.

A key has at most one confirmed fact, a periodic key one per calendar month (ADR-0016):
whatever confirms a fact supersedes the previous confirmed one for its key and month. The fact
commands lock the user row first (`lock_case_file`), so two of them can't both find that nothing
is confirmed yet.
"""

from datetime import date
from uuid import UUID

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import FactRepository, FindingRepository, NotFoundError
from raindeer.domain.fact_keys import ProvenanceKind, fact_key, fact_month, validate_fact_value
from raindeer.domain.findings import AgentProposalPayload
from raindeer.domain.ids import new_id
from raindeer.domain.lifecycles import FACT_LIFECYCLE, FINDING_LIFECYCLE
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import FactStatus, FindingStatus
from raindeer.domain.values import FactValue

# The follow-up command in the finding an agent's answer leaves (ADR-0008).
CONFIRM_FACT = "confirm_fact"


def fact_ref(fact: Fact) -> ResultRef:
    return ResultRef(type=ObjectType.FACT, id=fact.id, status=fact.status.value)


async def load_fact(ctx: CommandContext, fact_id: UUID) -> Fact:
    fact = await FactRepository(ctx.session, ctx.cipher).get_for_update(fact_id)
    if fact is None:
        raise NotFoundError(f"no fact {fact_id} for this user")
    return fact


def new_user_fact(
    ctx: CommandContext,
    key: str,
    value: FactValue,
    status: FactStatus,
    *,
    valid_from: date | None = None,
    valid_to: date | None = None,
    supersedes_id: UUID | None = None,
) -> Fact:
    """A fact the user stated: an onboarding answer or a correction ("You told us")."""
    return Fact(
        id=new_id(),
        user_id=ctx.user_id,
        key=key,
        value=value,
        valid_from=valid_from,
        valid_to=valid_to,
        status=status,
        source_type=ProvenanceKind.USER,
        supersedes_id=supersedes_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        origin_event_id=ctx.event_id,
    )


def _end_of_validity(fact: Fact, today: date) -> date:
    """Today, unless the fact already ended earlier or hadn't started yet."""
    end = today
    if fact.valid_to is not None and fact.valid_to < end:
        end = fact.valid_to
    if fact.valid_from is not None and fact.valid_from > end:
        end = fact.valid_from
    return end


async def supersede(ctx: CommandContext, fact: Fact) -> list[ResultRef]:
    """Mark `fact` superseded and end its validity; a proposal to confirm it is dismissed.

    A periodic fact keeps its validity: a month's value stays that month's.
    """
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.SUPERSEDED)
    valid_to = fact.valid_to
    if not fact_key(fact.key).periodic:
        valid_to = _end_of_validity(fact, ctx.today)
    ended = fact.evolve(status=status, valid_to=valid_to, updated_at=touched_at(ctx, fact))
    await FactRepository(ctx.session, ctx.cipher).update(ended)
    refs = [fact_ref(ended)]
    if fact.status is FactStatus.PROPOSED:
        refs += await close_proposals(ctx, fact.id, FindingStatus.DISMISSED)
    return refs


async def supersede_open(
    ctx: CommandContext, key: str, *, month: date | None, proposals: bool
) -> tuple[UUID | None, list[ResultRef]]:
    """Supersede the key's confirmed fact and, with `proposals`, its proposed facts too.

    For a periodic key only the facts of `month` (from `fact_month`) are touched; other keys
    pass None. Returns the id of the confirmed fact that was replaced, if there was one.
    """
    if fact_key(key).periodic != (month is not None):
        # Otherwise every fact would be skipped silently.
        raise ValueError(f"{key}: a month is needed exactly for a periodic key")
    replaced: UUID | None = None
    refs: list[ResultRef] = []
    for fact in await FactRepository(ctx.session, ctx.cipher).list_open_for_update(key):
        if fact_month(key, fact.valid_from) != month:
            continue
        if fact.status is FactStatus.CONFIRMED:
            replaced = fact.id
        elif not proposals:
            continue
        refs += await supersede(ctx, fact)
    return replaced, refs


async def close_proposals(
    ctx: CommandContext, fact_id: UUID, outcome: FindingStatus
) -> list[ResultRef]:
    """Take the agent's proposals to confirm this fact out of the inbox: the user has decided."""
    findings = FindingRepository(ctx.session, ctx.cipher)
    about = ObjectRef(type=ObjectType.FACT, id=fact_id)
    refs: list[ResultRef] = []
    for finding in await findings.list_new_about_for_update(about):
        payload = finding.payload
        if not isinstance(payload, AgentProposalPayload):
            continue
        if payload.command != CONFIRM_FACT or payload.input != {"fact_id": str(fact_id)}:
            continue
        closed = finding.evolve(
            status=FINDING_LIFECYCLE.transition(finding.status, outcome),
            updated_at=touched_at(ctx, finding),
        )
        await findings.update(closed)
        refs.append(ResultRef(type=ObjectType.FINDING, id=closed.id, status=closed.status.value))
    return refs


async def confirm(ctx: CommandContext, fact: Fact) -> list[ResultRef]:
    """Confirm a locked proposed fact; it supersedes the key's confirmed fact for its month."""
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.CONFIRMED)
    month = fact_month(fact.key, fact.valid_from)
    replaced, refs = await supersede_open(ctx, fact.key, month=month, proposals=False)
    confirmed = fact.evolve(
        status=status,
        # Nothing replaced: a pointer the proposed fact already had stays.
        supersedes_id=replaced or fact.supersedes_id,
        updated_at=touched_at(ctx, fact),
    )
    await FactRepository(ctx.session, ctx.cipher).update(confirmed)
    refs.append(fact_ref(confirmed))
    refs += await close_proposals(ctx, fact.id, FindingStatus.ACCEPTED)
    return refs


async def correct(ctx: CommandContext, old: Fact, value: FactValue) -> list[ResultRef]:
    """Replace a locked fact's value with the user's: the old fact is superseded, and a new
    confirmed one carries the user as its source. Raises FactValueError for a value that
    doesn't fit the key."""
    validate_fact_value(old.key, value)
    refs = await supersede(ctx, old)
    # Correcting a proposed fact confirms the new value, which replaces the confirmed one.
    month = fact_month(old.key, old.valid_from)
    _, others = await supersede_open(ctx, old.key, month=month, proposals=False)
    corrected = new_user_fact(
        ctx,
        old.key,
        value,
        FactStatus.CONFIRMED,
        valid_from=old.valid_from,
        # A periodic value keeps its month.
        valid_to=old.valid_to if month is not None else None,
        supersedes_id=old.id,
    )
    await FactRepository(ctx.session, ctx.cipher).add(corrected)
    return [*refs, *others, fact_ref(corrected)]


async def dismiss(ctx: CommandContext, fact: Fact) -> list[ResultRef]:
    """Dismiss a locked proposed fact; an agent's proposal to confirm it leaves the inbox."""
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.DISMISSED)
    dismissed = fact.evolve(status=status, updated_at=touched_at(ctx, fact))
    await FactRepository(ctx.session, ctx.cipher).update(dismissed)
    refs = [fact_ref(dismissed)]
    refs += await close_proposals(ctx, fact.id, FindingStatus.DISMISSED)
    return refs


async def recompute_benefits(user_id: UUID) -> None:
    """Benefits follow from the confirmed facts. There is no rules engine before phase 6, so
    there is nothing to recompute yet; the fact commands already ask for it after they commit."""


def request_recomputation(ctx: CommandContext) -> None:
    user_id = ctx.user_id

    async def effect() -> None:
        await recompute_benefits(user_id)

    ctx.after_commit(effect)
