"""The drafter and its job against a scripted model (ADR-0025, task 7.14): the sources the code
looks up, each drafted field's claims kept or removed one by one, a required field emptied, and
what the job records for each outcome. Replayed real runs are in test_agents_drafter_cassettes.py.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

import httpx2
import pytest
from agent_support import completion
from pydantic import SecretStr

from corpus.fakes import FakeEmbedder, FakeReranker
from corpus_support import seed_section_version
from raindeer.agents.drafter import (
    NOT_CHOSEN,
    Drafted,
    NotDrafted,
    answer_model,
    draft_text,
)
from raindeer.agents.explainer import ExplainerModels
from raindeer.commands._draft_text import DRAFT_JOB
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import (
    CitationRepository,
    DecisionRepository,
    DraftRepository,
    EventRepository,
)
from raindeer.domain.claims import TextRun
from raindeer.domain.drafts import DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.models import Decision, Draft
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DraftTextFailure, DraftTextStatus
from raindeer.drafts.catalog import draft_specs
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.queries._view import open_view
from raindeer.worker.drafts import DraftRetryError, run_draft_text

SEPTEMBER = date(2026, 9, 1)
OWN_WORDS = "TEST-omat-sanat-xq"

type Answer = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass
class Gateway:
    """Answers the draft call with `drafted(body)` and each judge call by a word in its
    statement: TUKEE supported, anything else unsupported. Records every request body."""

    drafted: Answer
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
        if body["model"] == Alias.DRAFT.value:
            return httpx2.Response(200, json=self.drafted(body))
        statement = body["messages"][2]["content"]
        verdict = ("supported", "stated") if "TUKEE" in statement else ("unsupported", "not_stated")
        return httpx2.Response(
            200, json=completion(json.dumps({"verdict": verdict[0], "reason": verdict[1]}))
        )

    def calls(self, alias: Alias) -> list[dict[str, Any]]:
        return [body for body in self.bodies if body["model"] == alias.value]


def answering(build: Callable[[str, list[str]], dict[str, Any]]) -> Answer:
    """A draft answer built from the decision's handle and the sections' handles."""

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        messages = body["messages"]
        decision = json.loads(messages[2]["content"])["id"]
        sections = [json.loads(m["content"])["section_version_id"] for m in messages[3:]]
        return completion(json.dumps(build(decision, sections)))

    return answer


def text(value: str) -> dict[str, Any]:
    return {"type": "text", "text": value}


def case(decision: str, *parts: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "case", "parts": list(parts), "cites": [decision]}


def legal(sections: list[str], words: str) -> dict[str, Any]:
    return {"kind": "legal", "parts": [text(words)], "cites": sections}


def appeal_text(decision: str, sections: list[str]) -> dict[str, Any]:
    return {
        "demand": [legal(sections[-2:], "TUKEE Valitan päätöksestä lautakuntaan.")],
        "grounds": [
            case(
                decision,
                text("TUKEE Päätös on annettu "),
                {"type": "slot", "slot": "decision.decision_date"},
                text("."),
            ),
            # Not supported: removed by the judge.
            legal(sections[:1], "Laki takaa aina tuen."),
            # A digit: refused before the judge.
            case(decision, text("TUKEE Valitusaika on 30 päivää.")),
            # A section no lookup returned: refused before the judge.
            legal(["ref-99"], "TUKEE Laki sanoo niin."),
            # The drafter has no catalog to cite: refused before the judge.
            {"kind": "catalog", "parts": [text("TUKEE Lähetä Kelaan.")], "cites": ["kela"]},
        ],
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


async def _sections(services: CommandServices, *keys: str) -> list[UUID]:
    async with services.session_factory() as session, session.begin():
        return [
            (await seed_section_version(session, "938/2014", key, valid_from=date(2025, 1, 1))).id
            for key in keys
        ]


async def _run(
    services: CommandServices, user_id: UUID, command: str, input: dict[str, Any]
) -> Any:
    return await dispatch(
        services,
        command,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


async def _draft(
    services: CommandServices,
    draft_type: DraftType = DraftType.APPEAL,
    fields: dict[str, str] | None = None,
) -> tuple[UUID, Draft, Decision]:
    """A draft of Aleksi's September housing allowance decision, its text asked for."""
    user_id, decisions = await _aleksi(services)
    decision = decisions[f"{BenefitCode.HOUSING_ALLOWANCE.value}@{SEPTEMBER}"]
    source = {"type": "decision", "id": str(decision.id)}
    created = await _run(
        services, user_id, "create_draft", {"type": draft_type.value, "source_object": source}
    )
    draft_id = created.objects[0].id
    if fields:
        await _run(
            services, user_id, "update_draft_fields", {"draft_id": str(draft_id), "fields": fields}
        )
    await _run(services, user_id, "generate_draft_text", {"draft_id": str(draft_id)})
    return user_id, await _stored(services, user_id, draft_id), decision


