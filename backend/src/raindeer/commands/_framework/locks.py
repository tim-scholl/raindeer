"""The user lock every command that writes to a case file takes first (ADR-0008)."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.db.repositories import NotFoundError, UserRepository
from raindeer.domain.models import User
from raindeer.domain.statuses import UserStatus


async def lock_user(session: AsyncSession, user_id: UUID, *, exclusive: bool = False) -> User:
    """Make this user's commands run one after the other, and refuse a deleted user.

    A command loads the user's key before it waits for this lock, so `delete_account` may have
    committed in between: the status check keeps it from writing to the tombstone (ADR-0009).
    Taking it again in the same transaction is harmless. `exclusive` is for `delete_account`:
    it also waits for any transaction that inserted a row referencing the user, so the deletion
    sees that row once it is committed.
    """
    users = UserRepository(session)
    user = await (users.get_for_key_update if exclusive else users.get_for_update)(user_id)
    if user is None or user.status is not UserStatus.ACTIVE:
        raise NotFoundError(f"no user {user_id}")
    return user
