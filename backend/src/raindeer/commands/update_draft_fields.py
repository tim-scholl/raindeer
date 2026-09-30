"""update_draft_fields: fill in a draft's fields (user; an agent's call runs directly, ADR-0008).

The given fields are merged into the stored ones. Allowed while the draft is `drafting` or
`ready`; an edit of a `ready` draft returns it to `drafting`. Which fields a draft type has,
and what they may hold, is checked once the catalog specs exist (phase 7).
"""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from pydantic import (
    Field,
    StringConstraints,
    ValidationError,
    ValidatorFunctionWrapHandler,
    field_validator,
)

from raindeer.commands._case import touched_at
from raindeer.commands._drafts import draft_ref, load_draft
from raindeer.commands._framework import AgentMode, CommandContext, CommandInput, command
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import Identifier
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus

FieldText = Annotated[str, StringConstraints(max_length=10_000)]


class UpdateDraftFields(CommandInput):
    """Fields left out stay as they are; a field can be emptied but not removed."""

    draft_id: UUID
    fields: Annotated[dict[Identifier, FieldText], Field(min_length=1, max_length=50)]

    @field_validator("fields", mode="wrap")
    @classmethod
    def _refused_as_a_whole(
        cls, value: object, handler: ValidatorFunctionWrapHandler
    ) -> dict[str, str]:
        # Pydantic locates a bad entry by its name, and names are whatever the client sent;
        # an error must not quote input (ADR-0008).
        try:
            fields: dict[str, str] = handler(value)
        except ValidationError:
            raise ValueError("fields must map 1 to 50 field names to text") from None
        return fields


@command(
    "update_draft_fields",
    input=UpdateDraftFields,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def update_draft_fields(ctx: CommandContext, input: UpdateDraftFields) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    status = draft.status
    if status is not DraftStatus.DRAFTING:
        # A ready draft is open again after an edit; from submitted on, the fields are what
        # the user sent, and the lifecycle refuses.
        status = DRAFT_LIFECYCLE.transition(status, DraftStatus.DRAFTING)
    changed = draft.evolve(
        fields={**draft.fields, **input.fields},
        status=status,
        updated_at=touched_at(ctx, draft),
    )
    await DraftRepository(ctx.session, ctx.cipher).update(changed)
    return [draft_ref(changed)]