async def _stored(services: CommandServices, user_id: UUID, draft_id: UUID) -> Draft:
    async with open_view(services, user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_id)
    assert draft is not None
    return draft


def _models(gateway: Gateway) -> ExplainerModels:
    return ExplainerModels(llm=gateway.client(), embedder=FakeEmbedder(), reranker=FakeReranker())


async def _drafted(
    services: CommandServices, gateway: Gateway, user_id: UUID, draft: Draft, decision: Decision
) -> Drafted | NotDrafted:
    return await draft_text(
        services,
        _models(gateway),
        draft=draft,
        spec=draft_specs()[draft.type],
        decision=decision,
        user_id=user_id,
        correlation_id=new_id(),
    )


# --- the drafter ---------------------------------------------------------------------------------


def test_each_type_with_drafted_fields_answers_with_their_lists() -> None:
    assert list(answer_model(DraftType.APPEAL).model_json_schema()["properties"]) == [
        "demand",
        "grounds",
    ]
    assert list(answer_model(DraftType.CHANGE_REPORT).model_json_schema()["properties"]) == [
        "review_request"
    ]


async def test_the_model_reads_the_decision_and_the_sections_its_letter_cites(
    services: CommandServices,
) -> None:
    user_id, draft, decision = await _draft(services, fields={"own_words": OWN_WORDS})
    await _sections(services, "17", "34", "35")
    gateway = Gateway(answering(appeal_text))

    await _drafted(services, gateway, user_id, draft, decision)

    (request,) = gateway.calls(Alias.DRAFT)
    messages = request["messages"]
    assert messages[1]["content"] == "Write every claim in Finnish.\n"
    assert json.loads(messages[2]["content"])["benefit"] == "housing_allowance"
    # The legal basis's section first, then the appeal sections the spec requires; ids as handles.
    lookups = [json.loads(m["content"]) for m in messages[3:]]
    assert [lookup["label"] for lookup in lookups] == ["17 §", "34 §", "35 §"]
    assert all(lookup["section_version_id"].startswith("ref-") for lookup in lookups)
    assert request["response_format"]["json_schema"]["name"] == "DraftedAppeal"
    # The user's own words never go to a model.
    assert all(OWN_WORDS not in json.dumps(body) for body in gateway.bodies)


async def test_each_field_keeps_only_its_supported_claims(services: CommandServices) -> None:
    user_id, draft, decision = await _draft(services)
    await _sections(services, "17", "34", "35")
    gateway = Gateway(answering(appeal_text))

    drafted = await _drafted(services, gateway, user_id, draft, decision)

    assert isinstance(drafted, Drafted)
    assert set(drafted.fields) == {"demand", "grounds"}
    assert drafted.fields["demand"].removed_claims == 0
    grounds = drafted.fields["grounds"]
    assert grounds.removed_claims == 4
    (dated,) = grounds.claims
    assert [p.text for p in dated.claim.parts if isinstance(p, TextRun)] == [
        "TUKEE Päätös on annettu ",
        ".",
    ]
    (slot,) = dated.slots
    assert slot.value.value == decision.decision_date
    # The digit, the unreturned section and the catalog claim never reached the judge.
    assert len(gateway.calls(Alias.VERIFY)) == 3
    assert drafted.verifier_alias is Alias.VERIFY
    # What the run read, for the agent eval's citation check (task 7.16).
    read = {p.section_key for p in drafted.evidence.passages.values()}
    assert read == {"17", "34", "35"}
    assert ObjectRef(type=ObjectType.DECISION, id=decision.id) in drafted.evidence.objects


