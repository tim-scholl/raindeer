"""create_draft: start a draft of a type with a catalog spec (user; an agent's call runs
directly, ADR-0008).

The draft starts in `drafting` with no field filled in and its body rendered. The spec says what
it starts from (ADR-0025): a data request from nothing, the other types from a decision in force
about a benefit the spec takes, and an appeal or a reconsideration request from a decision whose
appeal instructions name that route. Without a type, the draft is "the appeal" of the source
decision: the type its appeal route calls for. The letter is in the given language, else the
user's locale when the spec has it, else the spec's first language.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any, Literal
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._drafts import body_of, draft_ref, source_problem
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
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
    UserRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.drafts import DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import DraftStatus
from raindeer.drafts.catalog import DraftSpec, draft_specs, draft_type_for_route

_NAME = "create_draft"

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
    # None: the appeal of the source decision, by its appeal route (ADR-0025).
    type: DraftType | None = None
    source_object: DraftSource | None = None
    # The letter's language; None: the user's locale when the spec has it, else its first.
    language: Locale | None = None


def _refused(loc: str, type: str) -> InvalidInputError:
    return InvalidInputError(_NAME, [{"loc": [loc], "type": type}])


@command(
    _NAME,
    input=CreateDraft,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def create_draft(ctx: CommandContext, input: CreateDraft) -> Sequence[ResultRef]:
    # Nothing existing changes, but the user lock keeps this in line with the user's other
    # commands (ADR-0008 lock order).
    await lock_case_file(ctx)
    source = None if input.source_object is None else await _own_source(ctx, input.source_object)
    decision = source if isinstance(source, Decision) else None
    spec = _spec(input.type, decision)
    given = None if input.source_object is None else input.source_object.type
    problem = source_problem(spec, given, decision)
    if problem is not None:
        raise InvalidInputError(_NAME, [problem])
    draft = Draft(
        id=new_id(),
        user_id=ctx.user_id,
        type=spec.type,
        language=await _language(ctx, spec, input.language),
        source_object=(
            None
            if input.source_object is None
            else ObjectRef(type=input.source_object.type, id=input.source_object.id)
        ),
        status=DraftStatus.DRAFTING,
        created_at=ctx.now,
        updated_at=ctx.now,
        origin_event_id=ctx.event_id,
    )
    draft = draft.evolve(body=body_of(spec, draft, decision))
    await DraftRepository(ctx.session, ctx.cipher).add(draft)
    return [draft_ref(draft)]


def _spec(draft_type: DraftType | None, decision: Decision | None) -> DraftSpec:
    if draft_type is None:
        if decision is None:
            raise _refused("type", "needs_a_decision")
        if decision.appeal is None:
            raise _refused("source_object", "no_appeal_route")
        draft_type = draft_type_for_route(decision.appeal.type)
    spec = draft_specs().get(draft_type)
    if spec is None:
        # The other types stay codes until their spec exists (ADR-0025).
        raise _refused("type", "no_spec")
    return spec


async def _language(ctx: CommandContext, spec: DraftSpec, given: Locale | None) -> Locale:
    if given is not None:
        if given not in spec.languages:
            raise _refused("language", "not_offered")
        return given
    user = await UserRepository(ctx.session).get(ctx.user_id)
    if user is not None and user.locale is not None and user.locale in spec.languages:
        return user.locale
    return spec.languages[0]


async def _own_source(ctx: CommandContext, source: DraftSource) -> Any:
    """The source object, once it is known to be this user's."""
    repository = _SOURCES[source.type](ctx.session, ctx.cipher)
    found = await repository.get(source.id)
    if found is None:
        raise NotFoundError(f"no {source.type.value} {source.id} for this user")
    return found
