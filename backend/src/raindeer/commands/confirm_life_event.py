"""confirm_life_event: a saved scenario has happened (user only, D18; ADR-0029).

`saved` -> `confirmed`; the changes the saved result lists (what the user saw) become confirmed
facts told by the user (`_scenarios.write_life_event`). Then the benefits are recomputed and,
when income changed, the cross-check runs (ADR-0016), after commit. Refused with 409: a confirmed
scenario (`invalid_transition`), a result with a change starting in a past month
(`stale_result`: preview and save again), and a change of a fact that isn't monthly before its
first month (`not_started`; task 6.11 review). No obligation is created (D21).
"""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from pydantic import ValidationError

from raindeer.commands._case import lock_case_file, touched_at
from raindeer.commands._crosscheck import is_income_key, request_crosscheck
from raindeer.commands._facts import request_recomputation
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    LifeEventNotStartedError,
    StaleScenarioError,
    command,
)
from raindeer.commands._scenarios import write_life_event
from raindeer.db.repositories import NotFoundError, ScenarioRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.fact_keys import fact_key
from raindeer.domain.lifecycles import SCENARIO_LIFECYCLE
from raindeer.domain.models import Scenario
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import ScenarioStatus
from raindeer.engines.scenarios import ScenarioResult

_NAME = "confirm_life_event"


class ConfirmLifeEvent(CommandInput):
    scenario_id: UUID


def _result(scenario: Scenario) -> ScenarioResult:
    try:
        return ScenarioResult.model_validate(scenario.results)
    except ValidationError:
        # `from None`: the error quotes the stored values.
        raise InvalidInputError(
            _NAME, [{"loc": ["scenario_id"], "type": "unreadable_result"}]
        ) from None


def _check_confirmable(result: ScenarioResult, current_month: date) -> None:
    """A change starting in a past month would write facts for months gone by: out of date. A
    change of a fact that isn't monthly can be confirmed once its first month has started
    (owner and orchestrator, task 6.11 review)."""
    if any(change.first_month < current_month for change in result.changes):
        raise StaleScenarioError("a change starts in a past month")
    if any(
        not fact_key(change.fact_key).periodic and change.first_month > current_month
        for change in result.changes
    ):
        raise LifeEventNotStartedError("a change starts in a later month")


@command(_NAME, input=ConfirmLifeEvent, actors={ActorKind.USER})
async def confirm_life_event(ctx: CommandContext, input: ConfirmLifeEvent) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    scenarios = ScenarioRepository(ctx.session, ctx.cipher)
    scenario = await scenarios.get_for_update(input.scenario_id)
    if scenario is None:
        raise NotFoundError(f"no scenario {input.scenario_id} for this user")
    status = SCENARIO_LIFECYCLE.transition(scenario.status, ScenarioStatus.CONFIRMED)
    result = _result(scenario)
    _check_confirmable(result, ctx.today.replace(day=1))
    refs = await write_life_event(ctx, result.changes)
    confirmed = scenario.evolve(status=status, updated_at=touched_at(ctx, scenario))
    await scenarios.update(confirmed)
    request_recomputation(ctx)
    if any(is_income_key(change.fact_key) for change in result.changes):
        request_crosscheck(ctx)
    return [*refs, ResultRef(type=ObjectType.SCENARIO, id=confirmed.id, status=status.value)]
