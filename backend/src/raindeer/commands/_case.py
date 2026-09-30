"""What commands that change existing case-file rows share: the user lock and row timestamps.

Lock order is user row, then the object, then its findings (ADR-0008). A command that takes
the user lock first can't deadlock with another one, whatever rows both go on to lock.
"""

from datetime import datetime

from raindeer.commands._framework import CommandContext
from raindeer.db.repositories import NotFoundError, UserRepository
from raindeer.domain.base import Timestamped


async def lock_case_file(ctx: CommandContext) -> None:
    """Make this user's commands on facts, deadlines and findings run one after the other."""
    if await UserRepository(ctx.session).get_for_update(ctx.user_id) is None:
        raise NotFoundError(f"no user {ctx.user_id}")


def touched_at(ctx: CommandContext, obj: Timestamped) -> datetime:
    """`updated_at` for a row this command changes.

    A command's time is taken before it waits for the user lock, so a command that started
    later may already have written the row: timestamps must not run backwards.
    """
    return max(ctx.now, obj.updated_at)