async def test_a_required_field_the_verifier_empties_fails(services: CommandServices) -> None:
    user_id, draft, decision = await _draft(services)
    await _sections(services, "34", "35")

    def no_demand(decision: str, sections: list[str]) -> dict[str, Any]:
        return appeal_text(decision, sections) | {"demand": [legal(sections, "Kela hylkää.")]}

    drafted = await _drafted(services, Gateway(answering(no_demand)), user_id, draft, decision)

    assert drafted == NotDrafted(DraftTextFailure.FIELD_REMOVED)


async def test_an_answer_invalid_twice_fails(services: CommandServices) -> None:
    user_id, draft, decision = await _draft(services)
    gateway = Gateway(lambda body: completion(json.dumps({"demand": "TEST not a list"})))

    drafted = await _drafted(services, gateway, user_id, draft, decision)

    assert drafted == NotDrafted(DraftTextFailure.INVALID_ANSWER)
    assert len(gateway.calls(Alias.DRAFT)) == 2


@pytest.mark.parametrize(
    ("chosen", "words"), [("income", "Tulot ovat muuttuneet."), (None, NOT_CHOSEN)]
)
async def test_a_change_report_names_the_kind_of_change(
    services: CommandServices, chosen: str | None, words: str
) -> None:
    fields = None if chosen is None else {"change_kind": chosen}
    user_id, draft, decision = await _draft(services, DraftType.CHANGE_REPORT, fields)
    await _sections(services, "17", "20", "27")

    def review(decision: str, sections: list[str]) -> dict[str, Any]:
        return {"review_request": [legal(sections[1:], "TUKEE Ilmoitan muutoksesta.")]}

    gateway = Gateway(answering(review))
    drafted = await _drafted(services, gateway, user_id, draft, decision)

    assert isinstance(drafted, Drafted)
    assert set(drafted.fields) == {"review_request"}
    (request,) = gateway.calls(Alias.DRAFT)
    assert request["messages"][1]["content"] == (
        f"Write every claim in Finnish. The kind of change the person reports: {words}\n"
    )
    # The legal basis's section, then the reporting and review sections the spec requires.
    labels = [json.loads(m["content"])["label"] for m in request["messages"][3:]]
    assert labels == ["17 §", "20 §", "27 §"]


# --- the job -------------------------------------------------------------------------------------


