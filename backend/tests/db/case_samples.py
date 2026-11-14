"""Synthetic case-file objects for the repository tests (AGENTS.md rule 5: no real data).

Every value that ends up in an encrypted column contains SENTINEL or SENTINEL_CENTS, so the raw
row tests can check that neither appears anywhere in plaintext.
"""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from corpus_support import citable_section_version
from raindeer.db.repositories import (
    BenefitRepository,
    CaseRepository,
    ChatMessageRepository,
    CitationRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    EventRepository,
    ExplanationRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
    NotificationRepository,
    ObligationRepository,
    ScenarioRepository,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain import models
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import CaseObject
from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.drafts import DraftedField, DraftedText, DraftType
from raindeer.domain.explanations import ExplainedMode, ExplanationContent
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import AgentProposalPayload, FindingKind, Severity
from raindeer.domain.ids import new_id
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
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import (
    BenefitStatus,
    ChatMessageStatus,
    CitationStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    DraftTextStatus,
    ExplanationStatus,
    ExtractionStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
    UserStatus,
)
from raindeer.domain.values import DatePeriod, Money, MoneyValue
from raindeer.security.crypto import FieldCipher
from raindeer.security.keys import EnvKeyProvider, generate_data_key

NOW = datetime(2026, 9, 29, 10, 0, tzinfo=UTC)
LATER = NOW + timedelta(hours=2)
SENTINEL = "TEST-sentinel-q7x9"
SENTINEL_CENTS = 7_391_137
SENTINEL_MONEY = Money(cents=SENTINEL_CENTS)
TEST_PROVIDER = EnvKeyProvider(b"\x42" * 32)


@dataclass(frozen=True)
class Owner:
    """One seeded user with the rows other samples refer to."""

    user: models.User
    cipher: FieldCipher
    event_id: UUID
    document_id: UUID
    decision_id: UUID
    # A corpus row that citations can point at.
    section_version_id: UUID

    @property
    def user_id(self) -> UUID:
        return self.user.id


def _shared(owner: Owner) -> dict[str, Any]:
    return {
        "id": new_id(),
        "user_id": owner.user_id,
        "created_at": NOW,
        "updated_at": NOW,
        "origin_event_id": owner.event_id,
    }


def make_user(event_id: UUID | None) -> models.User:
    return models.User(
        id=new_id(),
        keycloak_sub=f"TEST-{new_id()}",
        locale=Locale.FI,
        plain_language=False,
        email_reminders=True,
        status=UserStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
        origin_event_id=event_id,
    )


def make_event(user_id: UUID, command: str = "register_user") -> models.Event:
    event_id = new_id()
    return models.Event(
        id=event_id,
        user_id=user_id,
        command=command,
        actor_kind=ActorKind.SYSTEM,
        actor_id="test",
        idempotency_key=new_id(),
        payload_hash=b"\x01" * 32,
        correlation_id=new_id(),
        result=(ResultRef(type=ObjectType.USER, id=user_id, status="active"),),
        created_at=NOW,
    )


def make_document(owner: Owner) -> models.Document:
    return models.Document(
        **_shared(owner),
        type=DocumentType.KELA_DECISION,
        status=DocumentStatus.RECEIVED,
        storage_key=None,
        # Unique per user (ADR-0015), and seed_owner adds a second document.
        sha256=secrets.token_hex(32),
        mime="application/pdf",
        pages=2,
        received_via=ReceivedVia.UPLOAD,
        received_at=NOW,
    )


def make_extraction(owner: Owner) -> models.Extraction:
    return models.Extraction(
        **_shared(owner),
        document_id=owner.document_id,
        schema_type="kela_decision",
        schema_version="1",
        payload={"applicant": SENTINEL, "amount_cents": SENTINEL_CENTS},
        model_alias="raindeer-extract",
        prompt_version="extract-v1",
        parse_path=ParsePath.TEXT_LAYER,
        validation_errors=(models.FieldIssue(field="amount_cents", reason="not_grounded"),),
        status=ExtractionStatus.RECORDED,
    )


def make_fact(owner: Owner) -> models.Fact:
    return models.Fact(
        **_shared(owner),
        key="housing.rent_monthly",
        value=MoneyValue(value=SENTINEL_MONEY),
        valid_from=date(2026, 5, 1),
        valid_to=None,
        status=FactStatus.PROPOSED,
        source_type=ProvenanceKind.DOCUMENT,
        source_id=owner.document_id,
    )


def make_decision(owner: Owner) -> models.Decision:
    return models.Decision(
        **_shared(owner),
        document_id=owner.document_id,
        authority=Authority.KELA,
        benefit=BenefitCode.HOUSING_ALLOWANCE,
        decision_date=date(2026, 9, 20),
        sent_date=date(2026, 9, 21),
        delivery_method=DeliveryMethod.POST,
        period=DatePeriod(start=date(2026, 10, 1), end=None),
        amount=SENTINEL_MONEY,
        legal_basis=("938/2014 § 1",),
        appeal=models.AppealInstructions(
            type=AppealType.RECONSIDERATION, recipient="Kela", period_days=30
        ),
        income_basis_monthly=SENTINEL_MONEY,
        corrected_fields=(DecisionField.AMOUNT,),
        status=DecisionStatus.ACTIVE,
    )


def make_benefit(owner: Owner) -> models.Benefit:
    return models.Benefit(
        **_shared(owner),
        benefit_code=BenefitCode.HOUSING_ALLOWANCE,
        status=BenefitStatus.PAID,
        amount_monthly=SENTINEL_MONEY,
        period=DatePeriod(start=date(2026, 10, 1), end=date(2027, 9, 30)),
        basis=(ObjectRef(type=ObjectType.DECISION, id=owner.decision_id),),
        rules_version="rules-v0",
        trace={"steps": [{"code": "test", "note": SENTINEL}]},
    )


def make_deadline(owner: Owner) -> models.Deadline:
    return models.Deadline(
        **_shared(owner),
        kind=DeadlineKind.RECONSIDERATION_REQUEST,
        due_date=date(2026, 10, 28),
        rule_id="hallintolaki.reconsideration",
        rule_inputs={"note": SENTINEL, "sent_date": "2026-09-21"},
        source_decision_id=owner.decision_id,
        status=DeadlineStatus.PROPOSED,
    )


def make_obligation(owner: Owner) -> models.Obligation:
    return models.Obligation(
        **_shared(owner),
        kind=ObligationKind.JOB_APPLICATIONS,
        recurrence="FREQ=MONTHLY;BYMONTHDAY=1",
        dtstart=date(2026, 11, 1),
        next_due=date(2026, 11, 1),
        source=ObjectRef(type=ObjectType.DOCUMENT, id=owner.document_id),
        status=ObligationStatus.ACTIVE,
    )


def make_finding(owner: Owner) -> models.Finding:
    return models.Finding(
        **_shared(owner),
        kind=FindingKind.AGENT_PROPOSAL,
        severity=Severity.INFO,
        payload=AgentProposalPayload(
            agent="onboarding",
            command="answer_onboarding",
            input={"rent_cents": SENTINEL_CENTS, "note": SENTINEL},
        ),
        title=f"title {SENTINEL}",
        body=f"body {SENTINEL}",
        related_objects=(ObjectRef(type=ObjectType.DOCUMENT, id=owner.document_id),),
        status=FindingStatus.NEW,
    )


def make_scenario(owner: Owner) -> models.Scenario:
    return models.Scenario(
        **_shared(owner),
        type=ScenarioType.TAKE_JOB,
        inputs={"employer": SENTINEL, "salary_cents": SENTINEL_CENTS},
        results={"summary": SENTINEL},
        rules_version="rules-v0",
        status=ScenarioStatus.SAVED,
    )


def make_draft(owner: Owner) -> models.Draft:
    return models.Draft(
        **_shared(owner),
        type=DraftType.RECONSIDERATION_REQUEST,
        language=Locale.SV,
        fields={"reason": SENTINEL},
        body=f"body {SENTINEL}",
        translation=f"translation {SENTINEL}",
        source_object=ObjectRef(type=ObjectType.DECISION, id=owner.decision_id),
        submitted_at=NOW,
        reply_due=date(2026, 12, 1),
        status=DraftStatus.SUBMITTED,
        text_status=DraftTextStatus.READY,
        text_requested_at=NOW,
        drafted=DraftedText(fields={"grounds": DraftedField(claims=(_amount_claim(owner),))}),
    )


def _amount_claim(owner: Owner) -> ShownClaim:
    """A case claim about the decision's amount, with the sentinel amount as its slot's value."""
    decision = ObjectRef(type=ObjectType.DECISION, id=owner.decision_id)
    return ShownClaim(
        claim=Claim(
            kind=ClaimKind.CASE,
            parts=(
                TextRun(text="TEST amount "),
                ValueSlot(slot="decision.amount", ref=owner.decision_id),
            ),
            citations=(ObjectCitation(object=decision),),
        ),
        slots=(
            ResolvedSlot(
                slot="decision.amount",
                ref=owner.decision_id,
                value=MoneyValue(value=SENTINEL_MONEY),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
    )


def make_citation(owner: Owner) -> models.Citation:
    return models.Citation(
        **_shared(owner),
        owner=ObjectRef(type=ObjectType.DECISION, id=owner.decision_id),
        section_version_id=owner.section_version_id,
        claim=f"claim {SENTINEL}",
        verifier_alias="raindeer-verify",
        status=CitationStatus.VERIFIED,
    )


def make_notification(owner: Owner) -> models.Notification:
    return models.Notification(
        **_shared(owner),
        object_ref=ObjectRef(type=ObjectType.DEADLINE, id=new_id()),
        channel=NotificationChannel.EMAIL,
        send_at=LATER,
        lead_days=7,
        sent_at=None,
        status=NotificationStatus.SCHEDULED,
    )


def make_chat_message(owner: Owner) -> models.ChatMessage:
    # A question: an answer's text runs can't hold the sentinel's digits. An answer with its
    # tool calls is checked raw in tests/commands/test_commands_chat.py.
    return models.ChatMessage(
        **_shared(owner),
        thread_id=new_id(),
        context_object=ObjectRef(type=ObjectType.DECISION, id=owner.decision_id),
        role=ChatRole.USER,
        content=f"TEST question {SENTINEL}",
        status=ChatMessageStatus.COMPLETE,
    )


def make_explanation(owner: Owner) -> models.Explanation:
    decision = ObjectRef(type=ObjectType.DECISION, id=owner.decision_id)
    headline = ShownClaim(
        claim=Claim(
            kind=ClaimKind.CASE,
            parts=(
                TextRun(text="TEST amount "),
                ValueSlot(slot="decision.amount", ref=owner.decision_id),
            ),
            citations=(ObjectCitation(object=decision),),
        ),
        slots=(
            ResolvedSlot(
                slot="decision.amount",
                ref=owner.decision_id,
                value=MoneyValue(value=SENTINEL_MONEY),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
    )
    legal = ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(TextRun(text="TEST legal claim."),),
            citations=(SectionCitation(section_version_id=owner.section_version_id),),
        )
    )
    content = ExplanationContent(
        headline=headline,
        plain_language=ExplainedMode(removed_claims=1),
        easy_language=ExplainedMode(),
        legal_detail=ExplainedMode(claims=(legal,)),
        unresolved_legal_basis=(f"TEST {SENTINEL}",),
    )
    return models.Explanation(
        **_shared(owner),
        decision_id=owner.decision_id,
        locale=Locale.SV,
        prompt_version="explain_decision/v1",
        as_of=date(2026, 9, 1),
        content=content,
        removed_claims=1,
        status=ExplanationStatus.READY,
    )


# Builders for the case tables, keyed by table name; documents and decisions are also seeded.
CASE_SAMPLES: dict[str, Callable[[Owner], CaseObject]] = {
    "documents": make_document,
    "extractions": make_extraction,
    "facts": make_fact,
    "decisions": make_decision,
    "benefits": make_benefit,
    "deadlines": make_deadline,
    "obligations": make_obligation,
    "findings": make_finding,
    "scenarios": make_scenario,
    "drafts": make_draft,
    "citations": make_citation,
    "notifications": make_notification,
    "chat_messages": make_chat_message,
    "explanations": make_explanation,
}

CASE_REPOSITORIES: dict[str, type[CaseRepository[Any]]] = {
    "documents": DocumentRepository,
    "extractions": ExtractionRepository,
    "facts": FactRepository,
    "decisions": DecisionRepository,
    "benefits": BenefitRepository,
    "deadlines": DeadlineRepository,
    "obligations": ObligationRepository,
    "findings": FindingRepository,
    "scenarios": ScenarioRepository,
    "drafts": DraftRepository,
    "citations": CitationRepository,
    "notifications": NotificationRepository,
    "chat_messages": ChatMessageRepository,
    "explanations": ExplanationRepository,
}


async def seed_owner(session: AsyncSession) -> Owner:
    """A user with a data key, its register_user event, one document and one decision, and a
    section version to cite."""
    user_id = new_id()
    event = make_event(user_id)
    user = make_user(event.id).evolve(id=user_id)
    dek = generate_data_key()
    await UserRepository(session).add(user)
    await UserKeyRepository(session).add(user_id, TEST_PROVIDER.wrap(dek, user_id))
    await EventRepository(session, user_id).add(event)
    cipher = FieldCipher(dek, user_id)
    section_version = await citable_section_version(session)
    seeded = Owner(
        user,
        cipher,
        event.id,
        document_id=new_id(),
        decision_id=new_id(),
        section_version_id=section_version.id,
    )
    document = make_document(seeded).evolve(id=seeded.document_id)
    await DocumentRepository(session, cipher).add(document)
    decision = make_decision(seeded).evolve(id=seeded.decision_id)
    await DecisionRepository(session, cipher).add(decision)
    return seeded
