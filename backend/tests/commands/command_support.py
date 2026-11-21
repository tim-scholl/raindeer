"""Helpers for command tests: a fixed clock, fake commands and read-back helpers.

The fake commands live in their own registry, so they never become HTTP routes.
"""

import dataclasses
import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._framework import (
    Actor,
    AgentMode,
    CommandContext,
    CommandInput,
    CommandResult,
    CommandServices,
    Registry,
    dispatch,
    record_proposal,
)
from raindeer.commands._scenarios import typed_inputs
from raindeer.commands.save_scenario import SaveScenario
from raindeer.db.repositories import (
    BenefitRepository,
    CaseRepository,
    ChatMessageRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    EventRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
    NotFoundError,
    NotificationRepository,
    ObligationRepository,
    ScenarioRepository,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import CaseObject
from raindeer.domain.drafts import DraftType
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    AgentProposalPayload,
    DocumentReviewPayload,
    FindingKind,
    PossibleEntitlementPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    ChatRole,
    DeadlineKind,
    DocumentType,
    Locale,
    NotificationChannel,
    ObligationKind,
    ParsePath,
    ReceivedVia,
    ScenarioType,
)
from raindeer.domain.lifecycles import FINDING_LIFECYCLE
from raindeer.domain.models import (
    AppealInstructions,
    Benefit,
    ChatMessage,
    Deadline,
    Decision,
    Document,
    Draft,
    Event,
    Extraction,
    Fact,
    FieldIssue,
    Finding,
    Notification,
    Obligation,
    Scenario,
    User,
)
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import (
    BenefitStatus,
    ChatMessageStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    ExtractionStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
)
from raindeer.domain.values import Money, MoneyValue
from raindeer.engines.rules.case_inputs import CaseFile
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.engines.scenarios import baseline_from_case, run
from raindeer.intake.catalog import document_specs
from raindeer.intake.decisions import proposed_decisions
from raindeer.intake.facts import plan_stored
from raindeer.scenarios.catalog import scenario_specs
from raindeer.security.crypto import FieldCipher, event_payload_hash
from raindeer.security.keys import DataKey, EnvKeyProvider

NOW = datetime(2026, 9, 29, 10, 0, tzinfo=UTC)
SENTINEL = "TEST-sentinel-c4m8"
TEST_PROVIDER = EnvKeyProvider(b"\x24" * 32)


@dataclass
class Committed:
    """Services that really commit, and the users to delete after the test."""

    services: CommandServices
    user_ids: list[UUID] = field(default_factory=list)
    keycloak_subs: list[str] = field(default_factory=list)


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value


async def register(services: CommandServices, sub: str | None = None) -> UUID:
    """A new user through `register_user`; returns the user id."""
    result = await dispatch(
        services,
        "register_user",
        {"keycloak_sub": sub or f"TEST-{new_id()}"},
        actor=Actor.system("test_setup"),
        user_id=None,
        idempotency_key=new_id(),
    )
    (ref,) = result.objects
    return ref.id


async def user_key(session: AsyncSession, user_id: UUID) -> DataKey:
    wrapped = await UserKeyRepository(session).get(user_id)
    assert wrapped is not None
    return TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, user_id)


async def read_events(services: CommandServices, user_id: UUID) -> list[Event]:
    async with services.session_factory() as session:
        return await EventRepository(session, user_id).list()


async def read_user(services: CommandServices, user_id: UUID) -> User | None:
    async with services.session_factory() as session:
        return await UserRepository(session).get(user_id)


async def read_findings(services: CommandServices, user_id: UUID) -> list[Finding]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await FindingRepository(session, cipher).list()


async def read_facts(services: CommandServices, user_id: UUID) -> list[Fact]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await FactRepository(session, cipher).list()


