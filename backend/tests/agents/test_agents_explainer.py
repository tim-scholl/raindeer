"""The explainer and its job against a scripted model (ADR-0024, task 7.12): the sources the code
looks up, the four modes kept or removed claim by claim, a failed headline, and what the job
records for each outcome. Replayed real runs are in test_agents_explainer_cassettes.py."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

import httpx2
import pytest
from agent_support import TEST_PROVIDER, completion
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from corpus.fakes import FakeEmbedder, FakeReranker
from corpus_support import seed_section_version
from raindeer.agents.explainer import (
    Explained,
    ExplainerModels,
    NotExplained,
    explain,
    legal_basis_sections,
)
from raindeer.commands._explanations import EXPLAIN_JOB
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import (
    CitationRepository,
    DecisionRepository,
    EventRepository,
    ExplanationRepository,
    UserKeyRepository,
)
from raindeer.domain.claims import ObjectCitation, SectionCitation, TextRun
from raindeer.domain.corpus import SectionVersion
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, Locale
from raindeer.domain.models import Decision, Explanation
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import ExplanationFailure, ExplanationStatus
from raindeer.domain.values import Money, MoneyValue
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.queries._view import open_view
from raindeer.security.crypto import FieldCipher
from raindeer.worker.explanations import ExplainRetryError, run_explanation

HOUSING_17 = "Laki yleisestä asumistuesta (938/2014) 17 §"
HOUSING_22 = "Laki yleisestä asumistuesta (938/2014) 22 §"
SEPTEMBER = date(2026, 9, 1)

type Answer = Callable[[dict[str, Any]], dict[str, Any]]


# --- a model gateway that answers by alias --------------------------------------------------------


@dataclass
class Gateway:
    """Answers the explain call with `explanation(body)` and each judge call by a word in its
    statement: TUKEE supported, anything else unsupported. Records every request body."""

    explanation: Answer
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
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "TEST"}})
        if body["model"] == Alias.EXPLAIN.value:
            return httpx2.Response(200, json=self.explanation(body))
        statement = body["messages"][2]["content"]
        verdict = ("supported", "stated") if "TUKEE" in statement else ("unsupported", "not_stated")
        return httpx2.Response(
            200, json=completion(json.dumps({"verdict": verdict[0], "reason": verdict[1]}))
        )

    def calls(self, alias: Alias) -> list[dict[str, Any]]:
        return [body for body in self.bodies if body["model"] == alias.value]


def answering(build: Callable[[str, list[str]], dict[str, Any]]) -> Answer:
    """An explain answer built from the decision's handle and the sections' handles, as the
    request gave them."""

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        messages = body["messages"]
        decision = json.loads(messages[2]["content"])["id"]
        sections = []
        for message in messages[3:]:
            found = json.loads(message["content"])
            for passage in found.get("passages", [found]):
                if "section_version_id" in passage:
                    sections.append(passage["section_version_id"])
        return completion(json.dumps(build(decision, sections)))

    return answer


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def case(decision: str, *parts: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "case", "parts": list(parts), "cites": [decision]}


def legal(sections: list[str], words: str) -> dict[str, Any]:
    return {"kind": "legal", "parts": [text(words)], "cites": sections}


def four_modes(decision: str, sections: list[str]) -> dict[str, Any]:
    return {
        "headline": case(
            decision,
            text("TUKEE Kela myönsi asumistukea "),
            {"type": "slot", "slot": "decision.amount"},
            text(" kuukaudessa."),
        ),
        "plain_language": [
            # Without a section served, a handle no lookup returned: refused before the judge.
            legal(sections or ["ref-98"], "TUKEE Tuki lasketaan tulojen mukaan."),
            case(decision, text("Kela maksaa tuen aina takautuvasti.")),
        ],
        # A digit: refused before the judge.
        "easy_language": [case(decision, text("TUKEE Sinulla on 30 päivää aikaa."))],
        # A section no lookup returned: refused before the judge.
        "legal_detail": [legal(["ref-99"], "TUKEE Laki sanoo niin.")],
    }


# --- the case file -------------------------------------------------------------------------------


async def _aleksi(services: CommandServices) -> tuple[UUID, dict[str, Decision]]:
    """Aleksi's seeded case file; his decisions in force by benefit and period start."""
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")
    async with open_view(services, user_id) as view:
        decisions = await view.repo(DecisionRepository).list()
    found = {}
    for decision in decisions:
        assert decision.benefit is not None and decision.period is not None
        found[f"{decision.benefit.value}@{decision.period.start}"] = decision
    return user_id, found


