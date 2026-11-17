"""The What if assistant and its turn against a scripted model (ADR-0033, task 11.6): the scope
check, the case file loaded first, the tool loop on the scenario tools, the claims and estimates
written, checked and judged, what the answer holds and what is recorded. Replayed real runs are in
test_agents_what_if_cassettes.py; the HTTP stream in tests/queries/test_queries_chat.py."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

import httpx2
import pytest
from agent_support import completion, tool_call
from chat_support import seed_aleksi, text, tool_results
from pydantic import SecretStr

from corpus.fakes import FakeEmbedder, FakeReranker
from corpus_support import seed_rule_parameters
from raindeer.agents.chat import ChatEvents, ChatModels, ChatTurn, chat_tools
from raindeer.agents.claims import ClaimRefusal
from raindeer.agents.estimates import EstimateRefusal
from raindeer.agents.referrals import load_referrals
from raindeer.agents.tools import SCENARIO_TOOLS
from raindeer.agents.what_if import (
    STEP_LIMIT,
    WHAT_IF_TOOLS,
    answer_prompt,
    estimate_id,
    route_prompt,
    run_turn,
)
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import (
    BenefitRepository,
    ChatMessageRepository,
    DeadlineRepository,
    EventRepository,
    FactRepository,
    FindingRepository,
    ScenarioRepository,
)
from raindeer.domain.chat import (
    ChatAgent,
    ChatAnswerContent,
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.claims import CalculationCitation, CalculationResult, ClaimKind, TextRun
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale, ScenarioType
from raindeer.domain.models import ChatMessage
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.queries._view import open_view

TODAY = date(2026, 10, 4)
QUESTION = (
    "TEST Jos aloitan joulukuussa työn, jossa palkka on 1 600 euroa kuussa, mitä tuilleni käy?"
)
SUBTENANT = "TEST Jos otan alivuokralaisen, joka maksaa 300 euroa kuussa, paljonko maksan itse?"
TAKE_JOB = {
    "gross_monthly_pay": "1600.00",
    "work_time": "full_time",
    "start_month": "2026-12-01",
    "duration": "three_months",
    "replaces_current_job": True,
}
SUPPORTED = {"verdict": "supported", "reason": "stated", "amount": "480.00"}
NOT_STATED = {"verdict": "unsupported", "reason": "not_stated", "amount": None}
# verify_estimate's estimate message for `own_share` as recorded before labels (task Q.3).
UNLABELLED_ESTIMATE = (
    '{"estimate_of": {"eur_per_month": "TEST Vuokran osuus, jonka maksat itse"}, '
    '"engine_months": {"first": "2026-10-01", "last": "2027-03-01"}, '
    '"inputs": {"rent": {"eur_per_month": "780.00", "source": 1, "reads": {"value": "ref-4"}}, '
    '"subtenant_pays": {"eur_per_month": "300", "source": 0}}, '
    '"assumptions": ["TEST Alivuokralainen maksaa joka kuukausi saman verran."]}'
)

type Step = dict[str, Any] | Callable[[list[dict[str, Any]]], dict[str, Any]]


# --- a model gateway for What if turns -----------------------------------------------------------


@dataclass
class WhatIfGateway:
    """The scope check answers `route`; the scenario alias plays `steps` (the loop, then the
    answer); `verify_claim` supports a statement holding TUKEE; `verify_estimate` answers its
    run's entry of `estimate_runs`. `status` answers every scenario call with that status."""

    steps: list[Step]
    route: dict[str, Any] = field(default_factory=lambda: {"in_scope": True, "referral": None})
    estimate_runs: list[dict[str, Any]] = field(default_factory=lambda: [SUPPORTED] * 3)
    bodies: list[dict[str, Any]] = field(default_factory=list)
    status: int = 200

    def client(self) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=DEFAULT_EXTERNAL_ALIASES,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        messages = body["messages"]
        if body["model"] == Alias.SMALL.value:
            return httpx2.Response(200, json=completion(json.dumps(self.route)))
        if body["model"] == Alias.VERIFY.value:
            if messages[0]["content"].startswith("You check one estimate"):
                found = re.search(r"check (\d) of three", messages[1]["content"])
                assert found is not None
                answer = self.estimate_runs[int(found[1]) - 1]
                return httpx2.Response(200, json=completion(json.dumps(answer)))
            supported = "TUKEE" in messages[2]["content"]
            verdict = {
                "verdict": "supported" if supported else "unsupported",
                "reason": "stated" if supported else "not_stated",
            }
            return httpx2.Response(200, json=completion(json.dumps(verdict)))
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "TEST"}})
        assert body["model"] == Alias.SCENARIO.value
        step = self.steps.pop(0)
        return httpx2.Response(200, json=step(messages) if callable(step) else step)

    def calls(self, alias: Alias) -> list[dict[str, Any]]:
        return [body for body in self.bodies if body["model"] == alias.value]

    def models(self) -> ChatModels:
        return ChatModels(llm=self.client(), embedder=FakeEmbedder(), reranker=FakeReranker())