async def seed_fact(
    services: CommandServices,
    user_id: UUID,
    status: FactStatus = FactStatus.PROPOSED,
    **fields: Any,
) -> Fact:
    """A rent fact written through the repository, as intake will create them (phase 3)."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        values: dict[str, Any] = {
            "key": "housing.rent_monthly",
            "value": MoneyValue(value=Money(cents=78_000)),
            "source_type": ProvenanceKind.USER,
            **fields,
        }
        fact = Fact(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            created_at=NOW,
            updated_at=NOW,
            status=status,
            **values,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await FactRepository(session, cipher).add(fact)
    return fact


async def seed_proposal(
    services: CommandServices, user_id: UUID, fact_id: UUID, command: str = "confirm_fact"
) -> Finding:
    """An `agent_proposal` finding about a fact, as an agent's call leaves it in the inbox."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        finding = Finding(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            created_at=NOW,
            updated_at=NOW,
            kind=FindingKind.AGENT_PROPOSAL,
            severity=Severity.INFO,
            payload=AgentProposalPayload(
                agent="test_agent", command=command, input={"fact_id": str(fact_id)}
            ),
            related_objects=(ObjectRef(type=ObjectType.FACT, id=fact_id),),
            status=FindingStatus.NEW,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await FindingRepository(session, cipher).add(finding)
    return finding


async def read_deadlines(services: CommandServices, user_id: UUID) -> list[Deadline]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DeadlineRepository(session, cipher).list()


async def seed_deadline(
    services: CommandServices,
    user_id: UUID,
    status: DeadlineStatus = DeadlineStatus.PROPOSED,
    due_date: date = date(2026, 10, 23),
) -> Deadline:
    """A deadline written through the repository, as the deadline engine will create them
    (phase 4). The rule and its inputs are test values, not a real rule."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        deadline = Deadline(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            created_at=NOW,
            updated_at=NOW,
            kind=DeadlineKind.RECONSIDERATION_REQUEST,
            due_date=due_date,
            rule_id="test.rule",
            rule_inputs={"note": SENTINEL, "sent_date": "2026-09-21"},
            status=status,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await DeadlineRepository(session, cipher).add(deadline)
    return deadline


async def read_notifications(services: CommandServices, user_id: UUID) -> list[Notification]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await NotificationRepository(session, cipher).list()


async def seed_notification(
    services: CommandServices,
    user_id: UUID,
    about: ObjectRef | None = None,
    status: NotificationStatus = NotificationStatus.SCHEDULED,
    **fields: Any,
) -> Notification:
    """A notification as `track_deadline` leaves them: the 1-day in-app reminder of a deadline
    due on 23.10.2026 (about a new id unless `about` is given)."""
    values: dict[str, Any] = {
        "object_ref": about or ObjectRef(type=ObjectType.DEADLINE, id=new_id()),
        "channel": NotificationChannel.IN_APP,
        "send_at": datetime(2026, 10, 22, 6, 0, tzinfo=UTC),
        "lead_days": 1,
        "sent_at": NOW if status is NotificationStatus.SENT else None,
        **fields,
    }
    return await _add(
        services, user_id, NotificationRepository, Notification, status=status, **values
    )


async def update_notification(services: CommandServices, notification: Notification) -> None:
    """Overwrite a notification through its repository, as the sending job will (task 4.9)."""
    async with services.session_factory() as session, session.begin():
        cipher = FieldCipher(await user_key(session, notification.user_id), notification.user_id)
        await NotificationRepository(session, cipher).update(notification)


async def seed_finding(
    services: CommandServices,
    user_id: UUID,
    payload: Any,
    *,
    related: Sequence[ObjectRef] = (),
    status: FindingStatus = FindingStatus.NEW,
) -> Finding:
    """A finding of the payload's kind, as intake, the engines or an agent's call leave them."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        finding = Finding(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            created_at=NOW,
            updated_at=NOW,
            kind=payload.kind,
            severity=Severity.INFO,
            payload=payload,
            related_objects=tuple(related),
            status=status,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await FindingRepository(session, cipher).add(finding)
    return finding


async def read_drafts(services: CommandServices, user_id: UUID) -> list[Draft]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DraftRepository(session, cipher).list()


