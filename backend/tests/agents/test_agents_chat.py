"""The chat agent and its turn against a scripted model (ADR-0023, ADR-0024, task 7.13): the scope
check, the object in view loaded first, the tool loop, the claims written and verified, what is
recorded for each outcome, and the commands a turn may call. Replayed real runs are in
test_agents_chat_cassettes.py."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

import httpx2
import pytest
from agent_support import completion, tool_call
from chat_support import (
    Aleksi,
    Gateway,
    chat_models,
    claims,
    in_view,
    seed_aleksi,
    text,
    tool_results,
)
from pydantic import SecretStr

from corpus.fakes import FakeEmbedder, FakeReranker
from corpus_support import seed_section_version
from llm.llm_support import budget_exceeded_response
from raindeer.agents.chat import ANSWER_PROMPT, ChatEvents, ChatModels, ChatTurn, run_turn
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.corpus.statutes import STATUTES
from raindeer.db.repositories import (
    ChatMessageRepository,
    DeadlineRepository,
    DraftRepository,
    FindingRepository,
)
from raindeer.domain.chat import (
    ChatAnswerContent,
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatStatus,
    ChatToolCall,
)
from raindeer.domain.claims import ObjectCitation, SectionCitation
from raindeer.domain.findings import FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole, Locale
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    ChatMessageStatus,
    DeadlineStatus,
    DraftStatus,
    FindingStatus,
)
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.prompts.registry import load
from raindeer.queries._view import open_view

TODAY = date(2026, 10, 4)

type Step = dict[str, Any] | Callable[[list[dict[str, Any]]], dict[str, Any]]


async def _ask(
    services: CommandServices,
    user_id: UUID,
    question: str = "TEST Voinko valittaa tästä päätöksestä?",
    *,
    context: ObjectRef | None = None,
    thread_id: UUID | None = None,
) -> ChatTurn:
    """The question as `POST /v1/chat` stores it, and its turn."""
    correlation_id = new_id()
    input: dict[str, Any] = {"message": question, "locale": "fi"}
    if context is not None:
        input["context"] = {"type": context.type.value, "id": str(context.id)}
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
        locale=Locale.FI,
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


async def _messages(services: CommandServices, user_id: UUID) -> list[ChatMessage]:
    async with open_view(services, user_id) as view:
        return await view.repo(ChatMessageRepository).list()


async def _answer(services: CommandServices, turn: ChatTurn) -> ChatMessage:
    (answer,) = [m for m in await _messages(services, turn.user_id) if m.id == turn.message_id]
    return answer


def _decision(aleksi: Aleksi) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=aleksi.decision_id)


async def _section_34(services: CommandServices) -> UUID:
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(
            session, key="34", subsections=("TEST valitus lautakunnalle.",)
        )
    return section.id


# --- an answer -----------------------------------------------------------------------------------


def _appeal_answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Claims on the decision in view and on the section the loop read."""
    decision = in_view(messages)
    deadline = decision["deadlines"][0]["id"]
    (section,) = tool_results(messages)
    return claims(
        {
            "kind": "case",
            "parts": [
                text("TUKEE Valitusaikasi päättyy "),
                {"type": "slot", "slot": "deadline.due_date", "ref": deadline},
                text("."),
            ],
            "cites": [deadline],
        },
        {
            "kind": "legal",
            "parts": [text("TUKEE Valitus tehdään muutoksenhakulautakunnalle.")],
            "cites": [section["section_version_id"]],
        },
        # A digit: refused before the judge.
        {"kind": "case", "parts": [text("Sinulla on 30 päivää.")], "cites": [decision["id"]]},
        # Not supported by the judge.
        {"kind": "case", "parts": [text("Kela maksaa aina.")], "cites": [decision["id"]]},
    )


