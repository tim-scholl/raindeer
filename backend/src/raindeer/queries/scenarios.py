"""GET /v1/scenarios: saved what-if scenarios.

Inputs and results are left out until the scenario specs give them types (phase 6); until then
no command saves scenarios and the list is empty.
"""

from uuid import UUID

from pydantic import AwareDatetime

from raindeer.db.repositories import ScenarioRepository
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.statuses import ScenarioStatus
from raindeer.queries._view import ViewContext, ViewModel


class ScenarioItem(ViewModel):
    id: UUID
    type: ScenarioType
    status: ScenarioStatus
    rules_version: str
    created_at: AwareDatetime


class ScenariosView(ViewModel):
    scenarios: list[ScenarioItem]


async def load_scenarios(ctx: ViewContext) -> ScenariosView:
    """Newest first."""
    scenarios = await ctx.repo(ScenarioRepository).list()
    return ScenariosView(
        scenarios=[
            ScenarioItem(
                id=s.id,
                type=s.type,
                status=s.status,
                rules_version=s.rules_version,
                created_at=s.created_at,
            )
            for s in reversed(scenarios)
        ]
    )