async def _add[D: CaseObject](
    services: CommandServices,
    user_id: UUID,
    repository: type[CaseRepository[D]],
    model: type[D],
    **values: Any,
) -> D:
    """One row written through its repository, with the user's first event as its origin;
    created and changed at NOW unless `values` say otherwise."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        obj = model(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            **{"created_at": NOW, "updated_at": NOW, **values},
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await repository(session, cipher).add(obj)
    return obj


async def read_obligations(services: CommandServices, user_id: UUID) -> list[Obligation]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await ObligationRepository(session, cipher).list()


async def seed_obligation(
    services: CommandServices,
    user_id: UUID,
    status: ObligationStatus = ObligationStatus.ACTIVE,
    **fields: Any,
) -> Obligation:
    """An obligation as `add_obligation` leaves it: monthly on the 15th from 15.10.2026."""
    values: dict[str, Any] = {
        "kind": ObligationKind.INCOME_REPORTING,
        "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
        "dtstart": date(2026, 10, 15),
        "next_due": date(2026, 10, 15),
        **fields,
    }
    return await _add(services, user_id, ObligationRepository, Obligation, status=status, **values)


_SUBMITTED_OR_LATER = {DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED}


async def seed_draft(
    services: CommandServices,
    user_id: UUID,
    status: DraftStatus = DraftStatus.DRAFTING,
    **fields: Any,
) -> Draft:
    """A draft in `status`, as the draft commands would have left it: a Finnish data request
    unless `fields` say otherwise."""
    values: dict[str, Any] = {
        "type": DraftType.DATA_REQUEST,
        "language": Locale.FI,
        "submitted_at": NOW if status in _SUBMITTED_OR_LATER else None,
        **fields,
    }
    return await _add(services, user_id, DraftRepository, Draft, status=status, **values)


async def seed_chat_turn(
    services: CommandServices, user_id: UUID, thread_id: UUID, correlation_id: UUID
) -> ChatMessage:
    """A user's question in `thread_id`, as `post_chat_message` will store it at the start of a
    chat turn (task 7.13): its event carries the turn's correlation id (ADR-0025, 2026-11-03)."""
    async with services.session_factory() as session, session.begin():
        key = await user_key(session, user_id)
        event = Event(
            id=new_id(),
            user_id=user_id,
            command="post_chat_message",
            actor_kind=ActorKind.USER,
            actor_id=str(user_id),
            idempotency_key=new_id(),
            payload_hash=event_payload_hash(key, b"{}"),
            correlation_id=correlation_id,
            created_at=NOW,
        )
        await EventRepository(session, user_id).add(event)
        message = ChatMessage(
            id=new_id(),
            user_id=user_id,
            origin_event_id=event.id,
            created_at=NOW,
            updated_at=NOW,
            thread_id=thread_id,
            role=ChatRole.USER,
            content="TEST question",
            status=ChatMessageStatus.COMPLETE,
        )
        await ChatMessageRepository(session, FieldCipher(key, user_id)).add(message)
    return message


async def _seed_document(services: CommandServices, user_id: UUID) -> Document:
    return await seed_document(services, user_id, type=DocumentType.KELA_DECISION)


async def seed_document(
    services: CommandServices,
    user_id: UUID,
    status: DocumentStatus = DocumentStatus.RECEIVED,
    **fields: Any,
) -> Document:
    """A document in `status`, as upload and intake leave it; a failed one is `unreadable`."""
    values: dict[str, Any] = {
        "type": DocumentType.UNCLASSIFIED,
        # Unique per user (ADR-0015).
        "sha256": secrets.token_hex(32),
        "mime": "application/pdf",
        "pages": 1,
        "received_via": ReceivedVia.UPLOAD,
        "received_at": NOW,
        "failure_reason": (
            DocumentFailureReason.UNREADABLE if status is DocumentStatus.FAILED else None
        ),
        **fields,
    }
    return await _add(services, user_id, DocumentRepository, Document, status=status, **values)


async def seed_source(services: CommandServices, user_id: UUID, type: ObjectType) -> ObjectRef:
    """An object of `type` a draft can start from, as intake and the engines will create them
    (phases 3 to 6). All values are test values."""
    obj: CaseObject
    if type is ObjectType.DOCUMENT:
        obj = await _seed_document(services, user_id)
    elif type is ObjectType.DECISION:
        document = await _seed_document(services, user_id)
        obj = await _add(
            services,
            user_id,
            DecisionRepository,
            Decision,
            document_id=document.id,
            authority=Authority.KELA,
            benefit=BenefitCode.HOUSING_ALLOWANCE,
            decision_date=date(2026, 9, 20),
            status=DecisionStatus.ACTIVE,
        )
    elif type is ObjectType.BENEFIT:
        obj = await _add(
            services,
            user_id,
            BenefitRepository,
            Benefit,
            benefit_code=BenefitCode.HOUSING_ALLOWANCE,
            status=BenefitStatus.PAID,
            rules_version="rules-v0",
        )
    elif type is ObjectType.FACT:
        obj = await seed_fact(services, user_id)
    elif type is ObjectType.DEADLINE:
        obj = await seed_deadline(services, user_id)
    elif type is ObjectType.OBLIGATION:
        obj = await _add(
            services,
            user_id,
            ObligationRepository,
            Obligation,
            kind=ObligationKind.JOB_APPLICATIONS,
            recurrence="FREQ=MONTHLY;BYMONTHDAY=1",
            dtstart=date(2026, 10, 1),
            status=ObligationStatus.ACTIVE,
        )
    elif type is ObjectType.FINDING:
        payload = PossibleEntitlementPayload(
            benefit_code=BenefitCode.TOIMEENTULOTUKI, rules_version="rules-v0"
        )
        obj = await seed_finding(services, user_id, payload)
    elif type is ObjectType.SCENARIO:
        obj = await _add(
            services,
            user_id,
            ScenarioRepository,
            Scenario,
            type=ScenarioType.TAKE_JOB,
            inputs={"note": SENTINEL},
            rules_version="rules-v0",
            status=ScenarioStatus.SAVED,
        )
    else:
        raise ValueError(f"no test object for source type {type}")
    return ObjectRef(type=type, id=obj.id)