async def test_an_answer_keeps_its_verified_claims(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)
    section_id = await _section_34(services)
    gateway = Gateway(
        [
            completion(
                calls=[tool_call("get_section", {"statute_id": "938/2014", "section": "34"})]
            ),
            completion("TEST Voit valittaa lautakunnalle."),
            _appeal_answer,
        ]
    )
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))
    heard = Heard()

    recorded = await run_turn(services, chat_models(gateway), turn, heard.events())

    assert heard.statuses == [ChatStatus.THINKING, ChatStatus.SEARCHING, ChatStatus.CHECKING]
    assert heard.tools == [ChatToolCall(position=1, name="get_section")]
    answer = await _answer(services, turn)
    assert answer.role is ChatRole.ASSISTANT and answer.status is ChatMessageStatus.COMPLETE
    # The stored answer has its citations' ids; the turn's outcome is as judged.
    assert isinstance(recorded.outcome, ChatAnswerContent)
    assert isinstance(answer.content, ChatAnswerContent)
    assert answer.content.kind is ChatAnswerKind.ANSWER
    assert answer.content.removed_claims == 2
    due, legal = answer.content.claims
    deadline = ObjectRef(type=ObjectType.DEADLINE, id=aleksi.deadline_id)
    assert due.claim.citations == (ObjectCitation(object=deadline),)
    (slot,) = due.slots
    assert (slot.slot, slot.ref) == ("deadline.due_date", aleksi.deadline_id)
    (cited,) = legal.claim.citations
    assert isinstance(cited, SectionCitation) and cited.section_version_id == section_id
    # Stored as verified: the id is set.
    assert cited.citation_id is not None
    # The cards are what the kept claims cite: the deadline; the section came from a corpus tool.
    assert answer.content.objects == (deadline,)
    # Cited as of the September period's start, the decision's day.
    assert answer.content.as_of == date(2026, 9, 1)
    assert answer.tool_calls == (ChatToolCall(position=1, name="get_section"),)
    assert len(gateway.calls(Alias.VERIFY)) == 3
    # What the turn read, for the agent eval's citation check (task 7.16): the tool's section
    # and the object in view.
    assert recorded.evidence is not None
    assert set(recorded.evidence.passages) == {section_id}
    assert deadline in recorded.evidence.objects


async def test_the_cards_are_what_the_answer_cites_not_what_the_tools_read(
    services: CommandServices,
) -> None:
    """Task A.6: a list tool's objects (the case file's facts) are no cards unless a claim cites
    them, and the object in view is none even when cited."""
    aleksi = await seed_aleksi(services)

    def answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
        decision = in_view(messages)
        (listed,) = tool_results(messages)
        return claims(
            {
                "kind": "case",
                "parts": [text("TUKEE Päätöksessä ei kerrota laskentatapaa.")],
                "cites": [decision["id"]],
            },
            {
                "kind": "case",
                "parts": [text("TUKEE Kansiossasi on tietoja tuloistasi.")],
                "cites": [listed["facts"][0]["id"]],
            },
        )

    gateway = Gateway(
        [
            completion(calls=[tool_call("list_facts", {})]),
            completion("TEST Laskentatapaa ei kerrota."),
            answer,
        ]
    )
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))

    await run_turn(services, chat_models(gateway), turn, Heard().events())

    answer_message = await _answer(services, turn)
    assert isinstance(answer_message.content, ChatAnswerContent)
    assert len(answer_message.content.claims) == 2
    (cited_fact,) = answer_message.content.claims[1].claim.citations
    assert isinstance(cited_fact, ObjectCitation)
    # The one cited fact only, though the tool returned all of them; no card for the decision.
    assert answer_message.content.objects == (cited_fact.object,)
    (call,) = answer_message.tool_calls
    assert len(call.objects) > 1 and cited_fact.object in call.objects


