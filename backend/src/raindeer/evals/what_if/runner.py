"""The What if eval's runner (task 11.8): each case asked as 11.6's recorded turns are, and what
the metrics check it against.

Per case, in the caller's transaction: the persona seeded afresh; on the seeded file, before any
model is asked, an engine case's expected result as the preview computes it (a catalog case) or
`run_changes` on its changes (a combined case), which must give the case file's `differences`;
then the question stored in a What if thread on the persona's seeding day and the turn run
(`chat_cases.ask_case`), and the stored decisions and deadlines the turn's slots may name. A
spent budget or an unavailable model stops the run (`ModelsStoppedError`): no case's failure.
"""

from collections.abc import Callable, Sequence
from datetime import date
from typing import Final
from uuid import UUID

from raindeer.agents.claims import SlotSources
from raindeer.agents.verifier import load_slot_sources
from raindeer.commands._benefits import read_case_file
from raindeer.commands._framework import CommandServices
from raindeer.commands._scenarios import ScenarioRequestError, compute_scenario
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.chat import ChatErrorCode, ChatFailure
from raindeer.domain.scenarios import ChangeRefusal, ScenarioInputError
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    run_changes,
)
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.wired import ModelsStoppedError, SetMismatchError
from raindeer.evals.seed import load_persona
from raindeer.evals.what_if.chat_cases import ask_case, models_of
from raindeer.evals.what_if.questions import (
    CatalogCase,
    CombinedCase,
    WhatIfQuestion,
    differences,
    free_changes,
    scenario_request,
    what_if_case,
)
from raindeer.evals.what_if.runs import CaseRun
from raindeer.evals.what_if.written import CaseTally
from raindeer.llm.client import LlmClient
from raindeer.queries._view import open_view

__all__ = [
    "ClientFor",
    "ModelsStoppedError",
    "SetMismatchError",
    "check_expected",
    "expected_result",
    "run_case",
    "run_cases",
]

# The chat errors that stop the eval instead of failing a turn, as in the agent eval.
_STOPPING: Final = {ChatErrorCode.BUDGET_EXCEEDED, ChatErrorCode.MODEL_UNAVAILABLE}

# A client for the case's turn, its transport passing the tally (`CaseTally.transport`); the
# runner closes it.
type ClientFor = Callable[[str, CaseTally], LlmClient]


async def run_cases(
    services: CommandServices,
    cases: Sequence[WhatIfQuestion],
    client_for: ClientFor,
    on_case: Callable[[CaseRun], None] | None = None,
) -> list[CaseRun]:
    """Raises ModelsStoppedError, SetMismatchError and a replay's CassetteMissError."""
    runs: list[CaseRun] = []
    for case in cases:
        tally = CaseTally()
        async with client_for(case.id, tally) as llm:
            run = await run_case(services, case, llm, tally)
        if on_case is not None:
            on_case(run)
        runs.append(run)
    return runs


async def run_case(
    services: CommandServices, case: WhatIfQuestion, llm: LlmClient, tally: CaseTally
) -> CaseRun:
    persona = load_persona(case.persona)
    expected: list[ScenarioResult | ChangesResult | None] = []

    async def check(on_day: CommandServices, user_id: UUID) -> None:
        # On the seeded file, before any model is asked: a case file that doesn't match it
        # stops the run without a call.
        result = await expected_result(on_day, user_id, case, persona.seeded_on)
        check_expected(case, result)
        expected.append(result)

    asked = await ask_case(services, what_if_case(case), models_of(llm), check)
    outcome = asked.recorded.outcome
    if isinstance(outcome, ChatFailure) and outcome.error in _STOPPING:
        raise ModelsStoppedError(case.id, outcome.error.value)
    on_day = on_seeding_day(services, persona)
    evidence = asked.recorded.evidence
    sources = (
        SlotSources(decisions={}, deadlines={})
        if evidence is None
        else await load_slot_sources(on_day, asked.user_id, evidence)
    )
    return CaseRun(
        case=case,
        recorded=asked.recorded,
        expected=expected[0],
        sources=sources,
        rows_before=asked.rows_before,
        rows_after=asked.rows_after,
        usage=tally.usage,
        written=tuple(tally.written),
    )


async def expected_result(
    services: CommandServices, user_id: UUID, case: WhatIfQuestion, today: date
) -> ScenarioResult | ChangesResult | None:
    """An engine case's result on the seeded case file, as the assistant's tools compute it:
    the preview on its inputs, or `run_changes` on its changes; None for the other cases.
    Raises SetMismatchError when the engine refuses the case's inputs or changes."""
    if not isinstance(case, CatalogCase | CombinedCase):
        return None
    try:
        async with open_view(services, user_id) as view:
            if isinstance(case, CatalogCase):
                request = scenario_request(case)
                return await compute_scenario(view.session, view.cipher, request, today)
            case_file = await read_case_file(view.session, view.cipher)
            parameters = await CorpusRepository(view.session).reviewed_parameter_periods()
            baseline = baseline_from_case(
                case_file, today.replace(day=1), parameters, REFERENCE_TABLES
            )
            changes = free_changes(case, baseline.current_month)
            return run_changes(changes, baseline, parameters, REFERENCE_TABLES)
    except (ScenarioRequestError, ScenarioInputError, ChangeRefusal) as error:
        raise SetMismatchError(
            f"{case.id}: the engine refuses the expected case: {error}"
        ) from None


def check_expected(case: WhatIfQuestion, result: ScenarioResult | ChangesResult | None) -> None:
    """Raises SetMismatchError when the seeded case file gives other months than the case file
    says."""
    if result is None or not isinstance(case, CatalogCase | CombinedCase):
        return
    found = differences(result)
    if found != case.expected.differences:
        raise SetMismatchError(
            f"{case.id}: the seeded case file gives {list(found)}, the case file says "
            f"{list(case.expected.differences)}"
        )
