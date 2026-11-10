"""save_scenario: the user keeps a What if scenario (user only, D18; ADR-0029).

The inputs are checked against the type's catalog spec and the scenario computed for six months
from the current month (`_scenarios.compute_scenario`); inputs and result are stored encrypted
with the rules version, status `saved`. The result is a snapshot: a later recomputation of the
benefits doesn't change it (D21).
"""

from collections.abc import Sequence

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import CommandContext, InvalidInputError, command
from raindeer.commands._scenarios import ScenarioRequest, ScenarioRequestError, compute_scenario
from raindeer.db.repositories import ScenarioRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Scenario
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import ScenarioStatus

_NAME = "save_scenario"


class SaveScenario(ScenarioRequest):
    """A scenario type and its inputs, as for the preview."""


@command(_NAME, input=SaveScenario, actors={ActorKind.USER})
async def save_scenario(ctx: CommandContext, input: SaveScenario) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    try:
        result = await compute_scenario(ctx.session, ctx.cipher, input, ctx.today)
    except ScenarioRequestError as error:
        raise InvalidInputError(_NAME, [{"loc": error.loc, "type": error.type}]) from None
    scenario = Scenario(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        type=input.type,
        # As sent: money in cents, months as ISO dates.
        inputs=input.model_dump(mode="json")["inputs"],
        results=result.to_json(),
        rules_version=result.rules_version,
        status=ScenarioStatus.SAVED,
    )
    await ScenarioRepository(ctx.session, ctx.cipher).add(scenario)
    return [ResultRef(type=ObjectType.SCENARIO, id=scenario.id, status=scenario.status.value)]