def answer(*claims: dict[str, Any], estimates: list[dict[str, Any]] | None = None) -> Any:
    return completion(json.dumps({"claims": list(claims), "estimates": estimates or []}))


def slot(name: str, ref: str) -> dict[str, Any]:
    return {"type": "slot", "slot": name, "ref": ref}


def simulations(messages: list[dict[str, Any]]) -> list[str]:
    """The handles of the simulations the loop's tools returned, in order."""
    return [r["simulation"] for r in tool_results(messages) if "simulation" in r]


def rent_fact(messages: list[dict[str, Any]]) -> str:
    """The handle of the rent fact in the facts the model starts from (after the instruction)."""
    facts = json.loads(messages[2]["content"])["facts"]
    (rent,) = [f for f in facts if f["key"] == "housing.rent_monthly"]
    handle: str = rent["id"]
    return handle


def own_share(rent: str, amount: str = "480.00") -> dict[str, Any]:
    """The rent the person pays themself with the subtenant's 300 EUR, as the model writes it."""
    return {
        "subject": "TEST Vuokran osuus, jonka maksat itse",
        "unit": "eur_per_month",
        "amount": amount,
        "benefit": None,
        "month": None,
        "inputs": [
            {
                "name": "rent",
                "value": "780.00",
                "unit": "eur_per_month",
                "source": {"type": "case", "ref": rent, "field": None},
            },
            {
                "name": "subtenant_pays",
                "value": "300",
                "unit": "eur_per_month",
                "source": {"type": "message"},
            },
        ],
        "steps": [
            {
                "name": "own_share",
                "operation": "subtract",
                "operands": ["rent", "subtenant_pays"],
                "places": None,
                "result": amount,
                "unit": "eur_per_month",
            }
        ],
        "assumptions": ["TEST Alivuokralainen maksaa joka kuukausi saman verran."],
    }


# --- the case file and the turn ------------------------------------------------------------------


async def _aleksi(services: CommandServices) -> UUID:
    """Aleksi's case file with D12's reviewed parameters, as the scenario tools read them."""
    async with services.session_factory() as session, session.begin():
        await seed_rule_parameters(session)
    return (await seed_aleksi(services)).user_id


async def _ask(
    services: CommandServices,
    user_id: UUID,
    question: str = QUESTION,
    *,
    thread_id: UUID | None = None,
    locale: Locale = Locale.FI,
) -> ChatTurn:
    """The question as `POST /v1/chat` stores it for the What if agent, and its turn."""
    correlation_id = new_id()
    input: dict[str, Any] = {"message": question, "locale": locale.value, "agent": "what_if"}
    if thread_id is not None:
        input["thread_id"] = str(thread_id)
    result = await dispatch(
        services,
        "post_chat_message",
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=correlation_id,
    )
    (ref,) = result.objects
    return ChatTurn(
        user_id=user_id,
        question_id=ref.id,
        message_id=new_id(),
        correlation_id=correlation_id,
        locale=locale,
        today=TODAY,
    )


