"""The dispatcher: validate → authorise → idempotency → handler → event → commit → effects.

One transaction per command (ADR-0008). A concurrent duplicate either loses on a unique
constraint, is rolled back and retried once, and the retry replays the winner's event; or it
waits for the user lock and is refused because the winner already changed the object (or
deleted the user), and a second lookup of the key replays the winner's event.
"""

import hmac
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from psycopg.errors import UniqueViolation
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import (
    Actor,
    Clock,
    CommandContext,
    CommandResult,
    Effect,
    SystemClock,
)
from raindeer.commands._framework.errors import (
    ActorNotPermittedError,
    IdempotencyConflictError,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
)
from raindeer.commands._framework.jobs import JobQueue
from raindeer.commands._framework.propose import lists_open_finding, record_proposal
from raindeer.commands._framework.registry import (
    AgentMode,
    CommandInput,
    CommandSpec,
    Registry,
)
from raindeer.commands._framework.registry import (
    registry as default_registry,
)
from raindeer.db.codec import canonical_json
from raindeer.db.repositories import (
    EventRepository,
    NotFoundError,
    UserKeyRepository,
    UserRepository,
)
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.lifecycles import InvalidTransition
from raindeer.domain.models import Event
from raindeer.domain.refs import ResultRef
from raindeer.security.crypto import event_payload_hash
from raindeer.security.keys import DataKey, KeyProvider
from raindeer.storage import DocumentStore

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class CommandServices:
    """What the dispatcher needs from the application; built once per app or worker."""

    session_factory: async_sessionmaker[AsyncSession]
    key_provider: KeyProvider
    # Document files (ADR-0015); commands only remove objects, after commit.
    document_store: DocumentStore
    # Worker jobs commands ask for after commit (ADR-0015).
    jobs: JobQueue
    clock: Clock = field(default_factory=SystemClock)
    registry: Registry = default_registry


@dataclass(frozen=True, slots=True)
class _Call:
    spec: CommandSpec[Any]
    input: CommandInput
    actor: Actor
    user_id: UUID | None
    idempotency_key: UUID
    correlation_id: UUID
    now: datetime


async def dispatch(
    services: CommandServices,
    name: str,
    input: Mapping[str, Any] | CommandInput,
    *,
    actor: Actor,
    user_id: UUID | None,
    idempotency_key: UUID,
    correlation_id: UUID | None = None,
) -> CommandResult:
    """Run command `name` for `user_id` as `actor` in its own transaction.

    `user_id` is None only for `register_user`, which creates the user.
    """
    spec = services.registry.get(name)
    command_input = _validate(spec, input)
    _authorise(spec, actor)
    _check_user(spec, actor, user_id)
    call = _Call(
        spec=spec,
        input=command_input,
        actor=actor,
        user_id=user_id,
        idempotency_key=idempotency_key,
        correlation_id=correlation_id or new_id(),
        now=services.clock.now(),
    )
    for attempt in (1, 2):
        effects: list[Effect] = []
        try:
            async with services.session_factory() as session, session.begin():
                result = await _execute(services, call, session, effects, key=None)
        except IntegrityError as error:
            if attempt == 1 and isinstance(error.orig, UniqueViolation):
                logger.info("command_duplicate_retried", command=name)
                continue
            raise
        except (ObjectNotFoundError, TransitionNotAllowedError):
            # The refusals a duplicate that lost the race gets; other refusals don't depend on
            # what a concurrent call committed, so they stand without a second lookup.
            replayed = await _replay_after_refusal(services, call)
            if replayed is None:
                raise
            logger.info("command_duplicate_replayed_after_refusal", command=name)
            # The refused attempt was rolled back: its effects must not run.
            result, effects = replayed, []
        await _run_effects(name, effects)
        logger.info(
            "command_dispatched",
            command=name,
            actor_kind=actor.kind.value,
            event_id=str(result.event_id),
            replayed=result.replayed,
        )
        return result
    raise AssertionError("unreachable: the second attempt returns or raises")


