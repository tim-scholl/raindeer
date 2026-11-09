"""GET /v1/decisions/{id}/explanation (ADR-0024, task 7.12): the decision's newest explanation in
the UI's locale under the current prompt version, with its claims' values as judged and each
cited section version as the corpus labels it."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import httpx
from query_support import Seeder, register

from corpus_support import seed_section_version
from raindeer.commands._explanations import EXPLAIN_JOB
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.domain.claims import (
    Claim,
    ClaimKind,
    ObjectCitation,
    ResolvedSlot,
    SectionCitation,
    ShownClaim,
    TextRun,
    ValueSlot,
)
from raindeer.domain.explanations import ExplainedMode, ExplanationContent
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.models import Decision
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.values import Money, MoneyValue
from raindeer.llm.aliases import Alias

Get = Callable[..., Any]


async def _setup(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> tuple[UUID, Decision, Get]:
    user_id = await register(services)
    sign_in(user_id)
    seed = Seeder(services, user_id)
    decision = await seed.decision((await seed.document()).id)

    async def get(locale: str = "fi", status: int = 200) -> Any:
        response = await client.get(
            f"/v1/decisions/{decision.id}/explanation", params={"locale": locale}
        )
        assert response.status_code == status
        return response.json()

    return user_id, decision, get


async def _command(
    services: CommandServices, user_id: UUID, name: str, input: dict[str, Any], actor: Actor
) -> UUID:
    result = await dispatch(
        services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )
    return result.objects[0].id


async def _request(services: CommandServices, user_id: UUID, decision: Decision) -> UUID:
    input = {"decision_id": str(decision.id), "locale": "fi"}
    return await _command(services, user_id, "request_explanation", input, Actor.user(user_id))


async def _record(
    services: CommandServices, user_id: UUID, explanation_id: UUID, outcome: dict[str, Any]
) -> None:
    input = {"explanation_id": str(explanation_id), **outcome}
    await _command(services, user_id, "record_explanation", input, Actor.system(EXPLAIN_JOB))


def _content(decision: Decision, section_version_id: UUID) -> ExplanationContent:
    headline = ShownClaim(
        claim=Claim(
            kind=ClaimKind.CASE,
            parts=(
                TextRun(text="TEST Kela granted "),
                ValueSlot(slot="decision.amount", ref=decision.id),
                TextRun(text="."),
            ),
            citations=(ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=decision.id)),),
        ),
        slots=(
            ResolvedSlot(
                slot="decision.amount",
                ref=decision.id,
                value=MoneyValue(value=Money(cents=41_200)),
                provenance=ProvenanceKind.DOCUMENT,
            ),
        ),
    )
    legal = ShownClaim(
        claim=Claim(
            kind=ClaimKind.LEGAL,
            parts=(TextRun(text="TEST the act counts the income."),),
            citations=(SectionCitation(section_version_id=section_version_id),),
        )
    )
    return ExplanationContent(
        headline=headline,
        plain_language=ExplainedMode(claims=(legal,), removed_claims=1),
        easy_language=ExplainedMode(),
        legal_detail=ExplainedMode(claims=(legal,)),
        unresolved_legal_basis=("TEST Laki yleistuesta 2 luku 5 §",),
    )


async def test_nothing_requested_is_none(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    _, decision, get = await _setup(services, sign_in, client)

    assert await get() == {
        "decision_id": str(decision.id),
        "locale": "fi",
        "status": "none",
        "explanation_id": None,
        "as_of": None,
        "modes": None,
        "unresolved_legal_basis": [],
        "updated_at": None,
    }


async def test_a_requested_explanation_is_preparing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id, decision, get = await _setup(services, sign_in, client)
    explanation_id = await _request(services, user_id, decision)

    found = await get()

    assert found["status"] == "preparing"
    assert found["explanation_id"] == str(explanation_id)
    # The seeded decision's period starts on 1.10.2026.
    assert found["as_of"] == "2026-10-01"
    assert found["modes"] is None
    # Another locale has none of its own yet.
    assert (await get("sv"))["status"] == "none"


async def test_a_ready_explanation_shows_its_claims_and_citations(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id, decision, get = await _setup(services, sign_in, client)
    async with services.session_factory() as session, session.begin():
        section = await seed_section_version(session, key="17", valid_from=date(2025, 1, 1))
    explanation_id = await _request(services, user_id, decision)
    content = _content(decision, section.id)
    outcome = {"content": content.model_dump(mode="json"), "verifier_alias": Alias.VERIFY.value}
    await _record(services, user_id, explanation_id, outcome)

    found = await get()

    assert found["status"] == "ready"
    modes = found["modes"]
    assert modes["headline"] == {
        "kind": "case",
        "parts": [
            {"type": "text", "text": "TEST Kela granted "},
            {
                "type": "slot",
                "slot": "decision.amount",
                "ref": str(decision.id),
                "value": {"type": "money", "value": {"cents": 41200, "currency": "EUR"}},
                "unit": None,
                "provenance": "document",
            },
            {"type": "text", "text": "."},
        ],
        "citations": [{"type": "object", "object": {"type": "decision", "id": str(decision.id)}}],
    }
    assert modes["plain_language"]["removed_claims"] == 1
    assert modes["easy_language"] == {"claims": [], "removed_claims": 0}
    (legal,) = modes["legal_detail"]["claims"]
    (citation,) = legal["citations"]
    citation_id = citation.pop("citation_id")
    assert UUID(citation_id)
    assert citation == {
        "type": "section_version",
        "section_version_id": str(section.id),
        "statute_id": "938/2014",
        "section_key": "17",
        "label": "17 §",
        "heading": "TEST otsikko",
        "language": "fin",
        "as_of": "2026-10-01",
    }
    # The same claim in two modes is two stored citations.
    (plain,) = modes["plain_language"]["claims"]
    assert plain["citations"][0]["citation_id"] != citation_id
    assert found["unresolved_legal_basis"] == ["TEST Laki yleistuesta 2 luku 5 §"]


async def test_a_failed_explanation_until_it_is_requested_again(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    user_id, decision, get = await _setup(services, sign_in, client)
    failed = await _request(services, user_id, decision)
    await _record(services, user_id, failed, {"failure_reason": "headline_removed"})

    assert (await get())["status"] == "failed"
    assert (await get())["explanation_id"] == str(failed)

    again = await _request(services, user_id, decision)

    assert (await get())["status"] == "preparing"
    assert (await get())["explanation_id"] == str(again)


async def test_another_users_decision_is_404(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    _, decision, _ = await _setup(services, sign_in, client)
    sign_in(await register(services))

    response = await client.get(f"/v1/decisions/{decision.id}/explanation", params={"locale": "fi"})

    assert response.status_code == 404
