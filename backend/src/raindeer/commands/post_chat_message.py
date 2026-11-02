"""post_chat_message: store the user's chat question and its context object (user only,
ADR-0023).

It runs only from `POST /v1/chat`, which then streams the answer, so it has no command route of
its own. Without a `thread_id` it starts a thread on `context`; a thread keeps its context. The
contract is published in task 7.1; the handler lands in task 7.13 and answers `not_implemented`
until then.
"""

from collections.abc import Sequence
from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints

from raindeer.commands._framework import (
    CommandContext,
    CommandInput,
    NotImplementedYetError,
    command,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType, ResultRef

ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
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


@command("post_chat_message", input=PostChatMessage, actors={ActorKind.USER})
async def post_chat_message(ctx: CommandContext, input: PostChatMessage) -> Sequence[ResultRef]:
    raise NotImplementedYetError("post_chat_message lands in task 7.13")
