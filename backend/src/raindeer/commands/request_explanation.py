"""request_explanation: ask for a decision's explanation in a locale (user only, ADR-0024).

Creates the explanation as `preparing` and enqueues the explainer, unless one for that decision,
locale and prompt version is `preparing` or `ready`. The contract is published in task 7.1; the
handler lands in task 7.12 and answers `not_implemented` until then.
"""

from collections.abc import Sequence
from uuid import UUID

from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    NotImplementedYetError,
    command,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ResultRef


class RequestExplanation(CommandInput):
    decision_id: UUID
    locale: Locale


@command("request_explanation", input=RequestExplanation, actors={ActorKind.USER})
async def request_explanation(
    ctx: CommandContext, input: RequestExplanation
) -> Sequence[ResultRef]:
    raise NotImplementedYetError("request_explanation lands in task 7.12")
