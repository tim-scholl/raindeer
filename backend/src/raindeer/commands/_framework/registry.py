"""Command specs and the registry they are declared in (ADR-0008).

A command module declares its input model and handler with `@command(...)`; the policy (which
actor kinds may call it, and how agents may) is data on the spec, checked at registration.
"""

import re
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._framework.errors import UnknownCommandError
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ResultRef

if TYPE_CHECKING:
    from raindeer.commands._framework.context import CommandContext

_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")


class AgentMode(StrEnum):
    # User-only: confirming, dismissing, advancing status, export, deletion, preferences.
    FORBIDDEN = "forbidden"
    # Reversible and low-risk: runs as called; the UI offers undo.
    DIRECT = "direct"
    # Changes what the system believes: an agent's call becomes an `agent_proposal` finding.
    PROPOSE = "propose"


class CommandInput(BaseModel):
    """Base for command inputs: immutable, and unknown fields are an error."""

    model_config = ConfigDict(frozen=True, extra="forbid")


type Handler[I: CommandInput] = Callable[["CommandContext", I], Awaitable[Sequence[ResultRef]]]
# For commands that create the user: finds the user this input already created, if any.
type UserLookup[I: CommandInput] = Callable[[AsyncSession, I], Awaitable[UUID | None]]


@dataclass(frozen=True, slots=True)
class CommandSpec[I: CommandInput]:
    name: str
    input: type[I]
    handler: Handler[I]
    actors: frozenset[ActorKind]
    agent_mode: AgentMode
    # The handler deals with `ctx.proposing` itself, e.g. by creating `proposed` objects.
    handles_proposals: bool = False
    # Set only on `register_user`: the command runs before the user and its key exist, and is
    # idempotent per what this lookup finds instead of per idempotency key.
    existing_user: UserLookup[I] | None = None
    # Set only on `delete_account`: the handler destroys the user's key, so the event gets no
    # payload hash, and a replay is answered from the tombstone's event (ADR-0009).
    deletes_user: bool = False

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError(f"command name {self.name!r} is not a lowercase identifier")
        if not isinstance(self.input, type) or not issubclass(self.input, CommandInput):
            raise TypeError(f"{self.name}: input must subclass CommandInput")
        config = self.input.model_config
        if config.get("frozen") is not True or config.get("extra") != "forbid":
            raise TypeError(f"{self.name}: input must stay frozen with extra='forbid'")
        if not self.actors:
            raise ValueError(f"{self.name}: at least one actor kind is required")
        agents_allowed = ActorKind.AGENT in self.actors
        if agents_allowed == (self.agent_mode is AgentMode.FORBIDDEN):
            raise ValueError(
                f"{self.name}: agent_mode must be forbidden exactly when agents are not allowed"
            )
        if self.handles_proposals and self.agent_mode is not AgentMode.PROPOSE:
            raise ValueError(f"{self.name}: handles_proposals needs agent_mode propose")
        if self.existing_user is not None and self.actors != {ActorKind.SYSTEM}:
            raise ValueError(f"{self.name}: existing_user is only for system-only commands")
        if self.deletes_user and self.actors != {ActorKind.USER}:
            raise ValueError(f"{self.name}: deletes_user is only for user-only commands")

    def permits(self, kind: ActorKind) -> bool:
        return kind in self.actors

    @property
    def http_routable(self) -> bool:
        """Only user commands get an HTTP route; agents and jobs dispatch in-process."""
        return ActorKind.USER in self.actors


class Registry:
    """Commands by name. The application uses the module-level `registry`."""

    def __init__(self) -> None:
        self._specs: dict[str, CommandSpec[Any]] = {}

    def add(self, spec: CommandSpec[Any]) -> None:
        if spec.name in self._specs:
            raise ValueError(f"command {spec.name!r} is already registered")
        self._specs[spec.name] = spec

    def get(self, name: str) -> CommandSpec[Any]:
        try:
            return self._specs[name]
        except KeyError:
            raise UnknownCommandError(f"no command {name!r}") from None

    def __iter__(self) -> Iterator[CommandSpec[Any]]:
        return iter(sorted(self._specs.values(), key=lambda spec: spec.name))

    def command[I: CommandInput](
        self,
        name: str,
        *,
        input: type[I],
        actors: Iterable[ActorKind],
        agent_mode: AgentMode = AgentMode.FORBIDDEN,
        handles_proposals: bool = False,
        existing_user: UserLookup[I] | None = None,
        deletes_user: bool = False,
    ) -> Callable[[Handler[I]], Handler[I]]:
        """Decorator that registers the handler under `name`."""

        def register(handler: Handler[I]) -> Handler[I]:
            self.add(
                CommandSpec(
                    name=name,
                    input=input,
                    handler=handler,
                    actors=frozenset(actors),
                    agent_mode=agent_mode,
                    handles_proposals=handles_proposals,
                    existing_user=existing_user,
                    deletes_user=deletes_user,
                )
            )
            return handler

        return register


registry = Registry()
command = registry.command