# --- Documents to review --------------------------------------------------------------------

# TEST payloads as `record_extraction` stores them: a field that failed validation is null.
REGISTER_PAYLOAD: dict[str, Any] = {
    "reporting_period": {"start": "2026-07-01", "end": "2026-09-30"},
    "entries": [
        {
            "payer": "TEST Oy",
            "income_type": "wages",
            "payment_date": "2026-07-15",
            "earning_period": None,
            "gross": {"cents": 120_000},
        },
        {
            "payer": "TEST Kela",
            "income_type": "benefit",
            "payment_date": "2026-08-04",
            "earning_period": None,
            "gross": {"cents": 35_000},
        },
        {
            "payer": "TEST Oy",
            "income_type": "wages",
            "payment_date": "2026-08-15",
            "earning_period": None,
            "gross": None,
        },
        {
            "payer": "TEST Kela",
            "income_type": "benefit",
            "payment_date": "2026-09-04",
            "earning_period": None,
            "gross": {"cents": 10_000},
        },
    ],
}
REGISTER_ISSUES = (("entries[2].gross", "not_in_text"),)
KELA_PAYLOAD: dict[str, Any] = {
    "authority": "kela",
    "benefit": "housing_allowance",
    "decision_date": "2026-09-14",
    "sent_date": "2026-09-15",
    "delivery_method": "post",
    "legal_basis": ["TEST 938/2014, 10 §"],
    "appeal": {"type": "reconsideration", "recipient": "TEST Kela", "period_days": 30},
    "periods": [
        {
            "period": {"start": "2026-08-01", "end": "2026-09-30"},
            "amount": {"cents": 41_230},
            "income_basis_monthly": {"cents": 0},
        },
        {
            "period": {"start": "2026-10-01", "end": None},
            "amount": {"cents": 28_815},
            "income_basis_monthly": {"cents": 120_000},
        },
    ],
}


@dataclass(frozen=True)
class SeededReview:
    document: Document
    extraction: Extraction
    facts: list[Fact]
    decisions: list[Decision]
    finding: Finding


def _kela_decisions(document_id: UUID, extraction: KelaDecisionExtraction) -> list[dict[str, Any]]:
    """One proposed decision per period row, as `record_extraction` builds them (ADR-0016)."""
    return [
        {
            "document_id": document_id,
            "status": DecisionStatus.PROPOSED,
            **{f.name: getattr(row, f.name) for f in dataclasses.fields(row)},
        }
        for row in proposed_decisions(extraction)
    ]


