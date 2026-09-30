"""What the fact commands share: superseding, the agent's proposals and the recomputation hook.

A key has at most one confirmed fact: whatever confirms a fact supersedes the key's previous
confirmed one. The fact commands lock the user row first, so two of them can't both find that
nothing is confirmed yet.
"""

from datetime import date, datetime
from uuid import UUID

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import (
    FactRepository,
    FindingRepository,
    NotFoundError,
    UserRepository,
)
from raindeer.domain.base import Timestamped
from raindeer.domain.fact_keys import ProvenanceKind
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


async def lock_facts(ctx: CommandContext) -> None:
    """Make this user's fact commands run one after the other."""
    if await UserRepository(ctx.session).get_for_update(ctx.user_id) is None:
        raise NotFoundError(f"no user {ctx.user_id}")


def touched_at(ctx: CommandContext, obj: Timestamped) -> datetime:
    """`updated_at` for a row this command changes.

    A command's time is taken before it waits for the user lock, so a command that started
    later may already have written the row: timestamps must not run backwards.
    """
    return max(ctx.now, obj.updated_at)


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
    supersedes_id: UUID | None = None,
) -> Fact:
    """A fact the user stated: an onboarding answer or a correction ("You told us")."""
    return Fact(
        id=new_id(),
        user_id=ctx.user_id,
        key=key,
        value=value,
        valid_from=valid_from,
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
    """Mark `fact` superseded and end its validity; a proposal to confirm it is dismissed."""
    status = FACT_LIFECYCLE.transition(fact.status, FactStatus.SUPERSEDED)
    ended = fact.evolve(
        status=status,
        valid_to=_end_of_validity(fact, ctx.today),
        updated_at=touched_at(ctx, fact),
    )
    await FactRepository(ctx.session, ctx.cipher).update(ended)
    refs = [fact_ref(ended)]
    if fact.status is FactStatus.PROPOSED:
        refs += await close_proposals(ctx, fact.id, FindingStatus.DISMISSED)
    return refs


async def supersede_open(
    ctx: CommandContext, key: str, *, proposals: bool
) -> tuple[UUID | None, list[ResultRef]]:
    """Supersede the key's confirmed fact and, with `proposals`, its proposed facts too.

    Returns the id of the confirmed fact that was replaced, if there was one.
    """
    replaced: UUID | None = None
    refs: list[ResultRef] = []
    for fact in await FactRepository(ctx.session, ctx.cipher).list_open_for_update(key):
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


async def recompute_benefits(user_id: UUID) -> None:
    """Benefits follow from the confirmed facts. There is no rules engine before phase 6, so
    there is nothing to recompute yet; the fact commands already ask for it after they commit."""


def request_recomputation(ctx: CommandContext) -> None:
    user_id = ctx.user_id

    async def effect() -> None:
        await recompute_benefits(user_id)

    ctx.after_commit(effect)
