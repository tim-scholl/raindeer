"""post_chat_message: store the user's chat question and its context object (user only,
ADR-0023).

It runs only from `POST /v1/chat`, which then streams the answer, so it has no command route of
its own. Without a `thread_id` it starts a thread on `context`, which must be the user's; a
thread keeps its context, so a `context` sent with a `thread_id` must be the thread's own. A
thread also keeps the agent that answers it (ADR-0033): `agent` must be the thread's own
(`agent_mismatch`), and a What if thread takes no context (`context_not_allowed`, D8). The
event carries the turn's correlation id: the answer and the turn's tool calls find the thread
from it (ADR-0025 amendment 2026-11-03).
"""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from raindeer.commands._case import lock_case_file
from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    InvalidInputError,
    command,
)
from raindeer.db.repositories import ChatMessageRepository, NotFoundError
from raindeer.db.repositories.case_file import CASE_REPOSITORIES
from raindeer.domain.actors import ActorKind
from raindeer.domain.chat import ChatAgent, ChatText
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ChatRole, Locale
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import ChatMessageStatus

_NAME = "post_chat_message"

# A literal, so the API schema lists the types a client may send.
ChatContextType = Literal[
    ObjectType.DOCUMENT,
    ObjectType.DECISION,
    ObjectType.BENEFIT,
    ObjectType.FACT,
    ObjectType.DEADLINE,
    ObjectType.OBLIGATION,
    ObjectType.FINDING,
    ObjectType.SCENARIO,
    ObjectType.DRAFT,
]


class ChatContext(CommandInput):
    """The object in view when the user asked."""

    type: ChatContextType
    id: UUID


class PostChatMessage(CommandInput):
    thread_id: UUID | None = None
    context: ChatContext | None = None
    message: ChatText
    # The language the answer is written in: the UI's locale.
    locale: Locale
    # The agent that answers: the chat agent, or the What if assistant (ADR-0033).
    agent: ChatAgent = ChatAgent.CHAT

    @property
    def context_ref(self) -> ObjectRef | None:
        return (
            None if self.context is None else ObjectRef(type=self.context.type, id=self.context.id)
        )


@command(_NAME, input=PostChatMessage, actors={ActorKind.USER})
async def post_chat_message(ctx: CommandContext, input: PostChatMessage) -> Sequence[ResultRef]:
    await lock_case_file(ctx)
    messages = ChatMessageRepository(ctx.session, ctx.cipher)
    if input.thread_id is None:
        thread_id = new_id()
        _check_agent_takes_context(input)
        context = input.context_ref
        if context is not None:
            await _check_context(ctx, context)
    else:
        first = await messages.first_in_thread(input.thread_id)
        if first is None:
            raise NotFoundError(f"no chat thread {input.thread_id} for this user")
        if input.agent is not first.agent:
            raise InvalidInputError(_NAME, [{"loc": ["agent"], "type": "agent_mismatch"}])
        _check_agent_takes_context(input)
        thread_id, context = input.thread_id, first.context_object
        if input.context is not None and input.context_ref != context:
            raise InvalidInputError(_NAME, [{"loc": ["context"], "type": "context_mismatch"}])
    message = ChatMessage(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        thread_id=thread_id,
        context_object=context,
        role=ChatRole.USER,
        content=input.message,
        status=ChatMessageStatus.COMPLETE,
        agent=input.agent,
    )
    await messages.add(message)
    return [ResultRef(type=ObjectType.CHAT_MESSAGE, id=message.id, status=message.status.value)]


def _check_agent_takes_context(input: PostChatMessage) -> None:
    if input.agent is ChatAgent.WHAT_IF and input.context is not None:
        raise InvalidInputError(_NAME, [{"loc": ["context"], "type": "context_not_allowed"}])


async def _check_context(ctx: CommandContext, context: ObjectRef) -> None:
    """The object in view must be the user's: a chat about someone else's object is not found."""
    repository = CASE_REPOSITORIES[context.type](ctx.session, ctx.cipher)
    if await repository.get(context.id) is None:
        raise NotFoundError(f"no {context.type.value} {context.id} for this user")
