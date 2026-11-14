"""Why a command was refused. The API maps each class to an HTTP status (ADR-0008).

Messages and `code` never contain input values; they may contain ids and command names.
"""

from typing import Any, ClassVar


class CommandError(Exception):
    """A refused command. `code` is the stable reason the API returns."""

    code: ClassVar[str]


class UnknownCommandError(CommandError):
    code = "unknown_command"


class InvalidInputError(CommandError):
    code = "invalid_input"

    def __init__(self, command: str, errors: list[dict[str, Any]]) -> None:
        super().__init__(f"invalid input for {command}")
        # Location and error type per problem, never the offending value.
        self.errors = errors


class ActorNotPermittedError(CommandError):
    code = "actor_not_permitted"


class ObjectNotFoundError(CommandError):
    """Missing, or owned by another user: the two look the same."""

    code = "not_found"


class TransitionNotAllowedError(CommandError):
    code = "invalid_transition"


class IdempotencyConflictError(CommandError):
    """The idempotency key was already used for this command with another input."""

    code = "idempotency_conflict"


class ProposalOutdatedError(CommandError):
    """`accept_finding`'s follow-up no longer fits: its object is gone, the step isn't allowed
    any more, or its input is refused. The finding stays in the inbox (task 7.7)."""

    code = "proposal_outdated"


class LifeEventNotStartedError(TransitionNotAllowedError):
    """`confirm_life_event` on a change of a fact that isn't monthly before its first month: such
    a fact is replaced as an onboarding answer replaces it, so only once it holds (task 6.11)."""

    code = "not_started"


class StaleScenarioError(TransitionNotAllowedError):
    """`confirm_life_event` on a result with a change starting in a past month: preview and save
    again."""

    code = "stale_result"


class NotImplementedYetError(CommandError):
    """A route or command whose contract is published before its task builds it (ADR-0023)."""

    code = "not_implemented"
