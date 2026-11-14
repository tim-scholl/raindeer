"""The case file's objects, one model per object in the concept's object model.

Models hold plaintext values; encryption of the † columns happens in repositories (ADR-0009).
"""

from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

from raindeer.domain.actors import ActorKind
from raindeer.domain.base import CaseObject, DomainModel, Timestamped
from raindeer.domain.chat import (
    ChatAgent,
    ChatAnswerContent,
    ChatFailure,
    ChatText,
    ChatToolCall,
)
from raindeer.domain.drafts import LETTER_LOCALES, DraftedText, DraftType
from raindeer.domain.explanations import ExplainPromptVersion, ExplanationContent
from raindeer.domain.extraction.common import IndexedFieldPath
from raindeer.domain.fact_keys import ProvenanceKind, fact_key, validate_fact_value
from raindeer.domain.findings import FindingKind, FindingPayload, Identifier, Severity
from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    ChatRole,
    DeadlineKind,
    DecisionField,
    DeliveryMethod,
    DocumentType,
    Locale,
    NotificationChannel,
    ObligationKind,
    ParsePath,
    ReceivedVia,
    ScenarioType,
)
from raindeer.domain.recurrence import Frequency, Recurrence, parse_recurrence
from raindeer.domain.refs import ObjectRef, ResultRef
from raindeer.domain.statuses import (
    BenefitStatus,
    ChatMessageStatus,
    CitationStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    DraftTextFailure,
    DraftTextStatus,
    ExplanationFailure,
    ExplanationStatus,
    ExtractionStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
    UserStatus,
)
from raindeer.domain.values import DatePeriod, FactValue, Money

# LiteLLM role alias (AGENTS.md rule 4); never a provider model name.
RoleAlias = Annotated[str, StringConstraints(pattern=r"^raindeer-[a-z]+$")]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
# HMAC-SHA256 of the canonical command input, keyed from the user's data key (ADR-0008).
PayloadHash = Annotated[bytes, Field(min_length=32, max_length=32)]


class User(Timestamped):
    # keycloak_sub and the preferences are None exactly on a deleted user (ADR-0009 tombstone).
    keycloak_sub: str | None
    locale: Locale | None
    plain_language: bool | None
    email_reminders: bool | None
    status: UserStatus
    deleted_at: AwareDatetime | None = None
    # None once delete_account has removed the register_user event.
    origin_event_id: UUID | None

    @model_validator(mode="after")
    def _tombstone(self) -> Self:
        deleted = self.status is UserStatus.DELETED
        if deleted != (self.deleted_at is not None):
            raise ValueError("deleted_at must be set exactly when the user is deleted")
        kept = [self.keycloak_sub, self.locale, self.plain_language, self.email_reminders]
        if deleted and any(value is not None for value in kept):
            raise ValueError("a deleted user keeps no keycloak_sub or preferences")
        if not deleted and any(value is None for value in kept):
            raise ValueError("a user that is not deleted needs keycloak_sub and preferences")
        return self


class Document(CaseObject):
    type: DocumentType
    status: DocumentStatus
    storage_key: str | None = None
    sha256: Sha256Hex
    mime: str
    pages: Annotated[int, Field(ge=1)] | None = None
    received_via: ReceivedVia
    received_at: AwareDatetime
    failure_reason: DocumentFailureReason | None = None

    @model_validator(mode="after")
    def _failure_reason_matches_status(self) -> Self:
        if (self.status is DocumentStatus.FAILED) != (self.failure_reason is not None):
            raise ValueError("failure_reason must be set exactly when the document failed")
        return self


class FieldIssue(DomainModel):
    """A field that failed a validation check: its path and the reason code, never its value."""

    field: IndexedFieldPath
    reason: Identifier


class Extraction(CaseObject):
    document_id: UUID
    schema_type: Identifier
    schema_version: str
    payload: dict[str, JsonValue]
    model_alias: RoleAlias
    prompt_version: str
    parse_path: ParsePath
    validation_errors: tuple[FieldIssue, ...] = ()
    status: ExtractionStatus


class Fact(CaseObject):
    key: str
    value: FactValue
    valid_from: date | None = None
    valid_to: date | None = None
    status: FactStatus
    source_type: ProvenanceKind
    # The document, extraction or scenario the value came from, if any.
    source_id: UUID | None = None
    # The earlier fact this one replaced: the corrected fact, or the key's previous confirmed one.
    supersedes_id: UUID | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        validate_fact_value(self.key, self.value)
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to is before valid_from")
        if fact_key(self.key).periodic and not _one_month(self.valid_from, self.valid_to):
            raise ValueError("a periodic fact's validity must lie in one calendar month")
        if self.source_type is ProvenanceKind.DOCUMENT and self.source_id is None:
            raise ValueError("a fact from a document needs a source_id")
        if self.source_type is ProvenanceKind.AI_ESTIMATE:
            raise ValueError("an ai_estimate is never a fact (ADR-0033)")
        if self.supersedes_id == self.id:
            raise ValueError("a fact can't supersede itself")
        return self


def _one_month(start: date | None, end: date | None) -> bool:
    if start is None or end is None:
        return False
    return (start.year, start.month) == (end.year, end.month)


