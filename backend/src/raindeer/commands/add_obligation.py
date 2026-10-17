"""add_obligation: the user adds a recurring obligation (an agent proposes; ADR-0019).

The first due date must be an occurrence of the rule, so the date typed is the one tracked, and
not before today in Helsinki. The obligation starts `active` with that date as `next_due` and
gets its reminders. It can name the user's decision or document it comes from.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from raindeer.commands import _reminders as reminders
from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.commands._obligations import about, is_occurrence, obligation_ref
from raindeer.db.repositories import (
    CaseRepository,
    DecisionRepository,
    DocumentRepository,
    NotFoundError,
    ObligationRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ObligationKind
from raindeer.domain.models import Obligation
from raindeer.domain.recurrence import Recurrence
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import ObligationStatus

_NAME = "add_obligation"

# Where each source type in `ObligationSource.type` is looked up; the two list the same types.
_SOURCES: Mapping[ObjectType, type[CaseRepository[Any]]] = MappingProxyType(
    {ObjectType.DOCUMENT: DocumentRepository, ObjectType.DECISION: DecisionRepository}
)


class ObligationSource(CommandInput):
    # A literal, so the API schema lists the types a client may send.
    type: Literal[ObjectType.DOCUMENT, ObjectType.DECISION]
    id: UUID


class AddObligation(CommandInput):
    kind: ObligationKind
    # The restricted RRULE of ADR-0019; anything else is a `value_error` on this field.
    recurrence: Recurrence
    first_due: date
    source_object: ObligationSource | None = None

    @field_validator("first_due")
    @classmethod
    def _an_occurrence(cls, first_due: date, info: ValidationInfo) -> date:
        recurrence = info.data.get("recurrence")
        if recurrence is None:  # refused above; that error is enough
            return first_due
        # Raises `ValueError` (a `value_error`) for a monthly rule after the 28th.
        if not is_occurrence(recurrence, first_due):
            raise PydanticCustomError("not_an_occurrence", "first_due is not an occurrence")
        return first_due


@command(
    _NAME,
    input=AddObligation,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
)
async def add_obligation(ctx: CommandContext, input: AddObligation) -> Sequence[ResultRef]:
    # "Today" needs the command's clock, so it isn't checked on the input alone; an agent's
    # proposal is checked when the user accepts it.
    if input.first_due < ctx.today:
        raise InvalidInputError(_NAME, [{"loc": ["first_due"], "type": "in_the_past"}])
    await lock_case_file(ctx)
    source = None if input.source_object is None else await _own_source(ctx, input.source_object)
    obligation = Obligation(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=input.kind,
        recurrence=input.recurrence,
        dtstart=input.first_due,
        next_due=input.first_due,
        source=source,
        status=ObligationStatus.ACTIVE,
    )
    await ObligationRepository(ctx.session, ctx.cipher).add(obligation)
    scheduled = await reminders.schedule(ctx, about(obligation), input.first_due)
    return [obligation_ref(obligation), *scheduled]


async def _own_source(ctx: CommandContext, source: ObligationSource) -> ObjectRef:
    """The reference to store, once the object is known to be this user's."""
    repository = _SOURCES[source.type](ctx.session, ctx.cipher)
    if await repository.get(source.id) is None:
        raise NotFoundError(f"no {source.type.value} {source.id} for this user")
    return ObjectRef(type=source.type, id=source.id)
