"""Seeding for the view tests: rows written through the repositories, as commands, intake and
the engines will leave them. All values are test values, not real rules or amounts."""

import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import JsonValue

from corpus_support import citable_section_version
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.db.repositories import (
    BenefitRepository,
    CaseRepository,
    CitationRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    ExtractionRepository,
    FactRepository,
    FindingRepository,
    NotificationRepository,
    ObligationRepository,
    ScenarioRepository,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.base import CaseObject
from raindeer.domain.corpus import ExternalParameterSource
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    AgentProposalPayload,
    DeadlineFoundPayload,
    FindingPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    AppealType,
    Authority,
    BenefitCode,
    DeadlineKind,
    DeliveryMethod,
    DocumentType,
    Locale,
    NotificationChannel,
    ObligationKind,
    ParsePath,
    ReceivedVia,
    ScenarioType,
)
from raindeer.domain.models import (
    AppealInstructions,
    Benefit,
    Citation,
    Deadline,
    Decision,
    Document,
    Draft,
    Extraction,
    Fact,
    FieldIssue,
    Finding,
    Notification,
    Obligation,
    Scenario,
)
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    BenefitStatus,
    CitationStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    ExtractionStatus,
    FactStatus,
    FindingStatus,
    NotificationStatus,
    ObligationStatus,
    ScenarioStatus,
)
from raindeer.domain.values import CodeValue, DatePeriod, Money, MoneyValue
from raindeer.engines.rules.assess import BenefitAssessment, StoredAssessment
from raindeer.engines.rules.trace import Trace, TraceInput, TraceStep
from raindeer.security.crypto import FieldCipher
from raindeer.security.keys import EnvKeyProvider

# 13:00 in Helsinki, so "today" is 29 September in both time zones.
NOW = datetime(2026, 9, 29, 10, 0, tzinfo=UTC)
TODAY = date(2026, 9, 29)
TEST_PROVIDER = EnvKeyProvider(b"\x51" * 32)
_SUBMITTED_OR_LATER = {DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED}


def stored_trace(
    code: BenefitCode,
    marker: str,
    source: ObjectRef,
    *,
    month: date = date(2026, 9, 1),
    status: BenefitStatus = BenefitStatus.PAID,
    provenance: ProvenanceKind = ProvenanceKind.CALCULATED,
) -> dict[str, JsonValue]:
    """A benefit row's stored assessment (task 6.7) with one step: `marker` is in the external
    source's title and `source` is the object the step's input comes from. `status` and
    `provenance` are the assessment's own (the amount's provenance, ADR-0028)."""
    external = ExternalParameterSource(
        title=marker,
        url="https://example.test/rules",
        published=date(2026, 9, 1),
        read_on=date(2026, 9, 2),
        snapshot="test/snapshot.txt",
    )
    trace = Trace(
        benefit=code,
        month=month,
        rules_version="rules-v0",
        tables_version="tables-v0",
        steps=(
            TraceStep(
                code=f"{code.value}.test_step",
                inputs=(
                    TraceInput(
                        name="rent",
                        value=MoneyValue(value=Money(cents=78_000)),
                        provenance=ProvenanceKind.DOCUMENT,
                        sources=(source,),
                    ),
                ),
                rules=(external,),
                result=MoneyValue(value=Money(cents=41_200)),
            ),
        ),
    )
    assessment = BenefitAssessment(
        benefit=code,
        status=status,
        amount=Money(cents=41_200),
        provenance=provenance,
        period=None,
        basis=(source,),
        estimate=Money(cents=41_200),
        trace=trace,
    )
    return StoredAssessment(assessment=assessment).model_dump(mode="json")


class FixedClock:
    def __init__(self, now: datetime = NOW) -> None:
        self.value = now

    def now(self) -> datetime:
        return self.value


async def register(services: CommandServices) -> UUID:
    result = await dispatch(
        services,
        "register_user",
        {"keycloak_sub": f"TEST-{new_id()}"},
        actor=Actor.system("test_setup"),
        user_id=None,
        idempotency_key=new_id(),
    )
    (ref,) = result.objects
    return ref.id


