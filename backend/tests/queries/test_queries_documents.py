"""GET /v1/documents, /v1/documents/{id}, /v1/decisions/{id} and /v1/scenarios."""

from collections.abc import Callable
from datetime import date, timedelta
from uuid import UUID

import httpx
from query_support import NOW, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.kinds import DocumentType, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import CitationStatus, DeadlineStatus, FactStatus

ISO_NOW = NOW.isoformat().replace("+00:00", "Z")


async def _seeder(services: CommandServices, sign_in: Callable[[UUID], None]) -> Seeder:
    user_id = await register(services)
    sign_in(user_id)
    return Seeder(services, user_id)


async def test_documents_newest_first_without_storage_details(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    older = await seed.document(received_at=NOW - timedelta(days=3))
    newer = await seed.document(type=DocumentType.PAYSLIP, pages=None)

    body = (await client.get("/v1/documents")).json()

    assert [d["id"] for d in body["documents"]] == [str(newer.id), str(older.id)]
    assert body["documents"][0] == {
        "id": str(newer.id),
        "type": "payslip",
        "status": "extracted",
        "mime": "application/pdf",
        "pages": None,
        "received_via": "upload",
        "received_at": ISO_NOW,
        "created_at": ISO_NOW,
    }
    assert "storage" not in str(body) and "ab" * 32 not in str(body)


async def test_a_document_with_its_decisions_and_open_facts(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    other = await seed.document()
    decision = await seed.decision(document.id)
    await seed.decision(other.id)
    read = await seed.fact(
        FactStatus.PROPOSED, source_type=ProvenanceKind.DOCUMENT, source_id=document.id
    )
    await seed.fact(
        FactStatus.SUPERSEDED, source_type=ProvenanceKind.DOCUMENT, source_id=document.id
    )
    await seed.fact(FactStatus.CONFIRMED, source_type=ProvenanceKind.DOCUMENT, source_id=other.id)
    # The source id alone isn't enough: the fact must also say it came from a document.
    await seed.fact(FactStatus.CONFIRMED, source_type=ProvenanceKind.USER, source_id=document.id)

    response = await client.get(f"/v1/documents/{document.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["document"]["id"] == str(document.id)
    assert [d["id"] for d in body["decisions"]] == [str(decision.id)]
    assert [f["id"] for f in body["facts"]] == [str(read.id)]
    assert body["facts"][0]["provenance"] == "document"


async def test_a_decision_with_its_deadlines_and_verified_citations(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(document.id)
    other = await seed.decision(document.id)
    later = await seed.deadline(
        DeadlineStatus.TRACKED, due_date=date(2026, 11, 1), source_decision_id=decision.id
    )
    first = await seed.deadline(DeadlineStatus.PROPOSED, source_decision_id=decision.id)
    await seed.deadline(DeadlineStatus.DISMISSED, source_decision_id=decision.id)
    await seed.deadline(source_decision_id=other.id)
    ref = ObjectRef(type=ObjectType.DECISION, id=decision.id)
    verified = await seed.citation(ref, claim="TEST verified claim")
    await seed.citation(ref, claim="TEST unverified claim", status=CitationStatus.UNVERIFIED)
    await seed.citation(ref, claim="TEST rejected claim", status=CitationStatus.REJECTED)
    await seed.citation(ObjectRef(type=ObjectType.DECISION, id=other.id), claim="TEST other")

    response = await client.get(f"/v1/decisions/{decision.id}")

    assert response.status_code == 200
    body = response.json()
    assert {k: v for k, v in body.items() if k not in {"deadlines", "citations"}} == {
        "id": str(decision.id),
        "document_id": str(document.id),
        "authority": "kela",
        "benefit": "housing_allowance",
        "decision_date": {"value": "2026-09-16", "provenance": "document"},
        "sent_date": {"value": "2026-09-16", "provenance": "document"},
        "delivery_method": "post",
        "period": {"value": {"start": "2026-10-01", "end": None}, "provenance": "document"},
        "amount": {"value": {"cents": 41_200, "currency": "EUR"}, "provenance": "document"},
        "legal_basis": ["TEST basis"],
        "appeal": {"type": "reconsideration", "recipient": "Kela", "period_days": 30},
        "status": "active",
    }
    assert [d["id"] for d in body["deadlines"]] == [str(first.id), str(later.id)]
    # Only claims that passed the verifier are shown (AGENTS.md rule 7).
    assert body["citations"] == [
        {
            "id": str(verified.id),
            "section_version_id": str(verified.section_version_id),
            "claim": "TEST verified claim",
        }
    ]


async def test_a_decision_without_optional_values(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(
        document.id,
        sent_date=None,
        delivery_method=None,
        period=None,
        amount=None,
        legal_basis=(),
        appeal=None,
    )

    body = (await client.get(f"/v1/decisions/{decision.id}")).json()

    assert [body[k] for k in ("sent_date", "delivery_method", "period", "amount", "appeal")] == [
        None
    ] * 5
    assert (body["legal_basis"], body["deadlines"], body["citations"]) == ([], [], [])


async def test_scenarios_newest_first_without_inputs_or_results(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    older = await seed.scenario(inputs={"note": "TEST-scenario-input"})
    newer = await seed.scenario(type=ScenarioType.JOB_ENDS)

    body = (await client.get("/v1/scenarios")).json()

    assert body == {
        "scenarios": [
            {
                "id": str(newer.id),
                "type": "job_ends",
                "status": "saved",
                "rules_version": "rules-v0",
                "created_at": ISO_NOW,
            },
            {
                "id": str(older.id),
                "type": "take_job",
                "status": "saved",
                "rules_version": "rules-v0",
                "created_at": ISO_NOW,
            },
        ]
    }