async def _execute(
    services: CommandServices,
    call: _Call,
    session: AsyncSession,
    effects: list[Effect],
    key: DataKey | None,
) -> CommandResult:
    spec = call.spec
    payload = _payload(call)

    if spec.existing_user is not None:
        found = await spec.existing_user(session, call.input)
        if found is not None:
            return await _replay_user_creation(session, spec.name, found)
    else:
        assert call.user_id is not None  # checked in dispatch
        key = key or await _load_key(session, services.key_provider, call.user_id)
        if key is None:
            deletion = await _stored_deletion(session, call)
            if deletion is None:
                raise ObjectNotFoundError(f"no user {call.user_id}")
            return deletion
        stored = await _stored_result(session, call, key, payload)
        if stored is not None:
            return stored

    ctx = CommandContext(
        actor=call.actor,
        user_id=call.user_id,
        key=key,
        session=session,
        key_provider=services.key_provider,
        document_store=services.document_store,
        jobs=services.jobs,
        event_id=new_id(),
        correlation_id=call.correlation_id,
        idempotency_key=call.idempotency_key,
        now=call.now,
        proposing=call.actor.kind is ActorKind.AGENT and spec.agent_mode is AgentMode.PROPOSE,
        nested=lambda parent, name, raw: _dispatch_nested(
            services, call, session, effects, parent, name, raw
        ),
        effects=effects,
    )
    try:
        if ctx.proposing and not spec.handles_proposals:
            refs = [await record_proposal(ctx, spec.name, call.input)]
        else:
            refs = list(await spec.handler(ctx, call.input))
    except NotFoundError as error:
        raise ObjectNotFoundError(str(error)) from error
    except InvalidTransition as error:
        raise TransitionNotAllowedError(str(error)) from error
    if ctx.proposing or ctx.acted_directly:
        _check_proposals(spec, ctx, refs)

    event = Event(
        id=ctx.event_id,
        user_id=ctx.user_id,
        command=spec.name,
        actor_kind=call.actor.kind,
        actor_id=call.actor.id,
        idempotency_key=call.idempotency_key,
        # The deletion destroyed the key the hash would be checked with (ADR-0009).
        payload_hash=None if spec.deletes_user else event_payload_hash(ctx.data_key, payload),
        correlation_id=call.correlation_id,
        result=tuple(refs),
        created_at=call.now,
    )
    # Last, so it records the final result; origin_event_id foreign keys are deferred.
    await EventRepository(session, ctx.user_id).add(event)
    return CommandResult(event_id=event.id, replayed=False, objects=event.result)


def _check_proposals(spec: CommandSpec[Any], ctx: CommandContext, refs: list[ResultRef]) -> None:
    """An agent's call in propose mode either proposed, listing each proposal in its result,
    or acted directly and left nothing in the inbox: the result is how its tool tells the model
    which (`recorded_proposal`), also when it is replayed."""
    if ctx.acted_directly:
        if lists_open_finding(refs):
            raise RuntimeError(f"{spec.name} acted directly for an agent but lists a new finding")
        return
    if not ctx.proposals_recorded:
        raise RuntimeError(f"{spec.name} ran for an agent in propose mode but recorded no proposal")
    if any(proposal not in refs for proposal in ctx.proposals_recorded):
        raise RuntimeError(f"{spec.name} left a proposal it recorded out of its result")


async def _dispatch_nested(
    services: CommandServices,
    parent_call: _Call,
    session: AsyncSession,
    effects: list[Effect],
    parent: CommandContext,
    name: str,
    raw: Mapping[str, Any],
) -> CommandResult:
    """A follow-up command as the user, in the parent's transaction (accepting a proposal).

    The child's key is derived from the parent's key and the command name, so one parent can
    dispatch a given command only once; a second call would replay the first.
    """
    if parent.actor.kind is not ActorKind.USER:
        raise ActorNotPermittedError(f"only a user command may dispatch {name}")
    spec = services.registry.get(name)
    command_input = _validate(spec, raw)
    actor = Actor.user(parent.user_id)
    _authorise(spec, actor)
    _check_user(spec, actor, parent.user_id)
    call = _Call(
        spec=spec,
        input=command_input,
        actor=actor,
        user_id=parent.user_id,
        # Derived, so replaying the parent with its key derives the same child key.
        idempotency_key=uuid.uuid5(parent_call.idempotency_key, name),
        correlation_id=parent_call.correlation_id,
        now=parent_call.now,
    )
    return await _execute(services, call, session, effects, key=parent.data_key)


def _validate[I: CommandInput](spec: CommandSpec[I], raw: Mapping[str, Any] | CommandInput) -> I:
    if isinstance(raw, spec.input):
        return raw
    try:
        return spec.input.model_validate(raw)
    except ValidationError as error:
        errors = [
            {"loc": list(e["loc"]), "type": e["type"]}
            for e in error.errors(include_url=False, include_context=False, include_input=False)
        ]
        # `from None`: the original error's message quotes the input.
        raise InvalidInputError(spec.name, errors) from None