async def seed_review(
    services: CommandServices,
    user_id: UUID,
    type: DocumentType = DocumentType.INCOMES_REGISTER_EXTRACT,
    payload: dict[str, Any] | None = None,
    issues: Sequence[tuple[str, str]] | None = None,
) -> SeededReview:
    """An `extracted` document with what `record_extraction` (task 3.11) will leave: the
    extraction, proposed facts or decisions, and the `document_review` finding."""
    if payload is None:
        payload = KELA_PAYLOAD if type is DocumentType.KELA_DECISION else REGISTER_PAYLOAD
    if issues is None:
        issues = () if type is DocumentType.KELA_DECISION else REGISTER_ISSUES
    document = await _add(
        services,
        user_id,
        DocumentRepository,
        Document,
        type=type,
        status=DocumentStatus.EXTRACTED,
        sha256=secrets.token_hex(32),
        mime="application/pdf",
        pages=1,
        received_via=ReceivedVia.UPLOAD,
        received_at=NOW,
    )
    extraction = await _add(
        services,
        user_id,
        ExtractionRepository,
        Extraction,
        document_id=document.id,
        schema_type=type.value,
        schema_version="1",
        payload=payload,
        model_alias="raindeer-extract",
        prompt_version=f"extract_{type.value}@1",
        parse_path=ParsePath.TEXT_LAYER,
        validation_errors=tuple(FieldIssue(field=f, reason=r) for f, r in issues),
        status=ExtractionStatus.RECORDED,
    )
    facts = [
        await seed_fact(
            services,
            user_id,
            key=fact.key,
            value=fact.value,
            valid_from=fact.valid_from,
            valid_to=fact.valid_to,
            source_type=ProvenanceKind.DOCUMENT,
            source_id=document.id,
        )
        for fact in plan_stored(extraction, document_specs()).proposed
    ]
    decisions = []
    if type is DocumentType.KELA_DECISION:
        model = KelaDecisionExtraction.model_validate(payload)
        for values in _kela_decisions(document.id, model):
            decisions.append(await _add(services, user_id, DecisionRepository, Decision, **values))
    plan = plan_stored(extraction, document_specs())
    document_ref = ObjectRef(type=ObjectType.DOCUMENT, id=document.id)
    review = DocumentReviewPayload(
        document=document_ref,
        document_type=type,
        values_to_check=len(facts) + len(decisions),
        values_missing=len(plan.missing),
    )
    finding = await seed_finding(services, user_id, review, related=(document_ref,))
    return SeededReview(document, extraction, facts, decisions, finding)


async def read_decisions(services: CommandServices, user_id: UUID) -> list[Decision]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DecisionRepository(session, cipher).list()


async def read_documents(services: CommandServices, user_id: UUID) -> list[Document]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return await DocumentRepository(session, cipher).list()


async def seed_decision(services: CommandServices, user_id: UUID, **fields: Any) -> Decision:
    """A decision of a document of its own; active and complete unless `fields` say otherwise."""
    document = await _seed_document(services, user_id)
    values: dict[str, Any] = {
        "authority": Authority.KELA,
        "benefit": BenefitCode.HOUSING_ALLOWANCE,
        "decision_date": date(2026, 5, 4),
        "status": DecisionStatus.ACTIVE,
        **fields,
    }
    return await _add(
        services, user_id, DecisionRepository, Decision, document_id=document.id, **values
    )


async def set_document_status(
    services: CommandServices, user_id: UUID, document: Document, status: DocumentStatus
) -> None:
    async with services.session_factory() as session, session.begin():
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await DocumentRepository(session, cipher).update(document.evolve(status=status))


# --- Fake commands -------------------------------------------------------------------------

fake_registry = Registry()
# Filled by the `effect` after-commit hook; tests clear it.
EFFECTS: list[str] = []


class Note(CommandInput):
    text: str


async def _add_note(ctx: CommandContext, text: str) -> ResultRef:
    """Stores `text` as a finding: any row will do to show what a handler wrote."""
    finding = Finding(
        id=new_id(),
        user_id=ctx.user_id,
        origin_event_id=ctx.event_id,
        created_at=ctx.now,
        updated_at=ctx.now,
        kind=FindingKind.AGENT_PROPOSAL,
        severity=Severity.INFO,
        payload=AgentProposalPayload(agent="note", command="note", input={"text": text}),
        status=FindingStatus.NEW,
    )
    await FindingRepository(ctx.session, ctx.cipher).add(finding)
    return ResultRef(type=ObjectType.FINDING, id=finding.id, status=finding.status.value)


