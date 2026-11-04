"""What a handler works with: actor, user, transaction, time, and the command's result type."""

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol, Self
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._framework.jobs import JobQueue
from raindeer.config import Settings
from raindeer.domain.actors import ActorKind
from raindeer.domain.base import DomainModel
from raindeer.domain.refs import ResultRef
from raindeer.security.crypto import FieldCipher
from raindeer.security.keys import DataKey, KeyProvider
from raindeer.storage import DocumentStore

# Deadlines and "today" are Finnish dates (AGENTS.md conventions).
HELSINKI = ZoneInfo("Europe/Helsinki")
_AGENT_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


@dataclass(frozen=True, slots=True)
class Actor:
    """Who issued a command: the user (id), an agent (name) or a system job (name)."""

    kind: ActorKind
    id: str

    @classmethod
    def user(cls, user_id: UUID) -> Self:
        return cls(ActorKind.USER, str(user_id))

    @classmethod
    def agent(cls, name: str) -> Self:
        # Stored in `agent_proposal` payloads, which only take identifiers.
        if not _AGENT_NAME.fullmatch(name):
            raise ValueError(f"agent name {name!r} is not a lowercase identifier")
        return cls(ActorKind.AGENT, name)

    @classmethod
    def system(cls, job: str) -> Self:
        if not job:
            raise ValueError("a system actor needs a job name")
        return cls(ActorKind.SYSTEM, job)


class Clock(Protocol):
    def now(self) -> datetime:
        """The current time, timezone-aware."""
        ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class FrozenClock:
    """Always the same instant: the demo clock (ADR-0027)."""

    at: datetime

    def now(self) -> datetime:
        return self.at


def clock_from_settings(settings: Settings) -> Clock:
    """The system clock, or the demo clock `RAINDEER_FIXED_NOW` with a warning: the API and the
    worker log it at startup (ADR-0027)."""
    if settings.fixed_now is None:
        return SystemClock()
    structlog.get_logger(__name__).warning("fixed_clock", now=settings.fixed_now.isoformat())
    return FrozenClock(settings.fixed_now)


class CommandResult(DomainModel):
    """What a command returns: object references only, no personal values (ADR-0008)."""

    event_id: UUID
    replayed: bool
    objects: tuple[ResultRef, ...]


type Effect = Callable[[], Awaitable[None]]
type NestedDispatch = Callable[["CommandContext", str, Mapping[str, Any]], Awaitable[CommandResult]]


class CommandContext:
    """One command's view of the world. Built by the dispatcher; handlers never commit."""

    __slots__ = (
        "_acted_directly",
        "_cipher",
        "_effects",
        "_key",
        "_nested",
        "_proposals",
        "_user_id",
        "actor",
        "correlation_id",
        "document_store",
        "event_id",
        "idempotency_key",
        "jobs",
        "key_provider",
        "now",
        "proposing",
        "session",
    )

    def __init__(
        self,
        *,
        actor: Actor,
        user_id: UUID | None,
        key: DataKey | None,
        session: AsyncSession,
        key_provider: KeyProvider,
        document_store: DocumentStore,
        jobs: JobQueue,
        event_id: UUID,
        correlation_id: UUID,
        idempotency_key: UUID,
        now: datetime,
        proposing: bool,
        nested: NestedDispatch,
        effects: list[Effect],
    ) -> None:
        self.actor = actor
        self.session = session
        # Only `register_user` uses it, to wrap the new user's data key.
        self.key_provider = key_provider
        # Only `delete_account` uses it, to remove the user's files after commit.
        self.document_store = document_store
        # Commands defer jobs through `defer_after_commit`, never directly.
        self.jobs = jobs
        # Created objects set `origin_event_id` to this; the event row is inserted last.
        self.event_id = event_id
        self.correlation_id = correlation_id
        self.idempotency_key = idempotency_key
        # One timestamp per command, for every row it writes.
        self.now = now
        # An agent called a `propose` command: record a proposal instead of changing beliefs.
        self.proposing = proposing
        self._user_id = user_id
        self._key = key
        self._cipher: FieldCipher | None = None
        self._nested = nested
        self._effects = effects
        self._proposals: list[ResultRef] = []
        self._acted_directly = False

    @property
    def user_id(self) -> UUID:
        if self._user_id is None:
            raise RuntimeError("no user is bound to this command yet")
        return self._user_id

    @property
    def data_key(self) -> DataKey:
        """For the dispatcher's payload hash; handlers use `cipher`."""
        if self._key is None:
            raise RuntimeError("no data key is bound to this command yet")
        return self._key

    @property
    def cipher(self) -> FieldCipher:
        if self._cipher is None:
            self._cipher = FieldCipher(self.data_key, self.user_id)
        return self._cipher

    @property
    def today(self) -> date:
        return self.now.astimezone(HELSINKI).date()

    def bind_new_user(self, user_id: UUID, key: DataKey) -> None:
        """Called by `register_user` once it has created the user and its data key."""
        if self._user_id is not None:
            raise RuntimeError("this command already has a user")
        self._user_id = user_id
        self._key = key

    def after_commit(self, effect: Effect) -> None:
        """Run `effect` only once the command's transaction has committed."""
        self._effects.append(effect)

    def defer_after_commit(self, task: str, args: Mapping[str, str], *, lock: str | None) -> None:
        """Queue worker job `task` once the command has committed (ADR-0015). A failed enqueue
        is logged, not raised: the command already committed."""
        jobs = self.jobs

        async def effect() -> None:
            await jobs.defer(task, args, lock=lock)

        self.after_commit(effect)

    async def dispatch_nested(self, name: str, input: Mapping[str, Any]) -> CommandResult:
        """Run command `name` as the user in this transaction, with its own event (ADR-0008)."""
        return await self._nested(self, name, input)

    def note_proposal(self, finding: ResultRef) -> None:
        self._proposals.append(finding)

    @property
    def proposals_recorded(self) -> tuple[ResultRef, ...]:
        """The `agent_proposal` findings this call recorded or was given back (deduped)."""
        return tuple(self._proposals)

    def act_directly(self) -> None:
        """Run this agent call as called instead of proposing it: only for a command that
        handles its proposals and whose own rule allows it (discard_draft, ADR-0025)."""
        if not self.proposing or self._proposals:
            raise RuntimeError("only a proposing call that has proposed nothing can act directly")
        self.proposing = False
        self._acted_directly = True

    @property
    def acted_directly(self) -> bool:
        return self._acted_directly
