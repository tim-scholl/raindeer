"""update_preferences: locale, plain language and email reminders (user only, ADR-0008,
ADR-0019)."""

from collections.abc import Sequence
from typing import Self

from pydantic import model_validator

from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import NotFoundError, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import UserStatus


class UpdatePreferences(CommandInput):
    """Fields left out stay as they are."""

    locale: Locale | None = None
    plain_language: bool | None = None
    email_reminders: bool | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if self.locale is None and self.plain_language is None and self.email_reminders is None:
            raise ValueError("set at least one of locale, plain_language and email_reminders")
        return self


@command("update_preferences", input=UpdatePreferences, actors={ActorKind.USER})
async def update_preferences(ctx: CommandContext, input: UpdatePreferences) -> Sequence[ResultRef]:
    users = UserRepository(ctx.session)
    user = await users.get_for_update(ctx.user_id)
    if user is None or user.status is not UserStatus.ACTIVE:
        raise NotFoundError(f"no user {ctx.user_id}")
    updated = user.evolve(**input.model_dump(exclude_none=True), updated_at=ctx.now)
    await users.update(updated)
    return [ResultRef(type=ObjectType.USER, id=updated.id, status=updated.status.value)]