async def test_the_model_starts_from_the_object_in_view(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway(
        [
            completion("TEST Voit valittaa."),
            lambda messages: claims(
                {
                    "kind": "case",
                    "parts": [text("TUKEE Päätös koskee asumistukea.")],
                    "cites": [in_view(messages)["id"]],
                }
            ),
        ]
    )
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))

    await run_turn(services, chat_models(gateway), turn, Heard().events())

    loop, written = gateway.calls(Alias.EXPLAIN)
    messages = loop["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "user"]
    assert in_view(messages)["id"].startswith("ref-")
    assert messages[2]["content"] == "TEST Voinko valittaa tästä päätöksestä?"
    assert {t["function"]["name"] for t in loop["tools"]} >= {
        "get_decision",
        "search_corpus",
        "track_deadline",
        "create_draft",
        "discard_draft",
        "generate_draft_text",
    }
    # Never offered: a forbidden command, and the system's own.
    offered = {t["function"]["name"] for t in loop["tools"]}
    assert "record_chat_answer" not in offered and "record_draft_text" not in offered
    # The claims follow the loop's prose answer, redacted, then the instruction.
    assert [m["role"] for m in written["messages"][-2:]] == ["assistant", "user"]
    assert written["messages"][-1]["content"].endswith("every claim in Finnish.\n")
    assert written["response_format"]["json_schema"]["name"] == "ModelChatAnswer"


async def test_a_follow_up_sends_the_earlier_turn(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)

    def answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
        return claims(
            {
                "kind": "case",
                "parts": [text("TUKEE Päätös koskee asumistukea.")],
                "cites": [in_view(messages)["id"]],
            }
        )

    first = await _ask(services, aleksi.user_id, context=_decision(aleksi))
    gateway = Gateway([completion("TEST vastaus."), answer, completion("TEST lisää."), answer])
    await run_turn(services, chat_models(gateway), first, Heard().events())
    thread = (await _answer(services, first)).thread_id

    second = await _ask(services, aleksi.user_id, "TEST Entä sitten?", thread_id=thread)
    await run_turn(services, chat_models(gateway), second, Heard().events())

    route = gateway.calls(Alias.SMALL)[-1]["messages"]
    assert route[-2]["content"] == "Earlier question: TEST Voinko valittaa tästä päätöksestä?"
    assert route[-1]["content"] == "Question: TEST Entä sitten?"
    loop = gateway.calls(Alias.EXPLAIN)[2]["messages"]
    assert [m["role"] for m in loop] == ["system", "user", "user", "assistant", "user"]
    assert loop[3]["content"] == "TUKEE Päätös koskee asumistukea."
    assert loop[4]["content"] == "TEST Entä sitten?"


# --- out of scope --------------------------------------------------------------------------------


async def test_an_out_of_scope_question_gets_the_referral_alone(
    services: CommandServices,
) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway([], route={"in_scope": False, "referral": "tax"})
    turn = await _ask(services, aleksi.user_id, "TEST Miten täytän veroilmoituksen?")
    heard = Heard()

    await run_turn(services, chat_models(gateway), turn, heard.events())

    assert heard.statuses == [ChatStatus.THINKING]
    answer = await _answer(services, turn)
    assert isinstance(answer.content, ChatAnswerContent)
    assert (answer.content.kind, answer.content.referral) == (ChatAnswerKind.REFERRAL, "tax")
    assert answer.content.claims == () and answer.tool_calls == ()
    assert gateway.calls(Alias.EXPLAIN) == [] and gateway.calls(Alias.VERIFY) == []
    route = gateway.calls(Alias.SMALL)[0]["messages"]
    assert route[1]["content"] == "The person is looking at: nothing in particular.\n"


async def test_a_referral_outside_the_catalog_fails_the_turn(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway([], route={"in_scope": False, "referral": "TEST_unknown"})
    turn = await _ask(services, aleksi.user_id)

    recorded = await run_turn(services, chat_models(gateway), turn, Heard().events())

    # Answered invalid twice, so no route: the turn fails rather than guess.
    assert recorded.outcome == ChatFailure(error=ChatErrorCode.AGENT_FAILED)
    assert len(gateway.calls(Alias.SMALL)) == 2


# --- failures ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "error"),
    [(503, ChatErrorCode.MODEL_UNAVAILABLE), (400, ChatErrorCode.AGENT_FAILED)],
)
async def test_a_model_error_is_recorded_as_failed(
    services: CommandServices, status: int, error: ChatErrorCode
) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway([], status=status)
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))
    heard = Heard()

    recorded = await run_turn(services, chat_models(gateway), turn, heard.events())

    assert recorded.outcome == ChatFailure(error=error)
    answer = await _answer(services, turn)
    assert answer.status is ChatMessageStatus.FAILED
    assert answer.content == ChatFailure(error=error)
    assert heard.statuses == [ChatStatus.THINKING, ChatStatus.SEARCHING]


async def test_a_spent_budget_is_its_own_failure(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway([])
    turn = await _ask(services, aleksi.user_id)

    def spent(request: httpx2.Request) -> httpx2.Response:
        return budget_exceeded_response()

    llm = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=httpx2.MockTransport(spent),
        max_retries=0,
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )
    models = ChatModels(llm=llm, embedder=FakeEmbedder(), reranker=FakeReranker())

    recorded = await run_turn(services, models, turn, Heard().events())

    assert recorded.outcome == ChatFailure(error=ChatErrorCode.BUDGET_EXCEEDED)
    assert gateway.bodies == []


async def test_an_answer_whose_claims_are_all_removed_is_stored(
    services: CommandServices,
) -> None:
    aleksi = await seed_aleksi(services)
    gateway = Gateway(
        [
            completion("TEST vastaus."),
            lambda messages: claims(
                {
                    "kind": "case",
                    "parts": [text("Kela maksaa aina.")],
                    "cites": [in_view(messages)["id"]],
                },
                {"kind": "case", "parts": [text("Sinulla on 30 päivää.")], "cites": ["ref-1"]},
            ),
        ]
    )
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))

    recorded = await run_turn(services, chat_models(gateway), turn, Heard().events())

    # Shown as an answer with nothing kept, so the UI says statements were left out.
    answer = await _answer(services, turn)
    assert answer.status is ChatMessageStatus.COMPLETE
    assert isinstance(answer.content, ChatAnswerContent)
    assert (answer.content.claims, answer.content.removed_claims) == ((), 2)
    assert recorded.outcome == answer.content


async def test_an_answer_without_valid_claims_fails_the_turn(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)
    invalid = completion(json.dumps({"claims": []}))
    gateway = Gateway([completion("TEST vastaus."), invalid, invalid])
    turn = await _ask(services, aleksi.user_id, context=_decision(aleksi))

    recorded = await run_turn(services, chat_models(gateway), turn, Heard().events())

    assert recorded.outcome == ChatFailure(error=ChatErrorCode.AGENT_FAILED)
    assert gateway.calls(Alias.VERIFY) == []