class AppealInstructions(DomainModel):
    type: AppealType
    recipient: str
    period_days: Annotated[int, Field(ge=1)]


# A decision in force needs these; a proposed one may lack them until the review supplies them
# (owner, 2026-10-09, task 3.12).
REQUIRED_IN_FORCE = ("authority", "benefit", "decision_date")
_IN_FORCE = {DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED}


class Decision(CaseObject):
    document_id: UUID
    authority: Authority | None
    benefit: BenefitCode | None
    decision_date: date | None
    sent_date: date | None = None
    delivery_method: DeliveryMethod | None = None
    period: DatePeriod | None = None
    amount: Money | None = None
    legal_basis: tuple[str, ...] = ()
    appeal: AppealInstructions | None = None
    # The monthly income the decision assumed; the income cross-check compares it (ADR-0016).
    income_basis_monthly: Money | None = None
    # Fields the user corrected in the review: their provenance is the user, not the document.
    corrected_fields: tuple[DecisionField, ...] = ()
    status: DecisionStatus

    @model_validator(mode="after")
    def _check_corrections(self) -> Self:
        if len(set(self.corrected_fields)) != len(self.corrected_fields):
            raise ValueError("a field is listed in corrected_fields more than once")
        if self.status is DecisionStatus.PROPOSED and self.corrected_fields:
            raise ValueError("a proposed decision has no corrected_fields before its review")
        return self

    @model_validator(mode="after")
    def _complete_in_force(self) -> Self:
        if self.status in _IN_FORCE:
            missing = [name for name in REQUIRED_IN_FORCE if getattr(self, name) is None]
            if missing:
                raise ValueError(f"a decision in force needs {', '.join(missing)}")
        return self


class Benefit(CaseObject):
    benefit_code: BenefitCode
    status: BenefitStatus
    amount_monthly: Money | None = None
    period: DatePeriod | None = None
    # Facts and decisions the rules engine used.
    basis: tuple[ObjectRef, ...] = ()
    rules_version: str
    # How the rules engine got the status and amount (ADR-0028; written by task 6.7).
    trace: dict[str, JsonValue] | None = None


class Deadline(CaseObject):
    kind: DeadlineKind
    due_date: date
    rule_id: str
    rule_inputs: dict[str, JsonValue]
    source_decision_id: UUID | None = None
    status: DeadlineStatus


class Obligation(CaseObject):
    kind: ObligationKind
    # Restricted iCalendar RRULE, e.g. "FREQ=MONTHLY;BYMONTHDAY=1" (ADR-0019).
    recurrence: Recurrence
    # The first due date; occurrences are counted from it.
    dtstart: date
    next_due: date | None = None
    source: ObjectRef | None = None
    status: ObligationStatus

    @model_validator(mode="after")
    def _monthly_start_day(self) -> Self:
        # dateutil repeats dtstart's day and skips the months that lack it.
        rule = parse_recurrence(self.recurrence)
        if rule.frequency is Frequency.MONTHLY and not rule.by_month_day and self.dtstart.day > 28:
            raise ValueError("a monthly obligation starting after the 28th needs BYMONTHDAY")
        return self


class Finding(CaseObject):
    kind: FindingKind
    severity: Severity
    payload: FindingPayload
    # Model-written text only; system findings render from kind + payload (ADR-0011).
    title: str | None = None
    body: str | None = None
    related_objects: tuple[ObjectRef, ...] = ()
    status: FindingStatus

    @model_validator(mode="after")
    def _payload_matches_kind(self) -> Self:
        if self.payload.kind is not self.kind:
            raise ValueError(f"payload of kind {self.payload.kind} on a {self.kind} finding")
        return self


class Scenario(CaseObject):
    type: ScenarioType
    inputs: dict[str, JsonValue]
    results: dict[str, JsonValue] | None = None
    rules_version: str
    status: ScenarioStatus


_SUBMITTED_OR_LATER = {DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED}


class Draft(CaseObject):
    type: DraftType
    # The letter's language; its template and the choices' words are in it (task 7.10).
    language: Locale
    fields: dict[str, JsonValue] = Field(default_factory=dict)
    body: str | None = None
    translation: str | None = None
    source_object: ObjectRef | None = None
    submitted_at: AwareDatetime | None = None
    reply_due: date | None = None
    status: DraftStatus
    # The drafter's run (ADR-0025 amendment 2026-11-02, task 7.14).
    text_status: DraftTextStatus = DraftTextStatus.NONE
    # When the drafter was last asked for; a `preparing` run older than the requeue time is
    # queued again.
    text_requested_at: AwareDatetime | None = None
    text_failure_reason: DraftTextFailure | None = None
    # The drafted fields' verified claims; kept through a later run until it stores its own.
    drafted: DraftedText | None = None

    @model_validator(mode="after")
    def _text_status_matches(self) -> Self:
        asked = self.text_status is not DraftTextStatus.NONE
        if asked != (self.text_requested_at is not None):
            raise ValueError("text_requested_at must be set exactly once the text was asked for")
        if (self.text_status is DraftTextStatus.FAILED) != (self.text_failure_reason is not None):
            raise ValueError("text_failure_reason must be set exactly when the text failed")
        if not asked and self.drafted is not None:
            raise ValueError("only the drafter writes drafted claims")
        return self

    @model_validator(mode="after")
    def _submitted_at_matches_status(self) -> Self:
        if (self.status in _SUBMITTED_OR_LATER) != (self.submitted_at is not None):
            raise ValueError("submitted_at must be set exactly from status submitted on")
        return self

    @model_validator(mode="after")
    def _written_in_an_official_language(self) -> Self:
        if self.language not in LETTER_LOCALES:
            raise ValueError("a letter is written in Finnish or Swedish")
        return self


