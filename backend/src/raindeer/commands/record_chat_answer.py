"""record_chat_answer: a chat turn's outcome (system `chat`, ADR-0023, task 7.13).

The turn's code stores it, never the model: as a system command it is never offered as a tool.
It stores the assistant message under the id the stream announced in its `start` part, in the
question's thread, with the turn's tool calls: the verified answer (`complete`), the referral
alone (`complete`), or the failure's code (`failed`). An answer's section citations are stored as
`verified` with the verifier's alias, owned by the message, in this transaction
(`store_citations`); their ids go back into the stored claims. One answer per question. The
answer takes its question's agent; only a What if answer holds simulations and estimates
(ADR-0033), and they are stored in the message alone.
"""

from collections.abc import Sequence
from typing import Final, Self
from uuid import UUID

from pydantic import model_validator

from raindeer.commands._case import lock_case_file
from raindeer.commands._claims import store_citations
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    TransitionNotAllowedError,
    command,
)
from raindeer.db.repositories import ChatMessageRepository, EventRepository, NotFoundError
from raindeer.domain.actors import ActorKind
from raindeer.domain.chat import ChatAgent, ChatAnswerContent, ChatFailure, ChatToolCall
from raindeer.domain.claims import SectionCitation, VerifiedText
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.llm.aliases import Alias

_NAME = "record_chat_answer"
# The system actor that runs chat turns.
CHAT_AGENT: Final = "chat"


class RecordChatAnswer(CommandInput):
    # The assistant message's id, as the stream's `start` part announced it.
    message_id: UUID
    # The user's question this answers.
    question_id: UUID
    outcome: ChatAnswerContent | ChatFailure
    tool_calls: tuple[ChatToolCall, ...] = ()
    # An answer with claims: the verifier that kept them.
    verifier_alias: Alias | None = None

    @model_validator(mode="after")
    def _verifier_with_claims(self) -> Self:
        has_claims = isinstance(self.outcome, ChatAnswerContent) and bool(self.outcome.claims)
        if has_claims != (self.verifier_alias is not None):
            raise ValueError("claims come with their verifier's alias, and only they")
        return self


@command(_NAME, input=RecordChatAnswer, actors={ActorKind.SYSTEM})
async def record_chat_answer(ctx: CommandContext, input: RecordChatAnswer) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    messages = ChatMessageRepository(ctx.session, ctx.cipher)
    question = await messages.get(input.question_id)
    if question is None or question.role is not ChatRole.USER:
        raise NotFoundError(f"no chat question {input.question_id} for this user")
    asked = await EventRepository(ctx.session, ctx.user_id).get(question.origin_event_id)
    if asked is None or asked.correlation_id != ctx.correlation_id:
        # The answer must carry its turn's correlation id: replays and discard_draft find the
        # turn's messages by it.
        raise InvalidInputError(_NAME, [{"loc": ["question_id"], "type": "another_turn"}])
    turn = await messages.of_turn(question.thread_id, ctx.correlation_id)
    if any(m.role is ChatRole.ASSISTANT for m in turn):
        raise TransitionNotAllowedError(f"question {question.id} is answered already")
    outcome = input.outcome
    has_results = isinstance(outcome, ChatAnswerContent) and bool(
        outcome.simulations or outcome.estimates
    )
    if has_results and question.agent is not ChatAgent.WHAT_IF:
        raise InvalidInputError(_NAME, [{"loc": ["outcome"], "type": "agent_mismatch"}])
    if isinstance(outcome, ChatAnswerContent) and outcome.claims:
        assert input.verifier_alias is not None  # checked by the input
        owner = ObjectRef(type=ObjectType.CHAT_MESSAGE, id=input.message_id)
        outcome = await _with_citations(ctx, owner, outcome, input.verifier_alias)
    failed = isinstance(outcome, ChatFailure)
    message = ChatMessage(
        id=input.message_id,
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        thread_id=question.thread_id,
        context_object=question.context_object,
        role=ChatRole.ASSISTANT,
        content=outcome,
        tool_calls=input.tool_calls,
        status=ChatMessageStatus.FAILED if failed else ChatMessageStatus.COMPLETE,
        agent=question.agent,
    )
    await messages.add(message)
    return [ResultRef(type=ObjectType.CHAT_MESSAGE, id=message.id, status=message.status.value)]


async def _with_citations(
    ctx: CommandContext, owner: ObjectRef, answer: ChatAnswerContent, alias: Alias
) -> ChatAnswerContent:
    """`answer` with every section citation stored and its id set, claims in the same order."""
    if any(
        isinstance(c, SectionCitation) and c.citation_id is not None
        for shown in answer.claims
        for c in shown.claim.citations
    ):
        raise InvalidInputError(_NAME, [{"loc": ["outcome"], "type": "citations_stored"}])
    stored = await store_citations(
        ctx, owner, VerifiedText(claims=tuple(s.claim for s in answer.claims)), alias
    )
    claims = tuple(
        shown.evolve(claim=claim) for shown, claim in zip(answer.claims, stored.claims, strict=True)
    )
    return answer.evolve(claims=claims)
