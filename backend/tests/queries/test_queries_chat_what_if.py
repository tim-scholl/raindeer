"""The What if contract over HTTP (ADR-0033, task 11.3): `POST /v1/chat` takes `agent` and
answers 501 for `what_if` until task 11.6; `GET /v1/chat/threads` filters by agent; the thread view
serves an answer's simulations as the scenario views serve a result, and its estimates with their
inputs' sources inline. The fixed clock is 29.9.2026. TEST values, a synthetic household."""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import Seeder, register

from corpus_support import seed_rule_parameters, seed_section_version
from raindeer.commands._benefits import read_case_file
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.commands._scenarios import ScenarioRequest, compute_scenario
from raindeer.commands.record_chat_answer import CHAT_AGENT
from raindeer.db.repositories import ChatMessageRepository, FactRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.chat import ChatAnswerContent, ChatAnswerKind
from raindeer.domain.claims import (
    CalculationCitation,
    CalculationResult,
    Claim,
    ClaimKind,
    ResolvedSlot,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.corpus import CorpusParameterSource, ParameterUnit
from raindeer.domain.estimates import (
    CatalogSimulation,
    ChangesSimulation,
    Estimate,
    EstimateCaseSource,
    EstimateInput,
    EstimateMessageSource,
    EstimateParameterSource,
    EstimateSectionSource,
    EstimateSimulationSource,
    EstimateStep,
    EstimateUnit,
    QuantityUnit,
    StepOperation,
)
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.scenarios import FreeChange
from raindeer.domain.values import CodeValue, IntegerValue, Money, MoneyValue
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import baseline_from_case, run_changes
from raindeer.queries._view import open_view
from raindeer.queries.benefits import resolve_citations
from raindeer.queries.chat import ChatThreadDetail
from raindeer.queries.scenarios import changes_result_view, result_citations

SEPTEMBER = date(2026, 9, 1)
TAKE_JOB = {
    "type": "take_job",
    "inputs": {
        "gross_monthly_pay": {"cents": 160_000, "currency": "EUR"},
        "work_time": "full_time",
        "start_month": "2026-10-01",
        "duration": "three_months",
        "replaces_current_job": True,
    },
}
QUESTION = "TEST Jos otan työn lokakuusta ja alivuokralainen maksaa 300 euroa, mitä jää?"


async def _home(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    """One adult renting in Tampere for 780 EUR with 25 EUR utilities, unemployed, with 800 EUR
    of September wages; D12's reviewed parameters."""
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    user_id = await register(services)
    seed = Seeder(services, user_id)
    for key, value in {
        "household.adults": IntegerValue(value=1),
        "household.children": IntegerValue(value=0),
        "housing.rent_monthly": MoneyValue(value=Money(cents=78_000)),
        "housing.utilities_monthly": MoneyValue(value=Money(cents=2_500)),
        "housing.municipality": CodeValue(value="837"),
        "situation.main": CodeValue(value="unemployed"),
    }.items():
        await seed.add(
            FactRepository,
            Fact,
            key=key,
            value=value,
            status="confirmed",
            source_type=ProvenanceKind.USER,
        )
    await seed.add(
        FactRepository,
        Fact,
        key="income.earned_monthly_gross",
        value=MoneyValue(value=Money(cents=80_000)),
        valid_from=SEPTEMBER,
        valid_to=date(2026, 9, 30),
        status="confirmed",
        source_type=ProvenanceKind.USER,
    )
    sign_in(user_id)
    return user_id


async def _ask(services: CommandServices, user_id: UUID, turn: UUID, agent: str) -> UUID:
    result = await dispatch(
        services,
        "post_chat_message",
        {"message": QUESTION, "locale": "fi", "agent": agent},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=turn,
    )
    (ref,) = result.objects
    return ref.id


async def _record(
    services: CommandServices, user_id: UUID, turn: UUID, question: UUID, answer: ChatAnswerContent
) -> None:
    await dispatch(
        services,
        "record_chat_answer",
        {
            "message_id": str(new_id()),
            "question_id": str(question),
            "outcome": answer.model_dump(mode="json"),
            "verifier_alias": "raindeer-verify",
        },
        actor=Actor.system(CHAT_AGENT),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=turn,
    )


async def _simulations(
    services: CommandServices, user_id: UUID
) -> tuple[CatalogSimulation, ChangesSimulation, dict[str, Any]]:
    """The take-job scenario and a move to Helsinki as free-form changes, as the engine computes
    them now; and the free-form result as the scenario views would serve it."""
    move = (
        FreeChange(
            fact_key="housing.rent_monthly",
            value=MoneyValue(value=Money(cents=95_000)),
            first_month=date(2026, 11, 1),
        ),
        FreeChange(
            fact_key="housing.municipality",
            value=CodeValue(value="091"),
            first_month=date(2026, 11, 1),
        ),
    )
    async with open_view(services, user_id) as ctx:
        request = ScenarioRequest.model_validate(TAKE_JOB)
        catalog = await compute_scenario(ctx.session, ctx.cipher, request, ctx.today)
        case = await read_case_file(ctx.session, ctx.cipher)
        parameters = await CorpusRepository(ctx.session).reviewed_parameter_periods()
        baseline = baseline_from_case(case, ctx.today.replace(day=1), parameters, REFERENCE_TABLES)
        changes = run_changes(move, baseline, parameters, REFERENCE_TABLES)
        resolved = await resolve_citations(ctx, result_citations(changes))
    served = changes_result_view(changes, resolved).model_dump(mode="json")
    return (
        CatalogSimulation(
            id=new_id(),
            type=request.type,
            inputs=request.model_dump(mode="json")["inputs"],
            result=catalog.to_json(),
        ),
        ChangesSimulation(id=new_id(), changes=move, result=changes.to_json()),
        served,
    )


def _estimate(
    question: UUID, rent_fact: UUID, section: UUID, simulation: CatalogSimulation
) -> Estimate:
    """Every kind of source: the rent fact, a parameter, a section, the question, a simulation."""
    parameter = EstimateParameterSource(
        name="test.migration_share",
        value=Decimal(50),
        unit=ParameterUnit.PERCENT,
        valid_from=date(2026, 1, 1),
        source=CorpusParameterSource(section_version_id=section),
    )
    inputs = (
        EstimateInput(
            name="rent",
            value=Decimal(780),
            unit=QuantityUnit.EUR_PER_MONTH,
            source=EstimateCaseSource(object=ObjectRef(type=ObjectType.FACT, id=rent_fact)),
        ),
        EstimateInput(
            name="subtenant",
            value=Decimal(300),
            unit=QuantityUnit.EUR_PER_MONTH,
            source=EstimateMessageSource(message_id=question),
        ),
        EstimateInput(name="share", value=Decimal(50), unit=QuantityUnit.PERCENT, source=parameter),
        EstimateInput(
            name="days",
            value=Decimal(2),
            unit=QuantityUnit.NUMBER,
            source=EstimateSectionSource(section_version_id=section),
        ),
        EstimateInput(
            name="difference",
            value=Decimal(0),
            unit=QuantityUnit.EUR,
            source=EstimateSimulationSource(
                simulation_id=simulation.id, slot="simulation.total_difference"
            ),
        ),
    )
    steps = (
        EstimateStep(
            name="own",
            operation=StepOperation.SUBTRACT,
            operands=("rent", "subtenant"),
            result=Decimal(480),
        ),
        EstimateStep(
            name="half",
            operation=StepOperation.MULTIPLY,
            operands=("own", "share"),
            result=Decimal(240),
        ),
        EstimateStep(
            name="total",
            operation=StepOperation.ADD,
            operands=("half", "difference"),
            result=Decimal(240),
            unit=QuantityUnit.EUR_PER_MONTH,
        ),
    )
    return Estimate(
        id=new_id(),
        subject=(TextRun(text="TEST Puolet omasta osuudestasi vuokrasta"),),
        unit=EstimateUnit.EUR_PER_MONTH,
        amount=Money(cents=24_000),
        inputs=inputs,
        steps=steps,
        assumptions=(TextRun(text="TEST Vuokra pysyy ennallaan."),),
    )


def _claim(estimate: Estimate) -> ShownClaim:
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CALCULATION,
            parts=(TextRun(text="TEST Arvio: "), ValueSlot(slot="estimate.value", ref=estimate.id)),
            citations=(
                CalculationCitation(result=CalculationResult.ESTIMATE, result_id=estimate.id),
            ),
        ),
        slots=(
            ResolvedSlot(
                slot="estimate.value",
                ref=estimate.id,
                value=MoneyValue(value=estimate.amount),
                provenance=ProvenanceKind.AI_ESTIMATE,
            ),
        ),
    )