@dataclass
class Heard:
    statuses: list[ChatStatus] = field(default_factory=list)
    tools: list[ChatToolCall] = field(default_factory=list)

    def events(self) -> ChatEvents:
        async def status(value: ChatStatus) -> None:
            self.statuses.append(value)

        async def tool(call: ChatToolCall) -> None:
            self.tools.append(call)

        return ChatEvents(status=status, tool=tool)


async def _answer(services: CommandServices, turn: ChatTurn) -> ChatMessage:
    async with open_view(services, turn.user_id) as view:
        messages = await view.repo(ChatMessageRepository).list()
    (found,) = [m for m in messages if m.id == turn.message_id]
    return found


async def _rows(services: CommandServices, user_id: UUID) -> dict[str, int]:
    """How many facts, benefits, deadlines, scenarios and findings the case file holds."""
    repositories = {
        "facts": FactRepository,
        "benefits": BenefitRepository,
        "deadlines": DeadlineRepository,
        "scenarios": ScenarioRepository,
        "findings": FindingRepository,
    }
    async with open_view(services, user_id) as view:
        return {name: len(await view.repo(repo).list()) for name, repo in repositories.items()}


def _take_job(claims: Callable[[str], list[dict[str, Any]]]) -> list[Step]:
    """A preview of the job, a prose answer, then the claims written over its handle."""

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        (handle,) = simulations(messages)
        return answer(*claims(handle))

    return [
        completion(calls=[tool_call("preview_scenario", {"type": "take_job", "inputs": TAKE_JOB})]),
        completion("TEST Asumistukesi pienenisi."),
        written,
    ]


def _on_the_job(handle: str) -> list[dict[str, Any]]:
    return [
        {
            "kind": "calculation",
            "parts": [
                text("TUKEE Asumistukesi muuttuisi kolmantena kuukautena "),
                slot("simulation.m3.housing_allowance.difference", handle),
                text("."),
            ],
            "cites": [handle],
        },
        # Not supported by the judge.
        {
            "kind": "calculation",
            "parts": [text("Kela maksaa aina."), slot("simulation.total_difference", handle)],
            "cites": [handle],
        },
        # A digit: refused before the judge.
        {"kind": "calculation", "parts": [text("TUKEE Kolme kuukautta: 3.")], "cites": [handle]},
    ]


# --- the answer ----------------------------------------------------------------------------------


async def test_a_catalog_change_is_answered_with_the_engines_simulation(
    services: CommandServices,
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_take_job(_on_the_job))
    turn = await _ask(services, user_id)
    before = await _rows(services, user_id)
    heard = Heard()

    recorded = await run_turn(services, gateway.models(), turn, heard.events())

    assert heard.statuses == [ChatStatus.THINKING, ChatStatus.SEARCHING, ChatStatus.CHECKING]
    assert heard.tools == [ChatToolCall(position=1, name="preview_scenario")]
    stored = await _answer(services, turn)
    assert stored.agent is ChatAgent.WHAT_IF and stored.status is ChatMessageStatus.COMPLETE
    content = stored.content
    assert isinstance(content, ChatAnswerContent) and content.kind is ChatAnswerKind.ANSWER
    (simulation,) = content.simulations
    assert isinstance(simulation, CatalogSimulation) and simulation.type is ScenarioType.TAKE_JOB
    assert simulation.inputs["gross_monthly_pay"] == {"cents": 160_000, "currency": "EUR"}
    # The engine's result as the tool computed it, and the slot reads it.
    assert recorded.evidence is not None
    (computed,) = recorded.evidence.simulations.values()
    assert simulation == computed.simulation
    (kept,) = content.claims
    assert kept.claim.kind is ClaimKind.CALCULATION
    assert kept.claim.citations == (
        CalculationCitation(result=CalculationResult.SIMULATION, result_id=simulation.id),
    )
    (value,) = kept.slots
    assert (value.slot, value.ref) == ("simulation.m3.housing_allowance.difference", simulation.id)
    assert content.removed_claims == 2 and content.estimates == ()
    assert [o.refusal for o in recorded.claim_outcomes] == [None, None, ClaimRefusal.DIGIT]
    assert len(gateway.calls(Alias.VERIFY)) == 2
    assert stored.tool_calls == (ChatToolCall(position=1, name="preview_scenario"),)
    # A turn writes its chat message and nothing else.
    assert await _rows(services, user_id) == before
    async with open_view(services, user_id) as view:
        events = await EventRepository(view.session, user_id).list()
    answered = [e for e in events if e.correlation_id == turn.correlation_id]
    assert [(e.command, e.actor_id) for e in answered][-1] == ("record_chat_answer", "what_if")