# --- commands in a turn --------------------------------------------------------------------------


async def test_a_proposal_to_track_a_deadline_is_accepted_by_the_user(
    services: CommandServices,
) -> None:
    aleksi = await seed_aleksi(services)

    def track(messages: list[dict[str, Any]]) -> dict[str, Any]:
        deadline = in_view(messages)["deadlines"][0]["id"]
        return completion(calls=[tool_call("track_deadline", {"deadline_id": deadline})])

    def answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
        (proposed,) = tool_results(messages)
        (finding,) = proposed["objects"]
        return claims(
            {
                "kind": "case",
                "parts": [text("TUKEE Ehdotin valitusajan seuraamista; vahvista se.")],
                "cites": [finding["id"]],
            }
        )

    gateway = Gateway([track, completion("TEST Ehdotin seurantaa."), answer])
    turn = await _ask(
        services, aleksi.user_id, "TEST Muistuta minua valitusajasta.", context=_decision(aleksi)
    )
    heard = Heard()

    await run_turn(services, chat_models(gateway), turn, heard.events())

    async with open_view(services, aleksi.user_id) as view:
        (finding,) = [
            f
            for f in await view.repo(FindingRepository).list()
            if f.kind is FindingKind.AGENT_PROPOSAL
        ]
    finding_ref = ObjectRef(type=ObjectType.FINDING, id=finding.id)
    assert heard.tools == [ChatToolCall(position=1, name="track_deadline", objects=(finding_ref,))]
    answer_message = await _answer(services, turn)
    assert isinstance(answer_message.content, ChatAnswerContent)
    # The card the UI shows for a proposal: the finding among the answer's objects.
    assert answer_message.content.objects == (finding_ref,)
    (claim,) = answer_message.content.claims
    assert claim.claim.citations == (ObjectCitation(object=finding_ref),)

    await dispatch(
        services,
        "accept_finding",
        {"finding_id": str(finding.id)},
        actor=Actor.user(aleksi.user_id),
        user_id=aleksi.user_id,
        idempotency_key=new_id(),
    )

    async with open_view(services, aleksi.user_id) as view:
        deadline = await view.repo(DeadlineRepository).get(aleksi.deadline_id)
        accepted = await view.repo(FindingRepository).get(finding.id)
    assert deadline is not None and deadline.status is DeadlineStatus.TRACKED
    assert accepted is not None and accepted.status is FindingStatus.ACCEPTED


async def test_a_draft_created_in_a_turn_is_discarded_in_it(services: CommandServices) -> None:
    aleksi = await seed_aleksi(services)

    def discard(messages: list[dict[str, Any]]) -> dict[str, Any]:
        (created,) = tool_results(messages)
        (draft,) = created["objects"]
        return completion(
            calls=[tool_call("discard_draft", {"draft_id": draft["id"]}, call_id="call_b")]
        )

    def answer(messages: list[dict[str, Any]]) -> dict[str, Any]:
        _, discarded = tool_results(messages)
        (draft,) = discarded["objects"]
        return claims(
            {
                "kind": "case",
                "parts": [text("TUKEE Poistin luonnoksen.")],
                "cites": [draft["id"]],
            }
        )

    gateway = Gateway(
        [
            completion(calls=[tool_call("create_draft", {"type": "data_request"})]),
            discard,
            completion("TEST Poistin luonnoksen."),
            answer,
        ]
    )
    turn = await _ask(services, aleksi.user_id, "TEST Tee tietopyyntö ja poista se.")
    heard = Heard()

    await run_turn(services, chat_models(gateway), turn, heard.events())

    async with open_view(services, aleksi.user_id) as view:
        (draft,) = await view.repo(DraftRepository).list()
    # Discarded directly, not proposed: an agent made it in this thread (ADR-0025).
    assert draft.status is DraftStatus.DISCARDED
    assert [(c.position, c.name, c.error) for c in heard.tools] == [
        (1, "create_draft", None),
        (2, "discard_draft", None),
    ]
    async with open_view(services, aleksi.user_id) as view:
        findings = await view.repo(FindingRepository).list()
    assert not [f for f in findings if f.kind is FindingKind.AGENT_PROPOSAL]


def test_the_answer_prompt_names_every_act_in_the_corpus() -> None:
    # The model reads acts by statute id; from v2 the prompt lists them, so it neither guesses an
    # id nor searches for an act the corpus lacks (task 7.16b, in-08 and in-10).
    prompt = load(*ANSWER_PROMPT)

    assert [id for id in STATUTES if id not in prompt.system] == []
