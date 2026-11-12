"""The actions a view offers on an object are exactly the commands that accept it: each offered
one runs, each other one is refused as an invalid transition (409)."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import pytest
from query_support import Seeder, register

from raindeer.commands._framework import (
    Actor,
    CommandServices,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.domain.drafts import DraftType
from raindeer.domain.findings import PossibleEntitlementPayload
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode
from raindeer.domain.statuses import (
    DeadlineStatus,
    DocumentFailureReason,
    DocumentStatus,
    DraftStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.queries._view import (
    UserAction,
    deadline_actions,
    document_actions,
    draft_actions,
    draft_next_statuses,
    fact_actions,
    finding_actions,
)

_RENT = {"type": "money", "value": {"cents": 90_000}}


async def _accepts(
    services: CommandServices, user_id: UUID, name: str, input: dict[str, Any]
) -> bool:
    """Whether `name` runs; any refusal other than an invalid transition fails the test."""
    try:
        await dispatch(
            services,
            name,
            input,
            actor=Actor.user(user_id),
            user_id=user_id,
            idempotency_key=new_id(),
        )
    except TransitionNotAllowedError:
        return False
    return True


async def _check(
    services: CommandServices,
    offered: list[UserAction],
    candidates: dict[UserAction, dict[str, Any]],
    seed: Callable[[], Awaitable[UUID]],
    user_id: UUID,
) -> None:
    for action, input in candidates.items():
        object_id = await seed()
        body = {key: str(object_id) if value is None else value for key, value in input.items()}
        accepted = await _accepts(services, user_id, action.value, body)
        assert accepted == (action in offered), action


@pytest.fixture
async def user_id(services: CommandServices) -> UUID:
    return await register(services)


@pytest.mark.parametrize("status", list(FactStatus))
async def test_fact_actions(services: CommandServices, user_id: UUID, status: FactStatus) -> None:
    async def seed() -> UUID:
        return (await Seeder(services, user_id).fact(status)).id

    candidates: dict[UserAction, dict[str, Any]] = {
        UserAction.CONFIRM_FACT: {"fact_id": None},
        UserAction.CORRECT_FACT: {"fact_id": None, "value": _RENT},
        UserAction.DISMISS_FACT: {"fact_id": None},
    }
    await _check(services, fact_actions(status), candidates, seed, user_id)


@pytest.mark.parametrize("status", list(DeadlineStatus))
async def test_deadline_actions(
    services: CommandServices, user_id: UUID, status: DeadlineStatus
) -> None:
    async def seed() -> UUID:
        return (await Seeder(services, user_id).deadline(status)).id

    candidates: dict[UserAction, dict[str, Any]] = {
        UserAction.TRACK_DEADLINE: {"deadline_id": None},
        UserAction.DISMISS_DEADLINE: {"deadline_id": None},
        UserAction.COMPLETE_DEADLINE: {"deadline_id": None},
    }
    await _check(services, deadline_actions(status), candidates, seed, user_id)


@pytest.mark.parametrize("status", list(FindingStatus))
async def test_finding_actions(
    services: CommandServices, user_id: UUID, status: FindingStatus
) -> None:
    payload = PossibleEntitlementPayload(
        benefit_code=BenefitCode.TOIMEENTULOTUKI, rules_version="rules-v0"
    )

    async def seed() -> UUID:
        return (await Seeder(services, user_id).finding(payload, status)).id

    candidates: dict[UserAction, dict[str, Any]] = {
        UserAction.ACCEPT_FINDING: {"finding_id": None},
        UserAction.DISMISS_FINDING: {"finding_id": None},
    }
    await _check(services, finding_actions(status), candidates, seed, user_id)


@pytest.mark.parametrize("status", list(DocumentStatus))
async def test_document_actions(
    services: CommandServices, user_id: UUID, status: DocumentStatus
) -> None:
    failure = DocumentFailureReason.UNREADABLE if status is DocumentStatus.FAILED else None

    async def seed() -> UUID:
        document = await Seeder(services, user_id).document(status=status, failure_reason=failure)
        return document.id

    candidates: dict[UserAction, dict[str, Any]] = {
        UserAction.RETRY_DOCUMENT: {"document_id": None},
    }
    await _check(services, document_actions(status, failure), candidates, seed, user_id)


async def test_a_document_of_a_type_not_read_is_offered_no_retry(
    services: CommandServices, user_id: UUID
) -> None:
    # Reading it again ends the same way (ADR-0016): the view withholds the retry it would accept.
    assert document_actions(DocumentStatus.FAILED, DocumentFailureReason.UNSUPPORTED_TYPE) == []
    document = await Seeder(services, user_id).document(
        status=DocumentStatus.FAILED, failure_reason=DocumentFailureReason.UNSUPPORTED_TYPE
    )
    assert await _accepts(
        services, user_id, UserAction.RETRY_DOCUMENT.value, {"document_id": str(document.id)}
    )


@pytest.mark.parametrize("status", list(DraftStatus))
async def test_draft_actions_and_next_statuses(
    services: CommandServices, user_id: UUID, status: DraftStatus
) -> None:
    async def seed() -> UUID:
        # A data request: no source decision is needed to render its body.
        draft = await Seeder(services, user_id).draft(
            status, type=DraftType.DATA_REQUEST, fields={}
        )
        return draft.id

    candidates: dict[UserAction, dict[str, Any]] = {
        UserAction.UPDATE_DRAFT_FIELDS: {"draft_id": None, "fields": {"own_words": "TEST"}},
        UserAction.DISCARD_DRAFT: {"draft_id": None},
    }
    await _check(services, draft_actions(status), candidates, seed, user_id)

    offered = draft_next_statuses(status)
    assert (UserAction.ADVANCE_DRAFT_STATUS in draft_actions(status)) == bool(offered)
    assert DraftStatus.DISCARDED not in offered
    # advance_draft_status refuses `discarded` as input (422): discard_draft does that step.
    for target in [t for t in DraftStatus if t is not DraftStatus.DISCARDED]:
        draft_id = await seed()
        input = {"draft_id": str(draft_id), "status": target.value}
        accepted = await _accepts(services, user_id, "advance_draft_status", input)
        assert accepted == (target in offered), target