async def test_the_model_starts_from_the_case_file_with_the_months_it_computes(
    services: CommandServices,
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_take_job(_on_the_job))
    turn = await _ask(services, user_id)

    await run_turn(services, gateway.models(), turn, Heard().events())

    first = gateway.calls(Alias.SCENARIO)[0]
    roles = [m["role"] for m in first["messages"]]
    assert roles == ["system", "user", "user", "user", "user"]
    instruction = first["messages"][1]["content"]
    said = " ".join(instruction.split())
    assert "Today is 2026-10-04" in said
    assert "from 2026-10-01 to 2027-03-01" in said and "in Finnish" in said
    assert "facts" in json.loads(first["messages"][2]["content"])
    assert "benefits" in json.loads(first["messages"][3]["content"])
    assert first["messages"][4]["content"].startswith("TEST Jos aloitan joulukuussa")
    names = [tool["function"]["name"] for tool in first["tools"]]
    assert names == [tool.name for tool in WHAT_IF_TOOLS]
    # The answer is written after the loop, with the same instruction last.
    written = gateway.calls(Alias.SCENARIO)[-1]
    assert written["messages"][-1]["content"] == instruction
    assert written["response_format"]["json_schema"]["name"] == "ModelWhatIfAnswer"


def test_the_assistant_has_its_own_tools_and_no_command() -> None:
    names = {tool.name for tool in WHAT_IF_TOOLS}
    assert names == {
        "list_facts",
        "list_benefits",
        "get_section",
        "search_corpus",
        "expand",
        *(tool.name for tool in SCENARIO_TOOLS),
    }
    assert STEP_LIMIT == 10
    assert answer_prompt().alias is Alias.SCENARIO and route_prompt().alias is Alias.SMALL


def test_the_chat_agents_tools_are_unchanged(services: CommandServices) -> None:
    # R1: the chat agent offers no scenario tool.
    assert not {tool.name for tool in chat_tools(services)} & {t.name for t in SCENARIO_TOOLS}


def test_the_scope_check_prompt_lists_the_catalog_as_signed_off() -> None:
    """`what_if_route` holds each referral's `when` and `not_when` word for word, as `chat_route`
    does (test_agents_referrals.py)."""
    system = " ".join(route_prompt().system.split())
    catalog = load_referrals()
    assert set(re.findall(r"- ([a-z_]+): ", system)) == catalog.codes()
    for referral in catalog.referrals:
        assert f"- {referral.code}: {' '.join(referral.when.split())}" in system, referral.code
        assert f"Stays in scope: {' '.join(referral.not_when.split())}" in system, referral.code


async def test_combined_changes_go_through_simulate_changes(services: CommandServices) -> None:
    user_id = await _aleksi(services)
    changes = [
        {
            "fact_key": "income.earned_monthly_gross",
            "value": "1400.00",
            "first_month": "2026-12-01",
        },
        {"fact_key": "housing.rent_monthly", "value": "650.00", "first_month": "2026-12-01"},
    ]

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        (handle,) = simulations(messages)
        return answer(
            {
                "kind": "calculation",
                "parts": [
                    text("TUKEE Kuuden kuukauden muutos olisi "),
                    slot("simulation.total_difference", handle),
                    text("."),
                ],
                "cites": [handle],
            }
        )

    gateway = WhatIfGateway(
        [
            completion(calls=[tool_call("simulate_changes", {"changes": changes})]),
            completion("TEST Tuet muuttuisivat."),
            written,
        ]
    )
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    (simulation,) = recorded.outcome.simulations
    assert isinstance(simulation, ChangesSimulation)
    assert [c.fact_key for c in simulation.changes] == [
        "income.earned_monthly_gross",
        "housing.rent_monthly",
    ]
    assert [c.name for c in recorded.tool_calls] == ["simulate_changes"]


