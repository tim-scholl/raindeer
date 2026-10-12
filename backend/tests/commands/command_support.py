"""Helpers for command tests: a fixed clock, fake commands and read-back helpers.

The fake commands live in their own registry, so they never become HTTP routes.
"""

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
from raindeer.db.repositories import (
    BenefitRepository,
    CaseRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
    EventRepository,
    FactRepository,
    FindingRepository,
    NotFoundError,
    ObligationRepository,
    ScenarioRepository,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import CaseObject
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.findings import (
    AgentProposalPayload,
    FindingKind,
    PossibleEntitlementPayload,
    Severity,
)
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import (
    Authority,
    BenefitCode,
    DeadlineKind,
    DocumentType,
    ObligationKind,
    ReceivedVia,
    ScenarioType,
)
from raindeer.domain.lifecycles import FINDING_LIFECYCLE
from raindeer.domain.models import (
    Benefit,
    Deadline,
    Decision,
    Document,
    Draft,
    Event,
    Fact,
    Finding,
    Obligation,
    Scenario,
    User,
)
from raindeer.domain.refs import ObjectRef, ObjectType, ResultRef
from raindeer.domain.statuses import (
    BenefitStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
    ObligationStatus,
    ScenarioStatus,
)
from raindeer.domain.values import Money, MoneyValue
from raindeer.security.crypto import FieldCipher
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
            due_date=date(2026, 10, 23),
            rule_id="test.rule",
            rule_inputs={"note": SENTINEL, "sent_date": "2026-09-21"},
            status=status,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await DeadlineRepository(session, cipher).add(deadline)
    return deadline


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
    """One row written through its repository, with the user's first event as its origin."""
    async with services.session_factory() as session, session.begin():
        user = await UserRepository(session).get(user_id)
        assert user is not None and user.origin_event_id is not None
        obj = model(
            id=new_id(),
            user_id=user_id,
            origin_event_id=user.origin_event_id,
            created_at=NOW,
            updated_at=NOW,
            **values,
        )
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        await repository(session, cipher).add(obj)
    return obj


_SUBMITTED_OR_LATER = {DraftStatus.SUBMITTED, DraftStatus.AWAITING, DraftStatus.ANSWERED}


async def seed_draft(
    services: CommandServices,
    user_id: UUID,
    status: DraftStatus = DraftStatus.DRAFTING,
    **fields: Any,
) -> Draft:
    """A draft in `status`, as the draft commands would have left it."""
    values: dict[str, Any] = {
        "type": DraftType.RECONSIDERATION_REQUEST,
        "submitted_at": NOW if status in _SUBMITTED_OR_LATER else None,
        **fields,
    }
    return await _add(services, user_id, DraftRepository, Draft, status=status, **values)


async def _seed_document(services: CommandServices, user_id: UUID) -> Document:
    return await _add(
        services,
        user_id,
        DocumentRepository,
        Document,
        type=DocumentType.KELA_DECISION,
        status=DocumentStatus.RECEIVED,
        # Unique per user (ADR-0015).
        sha256=secrets.token_hex(32),
        mime="application/pdf",
        received_via=ReceivedVia.UPLOAD,
        received_at=NOW,
    )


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
        case "update_draft_fields":
            draft = await seed_draft(services, user_id)
            return {"draft_id": str(draft.id), "fields": {"reason": "TEST text"}}
        case "advance_draft_status":
            return {"draft_id": str((await seed_draft(services, user_id)).id), "status": "ready"}
        case "answer_onboarding":
            return answers
        case "update_preferences":
            return {"locale": "en"}
        case "export_case_file":
            return {}
        case "delete_account":
            return {"confirm": True}
        case "register_document":
            return {
                "document_id": str(new_id()),
                "sha256": secrets.token_hex(32),
                "mime": "application/pdf",
                "pages": 1,
            }
    raise AssertionError(f"no input for {name}: add it here")