async def test_the_job_stores_the_text_and_its_citations(services: CommandServices) -> None:
    user_id, draft, decision = await _draft(services)
    assert decision.decision_date is not None
    day = decision.decision_date
    _, s34, s35 = await _sections(services, "17", "34", "35")
    gateway = Gateway(answering(appeal_text))

    await run_draft_text(services, _models(gateway), draft.id, user_id, last_attempt=False)

    stored = await _stored(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.READY
    assert stored.fields["demand"] == (
        "TUKEE Valitan päätöksestä lautakuntaan (938/2014, 34 §; 938/2014, 35 §)."
    )
    assert stored.fields["grounds"] == f"TUKEE Päätös on annettu {day.day}.{day.month}.{day.year}."
    assert stored.drafted is not None and stored.drafted.removed_claims == 4
    assert stored.body is not None and stored.fields["demand"] in stored.body
    async with open_view(services, user_id) as view:
        citations = await view.repo(CitationRepository).list()
    owner = ObjectRef(type=ObjectType.DRAFT, id=draft.id)
    assert {(c.owner, c.section_version_id) for c in citations} == {(owner, s34), (owner, s35)}
    async with services.session_factory() as session:
        events = await EventRepository(session, user_id).list()
    assert (events[-1].command, events[-1].actor_id) == ("record_draft_text", DRAFT_JOB)

    # A second run of the job finds it recorded and calls no model.
    again = Gateway(answering(appeal_text))
    await run_draft_text(services, _models(again), draft.id, user_id, last_attempt=False)
    assert again.bodies == []


async def test_the_job_records_an_emptied_field_as_failed(services: CommandServices) -> None:
    user_id, draft, _ = await _draft(services)
    await _sections(services, "34", "35")

    def no_grounds(decision: str, sections: list[str]) -> dict[str, Any]:
        return appeal_text(decision, sections) | {"grounds": [case(decision, text("Väärin."))]}

    await run_draft_text(
        services, _models(Gateway(answering(no_grounds))), draft.id, user_id, last_attempt=False
    )

    stored = await _stored(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.FAILED
    assert stored.text_failure_reason is DraftTextFailure.FIELD_REMOVED
    assert stored.fields == draft.fields


async def test_a_draft_discarded_meanwhile_calls_no_model(services: CommandServices) -> None:
    user_id, draft, _ = await _draft(services)
    await _run(services, user_id, "discard_draft", {"draft_id": str(draft.id)})
    gateway = Gateway(answering(appeal_text))

    await run_draft_text(services, _models(gateway), draft.id, user_id, last_attempt=False)

    assert gateway.bodies == []
    stored = await _stored(services, user_id, draft.id)
    assert stored.text_failure_reason is DraftTextFailure.DRAFT_CLOSED


async def test_an_unavailable_model_is_retried_then_fails_the_text(
    services: CommandServices,
) -> None:
    user_id, draft, _ = await _draft(services)
    down = Gateway(answering(appeal_text), status=503)

    with pytest.raises(DraftRetryError):
        await run_draft_text(services, _models(down), draft.id, user_id, last_attempt=False)
    assert (await _stored(services, user_id, draft.id)).text_status is DraftTextStatus.PREPARING

    await run_draft_text(services, _models(down), draft.id, user_id, last_attempt=True)

    stored = await _stored(services, user_id, draft.id)
    assert stored.text_status is DraftTextStatus.FAILED
    assert stored.text_failure_reason is DraftTextFailure.MODELS_UNAVAILABLE


async def test_a_refused_request_fails_the_text_at_once(services: CommandServices) -> None:
    user_id, draft, _ = await _draft(services)

    await run_draft_text(
        services,
        _models(Gateway(answering(appeal_text), status=400)),
        draft.id,
        user_id,
        last_attempt=False,
    )

    stored = await _stored(services, user_id, draft.id)
    assert stored.text_failure_reason is DraftTextFailure.MODELS_UNAVAILABLE


async def test_an_outcome_that_cant_be_recorded_fails_the_text_on_the_last_attempt(
    services: CommandServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, draft, _ = await _draft(services)
    await _sections(services, "34", "35")

    async def refusing_fields(*args: Any, **kwargs: Any) -> Any:
        if "fields" in args[2]:
            raise RuntimeError("TEST the database went away")
        return await dispatch(*args, **kwargs)

    monkeypatch.setattr("raindeer.worker.drafts.dispatch", refusing_fields)
    models = _models(Gateway(answering(appeal_text)))

    with pytest.raises(DraftRetryError):
        await run_draft_text(services, models, draft.id, user_id, last_attempt=False)
    assert (await _stored(services, user_id, draft.id)).text_status is DraftTextStatus.PREPARING

    await run_draft_text(services, models, draft.id, user_id, last_attempt=True)

    stored = await _stored(services, user_id, draft.id)
    assert stored.text_failure_reason is DraftTextFailure.DRAFTER_FAILED