async def test_a_simulation_no_kept_claim_cites_is_not_held(services: CommandServices) -> None:
    user_id = await _aleksi(services)

    def unsupported(handle: str) -> list[dict[str, Any]]:
        return [_on_the_job(handle)[1]]

    gateway = WhatIfGateway(_take_job(unsupported))
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert recorded.outcome.claims == () and recorded.outcome.removed_claims == 1
    assert recorded.outcome.simulations == ()
    stored = await _answer(services, turn)
    assert stored.status is ChatMessageStatus.COMPLETE


async def test_an_answer_holds_at_most_two_simulations(services: CommandServices) -> None:
    user_id = await _aleksi(services)
    pays = ["1200.00", "1600.00", "2000.00"]

    def preview(pay: str, call_id: str) -> dict[str, Any]:
        inputs = TAKE_JOB | {"gross_monthly_pay": pay}
        return tool_call("preview_scenario", {"type": "take_job", "inputs": inputs}, call_id)

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        return answer(
            *(
                {
                    "kind": "calculation",
                    "parts": [text("TUKEE Muutos: "), slot("simulation.total_difference", h)],
                    "cites": [h],
                }
                for h in simulations(messages)
            )
        )

    gateway = WhatIfGateway(
        [
            completion(calls=[preview(pay, f"call_{n}") for n, pay in enumerate(pays)]),
            completion("TEST Kolme palkkaa."),
            written,
        ]
    )
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert len(recorded.outcome.simulations) == 2
    assert len(recorded.outcome.claims) == 2 and recorded.outcome.removed_claims == 1
    cited = {c.claim.citations[0] for c in recorded.outcome.claims}
    assert {c.result_id for c in cited if isinstance(c, CalculationCitation)} == {
        s.id for s in recorded.outcome.simulations
    }
    # The claim on the third simulation, which doesn't fit, is the one left out.
    previews = [
        simulation.simulation
        for simulation in (recorded.evidence.simulations.values() if recorded.evidence else ())
    ]
    assert recorded.outcome.simulations == tuple(previews[:2])