@fake_registry.command(
    "note",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT, ActorKind.SYSTEM},
    agent_mode=AgentMode.DIRECT,
)
async def note(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    async def effect() -> None:
        EFFECTS.append(input.text)

    ctx.after_commit(effect)
    return [await _add_note(ctx, input.text)]


@fake_registry.command("note_user_only", input=Note, actors={ActorKind.USER})
async def note_user_only(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    return [await _add_note(ctx, input.text)]


@fake_registry.command("note_system_only", input=Note, actors={ActorKind.SYSTEM})
async def note_system_only(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    return [await _add_note(ctx, input.text)]


@fake_registry.command(
    "note_proposed",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
)
async def note_proposed(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    return [await _add_note(ctx, f"applied {input.text}")]


@fake_registry.command(
    "note_self_proposed",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def note_self_proposed(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    """Like a command that creates `proposed` objects: writes its own row plus the proposal."""
    created = await _add_note(ctx, f"draft {input.text}")
    if not ctx.proposing:
        return [created]
    proposal = await record_proposal(ctx, "note", {"text": input.text})
    return [created, proposal]


@fake_registry.command(
    "note_forgets_proposal",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def note_forgets_proposal(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    return [await _add_note(ctx, input.text)]


@fake_registry.command(
    "note_acts_directly",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def note_acts_directly(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    """Like discard_draft: some agent calls run as called, the others are proposed.

    "own" acts directly and writes nothing; "own+note" acts directly but leaves a finding in
    the inbox; "own+proposal" acts directly and then proposes too; anything else proposes.
    """
    if ctx.proposing and input.text.startswith("own"):
        ctx.act_directly()
        if input.text == "own+note":
            return [await _add_note(ctx, input.text)]
        if input.text == "own+proposal":
            return [await record_proposal(ctx, "note", {"text": input.text})]
        return []
    if ctx.proposing:
        return [await record_proposal(ctx, "note", {"text": input.text})]
    return []


@fake_registry.command(
    "note_hides_proposal",
    input=Note,
    actors={ActorKind.USER, ActorKind.AGENT},
    agent_mode=AgentMode.PROPOSE,
    handles_proposals=True,
)
async def note_hides_proposal(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    """Records a proposal but leaves it out of its result."""
    await record_proposal(ctx, "note", {"text": input.text})
    return []


@fake_registry.command(
    "explode", input=Note, actors={ActorKind.USER, ActorKind.AGENT}, agent_mode=AgentMode.DIRECT
)
async def explode(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    """Writes a row, changes the user, registers an effect, then fails."""
    await _add_note(ctx, input.text)
    users = UserRepository(ctx.session)
    user = await users.get_for_update(ctx.user_id)
    assert user is not None
    await users.update(user.evolve(plain_language=not user.plain_language))

    async def effect() -> None:
        EFFECTS.append(f"exploded {input.text}")

    ctx.after_commit(effect)
    raise RuntimeError("handler failed")


@fake_registry.command("missing", input=Note, actors={ActorKind.USER})
async def missing(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    raise NotFoundError(f"no findings row {new_id()} for this user")


@fake_registry.command("bad_transition", input=Note, actors={ActorKind.USER})
async def bad_transition(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    FINDING_LIFECYCLE.transition(FindingStatus.DISMISSED, FindingStatus.NEW)
    return []


@fake_registry.command("parent", input=Note, actors={ActorKind.USER})
async def parent(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    """Like `accept_finding`: runs a follow-up command as the user in the same transaction."""
    child: CommandResult = await ctx.dispatch_nested("note", {"text": f"child {input.text}"})
    return [*child.objects, await _add_note(ctx, f"parent {input.text}")]


@fake_registry.command(
    "agent_parent", input=Note, actors={ActorKind.AGENT}, agent_mode=AgentMode.DIRECT
)
async def agent_parent(ctx: CommandContext, input: Note) -> Sequence[ResultRef]:
    await ctx.dispatch_nested("note", {"text": input.text})
    return []


# Published with the agents' API contract (task 7.1); their handlers answer not_implemented.
# Each task that builds one removes it here; the matrix and concurrency tests cover it from then.
# Every command of the agents' contract is built since task 7.14; the set stays for the next
# contract published ahead of its task.
NOT_IMPLEMENTED: frozenset[str] = frozenset()


async def command_input(services: CommandServices, user_id: UUID, name: str) -> dict[str, Any]:
    """A valid input for the user command `name`, seeding the objects it acts on."""
    answers = {
        "answers": [
            {"key": "housing.rent_monthly", "value": {"type": "money", "value": {"cents": 1}}}
        ]
    }
    match name:
        case "accept_finding" | "dismiss_finding":
            fact = await seed_fact(services, user_id)
            return {"finding_id": str((await seed_proposal(services, user_id, fact.id)).id)}
        case "confirm_fact" | "dismiss_fact":
            return {"fact_id": str((await seed_fact(services, user_id)).id)}
        case "correct_fact":
            fact = await seed_fact(services, user_id)
            return {"fact_id": str(fact.id), "value": {"type": "money", "value": {"cents": 2}}}
        case "track_deadline" | "dismiss_deadline":
            return {"deadline_id": str((await seed_deadline(services, user_id)).id)}
        case "complete_deadline":
            deadline = await seed_deadline(services, user_id, DeadlineStatus.TRACKED)
            return {"deadline_id": str(deadline.id)}
        case "create_draft":
            return {"type": "data_request"}
        case "add_obligation":
            return {
                "kind": "income_reporting",
                "recurrence": "FREQ=MONTHLY;BYMONTHDAY=15",
                "first_due": "2026-10-15",
            }
        case "end_obligation":
            return {"obligation_id": str((await seed_obligation(services, user_id)).id)}
        case "update_draft_fields":
            draft = await seed_draft(services, user_id)
            # A choice: users and agents may both make it.
            return {"draft_id": str(draft.id), "fields": {"reply_format": "paper"}}
        case "advance_draft_status":
            return {"draft_id": str((await seed_draft(services, user_id)).id), "status": "ready"}
        case "answer_onboarding":
            return answers
        case "update_preferences":
            return {"locale": "en"}
        case "record_study_aid":
            return {"year": 2026, "months": [{"month": "2026-09-01", "amount": {"cents": 57538}}]}
        case "export_case_file":
            return {}
        case "delete_account":
            return {"confirm": True}
        case "review_document":
            seeded = await seed_review(services, user_id, DocumentType.KELA_DECISION)
            decisions = [{"decision_id": str(d.id), "action": "confirm"} for d in seeded.decisions]
            return {"document_id": str(seeded.document.id), "decisions": decisions}
        case "retry_document" | "dismiss_document":
            document = await seed_document(services, user_id, DocumentStatus.FAILED)
            return {"document_id": str(document.id)}
        case "request_explanation":
            decision = await seed_source(services, user_id, ObjectType.DECISION)
            return {"decision_id": str(decision.id), "locale": "fi"}
        case "post_chat_message":
            return {"message": "TEST question", "locale": "fi"}
        case "discard_draft":
            return {"draft_id": str((await seed_draft(services, user_id)).id)}
        case "generate_draft_text":
            # An appeal from a decision appealed by valitus: a draft with drafted fields.
            appeal = AppealInstructions(type=AppealType.APPEAL, recipient="TEST", period_days=30)
            decision = await seed_decision(services, user_id, appeal=appeal)
            source = ObjectRef(type=ObjectType.DECISION, id=decision.id)
            draft = await seed_draft(services, user_id, type=DraftType.APPEAL, source_object=source)
            return {"draft_id": str(draft.id)}
        case "save_scenario":
            return _scenario_input(services)
        case "confirm_life_event":
            scenario_id = await _saved_scenario(services, user_id)
            return {"scenario_id": str(scenario_id)}
        case "register_document":
            return {
                "document_id": str(new_id()),
                "sha256": secrets.token_hex(32),
                "mime": "application/pdf",
                "pages": 1,
            }
    raise AssertionError(f"no input for {name}: add it here")


def _scenario_input(services: CommandServices) -> dict[str, Any]:
    """A second job this month (the clock's): only monthly income changes, so it is valid and
    confirmable on any case file, also an empty one."""
    month = services.clock.now().date().replace(day=1)
    inputs = {
        "gross_monthly_pay": {"cents": 50_000},
        "work_time": "part_time",
        "start_month": month.isoformat(),
        "duration": "one_month",
        "replaces_current_job": False,
    }
    return {"type": "take_job", "inputs": inputs}


async def _saved_scenario(services: CommandServices, user_id: UUID) -> UUID:
    """That scenario saved, as `save_scenario` leaves it (computed on an empty case file without
    parameters: the rules' reasons instead of amounts)."""
    request = SaveScenario.model_validate(_scenario_input(services))
    spec = scenario_specs()[request.type]
    month = services.clock.now().date().replace(day=1)
    baseline = baseline_from_case(CaseFile(), month, (), REFERENCE_TABLES)
    result = run(spec, typed_inputs(spec, request.inputs), baseline, (), REFERENCE_TABLES)
    scenario = await _add(
        services,
        user_id,
        ScenarioRepository,
        Scenario,
        type=request.type,
        inputs=request.model_dump(mode="json")["inputs"],
        results=result.to_json(),
        rules_version=result.rules_version,
        status=ScenarioStatus.SAVED,
    )
    return scenario.id
