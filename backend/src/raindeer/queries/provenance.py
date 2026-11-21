"""GET /v1/provenance/{type}/{id}: where an object comes from.

Each step shows the event that created the object, every event whose result lists it (the
commands that created or changed it), for a fact where its value comes from, and for a deadline
the engine's rule, table version and inputs, and the legal sources of the rule with the section
version of each Finlex one that was in force when the deadline was computed (task 6.3). A fact's
step shows its value, and its chain continues through `supersedes_id` to the facts it replaced,
newest first.
"""

from datetime import date
from enum import StrEnum
from typing import Protocol, TypeGuard
from uuid import UUID

from pydantic import AwareDatetime, JsonValue

from raindeer.commands._framework import HELSINKI
from raindeer.db.repositories import CASE_REPOSITORIES, EventRepository
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.corpus import Language
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.models import Deadline, Decision, Event, Fact
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import FactValue
from raindeer.engines.deadlines import rules, sources
from raindeer.engines.deadlines.sources import LegalSource
from raindeer.queries._view import ViewContext, ViewModel, ViewNotFoundError


class FactSource(StrEnum):
    """Where a fact's value comes from, as far as its origin event tells."""

    ONBOARDING_ANSWER = "onboarding_answer"
    CORRECTION = "correction"
    # Read from a document by intake; `source_object` names the document (ADR-0016).
    DOCUMENT = "document"
    # The user gave or corrected the value while reviewing a document.
    DOCUMENT_REVIEW = "document_review"
    # An agent stated the value; the user may have confirmed it since (owner, 2026-10-01).
    AGENT_PROPOSAL = "agent_proposal"
    UNKNOWN = "unknown"


# A user-stated fact's source, by the command that created it; anything else is unknown.
_USER_FACT_SOURCES = {
    "answer_onboarding": FactSource.ONBOARDING_ANSWER,
    "correct_fact": FactSource.CORRECTION,
    "review_document": FactSource.DOCUMENT_REVIEW,
}


class _Stored(Protocol):
    """A case object: every `CaseObject` subclass declares its own status enum."""

    @property
    def id(self) -> UUID: ...
    @property
    def origin_event_id(self) -> UUID: ...
    @property
    def status(self) -> StrEnum: ...


class ProvenanceEvent(ViewModel):
    event_id: UUID
    command: str
    actor_kind: ActorKind
    # The agent's or system job's name; None when the user acted.
    actor_name: str | None
    created_at: AwareDatetime


# What the engine stores as an input: a date or id as text, a number of days, a list of
# assumptions, or nothing (`engines.deadlines.appeal`).
RuleInput = str | int | list[str] | None


class RuleSource(ViewModel):
    """A statute section a deadline rule follows. For a Finlex source `section_version_id` is the
    wording in force on the day the deadline was computed; None for an EU source (text only) and
    when the corpus has no wording served that day."""

    statute: str
    statute_id: str
    section: str
    url: str
    section_version_id: UUID | None


class DeadlineRule(ViewModel):
    """The deadline engine's rule and every input it used (ADR-0018)."""

    rule_id: str
    # None for a deadline made without the rules table.
    table_version: str | None
    inputs: dict[str, RuleInput]
    # The rule's own sources, then those of the delivery rule it used. Empty for a rule the
    # table doesn't know.
    sources: list[RuleSource]


class ProvenanceStep(ViewModel):
    type: ObjectType
    id: UUID
    status: str
    # Facts only: the value, so a replaced one shows what it was.
    value: FactValue | None
    # Facts only.
    source: FactSource | None
    # The object the value was read from: a fact's or a decision's document, a deadline's
    # decision.
    source_object: ObjectRef | None
    # Deadlines only.
    rule: DeadlineRule | None
    origin: ProvenanceEvent
    # Oldest first. Empty when no command listed the object (e.g. intake rows before phase 3).
    history: list[ProvenanceEvent]


class ProvenanceView(ViewModel):
    """The object first, then (facts only) each earlier fact it replaced."""

    chain: list[ProvenanceStep]


async def load_provenance(ctx: ViewContext, type: ObjectType, id: UUID) -> ProvenanceView:
    repository = CASE_REPOSITORIES.get(type)
    obj = None if repository is None else await ctx.repo(repository).get(id)
    if obj is None:
        raise ViewNotFoundError(f"no {type.value} {id}")
    chain = [await _step(ctx, type, obj)]
    seen = {obj.id}
    while isinstance(obj, Fact) and obj.supersedes_id is not None:
        earlier = await ctx.repo(CASE_REPOSITORIES[ObjectType.FACT]).get(obj.supersedes_id)
        # The foreign key keeps the earlier fact; `seen` only guards against a cycle.
        if earlier is None or earlier.id in seen:
            break
        seen.add(earlier.id)
        chain.append(await _step(ctx, type, earlier))
        obj = earlier
    return ProvenanceView(chain=chain)