def _authorise(spec: CommandSpec[Any], actor: Actor) -> None:
    if not spec.permits(actor.kind):
        raise ActorNotPermittedError(f"{actor.kind.value} may not call {spec.name}")


def _check_user(spec: CommandSpec[Any], actor: Actor, user_id: UUID | None) -> None:
    """Programming errors, not refusals: callers pass the user the request is about."""
    if spec.existing_user is not None:
        if user_id is not None:
            raise ValueError(f"{spec.name} creates the user and takes no user_id")
        return
    if user_id is None:
        raise ValueError(f"{spec.name} needs a user_id")
    if actor.kind is ActorKind.USER and actor.id != str(user_id):
        raise ValueError("a user actor can only act for its own user_id")


async def _load_key(session: AsyncSession, provider: KeyProvider, user_id: UUID) -> DataKey | None:
    """The user's data key; None if there is no such user, or a deleted one (ADR-0009)."""
    wrapped = await UserKeyRepository(session).get(user_id)
    if wrapped is None:
        return None
    return provider.unwrap(wrapped.wrapped, wrapped.key_version, user_id)


def _payload(call: _Call) -> bytes:
    """The canonical JSON input the event's payload hash is computed over."""
    return canonical_json(call.input.model_dump(mode="json"))


async def _stored_result(
    session: AsyncSession, call: _Call, key: DataKey, payload: bytes
) -> CommandResult | None:
    """The stored result of an earlier call with this key, None if there was none.

    The same key with another input, or from another actor kind, is a conflict: another actor
    kind means another effect (an agent's call may only have proposed).
    """
    assert call.user_id is not None
    stored = await EventRepository(session, call.user_id).get_by_idempotency_key(
        call.spec.name, call.idempotency_key
    )
    if stored is None:
        return None
    expected = event_payload_hash(key, payload)
    if (
        stored.actor_kind is not call.actor.kind
        or stored.payload_hash is None
        or not hmac.compare_digest(stored.payload_hash, expected)
    ):
        raise IdempotencyConflictError(f"idempotency key reused for {call.spec.name}")
    return CommandResult(event_id=stored.id, replayed=True, objects=stored.result)


async def _stored_deletion(session: AsyncSession, call: _Call) -> CommandResult | None:
    """A user without a key can only replay the deletion itself, from the tombstone's event.

    There is no key to check the payload hash with; the input is always the same confirmation.
    None for anything else: the caller answers 404, like for an unknown user.
    """
    assert call.user_id is not None
    if not call.spec.deletes_user:
        return None
    stored = await EventRepository(session, call.user_id).get_by_idempotency_key(
        call.spec.name, call.idempotency_key
    )
    if stored is None or stored.actor_kind is not call.actor.kind:
        return None
    return CommandResult(event_id=stored.id, replayed=True, objects=stored.result)


async def _replay_after_refusal(services: CommandServices, call: _Call) -> CommandResult | None:
    """After a refusal, look the key up again in a fresh transaction (ADR-0008).

    A concurrent duplicate passes the first lookup before the other call commits, then waits
    for the user lock and finds its object already changed (409) or its user deleted (404).
    By then the other call's event is committed, and this lookup sees it. None if there is no
    such event, so the refusal stands.
    """
    if call.spec.existing_user is not None:
        return None
    assert call.user_id is not None
    async with services.session_factory() as session, session.begin():
        key = await _load_key(session, services.key_provider, call.user_id)
        if key is None:
            return await _stored_deletion(session, call)
        return await _stored_result(session, call, key, _payload(call))


async def _replay_user_creation(
    session: AsyncSession, command: str, user_id: UUID
) -> CommandResult:
    """The command that created this user already ran: return that event's result."""
    user = await UserRepository(session).get(user_id)
    if user is None or user.origin_event_id is None:
        raise RuntimeError(f"user {user_id} has no origin event")
    event = await EventRepository(session, user_id).get(user.origin_event_id)
    if event is None or event.command != command:
        raise RuntimeError(f"user {user_id} has no {command} event")
    return CommandResult(event_id=event.id, replayed=True, objects=event.result)


async def _run_effects(command: str, effects: list[Effect]) -> None:
    # The command is committed; a failing effect must not turn that into an error response.
    for effect in effects:
        try:
            await effect()
        except Exception:
            logger.exception("after_commit_effect_failed", command=command)
