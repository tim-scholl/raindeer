"""GET /v1/chat/threads and /v1/chat/threads/{id}: the user's chat threads (ADR-0023, task
7.13), and a stored answer as the chat stream shows it.

A thread belongs to one user and keeps the context object it started on. An assistant message
shows its verified answer as claims, or a referral from the catalog; a failed turn shows its
status and no answer. Tool calls are kept with the answer but not shown here: the stream showed
them while the turn ran; the answer's `objects` are its object cards (ADR-0023, 2026-11-10).
"""

from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, NonNegativeInt, model_validator

from raindeer.db.repositories import ChatMessageRepository
from raindeer.domain.chat import ChatAnswerContent, ChatAnswerKind
from raindeer.domain.kinds import ChatRole
from raindeer.domain.models import ChatMessage
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.domain.values import Code
from raindeer.queries._claims import ClaimView, ClaimViews
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError


class Referral(ViewModel):
    # A code from docs/catalog/referrals.yaml; organisation and text come from the i18n files.
    code: Code


class ChatAnswer(ViewModel):
    kind: ChatAnswerKind
    # Empty for a referral.
    claims: list[ClaimView]
    removed_claims: NonNegativeInt
    referral: Referral | None
    # The object cards: what the kept claims cite, then the proposals (ADR-0023, 2026-11-10).
    objects: list[ObjectRef]

    @model_validator(mode="after")
    def _referral_alone(self) -> Self:
        is_referral = self.kind is ChatAnswerKind.REFERRAL
        if is_referral != (self.referral is not None):
            raise ValueError("a referral answer, and only one, names its referral")
        if is_referral and (self.claims or self.removed_claims):
            raise ValueError("a referral answer has no model-written claims")
        return self


class ChatMessageView(ViewModel):
    id: UUID
    role: Literal[ChatRole.USER, ChatRole.ASSISTANT]
    status: ChatMessageStatus
    # The user's question; None on assistant messages.
    text: str | None
    # A complete assistant message's answer; None on user messages and failed turns.
    answer: ChatAnswer | None
    created_at: AwareDatetime


class ChatThreadSummary(ViewModel):
    id: UUID
    context_object: ObjectRef | None
    message_count: NonNegativeInt
    created_at: AwareDatetime
    last_message_at: AwareDatetime


class ChatThreadsView(ViewModel):
    """Most recently active first."""

    threads: list[ChatThreadSummary]


class ChatThreadDetail(ViewModel):
    id: UUID
    context_object: ObjectRef | None
    # Oldest first.
    messages: list[ChatMessageView]


# --- reads ---------------------------------------------------------------------------------------


async def load_threads(ctx: ViewContext, context: ObjectRef | None = None) -> ChatThreadsView:
    """The user's threads, or those started on `context`, most recently active first."""
    rows = await ctx.repo(ChatMessageRepository).threads(context)
    return ChatThreadsView(
        threads=[
            ChatThreadSummary(
                id=row.thread_id,
                context_object=row.context_object,
                message_count=row.message_count,
                created_at=row.created_at,
                last_message_at=row.last_message_at,
            )
            for row in rows
        ]
    )


async def load_thread(ctx: ViewContext, thread_id: UUID) -> ChatThreadDetail:
    """Raises ViewNotFoundError for another user's thread or one that doesn't exist."""
    messages = await ctx.repo(ChatMessageRepository).in_thread(thread_id)
    if not messages:
        raise ViewNotFoundError(f"no chat thread {thread_id} for this user")
    return ChatThreadDetail(
        id=thread_id,
        context_object=messages[0].context_object,
        messages=[await message_view(ctx, message) for message in messages],
    )


async def message_view(ctx: ViewContext, message: ChatMessage) -> ChatMessageView:
    content = message.content
    if message.role is ChatRole.USER:
        assert isinstance(content, str)  # held by the model's validator
        return ChatMessageView(
            id=message.id,
            role=ChatRole.USER,
            status=message.status,
            text=content,
            answer=None,
            created_at=message.created_at,
        )
    answer = await answer_view(ctx, content) if isinstance(content, ChatAnswerContent) else None
    return ChatMessageView(
        id=message.id,
        role=ChatRole.ASSISTANT,
        status=message.status,
        text=None,
        answer=answer,
        created_at=message.created_at,
    )


async def answer_view(ctx: ViewContext, content: ChatAnswerContent) -> ChatAnswer:
    """A stored answer with its claims' citations as a popover needs them."""
    views = await ClaimViews.load(ctx.session, content.claims, content.as_of)
    shown = views.claims(content.claims, content.removed_claims)
    return ChatAnswer(
        kind=content.kind,
        claims=shown.claims,
        removed_claims=shown.removed_claims,
        referral=None if content.referral is None else Referral(code=content.referral),
        objects=list(content.objects),
    )