async def _step(ctx: ViewContext, type: ObjectType, obj: _Stored) -> ProvenanceStep:
    events = EventRepository(ctx.session, ctx.cipher.user_id)
    origin = await events.get(obj.origin_event_id)
    if origin is None:
        # The deferred foreign key makes every committed row's origin exist.
        raise RuntimeError(f"{type.value} {obj.id} has no origin event")
    return ProvenanceStep(
        type=type,
        id=obj.id,
        status=obj.status.value,
        value=obj.value if isinstance(obj, Fact) else None,
        source=_fact_source(obj, origin) if isinstance(obj, Fact) else None,
        source_object=_source_object(obj),
        rule=await _rule(ctx, obj) if isinstance(obj, Deadline) else None,
        origin=_event(origin),
        history=[_event(event) for event in await events.list_about(type, obj.id)],
    )


def _source_object(obj: _Stored) -> ObjectRef | None:
    if isinstance(obj, Fact) and obj.source_type is ProvenanceKind.DOCUMENT:
        assert obj.source_id is not None  # Fact requires it for a document source
        return ObjectRef(type=ObjectType.DOCUMENT, id=obj.source_id)
    if isinstance(obj, Decision):
        return ObjectRef(type=ObjectType.DOCUMENT, id=obj.document_id)
    if isinstance(obj, Deadline) and obj.source_decision_id is not None:
        return ObjectRef(type=ObjectType.DECISION, id=obj.source_decision_id)
    return None


# The current table's sources by rule id, not the deadline's own `table_version` (there is one
# version so far; an older table would need its rows kept). Rule ids are unique across the tables.
_ALL_RULES: tuple[
    rules.DeliveryRule | rules.AppealWindow | rules.ReplyRule | rules.FixedDateRule, ...
] = (
    *rules.DELIVERY_RULES,
    *rules.APPEAL_WINDOWS,
    *rules.REPLY_RULES,
    *rules.FIXED_DATE_RULES,
)
_TABLE_SOURCES: dict[str, tuple[LegalSource, ...]] = {rule.id: rule.sources for rule in _ALL_RULES}
if len(_TABLE_SOURCES) != len(_ALL_RULES):
    raise RuntimeError("a rule id is used in more than one of the deadline rule tables")

# Every Finnish deadline is counted and rolled by 150/1930 (`calendar.py`).
_COUNTING_SOURCES = (sources.COUNTING_RULE, sources.DEADLINE_HOLIDAYS)


def rule_sources(rule_id: str, delivery_rule_id: str | None) -> tuple[LegalSource, ...]:
    """The sources of the table's rule `rule_id`, then those of the delivery rule it counted the
    day of service by, then the counting rules of 150/1930 when any of them is a Finlex source
    (the EU reply rule counts by 1182/71 instead). A rule the table doesn't have (the letter's own
    period, a seeded test rule) contributes none."""
    delivery = () if delivery_rule_id is None else _TABLE_SOURCES.get(delivery_rule_id, ())
    own = _TABLE_SOURCES.get(rule_id, ()) + delivery
    if not any(source.anchor is not None for source in own):
        return own
    return own + tuple(source for source in _COUNTING_SOURCES if source not in own)


async def _rule_source(ctx: ViewContext, source: LegalSource, as_of: date) -> RuleSource:
    found = None
    if source.anchor is not None:
        found = await CorpusRepository(ctx.session).section_version_in_force(
            source.anchor.statute_id, source.anchor.section_key, Language.FIN, as_of
        )
    return RuleSource(
        statute=source.statute,
        statute_id=source.statute_id,
        section=source.section,
        url=source.url,
        section_version_id=None if found is None else found.id,
    )


async def _rule(ctx: ViewContext, deadline: Deadline) -> DeadlineRule:
    version = deadline.rule_inputs.get("table_version")
    delivery = deadline.rule_inputs.get("delivery_rule_id")
    computed_on = deadline.created_at.astimezone(HELSINKI).date()
    return DeadlineRule(
        rule_id=deadline.rule_id,
        table_version=version if isinstance(version, str) else None,
        # The views are typed: an input of another shape isn't shown.
        inputs={
            name: value for name, value in deadline.rule_inputs.items() if _is_rule_input(value)
        },
        sources=[
            await _rule_source(ctx, source, computed_on)
            for source in rule_sources(
                deadline.rule_id, delivery if isinstance(delivery, str) else None
            )
        ],
    )


def _is_rule_input(value: JsonValue) -> TypeGuard[RuleInput]:
    if isinstance(value, list):
        return all(isinstance(item, str) for item in value)
    return value is None or isinstance(value, str) or type(value) is int


def _fact_source(fact: Fact, origin: Event) -> FactSource:
    if fact.source_type is ProvenanceKind.DOCUMENT:
        return FactSource.DOCUMENT
    if fact.source_type is not ProvenanceKind.USER:
        return FactSource.UNKNOWN
    if origin.actor_kind is ActorKind.AGENT:
        return FactSource.AGENT_PROPOSAL
    return _USER_FACT_SOURCES.get(origin.command, FactSource.UNKNOWN)


def _event(event: Event) -> ProvenanceEvent:
    return ProvenanceEvent(
        event_id=event.id,
        command=event.command,
        actor_kind=event.actor_kind,
        actor_name=None if event.actor_kind is ActorKind.USER else event.actor_id,
        created_at=event.created_at,
    )
