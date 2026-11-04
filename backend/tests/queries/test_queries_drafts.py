"""GET /v1/drafts: every draft with its decrypted text, dates and next steps."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.drafts import DraftType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DraftStatus


def _iso(moment: Any) -> str:
    return str(moment.isoformat()).replace("+00:00", "Z")


async def _drafts(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[Seeder, Callable[[], Any]]:
    user_id = await register(services)
    sign_in(user_id)

    async def get() -> Any:
        response = await client.get("/v1/drafts")
        assert response.status_code == 200
        return response.json()["drafts"]

    return Seeder(services, user_id), get


async def test_a_draft_with_its_text_and_dates(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    source = ObjectRef(type=ObjectType.DOCUMENT, id=(await seed.document()).id)
    draft = await seed.draft(
        DraftStatus.AWAITING,
        type=DraftType.DATA_REQUEST,
        fields={"recipient": "TEST fund", "years": ""},
        body="TEST body",
        translation="TEST translation",
        source_object=source,
        reply_due=date(2026, 10, 15),
    )

    (item,) = await get()

    assert item == {
        "id": str(draft.id),
        "type": "data_request",
        "language": "fi",
        "status": "awaiting",
        "fields": {"recipient": "TEST fund", "years": ""},
        "body": "TEST body",
        "translation": "TEST translation",
        "source_object": {"type": "document", "id": str(source.id)},
        # When the user marked it submitted (task 1.8), not a confirmed delivery.
        "submitted_at": {"value": _iso(NOW), "provenance": "user"},
        "reply_due": {"value": "2026-10-15", "provenance": "calculated", "days_remaining": 16},
        "next_statuses": ["answered"],
        "actions": ["advance_draft_status"],
        "created_at": _iso(NOW),
        "updated_at": _iso(NOW),
    }


async def test_a_new_draft_has_no_dates(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    await seed.draft(fields={})

    (item,) = await get()

    assert (item["fields"], item["body"], item["submitted_at"], item["reply_due"]) == (
        {},
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("status", "next_statuses", "actions"),
    [
        (
            DraftStatus.DRAFTING,
            ["ready"],
            ["update_draft_fields", "advance_draft_status", "discard_draft"],
        ),
        (
            DraftStatus.READY,
            ["drafting", "submitted"],
            ["update_draft_fields", "advance_draft_status", "discard_draft"],
        ),
        (DraftStatus.SUBMITTED, ["awaiting"], ["advance_draft_status"]),
        (DraftStatus.AWAITING, ["answered"], ["advance_draft_status"]),
        (DraftStatus.ANSWERED, [], []),
    ],
)
async def test_next_steps_by_status(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    status: DraftStatus,
    next_statuses: list[str],
    actions: list[str],
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    await seed.draft(status)

    (item,) = await get()

    assert (item["next_statuses"], item["actions"]) == (next_statuses, actions)


async def test_a_discarded_draft_leaves_the_views(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    kept = await seed.draft()
    discarded = await seed.draft(DraftStatus.DISCARDED)

    assert [d["id"] for d in await get()] == [str(kept.id)]
    response = await client.get(f"/v1/drafts/{discarded.id}")
    # Like a draft that was never there (task 7.7); the export still holds it.
    assert (response.status_code, response.json()) == (404, {"detail": "not_found"})


async def test_most_recently_changed_first(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    older = await seed.draft()
    newer = await seed.draft(updated_at=NOW + timedelta(hours=1))
    same_time = await seed.draft()

    ids = [d["id"] for d in await get()]

    assert ids == [str(newer.id), str(same_time.id), str(older.id)]


async def test_a_draft_in_detail(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, get = await _drafts(services, sign_in, client)
    draft = await seed.draft(fields={"years": "", "grounds": "TEST grounds"}, body="TEST body")
    (item,) = await get()

    response = await client.get(f"/v1/drafts/{draft.id}")

    assert response.status_code == 200
    detail = response.json()
    # The list item, plus the fields as the spec types them: untyped text until specs exist.
    assert {key: detail[key] for key in item} == item
    assert detail["spec_version"] is None
    assert detail["removed_claims"] == 0
    assert detail["text_status"] == "none"
    assert detail["field_details"] == [
        {
            "name": name,
            "kind": None,
            "text": text,
            "value": None,
            "claims": [],
            "user_edited": False,
        }
        for name, text in [("grounds", "TEST grounds"), ("years", "")]
    ]
