"""The committed What if examples (task 11.3, ADR-0033), for the frontend's mocks (task 11.7):
`docs/api/examples/what-if-simulation.sse` (a take-job question answered with the catalog type's
simulation), `what-if-estimate.sse` (a job and a move answered with free-form changes and three AI
estimates) and `what-if-thread.json` (the thread holding both turns).

Built by the views' own mapping (`queries.chat.chat_answer`) from Aleksi's case file in memory, as
the scenario examples are: every amount of a simulation is the scenario engine's for October 2026
with D12's reviewed parameters, the catalog simulation is `scenario-preview.json`'s scenario, the
free-form one is the changes of `tests/engines/scenarios/cases/changes.yaml`'s first case. An
estimate's inputs are Aleksi's rent fact, a reviewed parameter, a simulation's value or a number
in his question; their working is checked by the domain's type. Every id is a uuid5, so the files
are the same each time. The texts are TEST examples, not the assistant's wording.

Rewrite them with
`WRITE_EXAMPLES=1 uv run pytest tests/queries/test_queries_what_if_examples.py`.
"""

import json
import os
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import count
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest
from test_queries_agents_examples import check_sequence, parse_stream
from test_queries_scenarios_examples import REQUEST

from raindeer.api.chat import (
    DONE,
    AnswerPart,
    ChatStreamPart,
    FinishPart,
    StartPart,
    StatusPart,
    StatusUpdate,
    ToolPart,
    ToolResult,
    UserMessage,
    UserMessagePart,
    encode_part,
)
from raindeer.commands._scenarios import typed_inputs
from raindeer.domain.chat import ChatAgent, ChatAnswerContent, ChatAnswerKind, ChatStatus
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    Claim,
    ClaimKind,
    ResolvedSlot,
    ShownClaim,
    SlotUnit,
    TextRun,
    ValueSlot,
)
from raindeer.domain.estimates import (
    CatalogSimulation,
    ChangesSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSimulationSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    StepOperation,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import BenefitCode, ChatRole, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import check_free_changes
from raindeer.domain.statuses import ChatMessageStatus, FactStatus
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import (
    ChangesResult,
    ScenarioResult,
    baseline_from_case,
    free_change_limits,
    run,
    run_changes,
)
from raindeer.evals.rules import personas
from raindeer.evals.rules.support import served_parameters
from raindeer.queries._view import Sourced
from raindeer.queries.chat import (
    ChatAnswer,
    ChatMessageView,
    ChatThreadDetail,
    chat_answer,
)
from raindeer.queries.scenarios import result_citations
from raindeer.scenarios.catalog import scenario_specs

EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
# The demo clock (ADR-0027): 2026-10-05 09:00 in Helsinki; the scenario examples' month.
OCTOBER = date(2026, 10, 1)
AS_OF = date(2026, 10, 5)
ASKED = datetime(2026, 10, 5, 6, 0, tzinfo=UTC)
FIRST_QUESTION = (
    "TEST Jos saisin kokoaikatyön 1 600 euron kuukausipalkalla marraskuusta kolmeksi "
    "kuukaudeksi, miten tukeni muuttuisivat?"
)
SECOND_QUESTION = (
    "TEST Entä jos työ alkaisikin joulukuussa ja muuttaisin tammikuussa Helsinkiin 950 euron "
    "vuokralle, vesimaksu 25 euroa? Paljonko vuokra nousisi, ja mikä ero olisi 12 kuukaudessa, "
    "jos se jatkuisi samana?"
)
# tests/engines/scenarios/cases/changes.yaml: aleksi_takes_a_job_and_moves_to_helsinki.
JOB_AND_MOVE = [
    {
        "fact_key": "income.earned_monthly_gross",
        "value": 1600,
        "first_month": "2026-12-01",
        "months": 3,
    },
    {
        "fact_key": "situation.main",
        "value": "full_time_work",
        "first_month": "2026-12-01",
        "months": 3,
    },
    {"fact_key": "housing.rent_monthly", "value": 950, "first_month": "2027-01-01"},
    {"fact_key": "housing.utilities_monthly", "value": 25, "first_month": "2027-01-01"},
    {"fact_key": "housing.municipality", "value": "091", "first_month": "2027-01-01"},
]
MAX_COSTS = "housing_allowance.max_costs.group_1.persons_1"


def _uuid(name: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"raindeer-test:what-if-examples:{name}")


class _Built:
    """Aleksi's file in memory and the two turns' stored answers."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The scenario examples' ids, so the catalog simulation is `scenario-preview.json`'s.
        numbers = count()
        monkeypatch.setattr(
            personas,
            "new_id",
            lambda: uuid5(NAMESPACE_URL, f"raindeer-test:scenario-examples:{next(numbers)}"),
        )
        persona = personas.PersonaCaseFile("aleksi")
        case = persona.case()
        self.parameters = served_parameters()
        self.baseline = baseline_from_case(case, OCTOBER, self.parameters, REFERENCE_TABLES)
        (self.rent,) = [
            f
            for f in persona.facts
            if f.key == "housing.rent_monthly" and f.status is FactStatus.CONFIRMED
        ]
        self.thread = _uuid("thread")
        self.questions = (_uuid("question-1"), _uuid("question-2"))
        self.answers = (_uuid("answer-1"), _uuid("answer-2"))
        self.catalog = self._catalog()
        self.changes = self._changes()

    def _catalog(self) -> tuple[CatalogSimulation, ScenarioResult]:
        spec = scenario_specs()[ScenarioType.TAKE_JOB]
        inputs = typed_inputs(spec, REQUEST.inputs)
        result = run(spec, inputs, self.baseline, self.parameters, REFERENCE_TABLES)
        simulation = CatalogSimulation(
            id=_uuid("simulation-catalog"),
            type=REQUEST.type,
            inputs=REQUEST.model_dump(mode="json")["inputs"],
            result=result.to_json(),
        )
        return simulation, result

    def _changes(self) -> tuple[ChangesSimulation, ChangesResult]:
        limits = free_change_limits(scenario_specs().values(), REFERENCE_TABLES)
        changes = check_free_changes(JOB_AND_MOVE, limits, OCTOBER)
        result = run_changes(changes, self.baseline, self.parameters, REFERENCE_TABLES)
        simulation = ChangesSimulation(
            id=_uuid("simulation-changes"), changes=changes, result=result.to_json()
        )
        return simulation, result

    def resolved(self) -> dict[tuple[str, str, date], UUID]:
        """Made-up section version ids for the traces, as the scenario examples have them."""
        keys = result_citations(self.catalog[1]) | result_citations(self.changes[1])
        return {key: uuid5(NAMESPACE_URL, f"raindeer-test:{key[0]}:{key[1]}") for key in keys}


# --- the answers ---------------------------------------------------------------------------------


def _slot(
    slot: str, ref: UUID, value: Sourced[Money], unit: SlotUnit | None = None
) -> tuple[ValueSlot, ResolvedSlot]:
    resolved = ResolvedSlot(
        slot=slot,
        ref=ref,
        value=MoneyValue(value=value.value),
        unit=unit,
        provenance=value.provenance,
    )
    return ValueSlot(slot=slot, ref=ref), resolved


def _calculation(
    result: CalculationResult, ref: UUID, before: str, slot: tuple[ValueSlot, ResolvedSlot]
) -> ShownClaim:
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CALCULATION,
            parts=(TextRun(text=before), slot[0], TextRun(text=".")),
            citations=(CalculationCitation(result=result, result_id=ref),),
        ),
        slots=(slot[1],),
    )


def _first_answer(built: _Built, view: ChatAnswer) -> ChatAnswerContent:
    """The take-job question: the catalog simulation and two sentences on its values."""
    simulation, _ = built.catalog
    shown = view.simulations[0].result
    assert shown is not None and shown.total_difference is not None
    november = shown.months[1].benefits[1]
    assert november.benefit is BenefitCode.HOUSING_ALLOWANCE
    assert november.scenario.amount is not None
    claims = (
        _calculation(
            CalculationResult.SIMULATION,
            simulation.id,
            "Kuuden kuukauden aikana tulosi ja tukesi muuttuisivat yhteensä ",
            _slot("simulation.total_difference", simulation.id, shown.total_difference),
        ),
        _calculation(
            CalculationResult.SIMULATION,
            simulation.id,
            "Marraskuussa asumistukesi olisi ",
            _slot(
                "simulation.m2.housing_allowance.scenario",
                simulation.id,
                november.scenario.amount,
                SlotUnit.EUR_PER_MONTH,
            ),
        ),
    )
    return ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=claims,
        removed_claims=1,
        simulations=(simulation,),
        as_of=AS_OF,
    )


def _message_input(name: str, euros: int, unit: QuantityUnit, built: _Built) -> EstimateInput:
    return EstimateInput(
        name=name,
        value=Decimal(euros),
        unit=unit,
        source=EstimateMessageSource(message_id=built.questions[1]),
    )


def _estimates(built: _Built) -> tuple[Estimate, Estimate, Estimate]:
    simulation, result = built.changes
    rent = built.rent.value
    assert isinstance(rent, MoneyValue)
    current_rent = EstimateInput(
        name="current_rent",
        value=Decimal(rent.value.cents) / 100,
        unit=QuantityUnit.EUR_PER_MONTH,
        source=EstimateCaseSource(object=ObjectRef(type=ObjectType.FACT, id=built.rent.id)),
    )
    new_rent = _message_input("new_rent", 950, QuantityUnit.EUR_PER_MONTH, built)
    rise = Decimal(950) - current_rent.value
    rent_rise = Estimate(
        id=_uuid("estimate-rent-rise"),
        subject=(
            TextRun(text="Kuinka paljon enemmän vuokraa maksaisit kuukaudessa muuton jälkeen"),
        ),
        unit=EstimateUnit.EUR_PER_MONTH,
        amount=Money(cents=int(rise * 100)),
        inputs=(new_rent, current_rent),
        steps=(
            EstimateStep(
                name="rise",
                operation=StepOperation.SUBTRACT,
                operands=("new_rent", "current_rent"),
                result=rise,
                unit=QuantityUnit.EUR_PER_MONTH,
            ),
        ),
        assumptions=(TextRun(text="Nykyinen vuokra pysyy ennallaan muuttoon asti."),),
    )
    sixth = result.months[5].total_difference
    assert sixth is not None
    sixth_month = EstimateInput(
        name="sixth_month",
        value=Decimal(sixth.cents) / 100,
        unit=QuantityUnit.EUR_PER_MONTH,
        source=EstimateSimulationSource(
            simulation_id=simulation.id, slot="simulation.m6.total_difference"
        ),
    )
    year = sixth_month.value * 12
    over_a_year = Estimate(
        id=_uuid("estimate-over-a-year"),
        subject=(
            TextRun(text="Ero kahdentoista kuukauden ajalta, jos kuudennen kuukauden ero jatkuisi"),
        ),
        unit=EstimateUnit.EUR,
        amount=Money(cents=int(year.quantize(Decimal("0.01")) * 100)),
        inputs=(sixth_month, _message_input("months", 12, QuantityUnit.MONTHS, built)),
        steps=(
            EstimateStep(
                name="year",
                operation=StepOperation.MULTIPLY,
                operands=("sixth_month", "months"),
                result=year,
                unit=QuantityUnit.EUR,
            ),
            EstimateStep(
                name="rounded",
                operation=StepOperation.ROUND,
                operands=("year",),
                places=2,
                result=year.quantize(Decimal("0.01")),
                unit=QuantityUnit.EUR,
            ),
        ),
        assumptions=(
            TextRun(
                text="Tulot, vuokra ja tukien säännöt pysyvät samoina kuin kuudennessa kuussa."
            ),
            TextRun(text="Laskelma ei ota huomioon veroja."),
        ),
    )
    (served,) = [
        p
        for p in built.parameters
        if p.name == MAX_COSTS
        and p.valid_from <= AS_OF
        and (p.valid_to is None or p.valid_to > AS_OF)
    ]
    max_costs = EstimateInput(
        name="max_costs",
        value=served.value,
        unit=QuantityUnit.EUR_PER_MONTH,
        source=EstimateParameterSource(
            name=served.name,
            value=served.value,
            unit=served.unit,
            valid_from=served.valid_from,
            valid_to=served.valid_to,
            source=served.source,
        ),
    )
    above = Decimal(950) - served.value
    above_max = Estimate(
        id=_uuid("estimate-above-max-costs"),
        subject=(
            TextRun(
                text="Kuinka paljon uusi vuokra ylittäisi yhden hengen enimmäisasumismenot "
                "Helsingissä"
            ),
        ),
        unit=EstimateUnit.EUR_PER_MONTH,
        amount=Money(cents=int(above * 100)),
        inputs=(new_rent, max_costs),
        steps=(
            EstimateStep(
                name="above",
                operation=StepOperation.SUBTRACT,
                operands=("new_rent", "max_costs"),
                result=above,
                unit=QuantityUnit.EUR_PER_MONTH,
            ),
        ),
        assumptions=(
            TextRun(text="Enimmäisasumismenot pysyvät ensi vuonna samoina."),
            TextRun(text="Vesimaksu jätetään laskelmasta pois."),
        ),
    )
    return rent_rise, over_a_year, above_max


def _second_answer(built: _Built, view: ChatAnswer) -> ChatAnswerContent:
    """The job and the move: the free-form simulation, three estimates and a sentence on each."""
    simulation, _ = built.changes
    shown = view.simulations[0].result
    assert shown is not None and shown.total_difference is not None
    estimates = _estimates(built)
    rent_rise, over_a_year, above_max = estimates

    def estimated(estimate: Estimate, unit: SlotUnit | None) -> tuple[ValueSlot, ResolvedSlot]:
        value = Sourced[Money](value=estimate.amount, provenance=ProvenanceKind.AI_ESTIMATE)
        return _slot("estimate.value", estimate.id, value, unit)

    claims = (
        _calculation(
            CalculationResult.SIMULATION,
            simulation.id,
            "Työ ja muutto yhdessä muuttaisivat tulojasi ja tukiasi kuuden kuukauden aikana ",
            _slot("simulation.total_difference", simulation.id, shown.total_difference),
        ),
        _calculation(
            CalculationResult.ESTIMATE,
            rent_rise.id,
            "Vuokrasi nousisi muuton jälkeen arviolta ",
            estimated(rent_rise, SlotUnit.EUR_PER_MONTH),
        ),
        _calculation(
            CalculationResult.ESTIMATE,
            over_a_year.id,
            "Jos kuudennen kuukauden ero jatkuisi samana, ero olisi vuodessa arviolta ",
            estimated(over_a_year, None),
        ),
        _calculation(
            CalculationResult.ESTIMATE,
            above_max.id,
            "Uusi vuokra ylittäisi yhden hengen enimmäisasumismenot arviolta ",
            estimated(above_max, SlotUnit.EUR_PER_MONTH),
        ),
    )
    return ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=claims,
        removed_claims=1,
        simulations=(simulation,),
        estimates=estimates,
        as_of=AS_OF,
    )


def _view(built: _Built, content: ChatAnswerContent) -> ChatAnswer:
    results = [
        built.catalog[1] if s.id == built.catalog[0].id else built.changes[1]
        for s in content.simulations
    ]
    return chat_answer(content, results, {}, built.resolved())


def _answers(built: _Built) -> tuple[ChatAnswer, ChatAnswer]:
    # The claims read the served values, so each answer is viewed once without them first.
    first_bare = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER, simulations=(built.catalog[0],), as_of=AS_OF
    )
    second_bare = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER, simulations=(built.changes[0],), as_of=AS_OF
    )
    first = _first_answer(built, _view(built, first_bare))
    second = _second_answer(built, _view(built, second_bare))
    return _view(built, first), _view(built, second)


# --- the files -----------------------------------------------------------------------------------


def _stream(
    built: _Built, turn: int, tools: list[tuple[str, list[ObjectRef]]], answer: ChatAnswer
) -> bytes:
    parts: list[ChatStreamPart] = [
        StartPart(messageId=built.answers[turn]),
        UserMessagePart(data=UserMessage(message_id=built.questions[turn], thread_id=built.thread)),
        StatusPart(data=StatusUpdate(status=ChatStatus.THINKING)),
        *(
            ToolPart(id=f"call-{n}", data=ToolResult(name=name, objects=objects))
            for n, (name, objects) in enumerate(tools, start=1)
        ),
        StatusPart(data=StatusUpdate(status=ChatStatus.CHECKING)),
        AnswerPart(data=answer),
        FinishPart(),
    ]
    return b"".join(encode_part(part) for part in parts) + DONE


def _thread(built: _Built, answers: tuple[ChatAnswer, ChatAnswer]) -> ChatThreadDetail:
    messages: list[ChatMessageView] = []
    texts = (FIRST_QUESTION, SECOND_QUESTION)
    for turn in (0, 1):
        asked = ASKED.replace(minute=5 * turn)
        messages.append(
            ChatMessageView(
                id=built.questions[turn],
                role=ChatRole.USER,
                status=ChatMessageStatus.COMPLETE,
                text=texts[turn],
                answer=None,
                created_at=asked,
            )
        )
        messages.append(
            ChatMessageView(
                id=built.answers[turn],
                role=ChatRole.ASSISTANT,
                status=ChatMessageStatus.COMPLETE,
                text=None,
                answer=answers[turn],
                created_at=asked.replace(second=30),
            )
        )
    return ChatThreadDetail(
        id=built.thread, context_object=None, agent=ChatAgent.WHAT_IF, messages=messages
    )


def _files(built: _Built) -> dict[str, bytes]:
    first, second = _answers(built)
    rent = ObjectRef(type=ObjectType.FACT, id=built.rent.id)
    thread = _thread(built, (first, second))
    return {
        "what-if-simulation.sse": _stream(built, 0, [("preview_scenario", [])], first),
        "what-if-estimate.sse": _stream(
            built,
            1,
            [("list_facts", [rent]), ("simulate_changes", []), ("get_parameters", [])],
            second,
        ),
        "what-if-thread.json": (
            json.dumps(thread.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
        ).encode(),
    }


def test_the_committed_examples_are_what_the_views_build_from_aleksis_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    files = _files(_Built(monkeypatch))
    if os.environ.get("WRITE_EXAMPLES"):
        for name, built in files.items():
            (EXAMPLES / name).write_bytes(built)

    for name, built in files.items():
        assert (EXAMPLES / name).read_bytes() == built, f"{name}: rerun with WRITE_EXAMPLES=1"


def test_the_streams_are_turns_of_the_thread() -> None:
    thread = ChatThreadDetail.model_validate_json((EXAMPLES / "what-if-thread.json").read_bytes())
    for turn, name in enumerate(("what-if-simulation.sse", "what-if-estimate.sse")):
        parts = parse_stream((EXAMPLES / name).read_bytes())
        check_sequence(parts)
        answer = parts[-2]
        assert answer.type == "data-answer"
        assert thread.messages[2 * turn + 1].answer == answer.data


def test_the_catalog_simulation_is_the_preview_example() -> None:
    # The form opens with these inputs, and the result is the preview's for them (task 6.11).
    thread = json.loads((EXAMPLES / "what-if-thread.json").read_text(encoding="utf-8"))
    preview = json.loads((EXAMPLES / "scenario-preview.json").read_text(encoding="utf-8"))
    (simulation,) = thread["messages"][1]["answer"]["simulations"]
    assert simulation["kind"] == "catalog"
    assert simulation["inputs"] == REQUEST.model_dump(mode="json")["inputs"]
    assert simulation["result"] == preview


def test_the_examples_cover_every_part_of_the_contract() -> None:
    thread = ChatThreadDetail.model_validate_json((EXAMPLES / "what-if-thread.json").read_bytes())
    answers = [m.answer for m in thread.messages if m.answer is not None]
    simulations = [s for a in answers for s in a.simulations]
    estimates = [e for a in answers for e in a.estimates]
    assert {s.kind for s in simulations} == {"catalog", "changes"}
    assert {i.source.type for e in estimates for i in e.inputs} == {
        "case",
        "parameter",
        "message",
        "simulation",
    }
    assert {s.operation for e in estimates for s in e.steps} >= {
        StepOperation.SUBTRACT,
        StepOperation.MULTIPLY,
        StepOperation.ROUND,
    }
    assert all(e.assumptions for e in estimates)
    assert all(e.amount.provenance is ProvenanceKind.AI_ESTIMATE for e in estimates)
    assert all(a.removed_claims for a in answers)
    for answer in answers:
        for claim in answer.claims:
            assert claim.kind is ClaimKind.CALCULATION
            for part in claim.parts:
                if isinstance(part, TextRun):
                    assert not any(char.isnumeric() for char in part.text)