@pytest.fixture
async def home(services: CommandServices, sign_in: Callable[[UUID], None]) -> UUID:
    return await _home(services, sign_in)


async def test_the_what_if_agent_answers_501_until_its_task_lands_and_stores_nothing(
    client: httpx.AsyncClient, services: CommandServices, home: UUID
) -> None:
    response = await client.post(
        "/v1/chat",
        json={"message": QUESTION, "locale": "fi", "agent": "what_if"},
        headers={"Idempotency-Key": str(new_id())},
    )

    assert (response.status_code, response.json()) == (501, {"detail": "not_implemented"})
    async with open_view(services, home) as ctx:
        assert await ctx.repo(ChatMessageRepository).list() == []


async def test_an_unknown_agent_is_422(client: httpx.AsyncClient, home: UUID) -> None:
    response = await client.post(
        "/v1/chat",
        json={"message": QUESTION, "locale": "fi", "agent": "drafter"},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == [{"loc": ["body", "agent"], "type": "enum"}]


async def test_the_thread_view_serves_simulations_and_estimates_and_threads_filter_by_agent(
    client: httpx.AsyncClient, services: CommandServices, home: UUID
) -> None:
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, key="15")
    async with open_view(services, home) as ctx:
        rent = next(
            f for f in await ctx.repo(FactRepository).list() if f.key.startswith("housing.rent")
        )
    catalog, changes, served_changes = await _simulations(services, home)
    chat_turn, what_if_turn = new_id(), new_id()
    chat_question = await _ask(services, home, chat_turn, "chat")
    question = await _ask(services, home, what_if_turn, "what_if")
    estimate = _estimate(question, rent.id, section.id, catalog)
    answer = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=(_claim(estimate),),
        removed_claims=1,
        simulations=(catalog, changes),
        estimates=(estimate,),
        as_of=date(2026, 9, 29),
    )
    await _record(services, home, what_if_turn, question, answer)
    async with open_view(services, home) as ctx:
        stored = [m for m in await ctx.repo(ChatMessageRepository).list() if m.id == question]
    (what_if_thread,) = {m.thread_id for m in stored}

    listed = (await client.get("/v1/chat/threads", params={"agent": "what_if"})).json()
    chats = (await client.get("/v1/chat/threads", params={"agent": "chat"})).json()
    every = (await client.get("/v1/chat/threads")).json()
    detail = (await client.get(f"/v1/chat/threads/{what_if_thread}")).json()
    preview = (await client.post("/v1/scenarios/preview", json=TAKE_JOB)).json()

    assert [(t["id"], t["agent"]) for t in listed["threads"]] == [(str(what_if_thread), "what_if")]
    assert [t["agent"] for t in chats["threads"]] == ["chat"]
    assert len(every["threads"]) == 2 and chat_question != question
    view = ChatThreadDetail.model_validate(detail)
    assert view.agent.value == "what_if" and view.context_object is None
    shown = detail["messages"][1]["answer"]
    assert shown["removed_claims"] == 1
    # A catalog simulation as the preview serves the same inputs, with the inputs for the form.
    first, second = shown["simulations"]
    assert (first["kind"], first["type"], first["inputs"]) == (
        "catalog",
        "take_job",
        TAKE_JOB["inputs"],
    )
    assert first["result"] == preview
    assert (second["kind"], second["result"]) == ("changes", served_changes)
    assert [c["fact_key"] for c in second["result"]["changes"]] == [
        "housing.rent_monthly",
        "housing.municipality",
    ]
    # The estimate: an AI estimate, its working, and each input's source inline.
    (served,) = shown["estimates"]
    assert served["amount"] == {
        "value": {"cents": 24_000, "currency": "EUR"},
        "provenance": "ai_estimate",
    }
    assert [step["result"] for step in served["steps"]] == ["480", "240", "240"]
    sources = {item["name"]: item["source"] for item in served["inputs"]}
    assert sources["rent"] == {
        "type": "case",
        "object": {"type": "fact", "id": str(rent.id)},
        "field": None,
    }
    assert sources["subtenant"] == {"type": "message", "message_id": str(question)}
    assert sources["share"]["source"] == {
        "kind": "corpus",
        "section_version_id": str(section.id),
    }
    assert {k: sources["days"][k] for k in ("statute_id", "label", "as_of")} == {
        "statute_id": "938/2014",
        "label": "15 §",
        "as_of": "2026-09-29",
    }
    assert sources["difference"]["simulation_id"] == str(catalog.id)
    # The claim on it cites the estimate, and its value is an AI estimate.
    (claim,) = shown["claims"]
    assert claim["kind"] == "calculation"
    assert claim["citations"] == [
        {"type": "calculation", "result": "estimate", "result_id": str(estimate.id)}
    ]
    assert claim["parts"][1]["provenance"] == "ai_estimate"