async def _housing(services: CommandServices) -> tuple[UUID, Decision]:
    user_id, decisions = await _aleksi(services)
    return user_id, decisions[f"{BenefitCode.HOUSING_ALLOWANCE.value}@{SEPTEMBER}"]


async def _section(services: CommandServices, key: str, **values: Any) -> SectionVersion:
    async with services.session_factory() as session, session.begin():
        return await seed_section_version(
            session, key=key, valid_from=date(2025, 1, 1), subsections=("TEST momentti.",), **values
        )


def _models(gateway: Gateway, embedder: FakeEmbedder | None = None) -> ExplainerModels:
    return ExplainerModels(
        llm=gateway.client(), embedder=embedder or FakeEmbedder(), reranker=FakeReranker()
    )


async def _explain(
    services: CommandServices,
    gateway: Gateway,
    user_id: UUID,
    decision: Decision,
    *,
    locale: Locale = Locale.FI,
    embedder: FakeEmbedder | None = None,
) -> Explained | NotExplained:
    assert decision.period is not None
    return await explain(
        services,
        _models(gateway, embedder),
        decision=decision,
        locale=locale,
        as_of=decision.period.start,
        user_id=user_id,
        explanation_id=new_id(),
        correlation_id=new_id(),
    )


# --- the legal basis -----------------------------------------------------------------------------


def test_legal_basis_strings_resolve_in_finnish_or_swedish() -> None:
    assert legal_basis_sections(HOUSING_17) == [("938/2014", "17")]
    assert legal_basis_sections("Laki toimeentulotuesta (1412/1997) 7 a §") == [("1412/1997", "7a")]
    # Mikael's Swedish letter.
    assert legal_basis_sections("Lagen om allmänt bostadsbidrag (938/2014) 7 §") == [
        ("938/2014", "7")
    ]
    # Aleksi's yleistuki letter names its act without a number in a way the parser leaves
    # unresolved (task 5.8); the explainer searches instead.
    assert legal_basis_sections("Laki yleistuesta 2 luku 5 §") == []


# --- the explainer -------------------------------------------------------------------------------