async def test_an_estimate_on_a_simulation_that_doesnt_fit_is_left_out(
    services: CommandServices,
) -> None:
    """Two previews fill the answer; an estimate reading a third, kept by its judges, is left
    out with the claim on it, and the two simulations stay (engine first, ADR-0033)."""
    user_id = await _aleksi(services)
    pays = ["1200.00", "1600.00", "2000.00"]

    def preview(pay: str, call_id: str) -> dict[str, Any]:
        inputs = TAKE_JOB | {"gross_monthly_pay": pay}
        return tool_call("preview_scenario", {"type": "take_job", "inputs": inputs}, call_id)

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        first, second, third = simulations(messages)
        estimate = {
            "subject": "TEST Palkka työn ensimmäisenä kuukautena",
            "unit": "eur_per_month",
            "amount": "2000.00",
            "benefit": None,
            "month": None,
            "inputs": [
                {
                    "name": "wages",
                    "value": "2000.00",
                    "unit": "eur_per_month",
                    "source": {"type": "simulation", "ref": third, "slot": "simulation.m3.wages"},
                }
            ],
            "steps": [
                {
                    "name": "rounded",
                    "operation": "round",
                    "operands": ["wages"],
                    "places": 2,
                    "result": "2000.00",
                    "unit": "eur_per_month",
                }
            ],
            "assumptions": [],
        }
        on = [
            {
                "kind": "calculation",
                "parts": [text("TUKEE Muutos: "), slot("simulation.total_difference", h)],
                "cites": [h],
            }
            for h in (first, second)
        ]
        on_estimate = {
            "kind": "calculation",
            "parts": [text("TUKEE Palkka: "), slot("estimate.value", "estimate-1")],
            "cites": ["estimate-1"],
        }
        return answer(*on, on_estimate, estimates=[estimate])

    gateway = WhatIfGateway(
        [
            completion(calls=[preview(pay, f"call_{n}") for n, pay in enumerate(pays)]),
            completion("TEST Kolme palkkaa."),
            written,
        ],
        estimate_runs=[SUPPORTED | {"amount": "2000.00"}] * 3,
    )
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert recorded.evidence is not None
    previews = [s.simulation for s in recorded.evidence.simulations.values()]
    # Judged and kept, but no room for the simulation it reads.
    (outcome,) = recorded.estimate_outcomes
    assert outcome.kept
    assert recorded.outcome.estimates == ()
    assert recorded.outcome.simulations == tuple(previews[:2])
    assert len(recorded.outcome.claims) == 2
    assert all(
        c.claim.citations[0]
        == CalculationCitation(result=CalculationResult.SIMULATION, result_id=s.id)
        for c, s in zip(recorded.outcome.claims, previews[:2], strict=True)
    )
    # The claim on the estimate and the estimate itself are left out.
    assert recorded.outcome.removed_claims == 2


# --- estimates -----------------------------------------------------------------------------------


def _estimating(
    amount: str = "480.00",
    *,
    benefit: str | None = None,
    month: str | None = None,
    labelled: bool = False,
) -> list[Step]:
    """No tool call; an estimate of the own share of the rent and a claim on it, its inputs and
    step labelled when `labelled`."""

    def written(messages: list[dict[str, Any]]) -> dict[str, Any]:
        estimate = own_share(rent_fact(messages), amount) | {"benefit": benefit, "month": month}
        if labelled:
            estimate["inputs"][0]["label"] = "TEST Vuokra"
            estimate["inputs"][1]["label"] = "TEST Alivuokralaisen maksu"
            estimate["steps"][0]["label"] = "TEST Oma osuutesi"
        return answer(
            {
                "kind": "calculation",
                "parts": [
                    text("TUKEE Maksaisit itse arviolta "),
                    slot("estimate.value", "estimate-1"),
                    text(" kuussa."),
                ],
                "cites": ["estimate-1"],
            },
            estimates=[estimate],
        )

    return [completion("TEST Maksaisit itse vähemmän."), written]


