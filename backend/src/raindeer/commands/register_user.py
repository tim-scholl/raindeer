"""register_user: the user row and its wrapped data key (system; ADR-0009, ADR-0010).

Idempotent per Keycloak subject rather than per idempotency key: a known subject replays the
first registration, whatever key or preferences the second call brings.
"""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from raindeer.commands._framework import CommandContext, CommandInput, command
from raindeer.db.repositories import UserKeyRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.models import User
from raindeer.domain.refs import ObjectType, ResultRef
from raindeer.domain.statuses import UserStatus
from raindeer.security.keys import generate_data_key


class RegisterUser(CommandInput):
    keycloak_sub: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    locale: Locale = Locale.FI
    plain_language: bool = False


async def _registered(session: AsyncSession, input: RegisterUser) -> UUID | None:
    user = await UserRepository(session).get_by_keycloak_sub(input.keycloak_sub)
    return None if user is None else user.id


@command("register_user", input=RegisterUser, actors={ActorKind.SYSTEM}, existing_user=_registered)
async def register_user(ctx: CommandContext, input: RegisterUser) -> Sequence[ResultRef]:
    user = User(
        id=new_id(),
        keycloak_sub=input.keycloak_sub,
        locale=input.locale,
        plain_language=input.plain_language,
        # On by default; changed with update_preferences (ADR-0019).
        email_reminders=True,
        status=UserStatus.ACTIVE,
        created_at=ctx.now,
        updated_at=ctx.now,
        origin_event_id=ctx.event_id,
    )
    data_key = generate_data_key()
    ctx.bind_new_user(user.id, data_key)
    # A racing registration of the same subject fails here on the unique keycloak_sub.
    await UserRepository(ctx.session).add(user)
    await UserKeyRepository(ctx.session).add(user.id, ctx.key_provider.wrap(data_key, user.id))
    return [ResultRef(type=ObjectType.USER, id=user.id, status=user.status.value)]
