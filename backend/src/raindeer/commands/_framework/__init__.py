"""Command framework: registry, context, dispatcher and propose helper (ADR-0008)."""

from raindeer.commands._framework.context import (
    HELSINKI,
    Actor,
    Clock,
    CommandContext,
    CommandResult,
    FrozenClock,
    SystemClock,
    clock_from_settings,
)
from raindeer.commands._framework.dispatch import CommandServices, dispatch
from raindeer.commands._framework.errors import (
    ActorNotPermittedError,
    CommandError,
    IdempotencyConflictError,
    InvalidInputError,
    NotImplementedYetError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    UnknownCommandError,
)
from raindeer.commands._framework.jobs import DeferredJob, InMemoryJobQueue, JobQueue
from raindeer.commands._framework.propose import record_proposal
from raindeer.commands._framework.registry import (
    AgentMode,
    CommandInput,
    CommandSpec,
    Registry,
    command,
    registry,
)

__all__ = [
    "HELSINKI",
    "Actor",
    "ActorNotPermittedError",
    "AgentMode",
    "Clock",
    "CommandContext",
    "CommandError",
    "CommandInput",
    "CommandResult",
    "CommandServices",
    "CommandSpec",
    "DeferredJob",
    "FrozenClock",
    "IdempotencyConflictError",
    "InMemoryJobQueue",
    "InvalidInputError",
    "JobQueue",
    "NotImplementedYetError",
    "ObjectNotFoundError",
    "Registry",
    "SystemClock",
    "TransitionNotAllowedError",
    "UnknownCommandError",
    "clock_from_settings",
    "command",
    "dispatch",
    "record_proposal",
    "registry",
]