async def test_an_estimate_that_passes_its_checks_and_judges_is_shown(
    services: CommandServices,
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_estimating(), estimate_runs=[SUPPORTED, NOT_STATED, SUPPORTED])
    turn = await _ask(services, user_id, SUBTENANT)
    before = await _rows(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    stored = await _answer(services, turn)
    content = stored.content
    assert isinstance(content, ChatAnswerContent)
    (estimate,) = content.estimates
    assert estimate.id == estimate_id(turn.question_id, 1)
    assert estimate.amount.cents == 48_000
    assert estimate.subject == (TextRun(text="TEST Vuokran osuus, jonka maksat itse"),)
    (claim,) = content.claims
    assert claim.claim.citations == (
        CalculationCitation(result=CalculationResult.ESTIMATE, result_id=estimate.id),
    )
    (value,) = claim.slots
    assert value.provenance is ProvenanceKind.AI_ESTIMATE
    assert content.removed_claims == 0 and content.simulations == ()
    (outcome,) = recorded.estimate_outcomes
    assert outcome.kept and outcome.verification is not None
    # Three estimate judges, then one claim judge reading the estimate with its working.
    judges = gateway.calls(Alias.VERIFY)
    assert len(judges) == 4
    (claim_judge,) = [
        b for b in judges if b["messages"][0]["content"].startswith("You check one s")
    ]
    source = json.loads(claim_judge["messages"][3]["content"])
    # Named as the claim's slot names it, `estimate.value` (task Q.3).
    assert source["estimate"] == "estimate-1"
    assert source["value"] == {"eur_per_month": "480.00"}
    assert "amount" not in source
    assert source["steps"] == {
        "own_share": {"subtract": ["rent", "subtenant_pays"], "result": "480.00"}
    }
    # Stored in the chat message only (ADR-0033).
    assert await _rows(services, user_id) == before


async def test_both_judges_read_an_estimates_labels(services: CommandServices) -> None:
    # Task Q.3 (L13): a label that says more than its input can be refused.
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_estimating(labelled=True))
    turn = await _ask(services, user_id, SUBTENANT)

    await run_turn(services, gateway.models(), turn, Heard().events())

    judges = gateway.calls(Alias.VERIFY)
    estimate_judges = [
        b for b in judges if b["messages"][0]["content"].startswith("You check one e")
    ]
    assert len(estimate_judges) == 3
    for body in estimate_judges:
        shown = json.loads(body["messages"][3]["content"])
        assert shown["inputs"]["rent"]["label"] == "TEST Vuokra"
        assert shown["inputs"]["subtenant_pays"]["label"] == "TEST Alivuokralaisen maksu"
        # Its working stays hidden: the judge computes the amount itself.
        assert "steps" not in shown
    (claim_judge,) = [
        b for b in judges if b["messages"][0]["content"].startswith("You check one s")
    ]
    source = json.loads(claim_judge["messages"][3]["content"])
    assert source["inputs"]["rent"]["label"] == "TEST Vuokra"
    assert source["inputs"]["subtenant_pays"]["label"] == "TEST Alivuokralaisen maksu"
    assert source["steps"]["own_share"]["label"] == "TEST Oma osuutesi"


async def test_an_unlabelled_estimate_reaches_its_judge_as_before(
    services: CommandServices,
) -> None:
    # The estimate as verify_estimate read it before labels (task Q.3): no key added.
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_estimating())
    turn = await _ask(services, user_id, SUBTENANT)

    await run_turn(services, gateway.models(), turn, Heard().events())

    (first, *_) = [
        b
        for b in gateway.calls(Alias.VERIFY)
        if b["messages"][0]["content"].startswith("You check one e")
    ]
    assert first["messages"][3]["content"] == UNLABELLED_ESTIMATE


