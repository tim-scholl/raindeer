"""correct_fact: the user replaces a fact's value (user only, ADR-0008).

The old fact is superseded, never edited; the new confirmed fact points to it and carries the
user as its source, whatever the old one's source was.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._crosscheck import is_income_key, request_crosscheck
from raindeer.commands._facts import correct, load_fact, request_recomputation
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import FactValueError
from raindeer.domain.refs import ResultRef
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
        refs = await correct(ctx, old, input.value)
    except FactValueError:
        # `from None`: the original message quotes the value.
        raise InvalidInputError(
            "correct_fact", [{"loc": ["value"], "type": "value_error"}]
        ) from None
    request_recomputation(ctx)
    if is_income_key(old.key):
        request_crosscheck(ctx)
    return refs
