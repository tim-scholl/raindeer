"""GET /v1/drafts: every draft with its decrypted text, dates and next steps."""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from query_support import NOW, Seeder, register

from corpus_support import seed_section_version
from raindeer.commands._draft_text import DRAFT_JOB
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.domain.claims import Claim, ClaimKind, SectionCitation, ShownClaim, TextRun
from raindeer.domain.drafts import DraftedField, DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType
from raindeer.domain.models import AppealInstructions
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import DraftStatus
from raindeer.llm.aliases import Alias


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
    draft = await seed.draft(
        type=DraftType.DECISION_GROUNDS_REQUEST,
        fields={"years": "", "grounds": "TEST grounds"},
        body="TEST body",
    )
    (item,) = await get()

    response = await client.get(f"/v1/drafts/{draft.id}")

    assert response.status_code == 200
    detail = response.json()
    # The list item, plus the fields: untyped text for a type without a spec.
    assert {key: detail[key] for key in item} == item
    assert detail["spec_version"] is None
    assert detail["removed_claims"] == 0
    assert detail["text_status"] == "none"
    assert detail["pdf_missing_characters"] == []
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


@pytest.mark.parametrize(
    ("body", "missing"),
    [
        ("TEST\n\nTEST ŋŧđ ąęł 漢字 漢\n", ["漢", "字"]),
        ("TEST\n\nTEST ŋŧđšžč ąęłńśźż\n", []),
        (None, []),
    ],
    ids=["cjk", "sami-and-polish", "no-body"],
)
async def test_a_draft_names_the_characters_its_pdf_cant_show(
    services: CommandServices,
    sign_in: Callable[[UUID], None],
    client: httpx.AsyncClient,
    body: str | None,
    missing: list[str],
) -> None:
    # The draft page points to the DOCX for these (task 9.7).
    seed, _ = await _drafts(services, sign_in, client)
    draft = await seed.draft(type=DraftType.DECISION_GROUNDS_REQUEST, fields={}, body=body)

    detail = (await client.get(f"/v1/drafts/{draft.id}")).json()

    assert detail["pdf_missing_characters"] == missing


# --- typed by the spec (task 7.14) -------------------------------------------------------------


async def _command(
    services: CommandServices, user_id: UUID, name: str, input: dict[str, Any], actor: Actor
) -> Any:
    return await dispatch(
        services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )


async def test_a_data_requests_fields_as_its_spec_types_them(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, _ = await _drafts(services, sign_in, client)
    draft = await seed.draft(
        type=DraftType.DATA_REQUEST, fields={"recipient": "kela", "stray": "TEST"}
    )

    detail = (await client.get(f"/v1/drafts/{draft.id}")).json()

    assert detail["spec_version"] == 1
    assert detail["text_status"] == "none"
    # The spec's fields in its order; an empty field has no text, a stray one is left out.
    assert [(f["name"], f["kind"], f["text"]) for f in detail["field_details"]] == [
        ("recipient", "choice", "kela"),
        ("reply_format", "choice", None),
        ("own_words", "user_text", None),
    ]


async def test_an_appeals_slot_and_drafted_claims(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed, _ = await _drafts(services, sign_in, client)
    user_id = seed.user_id
    user = Actor.user(user_id)
    document = await seed.document()
    appeal = AppealInstructions(type=AppealType.APPEAL, recipient="TEST board", period_days=30)
    decision = await seed.decision(document.id, appeal=appeal)
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, "938/2014", "34")
    source = {"type": "decision", "id": str(decision.id)}
    created = await _command(
        services, user_id, "create_draft", {"type": "appeal", "source_object": source}, user
    )
    draft_id = str(created.objects[0].id)
    await _command(services, user_id, "generate_draft_text", {"draft_id": draft_id}, user)
    legal = ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(TextRun(text="Päätökseen saa hakea muutosta."),),
            citations=(SectionCitation(section_version_id=section.id),),
        )
    )
    fields = {
        name: DraftedField(claims=(legal,), removed_claims=1).model_dump(mode="json")
        for name in ("demand", "grounds")
    }
    await _command(
        services,
        user_id,
        "record_draft_text",
        {"draft_id": draft_id, "fields": fields, "verifier_alias": Alias.VERIFY.value},
        Actor.system(DRAFT_JOB),
    )

    detail = (await client.get(f"/v1/drafts/{draft_id}")).json()

    assert detail["text_status"] == "ready"
    assert detail["removed_claims"] == 2
    by_name = {f["name"]: f for f in detail["field_details"]}
    assert by_name["decision_date"]["text"] is None
    assert by_name["decision_date"]["value"] == {
        "type": "slot",
        "slot": "decision.decision_date",
        "ref": str(decision.id),
        "value": {"type": "date", "value": "2026-09-16"},
        "unit": None,
        "provenance": "document",
    }
    demand = by_name["demand"]
    assert demand["text"] == "Päätökseen saa hakea muutosta (938/2014, 34 §)."
    assert demand["user_edited"] is False
    (claim,) = demand["claims"]
    (citation,) = claim["citations"]
    assert (citation["type"], citation["statute_id"], citation["label"]) == (
        "section_version",
        "938/2014",
        "34 §",
    )
    # Cited as of the start of the decision's period (ADR-0024).
    assert citation["as_of"] == "2026-10-01"

    edit = {"draft_id": draft_id, "fields": {"demand": "TEST oma vaatimus."}}
    await _command(services, user_id, "update_draft_fields", edit, user)

    edited = (await client.get(f"/v1/drafts/{draft_id}")).json()
    by_name = {f["name"]: f for f in edited["field_details"]}
    assert (by_name["demand"]["claims"], by_name["demand"]["user_edited"]) == ([], True)
    assert by_name["grounds"]["user_edited"] is False and by_name["grounds"]["claims"]
    assert edited["removed_claims"] == 1