@pytest.mark.parametrize(
    ("runs", "kept"),
    [
        ([SUPPORTED, NOT_STATED, NOT_STATED], False),
        # Supported, but not within a euro of the writer's amount.
        ([SUPPORTED | {"amount": "482.00"}] * 3, False),
        ([SUPPORTED, SUPPORTED | {"amount": "480.90"}, NOT_STATED], True),
    ],
)
async def test_an_estimate_is_kept_when_two_judges_support_it_within_a_euro(
    services: CommandServices, runs: list[dict[str, Any]], kept: bool
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway(_estimating(), estimate_runs=runs)
    turn = await _ask(services, user_id, SUBTENANT)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert bool(recorded.outcome.estimates) is kept
    assert bool(recorded.outcome.claims) is kept
    # A dropped estimate takes its claim with it and counts among the statements left out.
    assert recorded.outcome.removed_claims == (0 if kept else 2)
    if not kept:
        (outcome,) = recorded.claim_outcomes
        assert outcome.refusal is ClaimRefusal.RESULT_NOT_RETURNED


@pytest.mark.parametrize(
    ("amount", "benefit", "month", "refusal"),
    [
        # The working doesn't recompute to the amount.
        ("470.00", None, None, EstimateRefusal.AMOUNT_MISMATCH),
        # A benefit the engines compute, in one of the six months: simulated, never estimated.
        ("480.00", "housing_allowance", "2026-12-01", EstimateRefusal.ENGINE_COVERS),
    ],
)
async def test_an_estimate_its_code_checks_refuse_is_never_judged(
    services: CommandServices,
    amount: str,
    benefit: str | None,
    month: str | None,
    refusal: EstimateRefusal,
) -> None:
    user_id = await _aleksi(services)
    steps = _estimating(amount, benefit=benefit, month=month)
    if refusal is EstimateRefusal.AMOUNT_MISMATCH:
        # The step states 480.00, the amount 470.00.
        original = steps[1]
        assert callable(original)

        def mismatched(messages: list[dict[str, Any]]) -> dict[str, Any]:
            written = json.loads(original(messages)["choices"][0]["message"]["content"])
            written["estimates"][0]["steps"][0]["result"] = "480.00"
            return completion(json.dumps(written))

        steps = [steps[0], mismatched]
    gateway = WhatIfGateway(steps)
    turn = await _ask(services, user_id, SUBTENANT)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert recorded.outcome.estimates == () and recorded.outcome.claims == ()
    assert [o.refusal for o in recorded.estimate_outcomes] == [refusal]
    assert gateway.calls(Alias.VERIFY) == []


# --- referrals and failures ----------------------------------------------------------------------


async def test_an_out_of_scope_question_gets_the_referral_alone(
    services: CommandServices,
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway([], route={"in_scope": False, "referral": "tax"})
    turn = await _ask(services, user_id, "TEST Paljonko veroa maksan uudesta palkasta?")

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert recorded.outcome.kind is ChatAnswerKind.REFERRAL
    assert recorded.outcome.referral == "tax" and recorded.outcome.claims == ()
    assert gateway.calls(Alias.SCENARIO) == []
    (route,) = gateway.calls(Alias.SMALL)
    assert (
        route["messages"][-1]["content"] == "Question: TEST Paljonko veroa maksan uudesta palkasta?"
    )


async def test_a_follow_up_sends_the_earlier_turn(services: CommandServices) -> None:
    user_id = await _aleksi(services)
    first = WhatIfGateway([], route={"in_scope": False, "referral": "tax"})
    earlier = await _ask(services, user_id, "TEST Entä verot?")
    await run_turn(services, first.models(), earlier, Heard().events())
    async with open_view(services, user_id) as view:
        question = await view.repo(ChatMessageRepository).get(earlier.question_id)
    assert question is not None
    gateway = WhatIfGateway(_take_job(_on_the_job))
    turn = await _ask(services, user_id, thread_id=question.thread_id)

    await run_turn(services, gateway.models(), turn, Heard().events())

    (route,) = gateway.calls(Alias.SMALL)
    assert route["messages"][-2]["content"] == "Earlier question: TEST Entä verot?"
    loop = gateway.calls(Alias.SCENARIO)[0]["messages"]
    assert [m["content"] for m in loop[4:6]] == ["TEST Entä verot?", "[referred to: tax]"]


@pytest.mark.parametrize(
    ("status", "error"),
    [(503, ChatErrorCode.MODEL_UNAVAILABLE), (400, ChatErrorCode.AGENT_FAILED)],
)
async def test_a_model_error_is_recorded_as_failed(
    services: CommandServices, status: int, error: ChatErrorCode
) -> None:
    user_id = await _aleksi(services)
    gateway = WhatIfGateway([], status=status)
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert recorded.outcome == ChatFailure(error=error)
    stored = await _answer(services, turn)
    assert stored.status is ChatMessageStatus.FAILED and stored.content == ChatFailure(error=error)
    assert stored.agent is ChatAgent.WHAT_IF


async def test_a_loop_that_runs_out_of_steps_fails_the_turn(services: CommandServices) -> None:
    user_id = await _aleksi(services)
    facts = completion(calls=[tool_call("list_facts", {})])
    gateway = WhatIfGateway([facts] * STEP_LIMIT)
    turn = await _ask(services, user_id)

    recorded = await run_turn(services, gateway.models(), turn, Heard().events())

    assert recorded.outcome == ChatFailure(error=ChatErrorCode.AGENT_FAILED)
    assert len(gateway.calls(Alias.SCENARIO)) == STEP_LIMIT