class Seeder:
    """Adds rows for one user; every row's origin is the user's registration event."""

    def __init__(self, services: CommandServices, user_id: UUID) -> None:
        self.services = services
        self.user_id = user_id

    async def add[D: CaseObject](
        self, repository: type[CaseRepository[D]], model: type[D], **values: Any
    ) -> D:
        async with self.services.session_factory() as session, session.begin():
            user = await UserRepository(session).get(self.user_id)
            wrapped = await UserKeyRepository(session).get(self.user_id)
            assert user is not None and user.origin_event_id is not None and wrapped is not None
            key = TEST_PROVIDER.unwrap(wrapped.wrapped, wrapped.key_version, self.user_id)
            obj = model(
                id=new_id(),
                user_id=self.user_id,
                origin_event_id=user.origin_event_id,
                created_at=values.pop("created_at", NOW),
                updated_at=values.pop("updated_at", NOW),
                **values,
            )
            await repository(session, FieldCipher(key, self.user_id)).add(obj)
        return obj

    async def document(self, **values: Any) -> Document:
        defaults = {
            "type": DocumentType.KELA_DECISION,
            "status": DocumentStatus.EXTRACTED,
            "storage_key": "TEST/storage-key",
            # Unique per user (ADR-0015).
            "sha256": secrets.token_hex(32),
            "mime": "application/pdf",
            "pages": 2,
            "received_via": ReceivedVia.UPLOAD,
            "received_at": NOW,
        }
        return await self.add(DocumentRepository, Document, **(defaults | values))

    async def decision(self, document_id: UUID, **values: Any) -> Decision:
        defaults = {
            "document_id": document_id,
            "authority": Authority.KELA,
            "benefit": BenefitCode.HOUSING_ALLOWANCE,
            "decision_date": date(2026, 9, 16),
            "sent_date": date(2026, 9, 16),
            "delivery_method": DeliveryMethod.POST,
            "period": DatePeriod(start=date(2026, 10, 1)),
            "amount": Money(cents=41_200),
            "legal_basis": ("TEST basis",),
            "appeal": AppealInstructions(
                type=AppealType.RECONSIDERATION, recipient="Kela", period_days=30
            ),
            "status": DecisionStatus.ACTIVE,
        }
        return await self.add(DecisionRepository, Decision, **(defaults | values))

    async def extraction(
        self,
        document_id: UUID,
        type: DocumentType,
        payload: dict[str, Any],
        issues: tuple[tuple[str, str], ...] = (),
    ) -> Extraction:
        """An extraction as `record_extraction` stores it: failed fields null in the payload."""
        return await self.add(
            ExtractionRepository,
            Extraction,
            document_id=document_id,
            schema_type=type.value,
            schema_version="1",
            payload=payload,
            model_alias="raindeer-extract",
            prompt_version=f"extract_{type.value}@1",
            parse_path=ParsePath.TEXT_LAYER,
            validation_errors=tuple(FieldIssue(field=f, reason=r) for f, r in issues),
            status=ExtractionStatus.RECORDED,
        )

    async def benefit(self, **values: Any) -> Benefit:
        defaults = {
            "benefit_code": BenefitCode.YLEISTUKI,
            "status": BenefitStatus.PAID,
            "amount_monthly": Money(cents=83_300),
            "period": DatePeriod(start=date(2026, 5, 1)),
            "rules_version": "rules-v0",
        }
        return await self.add(BenefitRepository, Benefit, **(defaults | values))

    async def fact(self, status: FactStatus = FactStatus.CONFIRMED, **values: Any) -> Fact:
        defaults = {
            "key": "housing.rent_monthly",
            "value": MoneyValue(value=Money(cents=78_000)),
            "source_type": ProvenanceKind.USER,
            "status": status,
        }
        return await self.add(FactRepository, Fact, **(defaults | values))

    async def deadline(
        self, status: DeadlineStatus = DeadlineStatus.TRACKED, **values: Any
    ) -> Deadline:
        defaults = {
            "kind": DeadlineKind.RECONSIDERATION_REQUEST,
            "due_date": date(2026, 10, 23),
            "rule_id": "test.rule",
            "rule_inputs": {"note": "TEST rule input"},
            "status": status,
        }
        return await self.add(DeadlineRepository, Deadline, **(defaults | values))

    async def notification(
        self, about: ObjectRef, send_at: datetime, **values: Any
    ) -> Notification:
        defaults = {
            "object_ref": about,
            "channel": NotificationChannel.IN_APP,
            "send_at": send_at,
            "lead_days": 7,
            "status": NotificationStatus.SCHEDULED,
        }
        return await self.add(NotificationRepository, Notification, **(defaults | values))

    async def obligation(self, **values: Any) -> Obligation:
        defaults = {
            "kind": ObligationKind.JOB_APPLICATIONS,
            "recurrence": "FREQ=MONTHLY;BYMONTHDAY=-1",
            "dtstart": date(2026, 9, 30),
            "next_due": date(2026, 9, 30),
            "status": ObligationStatus.ACTIVE,
        }
        return await self.add(ObligationRepository, Obligation, **(defaults | values))

    async def finding(
        self,
        payload: FindingPayload,
        status: FindingStatus = FindingStatus.NEW,
        **values: Any,
    ) -> Finding:
        defaults = {"kind": payload.kind, "severity": Severity.INFO, "status": status}
        return await self.add(FindingRepository, Finding, payload=payload, **(defaults | values))

    async def draft(self, status: DraftStatus = DraftStatus.DRAFTING, **values: Any) -> Draft:
        defaults = {
            "type": DraftType.RECONSIDERATION_REQUEST,
            "language": Locale.FI,
            "fields": {"grounds": "TEST grounds"},
            "submitted_at": NOW if status in _SUBMITTED_OR_LATER else None,
            "status": status,
        }
        return await self.add(DraftRepository, Draft, **(defaults | values))

    async def scenario(self, **values: Any) -> Scenario:
        defaults = {
            "type": ScenarioType.TAKE_JOB,
            "inputs": {"note": "TEST input"},
            "results": {"note": "TEST result"},
            "rules_version": "rules-v0",
            "status": ScenarioStatus.SAVED,
        }
        return await self.add(ScenarioRepository, Scenario, **(defaults | values))

    async def citation(self, owner: ObjectRef, **values: Any) -> Citation:
        async with self.services.session_factory() as session, session.begin():
            section_version = await citable_section_version(session)
        defaults = {
            "section_version_id": section_version.id,
            "claim": "TEST claim",
            "verifier_alias": "raindeer-verifier",
            "status": CitationStatus.VERIFIED,
        }
        return await self.add(CitationRepository, Citation, owner=owner, **(defaults | values))


