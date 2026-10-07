"""correct_fact: the user replaces a fact's value (user only, ADR-0008).

The old fact is superseded, never edited; the new confirmed fact points to it and carries the
user as its source, whatever the old one's source was.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._facts import (
    fact_ref,
    load_fact,
    new_user_fact,
    request_recomputation,
    supersede,
    supersede_open,
)
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import FactRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import FactValueError, fact_month, validate_fact_value
from raindeer.domain.refs import ResultRef
from raindeer.domain.statuses import FactStatus
from raindeer.domain.values import FactValue


class CorrectFact(CommandInput):
    fact_id: UUID
    value: FactValue


@command("correct_fact", input=CorrectFact, actors={ActorKind.USER})
async def correct_fact(ctx: CommandContext, input: CorrectFact) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    old = await load_fact(ctx, input.fact_id)
    try:
        # The key is the stored fact's, so this can't be checked on the input alone.
        validate_fact_value(old.key, input.value)
    except FactValueError:
        # `from None`: the original message quotes the value.
        raise InvalidInputError(
            "correct_fact", [{"loc": ["value"], "type": "value_error"}]
        ) from None
    refs = await supersede(ctx, old)
    # Correcting a proposed fact confirms the new value, which replaces the confirmed one.
    month = fact_month(old.key, old.valid_from)
    _, others = await supersede_open(ctx, old.key, month=month, proposals=False)
    corrected = new_user_fact(
        ctx,
        old.key,
        input.value,
        FactStatus.CONFIRMED,
        valid_from=old.valid_from,
        # A periodic value keeps its month.
        valid_to=old.valid_to if month is not None else None,
        supersedes_id=old.id,
    )
    await FactRepository(ctx.session, ctx.cipher).add(corrected)
    request_recomputation(ctx)
    return [*refs, *others, fact_ref(corrected)]
