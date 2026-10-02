"""create_draft: start a draft of a v1 type (user; an agent's call runs directly, ADR-0008).

The draft starts empty in `drafting`. It can name the object it is about, e.g. the decision a
reconsideration request answers; which source a draft type needs comes with the catalog specs
(phase 7).
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, Literal
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._drafts import draft_ref
from raindeer.commands._framework import AgentMode, CommandContext, CommandInput, command
from raindeer.db.repositories import (
    BenefitRepository,
    CaseRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    FactRepository,
    FindingRepository,
    NotFoundError,
    ObligationRepository,
    ScenarioRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.drafts import DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.models import Draft
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DraftStatus

# The case-file objects a draft can start from, and where each is looked up. Every type in
# `DraftSource.type` needs its repository here.
_SOURCES: Mapping[ObjectType, type[CaseRepository[Any]]] = MappingProxyType(
    {
        ObjectType.DOCUMENT: DocumentRepository,
        ObjectType.DECISION: DecisionRepository,
        ObjectType.BENEFIT: BenefitRepository,
        ObjectType.FACT: FactRepository,
        ObjectType.DEADLINE: DeadlineRepository,
        ObjectType.OBLIGATION: ObligationRepository,
        ObjectType.FINDING: FindingRepository,
        ObjectType.SCENARIO: ScenarioRepository,
    }
)


class DraftSource(CommandInput):
    # A literal, so the API schema lists the types a client may send.
    type: Literal[
        ObjectType.DOCUMENT,
        ObjectType.DECISION,
        ObjectType.BENEFIT,
        ObjectType.FACT,
        ObjectType.DEADLINE,
        ObjectType.OBLIGATION,
        ObjectType.FINDING,
        ObjectType.SCENARIO,
    ]
    id: UUID


class CreateDraft(CommandInput):
    type: DraftType
    source_object: DraftSource | None = None


@command(
    "create_draft",
    input=CreateDraft,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def create_draft(ctx: CommandContext, input: CreateDraft) -> Sequence[ResultRef]:
    # Nothing existing changes, but the user lock keeps this in line with the user's other
    # commands (ADR-0008 lock order).
    await lock_case_file(ctx)
    source = None if input.source_object is None else await _own_source(ctx, input.source_object)
    draft = Draft(
        id=new_id(),
        user_id=ctx.user_id,
        type=input.type,
        source_object=source,
        status=DraftStatus.DRAFTING,
        created_at=ctx.now,
        updated_at=ctx.now,
        origin_event_id=ctx.event_id,
    )
    await DraftRepository(ctx.session, ctx.cipher).add(draft)
    return [draft_ref(draft)]


async def _own_source(ctx: CommandContext, source: DraftSource) -> ObjectRef:
    """The reference to store, once the object is known to be this user's."""
    repository = _SOURCES[source.type](ctx.session, ctx.cipher)
    if await repository.get(source.id) is None:
        raise NotFoundError(f"no {source.type.value} {source.id} for this user")
    return ObjectRef(type=source.type, id=source.id)
