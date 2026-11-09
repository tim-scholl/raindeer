"""post_chat_message and record_chat_answer (ADR-0023, task 7.13): a question starts or continues
a thread on its context; the turn's answer, referral or failure is stored once, under the turn's
correlation id, with its section citations as `verified`."""

from datetime import date
from typing import Any
from uuid import UUID

import pytest
from command_support import register, seed_decision, seed_draft, user_key
from sqlalchemy import text

from corpus_support import seed_section_version
from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands.record_chat_answer import CHAT_AGENT
from raindeer.db.repositories import ChatMessageRepository, CitationRepository
from raindeer.domain.chat import (
    ChatAnswerContent,
    ChatAnswerKind,
    ChatErrorCode,
    ChatFailure,
    ChatToolCall,
)
from raindeer.domain.claims import Claim, ClaimKind, SectionCitation, ShownClaim, TextRun
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import ChatMessageStatus, CitationStatus
from raindeer.llm.aliases import Alias
from raindeer.security.crypto import FieldCipher

CHAT = Actor.system(CHAT_AGENT)
AS_OF = date(2026, 9, 1)


async def _ask(
    services: CommandServices,
    user_id: UUID,
    *,
    message: str = "TEST Voinko valittaa?",
    context: ObjectRef | None = None,
    thread_id: UUID | None = None,
    correlation_id: UUID | None = None,
) -> ChatMessage:
    input: dict[str, Any] = {"message": message, "locale": "fi"}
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
        correlation_id=correlation_id or new_id(),
    )
    (ref,) = result.objects
    assert ref.type is ObjectType.CHAT_MESSAGE
    (stored,) = [m for m in await _messages(services, user_id) if m.id == ref.id]
    return stored


async def _messages(services: CommandServices, user_id: UUID) -> list[ChatMessage]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await ChatMessageRepository(session, cipher).list()


async def _record(
    services: CommandServices,
    user_id: UUID,
    question: ChatMessage,
    correlation_id: UUID,
    outcome: ChatAnswerContent | ChatFailure,
    *,
    message_id: UUID | None = None,
    tool_calls: tuple[ChatToolCall, ...] = (),
    alias: Alias | None = None,
    actor: Actor = CHAT,
) -> CommandResult:
    input: dict[str, Any] = {
        "message_id": str(message_id or new_id()),
        "question_id": str(question.id),
        "outcome": outcome.model_dump(mode="json"),
        "tool_calls": [call.model_dump(mode="json") for call in tool_calls],
    }
    if alias is not None:
        input["verifier_alias"] = alias.value
    return await dispatch(
        services,
        "record_chat_answer",
        input,
        actor=actor,
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=correlation_id,
    )


def _legal(section_version_id: UUID) -> ShownClaim:
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(TextRun(text="TEST Valitus tehdään lautakunnalle."),),
            citations=(SectionCitation(section_version_id=section_version_id),),
        )
    )


# --- post_chat_message --------------------------------------------------------------------------


async def test_a_question_without_a_thread_starts_one_on_its_context(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    context = ObjectRef(type=ObjectType.DECISION, id=decision.id)

    question = await _ask(services, user_id, context=context)

    assert question.role is ChatRole.USER
    assert question.content == "TEST Voinko valittaa?"
    assert question.context_object == context
    assert question.status is ChatMessageStatus.COMPLETE


async def test_a_question_in_a_thread_keeps_the_threads_context(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    context = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    first = await _ask(services, user_id, context=context)

    second = await _ask(services, user_id, thread_id=first.thread_id, message="TEST Entä sitten?")

    assert second.thread_id == first.thread_id
    assert second.context_object == context


async def test_a_question_without_context_starts_a_thread_without_one(
    services: CommandServices,
) -> None:
    user_id = await register(services)

    question = await _ask(services, user_id)

    assert question.context_object is None


async def test_another_context_in_a_thread_is_refused(services: CommandServices) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    draft = await seed_draft(services, user_id)
    first = await _ask(
        services, user_id, context=ObjectRef(type=ObjectType.DECISION, id=decision.id)
    )

    with pytest.raises(InvalidInputError):
        await _ask(
            services,
            user_id,
            thread_id=first.thread_id,
            context=ObjectRef(type=ObjectType.DRAFT, id=draft.id),
        )


async def test_another_users_context_or_thread_is_not_found(services: CommandServices) -> None:
    owner = await register(services)
    decision = await seed_decision(services, owner)
    context = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    thread = (await _ask(services, owner, context=context)).thread_id
    other = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _ask(services, other, context=context)
    with pytest.raises(ObjectNotFoundError):
        await _ask(services, other, thread_id=thread)


async def test_a_question_keeps_its_turns_correlation_id(services: CommandServices) -> None:
    user_id = await register(services)
    turn = new_id()

    question = await _ask(services, user_id, correlation_id=turn)

    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        repository = ChatMessageRepository(session, cipher)
        assert await repository.thread_of(turn) == question.thread_id
        assert [m.id for m in await repository.of_turn(question.thread_id, turn)] == [question.id]


# --- record_chat_answer -------------------------------------------------------------------------


async def test_an_answer_is_stored_with_its_tool_calls_and_verified_citations(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    decision = await seed_decision(services, user_id)
    context = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    turn = new_id()
    question = await _ask(services, user_id, context=context, correlation_id=turn)
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, key="34")
    answer = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER,
        claims=(_legal(section.id),),
        removed_claims=1,
        objects=(context,),
        as_of=AS_OF,
    )
    calls = (ChatToolCall(position=1, name="get_section"),)
    message_id = new_id()

    await _record(
        services,
        user_id,
        question,
        turn,
        answer,
        message_id=message_id,
        tool_calls=calls,
        alias=Alias.VERIFY,
    )

    (stored,) = [m for m in await _messages(services, user_id) if m.role is ChatRole.ASSISTANT]
    assert stored.id == message_id
    assert stored.thread_id == question.thread_id
    assert stored.context_object == context
    assert stored.status is ChatMessageStatus.COMPLETE
    assert stored.tool_calls == calls
    assert isinstance(stored.content, ChatAnswerContent)
    assert stored.content.removed_claims == 1
    (claim,) = stored.content.claims
    (cited,) = claim.claim.citations
    assert isinstance(cited, SectionCitation) and cited.citation_id is not None
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        (citation,) = await CitationRepository(session, cipher).list()
    assert citation.id == cited.citation_id
    assert citation.owner == ObjectRef(type=ObjectType.CHAT_MESSAGE, id=message_id)
    assert citation.status is CitationStatus.VERIFIED
    assert citation.verifier_alias == Alias.VERIFY.value


async def test_messages_and_tool_calls_are_ciphertext(services: CommandServices) -> None:
    user_id = await register(services)
    turn = new_id()
    question = await _ask(services, user_id, message="TEST plaintext-question", correlation_id=turn)
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, key="34")
    answer = ChatAnswerContent(
        kind=ChatAnswerKind.ANSWER, claims=(_legal(section.id),), as_of=AS_OF
    )
    calls = (ChatToolCall(position=1, name="search_corpus", error="not_found"),)
    await _record(services, user_id, question, turn, answer, tool_calls=calls, alias=Alias.VERIFY)

    async with services.session_factory() as session:
        rows = await session.execute(
            text("SELECT row_to_json(t)::text FROM chat_messages t WHERE t.user_id = :user_id"),
            {"user_id": user_id},
        )
        dumps = list(rows.scalars())
    assert len(dumps) == 2
    for dump in dumps:
        for plaintext in ("plaintext-question", "lautakunnalle", "search_corpus", "not_found"):
            assert plaintext not in dump


