"""GET /v1/chat/threads and /v1/chat/threads/{id}: the user's chat threads (ADR-0023).

A thread belongs to one user and keeps the context object it started on. Tool messages are kept
but not shown; an assistant message shows its verified answer as claims, or a referral from the
catalog. The view models are published in task 7.1; the reads land in task 7.13.
"""

from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, NonNegativeInt, model_validator

from raindeer.domain.kinds import ChatRole
from raindeer.domain.refs import ObjectRef
from raindeer.domain.statuses import ChatMessageStatus
from raindeer.domain.values import Code
from raindeer.queries._claims import ClaimView
from raindeer.queries._view import ViewModel


class ChatAnswerKind(StrEnum):
    ANSWER = "answer"
    # Out of scope: the referral alone, with no model-written claims.
    REFERRAL = "referral"


class Referral(ViewModel):
    # A code from docs/catalog/referrals.yaml; organisation and text come from the i18n files.
    code: Code


class ChatAnswer(ViewModel):
    kind: ChatAnswerKind
    # Empty for a referral.
    claims: list[ClaimView]
    removed_claims: NonNegativeInt
    referral: Referral | None
    # What the tools returned during the turn, for object cards.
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