class Citation(CaseObject):
    owner: ObjectRef
    section_version_id: UUID
    claim: str
    verifier_alias: RoleAlias | None = None
    status: CitationStatus

    @property
    def verified(self) -> bool:
        return self.status is CitationStatus.VERIFIED


class Event(DomainModel):
    """Append-only record of one command. Has no status and is never updated."""

    # The HMAC is raw bytes; JSON would otherwise try to write it as UTF-8.
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")

    id: UUID
    user_id: UUID
    command: Identifier
    actor_kind: ActorKind
    # User id, agent name or job name.
    actor_id: Annotated[str, StringConstraints(min_length=1)]
    idempotency_key: UUID | None
    # None only for the tombstone's delete_account event (ADR-0009).
    payload_hash: PayloadHash | None
    correlation_id: UUID
    result: tuple[ResultRef, ...] = ()
    created_at: AwareDatetime


class Notification(CaseObject):
    object_ref: ObjectRef
    channel: NotificationChannel
    send_at: AwareDatetime
    # Days before the object's due date (ADR-0019: 14, 7, 3, 1).
    lead_days: Annotated[int, Field(ge=0, le=14)]
    sent_at: AwareDatetime | None = None
    status: NotificationStatus

    @model_validator(mode="after")
    def _sent_at_matches_status(self) -> Self:
        if (self.status is NotificationStatus.SENT) != (self.sent_at is not None):
            raise ValueError("sent_at must be set exactly when the notification is sent")
        return self


class ChatMessage(CaseObject):
    thread_id: UUID
    context_object: ObjectRef | None = None
    role: ChatRole
    # The user's question; an assistant message's outcome: its answer when `complete`, its
    # failure when `failed` (task 7.13).
    content: ChatText | ChatAnswerContent | ChatFailure
    tool_calls: tuple[ChatToolCall, ...] = ()
    status: ChatMessageStatus
    # The agent that answers the thread, as its first message fixed it (ADR-0033); messages
    # written before migration 0012 are chat messages.
    agent: ChatAgent = ChatAgent.CHAT

    @model_validator(mode="after")
    def _agent_holds_its_kind_of_answer(self) -> Self:
        if self.agent is ChatAgent.WHAT_IF and self.context_object is not None:
            # D8: no context object for a What if thread in this phase.
            raise ValueError("a what_if thread has no context object")
        content = self.content
        has_results = isinstance(content, ChatAnswerContent) and bool(
            content.simulations or content.estimates
        )
        if has_results and self.agent is not ChatAgent.WHAT_IF:
            raise ValueError("only a what_if answer holds simulations and estimates")
        return self

    @model_validator(mode="after")
    def _content_matches_role(self) -> Self:
        if self.role is ChatRole.USER:
            if not isinstance(self.content, str) or self.tool_calls:
                raise ValueError("a user message holds its question and no tool calls")
            if self.status is not ChatMessageStatus.COMPLETE:
                raise ValueError("a user message is complete")
        elif self.role is ChatRole.ASSISTANT:
            expected = ChatFailure if self.status is ChatMessageStatus.FAILED else ChatAnswerContent
            if not isinstance(self.content, expected):
                raise ValueError("an assistant message holds its answer, or its failure")
        else:
            raise ValueError("tool results are not stored as messages (task 7.13)")
        return self


class Explanation(CaseObject):
    """One decision explained in one locale with one prompt version (ADR-0024, task 7.12)."""

    decision_id: UUID
    locale: Locale
    prompt_version: ExplainPromptVersion
    # The day the cited sections are served on: the decision period's start, or its decision
    # date without a period (owner, 2026-11-02).
    as_of: date
    # Only when `ready`.
    content: ExplanationContent | None = None
    # How many written claims the verifier removed, over the four modes.
    removed_claims: Annotated[int, Field(ge=0)] = 0
    failure_reason: ExplanationFailure | None = None
    status: ExplanationStatus

    @model_validator(mode="after")
    def _content_matches_status(self) -> Self:
        ready = self.status is ExplanationStatus.READY
        if ready != (self.content is not None):
            raise ValueError("content must be set exactly when the explanation is ready")
        if (self.status is ExplanationStatus.FAILED) != (self.failure_reason is not None):
            raise ValueError("failure_reason must be set exactly when the explanation failed")
        expected = 0 if self.content is None else self.content.removed_claims
        if self.removed_claims != expected:
            raise ValueError("removed_claims must count the content's removed claims")
        return self
