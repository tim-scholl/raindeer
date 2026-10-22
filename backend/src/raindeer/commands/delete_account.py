"""delete_account: the user's case file and key are deleted, a tombstone stays (ADR-0009).

User only, with an explicit confirmation. One transaction: every user-owned row including the
events, then the wrapped key, then the user row becomes the tombstone; the dispatcher writes
the one `delete_account` event last, without a payload hash. After commit, the user's
document files are deleted from the store.
"""

from collections.abc import Sequence
from typing import Literal

from raindeer.commands._case import touched_at
from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.commands._framework.locks import lock_user
from raindeer.db.repositories import UserRepository
from raindeer.db.repositories.deletion import delete_user_rows
from raindeer.domain.actors import ActorKind
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import UserStatus


class DeleteAccount(CommandInput):
    # Literal: anything but an explicit `true` is a 422.
    confirm: Literal[True]


@command("delete_account", input=DeleteAccount, actors={ActorKind.USER}, deletes_user=True)
async def delete_account(ctx: CommandContext, input: DeleteAccount) -> Sequence[ResultRef]:
    # The user lock first, and FOR UPDATE from the start: it waits for any transaction holding
    # a lock on the user, so no command of this user is half-way and every row referencing the
    # user is committed before the deletes run. Commands waiting for it find a tombstone.
    user = await lock_user(ctx.session, ctx.user_id, exclusive=True)
    users = UserRepository(ctx.session)
    await delete_user_rows(ctx.session, ctx.user_id)
    tombstone = user.evolve(
        status=UserStatus.DELETED,
        keycloak_sub=None,
        locale=None,
        plain_language=None,
        email_reminders=None,
        deleted_at=ctx.now,
        updated_at=touched_at(ctx, user),
        # The register_user event is gone; the tombstone keeps no origin.
        origin_event_id=None,
    )
    await users.update(tombstone)
    # The files are unreadable once the key is gone; this removes them too (ADR-0009, 2026-10-12
    # amendment). A failure is logged by the dispatcher and leaves them for the retention job.
    store, user_id = ctx.document_store, ctx.user_id

    async def delete_files() -> None:
        await store.delete_user(user_id)

    ctx.after_commit(delete_files)
    return [ResultRef(type=ObjectType.USER, id=tombstone.id, status=tombstone.status.value)]