async def test_each_mode_keeps_only_its_supported_claims(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    section = await _section(services, "17")
    gateway = Gateway(answering(four_modes))

    explained = await _explain(services, gateway, user_id, decision)

    assert isinstance(explained, Explained)
    content = explained.content
    assert [p.text for p in content.headline.claim.parts if isinstance(p, TextRun)] == [
        "TUKEE Kela myönsi asumistukea ",
        " kuukaudessa.",
    ]
    (amount,) = content.headline.slots
    assert (amount.slot, amount.ref, amount.value) == (
        "decision.amount",
        decision.id,
        MoneyValue(value=Money(cents=41_200)),
    )
    decision_ref = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    assert content.headline.claim.citations == (ObjectCitation(object=decision_ref),)
    (kept,) = content.plain_language.claims
    assert kept.claim.citations == (SectionCitation(section_version_id=section.id),)
    assert content.plain_language.removed_claims == 1
    assert (len(content.easy_language.claims), content.easy_language.removed_claims) == (0, 1)
    assert (len(content.legal_detail.claims), content.legal_detail.removed_claims) == (0, 1)
    # § 22 isn't in this corpus: said in the view, cited by nothing.
    assert content.unresolved_legal_basis == (HOUSING_22,)
    assert explained.verifier_alias is Alias.VERIFY
    # The claims refused by the code checks never reach the judge.
    assert len(gateway.calls(Alias.VERIFY)) == 3
    # What the run read, for the agent eval's citation check (task 7.16).
    assert section.id in explained.evidence.passages
    assert decision_ref in explained.evidence.objects


async def test_the_model_reads_the_decision_and_the_sections_served(
    services: CommandServices,
) -> None:
    user_id, decision = await _housing(services)
    section = await _section(services, "17")
    gateway = Gateway(answering(four_modes))

    await _explain(services, gateway, user_id, decision, locale=Locale.EN)

    (request,) = gateway.calls(Alias.EXPLAIN)
    messages = request["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "user", "user"]
    assert messages[1]["content"] == "Write every claim in English.\n"
    shown = json.loads(messages[2]["content"])
    assert shown["legal_basis"] == [HOUSING_17, HOUSING_22]
    # An English explanation cites the Finnish wording (ADR-0024); ids go as handles.
    lookup = json.loads(messages[3]["content"])
    assert lookup["subsections"] == list(section.subsections)
    assert lookup["section_version_id"].startswith("ref-")
    assert request["response_format"]["json_schema"]["name"] == "ModelExplanation"


async def test_a_repealed_section_is_not_cited(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    await _section(services, "17", repealed=True)
    gateway = Gateway(answering(four_modes))

    explained = await _explain(services, gateway, user_id, decision)

    assert isinstance(explained, Explained)
    assert explained.content.unresolved_legal_basis == (HOUSING_17, HOUSING_22)


async def test_without_a_resolved_section_the_benefits_acts_are_searched(
    services: CommandServices,
) -> None:
    user_id, decisions = await _aleksi(services)
    decision = decisions[f"{BenefitCode.YLEISTUKI.value}@2026-05-01"]
    embedder = FakeEmbedder()
    gateway = Gateway(answering(four_modes))

    explained = await _explain(services, gateway, user_id, decision, embedder=embedder)

    (query,) = embedder.calls
    assert "Laki yleistuesta 2 luku 5 §" in query[0]
    (request,) = gateway.calls(Alias.EXPLAIN)
    # The search found nothing in this corpus; its result is still what the model reads.
    assert json.loads(request["messages"][3]["content"])["passages"] == []
    assert isinstance(explained, Explained)
    assert explained.content.unresolved_legal_basis == ("Laki yleistuesta 2 luku 5 §",)


async def test_a_removed_headline_is_not_explained(services: CommandServices) -> None:
    user_id, decision = await _housing(services)

    def unsupported_headline(decision: str, sections: list[str]) -> dict[str, Any]:
        modes = four_modes(decision, sections)
        modes["headline"] = case(decision, text("Kela hylkäsi hakemuksen."))
        return modes

    gateway = Gateway(answering(unsupported_headline))

    explained = await _explain(services, gateway, user_id, decision)

    assert explained == NotExplained(ExplanationFailure.HEADLINE_REMOVED)


async def test_an_invalid_answer_twice_is_not_explained(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    gateway = Gateway(lambda body: completion(json.dumps({"headline": "TEST"})))

    explained = await _explain(services, gateway, user_id, decision)

    assert explained == NotExplained(ExplanationFailure.INVALID_ANSWER)
    assert len(gateway.calls(Alias.EXPLAIN)) == 2
    assert gateway.calls(Alias.VERIFY) == []


# --- the job -------------------------------------------------------------------------------------


async def _requested(services: CommandServices, user_id: UUID, decision: Decision) -> UUID:
    result = await dispatch(
        services,
        "request_explanation",
        {"decision_id": str(decision.id), "locale": "fi"},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    return result.objects[0].id


async def _stored(services: CommandServices, user_id: UUID, id: UUID) -> Explanation:
    async with services.session_factory() as session:
        found = await ExplanationRepository(session, await _key(session, user_id)).get(id)
    assert found is not None
    return found


async def _key(session: AsyncSession, user_id: UUID) -> FieldCipher:
    wrapped = await UserKeyRepository(session).get(user_id)
    assert wrapped is not None
    key = TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, user_id)
    return FieldCipher(key, user_id)


async def test_the_job_records_a_ready_explanation_with_its_citations(
    services: CommandServices,
) -> None:
    user_id, decision = await _housing(services)
    section = await _section(services, "17")
    explanation_id = await _requested(services, user_id, decision)
    gateway = Gateway(answering(four_modes))

    await run_explanation(services, _models(gateway), explanation_id, user_id, last_attempt=False)

    stored = await _stored(services, user_id, explanation_id)
    assert stored.status is ExplanationStatus.READY
    assert stored.removed_claims == 3
    async with services.session_factory() as session:
        (citation,) = await CitationRepository(session, await _key(session, user_id)).list()
    assert citation.owner == ObjectRef(type=ObjectType.EXPLANATION, id=explanation_id)
    assert citation.section_version_id == section.id
    assert citation.verifier_alias == Alias.VERIFY.value

    # A second run of the job finds it recorded and calls no model.
    again = Gateway(answering(four_modes))
    await run_explanation(services, _models(again), explanation_id, user_id, last_attempt=False)
    assert again.bodies == []


async def test_the_job_records_a_removed_headline_as_failed(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    explanation_id = await _requested(services, user_id, decision)

    def unsupported(decision: str, sections: list[str]) -> dict[str, Any]:
        return four_modes(decision, sections) | {
            "headline": case(decision, text("Kela hylkäsi hakemuksen."))
        }

    await run_explanation(
        services,
        _models(Gateway(answering(unsupported))),
        explanation_id,
        user_id,
        last_attempt=False,
    )

    stored = await _stored(services, user_id, explanation_id)
    assert stored.status is ExplanationStatus.FAILED
    assert stored.failure_reason is ExplanationFailure.HEADLINE_REMOVED


async def test_an_unavailable_model_is_retried_then_fails_the_explanation(
    services: CommandServices,
) -> None:
    user_id, decision = await _housing(services)
    explanation_id = await _requested(services, user_id, decision)
    down = Gateway(answering(four_modes), status=503)

    with pytest.raises(ExplainRetryError):
        await run_explanation(services, _models(down), explanation_id, user_id, last_attempt=False)
    assert (await _stored(services, user_id, explanation_id)).status is ExplanationStatus.PREPARING

    await run_explanation(services, _models(down), explanation_id, user_id, last_attempt=True)

    stored = await _stored(services, user_id, explanation_id)
    assert stored.status is ExplanationStatus.FAILED
    assert stored.failure_reason is ExplanationFailure.MODELS_UNAVAILABLE


async def test_a_refused_request_fails_the_explanation_at_once(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    explanation_id = await _requested(services, user_id, decision)
    refusing = Gateway(answering(four_modes), status=400)

    await run_explanation(services, _models(refusing), explanation_id, user_id, last_attempt=False)

    stored = await _stored(services, user_id, explanation_id)
    assert stored.failure_reason is ExplanationFailure.MODELS_UNAVAILABLE


async def test_the_job_records_as_the_explainer(services: CommandServices) -> None:
    user_id, decision = await _housing(services)
    explanation_id = await _requested(services, user_id, decision)

    await run_explanation(
        services,
        _models(Gateway(answering(four_modes))),
        explanation_id,
        user_id,
        last_attempt=False,
    )

    async with services.session_factory() as session:
        events = await EventRepository(session, user_id).list()
    assert (events[-1].command, events[-1].actor_id) == ("record_explanation", EXPLAIN_JOB)


async def test_an_outcome_that_cant_be_recorded_fails_the_explanation_on_the_last_attempt(
    services: CommandServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, decision = await _housing(services)
    await _section(services, "17")
    explanation_id = await _requested(services, user_id, decision)

    async def refusing_content(*args: Any, **kwargs: Any) -> Any:
        if "content" in args[2]:
            raise RuntimeError("TEST the database went away")
        return await dispatch(*args, **kwargs)

    monkeypatch.setattr("raindeer.worker.explanations.dispatch", refusing_content)
    models = _models(Gateway(answering(four_modes)))

    with pytest.raises(ExplainRetryError):
        await run_explanation(services, models, explanation_id, user_id, last_attempt=False)
    assert (await _stored(services, user_id, explanation_id)).status is ExplanationStatus.PREPARING

    await run_explanation(services, models, explanation_id, user_id, last_attempt=True)

    stored = await _stored(services, user_id, explanation_id)
    assert stored.status is ExplanationStatus.FAILED
    assert stored.failure_reason is ExplanationFailure.EXPLAINER_FAILED