@dataclass
class Case:
    """One of every object the views show, with `marker` in every encrypted text."""

    document: Document
    decision: Decision
    benefits: list[Benefit]
    facts: list[Fact]
    deadlines: list[Deadline]
    obligation: Obligation
    findings: list[Finding]
    drafts: list[Draft]
    scenario: Scenario
    citations: list[Citation]

    def ids(self) -> set[UUID]:
        objects: list[CaseObject] = [
            self.document,
            self.decision,
            *self.benefits,
            *self.facts,
            *self.deadlines,
            self.obligation,
            *self.findings,
            *self.drafts,
            self.scenario,
            *self.citations,
        ]
        return {obj.id for obj in objects}


async def seed_case(services: CommandServices, user_id: UUID, marker: str) -> Case:
    seed = Seeder(services, user_id)
    document = await seed.document()
    decision = await seed.decision(document.id, legal_basis=(marker,))
    proposed_deadline = await seed.deadline(DeadlineStatus.PROPOSED, source_decision_id=decision.id)
    deadlines = [
        proposed_deadline,
        await seed.deadline(DeadlineStatus.TRACKED, due_date=date(2026, 10, 9)),
        await seed.deadline(DeadlineStatus.DISMISSED),
    ]
    confirmed = await seed.fact(
        source_type=ProvenanceKind.DOCUMENT, source_id=document.id, status=FactStatus.CONFIRMED
    )
    facts = [
        confirmed,
        await seed.fact(
            FactStatus.PROPOSED,
            key="housing.type",
            value=CodeValue(value="rental"),
        ),
    ]
    findings = [
        await seed.finding(
            DeadlineFoundPayload(
                deadline=ObjectRef(type=ObjectType.DEADLINE, id=proposed_deadline.id),
                due_date=proposed_deadline.due_date,
            ),
            related_objects=(ObjectRef(type=ObjectType.DEADLINE, id=proposed_deadline.id),),
            title=marker,
        ),
        await seed.finding(
            AgentProposalPayload(
                agent="test_agent", command="confirm_fact", input={"fact_id": marker}
            ),
            related_objects=(ObjectRef(type=ObjectType.FACT, id=facts[1].id),),
        ),
    ]
    decision_ref = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    return Case(
        document=document,
        decision=decision,
        benefits=[
            await seed.benefit(),
            await seed.benefit(
                benefit_code=BenefitCode.HOUSING_ALLOWANCE,
                status=BenefitStatus.CHANGED,
                amount_monthly=Money(cents=41_200),
                basis=(decision_ref,),
                trace=stored_trace(BenefitCode.HOUSING_ALLOWANCE, marker, decision_ref),
            ),
        ],
        facts=facts,
        deadlines=deadlines,
        obligation=await seed.obligation(),
        findings=findings,
        drafts=[
            await seed.draft(fields={"grounds": marker}, source_object=decision_ref),
            await seed.draft(
                DraftStatus.AWAITING,
                type=DraftType.DATA_REQUEST,
                reply_due=date(2026, 10, 15),
                body=marker,
            ),
        ],
        scenario=await seed.scenario(inputs={"note": marker}),
        citations=[
            await seed.citation(decision_ref, claim=marker),
            await seed.citation(decision_ref, claim=marker, status=CitationStatus.UNVERIFIED),
        ],
    )
