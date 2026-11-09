"""update_draft_fields: fill in a draft's fields (user; an agent's call runs directly, ADR-0008).

The given fields are merged into the stored ones and the body is rendered again (ADR-0025).
Only the spec's fields are accepted, each within its limit, and at most 20,000 characters in all;
slots are the system's to fill, and an agent may set only `choice` fields. Allowed while the
draft is `drafting` or `ready`; an edit of a `ready` draft returns it to `drafting`. A drafted
field whose text changes drops its claims and their citations: it is the user's text now (task
7.14); it takes no edit while the drafter writes (`text_preparing`).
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
from raindeer.commands._draft_text import drafted_fields, drop_drafted
from raindeer.commands._drafts import (
    body_of,
    draft_ref,
    load_draft,
    source_decision,
    source_problem,
)
from raindeer.commands._framework import (
    AgentMode,
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import DraftRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import Identifier
from raindeer.domain.lifecycles import DRAFT_LIFECYCLE
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import DraftStatus, DraftTextStatus
from raindeer.drafts.catalog import draft_specs
from raindeer.drafts.fields import field_problems

_NAME = "update_draft_fields"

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
    _NAME,
    input=UpdateDraftFields,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.DIRECT,
)
async def update_draft_fields(ctx: CommandContext, input: UpdateDraftFields) -> Sequence[ResultRef]:
    draft = await load_draft(ctx, input.draft_id)
    status = draft.status
    if status is not DraftStatus.DRAFTING:
        # A ready draft is open again after an edit; from submitted on, the fields are what
        # the user sent, and the lifecycle refuses (409) whatever the fields.
        status = DRAFT_LIFECYCLE.transition(status, DraftStatus.DRAFTING)
    spec = draft_specs().get(draft.type)
    if spec is None:
        # Only a draft written before the specs (task 7.10) can lack one: it takes no fields.
        raise InvalidInputError(_NAME, [{"loc": ["fields"], "type": "no_spec"}])
    decision = await source_decision(ctx, draft)
    source = None if draft.source_object is None else draft.source_object.type
    if source_problem(spec, source, decision) is not None:
        # Started before the specs from a source its spec doesn't take, or its decision has
        # changed since: the letter can't be rendered, so it takes no edits.
        raise InvalidInputError(_NAME, [{"loc": ["draft_id"], "type": "outdated_draft"}])
    by_agent = ctx.actor.kind is ActorKind.AGENT
    problems = field_problems(spec, draft.fields, input.fields, by_agent=by_agent)
    if problems:
        raise InvalidInputError(_NAME, problems)
    # A drafted field whose text changes is the user's from now on (ADR-0025).
    drafted = {f.name for f in drafted_fields(spec)}
    edited = [n for n, text in input.fields.items() if n in drafted and text != draft.fields.get(n)]
    if edited and draft.text_status is DraftTextStatus.PREPARING:
        # The drafter's outcome would overwrite the edit.
        raise InvalidInputError(
            _NAME, [{"loc": ["fields", name], "type": "text_preparing"} for name in edited]
        )
    changed = draft.evolve(
        fields={**draft.fields, **input.fields},
        status=status,
        drafted=await drop_drafted(ctx, draft, edited),
        updated_at=touched_at(ctx, draft),
    )
    changed = changed.evolve(body=body_of(spec, changed, decision))
    await DraftRepository(ctx.session, ctx.cipher).update(changed)
    return [draft_ref(changed)]
