"""A chat turn's stored outcome (ADR-0023, ADR-0024, task 7.13).

An assistant message holds one of these, encrypted: the verified answer as shown claims, a
referral from the catalog alone, or a failure with its fixed code. Its tool calls are kept with
it: which tool, at which position in the turn, which case-file objects it returned, never the
model's arguments (they can echo case-file values).
"""

from datetime import date
from enum import StrEnum
from typing import Annotated, Final, Literal, Self

from pydantic import Field, NonNegativeInt, StringConstraints, model_validator

from raindeer.domain.base import DomainModel
from raindeer.domain.claims import ShownClaim
from raindeer.domain.findings import Identifier
from raindeer.domain.refs import ObjectRef
from raindeer.domain.values import Code

# A user's question.
ChatText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
# Claims a chat answer holds at most, so a turn makes at most this many judge calls.
MAX_ANSWER_CLAIMS: Final = 6


class ChatAnswerKind(StrEnum):
    ANSWER = "answer"
    # Out of scope: the referral alone, with no model-written claims.
    REFERRAL = "referral"


class ChatStatus(StrEnum):
    """What a running turn is doing, for the stream's status line."""

    THINKING = "thinking"
    SEARCHING = "searching"
    CHECKING = "checking"


class ChatErrorCode(StrEnum):
    """Why a turn ended without an answer; texts come from the i18n files."""

    AGENT_FAILED = "agent_failed"
    MODEL_UNAVAILABLE = "model_unavailable"
    BUDGET_EXCEEDED = "budget_exceeded"


class ChatAnswerContent(DomainModel):
    kind: ChatAnswerKind
    claims: Annotated[tuple[ShownClaim, ...], Field(max_length=MAX_ANSWER_CLAIMS)] = ()
    removed_claims: NonNegativeInt = 0
    # A code from docs/catalog/referrals.yaml; only on a referral.
    referral: Code | None = None
    # The object cards (ADR-0023, 2026-11-10): the objects the kept claims cite, then the
    # findings the tools returned (an agent's proposal), once each, without the object in view.
    objects: tuple[ObjectRef, ...] = ()
    # The day the cited sections were served on.
    as_of: date

    @model_validator(mode="after")
    def _referral_alone(self) -> Self:
        is_referral = self.kind is ChatAnswerKind.REFERRAL
        if is_referral != (self.referral is not None):
            raise ValueError("a referral answer, and only one, names its referral")
        if is_referral and (self.claims or self.removed_claims or self.objects):
            raise ValueError("a referral answer has no model-written claims and no tool results")
        return self


class ChatFailure(DomainModel):
    kind: Literal["failed"] = "failed"
    error: ChatErrorCode


class ChatToolCall(DomainModel):
    # In the turn, from 1: the stream's `call-N`.
    position: Annotated[int, Field(ge=1, le=999)]
    name: Identifier
    objects: tuple[ObjectRef, ...] = ()
    # The refusal's fixed code (`not_found`, `invalid_arguments`, ...).
    error: Code | None = None