async def test_a_referral_and_a_failure_are_stored(services: CommandServices) -> None:
    user_id = await register(services)
    first_turn, second_turn = new_id(), new_id()
    first = await _ask(services, user_id, correlation_id=first_turn)
    second = await _ask(services, user_id, thread_id=first.thread_id, correlation_id=second_turn)
    referral = ChatAnswerContent(kind=ChatAnswerKind.REFERRAL, referral="legal_aid", as_of=AS_OF)
    failure = ChatFailure(error=ChatErrorCode.MODEL_UNAVAILABLE)

    await _record(services, user_id, first, first_turn, referral)
    await _record(services, user_id, second, second_turn, failure)

    answers = [m for m in await _messages(services, user_id) if m.role is ChatRole.ASSISTANT]
    assert [(m.status, m.content) for m in answers] == [
        (ChatMessageStatus.COMPLETE, referral),
        (ChatMessageStatus.FAILED, failure),
    ]


async def test_a_question_is_answered_once(services: CommandServices) -> None:
    user_id = await register(services)
    turn = new_id()
    question = await _ask(services, user_id, correlation_id=turn)
    failure = ChatFailure(error=ChatErrorCode.AGENT_FAILED)
    await _record(services, user_id, question, turn, failure)

    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, question, turn, failure)


async def test_an_answer_under_another_turns_correlation_id_is_refused(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    question = await _ask(services, user_id, correlation_id=new_id())

    with pytest.raises(InvalidInputError):
        await _record(
            services, user_id, question, new_id(), ChatFailure(error=ChatErrorCode.AGENT_FAILED)
        )


async def test_claims_need_their_verifier_and_a_referral_has_none(
    services: CommandServices,
) -> None:
    user_id = await register(services)
    turn = new_id()
    question = await _ask(services, user_id, correlation_id=turn)
    answer = ChatAnswerContent(kind=ChatAnswerKind.ANSWER, claims=(_legal(new_id()),), as_of=AS_OF)

    with pytest.raises(InvalidInputError):
        await _record(services, user_id, question, turn, answer)
    with pytest.raises(ValueError, match="referral"):
        ChatAnswerContent(
            kind=ChatAnswerKind.REFERRAL,
            referral="legal_aid",
            claims=(_legal(new_id()),),
            as_of=AS_OF,
        )


async def test_only_the_chat_system_actor_records_an_answer(services: CommandServices) -> None:
    user_id = await register(services)
    turn = new_id()
    question = await _ask(services, user_id, correlation_id=turn)
    failure = ChatFailure(error=ChatErrorCode.AGENT_FAILED)

    for actor in (Actor.user(user_id), Actor.agent(CHAT_AGENT)):
        with pytest.raises(ActorNotPermittedError):
            await _record(services, user_id, question, turn, failure, actor=actor)


async def test_an_answer_to_another_users_question_is_not_found(
    services: CommandServices,
) -> None:
    owner = await register(services)
    turn = new_id()
    question = await _ask(services, owner, correlation_id=turn)
    other = await register(services)

    with pytest.raises(ObjectNotFoundError):
        await _record(
            services, other, question, turn, ChatFailure(error=ChatErrorCode.AGENT_FAILED)
        )
