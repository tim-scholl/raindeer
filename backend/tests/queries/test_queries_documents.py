"""GET /v1/documents, /v1/documents/{id}, /v1/decisions/{id} and /v1/scenarios."""

from collections.abc import Callable
from datetime import date, timedelta
from uuid import UUID

import httpx
from query_support import NOW, Seeder, register

from raindeer.commands._framework import CommandServices
from raindeer.domain.fact_keys import ProvenanceKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DeadlineKind, DecisionField, DocumentType, ScenarioType
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    CitationStatus,
    DeadlineStatus,
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    FactStatus,
)
from raindeer.domain.values import DatePeriod, Money
from raindeer.engines.deadlines.appeal import AppealDeadline, appeal_deadline

ISO_NOW = NOW.isoformat().replace("+00:00", "Z")
_REASON = DocumentFailureReason.UNREADABLE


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
        "failure_reason": None,
        "delayed": False,
        "actions": [],
    }
    assert "storage" not in str(body)
    assert newer.sha256 not in str(body) and older.sha256 not in str(body)


async def test_a_failed_document_shows_its_reason_and_can_be_retried(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    await seed.document(
        status=DocumentStatus.FAILED, failure_reason=DocumentFailureReason.NOT_RECOGNIZED
    )

    (item,) = (await client.get("/v1/documents")).json()["documents"]

    assert (item["status"], item["failure_reason"]) == ("failed", "not_recognized")
    assert item["actions"] == ["retry_document"]


async def test_a_document_of_a_type_not_read_has_no_retry(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    unsupported = await seed.document(
        type=DocumentType.RECEIPT,
        status=DocumentStatus.FAILED,
        failure_reason=DocumentFailureReason.UNSUPPORTED_TYPE,
    )
    unavailable = await seed.document(
        status=DocumentStatus.FAILED,
        failure_reason=DocumentFailureReason.MODELS_UNAVAILABLE,
        received_at=NOW - timedelta(days=1),
    )

    items = {d["id"]: d for d in (await client.get("/v1/documents")).json()["documents"]}

    assert items[str(unsupported.id)]["failure_reason"] == "unsupported_type"
    assert items[str(unsupported.id)]["actions"] == []
    assert items[str(unavailable.id)]["actions"] == ["retry_document"]
    detail = (await client.get(f"/v1/documents/{unsupported.id}")).json()
    assert detail["document"]["actions"] == []


async def _command(client: httpx.AsyncClient, name: str, document_id: UUID) -> None:
    response = await client.post(
        f"/v1/commands/{name}",
        json={"document_id": str(document_id)},
        headers={"Idempotency-Key": str(new_id())},
    )
    assert response.status_code == 200, response.text


async def test_the_list_names_the_dismissed_failed_documents_and_leaves_the_items_alone(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    dismissed = await seed.document(status=DocumentStatus.FAILED, failure_reason=_REASON)
    open_failed = await seed.document(status=DocumentStatus.FAILED, failure_reason=_REASON)
    await seed.document()
    before = (await client.get("/v1/documents")).json()
    assert before["attention_dismissed_ids"] == []

    await _command(client, "dismiss_document", dismissed.id)

    after = (await client.get("/v1/documents")).json()
    assert after["attention_dismissed_ids"] == [str(dismissed.id)]
    assert str(open_failed.id) not in after["attention_dismissed_ids"]
    # R1: the items, and the document an agent's `get_document` serves, carry no trace of it.
    assert after["documents"] == before["documents"]
    detail = (await client.get(f"/v1/documents/{dismissed.id}")).json()
    assert "dismissed" not in str(detail)


async def test_a_retried_document_is_no_longer_listed_as_dismissed(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    failed = await seed.document(status=DocumentStatus.FAILED, failure_reason=_REASON)
    await _command(client, "dismiss_document", failed.id)

    await _command(client, "retry_document", failed.id)

    assert (await client.get("/v1/documents")).json()["attention_dismissed_ids"] == []


async def test_a_document_parsing_for_more_than_ten_minutes_is_delayed(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    old = NOW - timedelta(minutes=11)
    stuck = await seed.document(status=DocumentStatus.PARSING, created_at=old, updated_at=old)
    recent = NOW - timedelta(minutes=9)
    busy = await seed.document(status=DocumentStatus.PARSING, created_at=recent, updated_at=recent)
    # Only `parsing` is delayed; an old extracted document is waiting for the user.
    done = await seed.document(created_at=old, updated_at=old)

    items = (await client.get("/v1/documents")).json()["documents"]
    detail = (await client.get(f"/v1/documents/{stuck.id}")).json()

    delayed = {item["id"]: item["delayed"] for item in items}
    assert delayed == {str(stuck.id): True, str(busy.id): False, str(done.id): False}
    assert detail["document"]["delayed"] is True


async def test_a_document_with_its_decisions_and_open_facts(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    other = await seed.document()
    decision = await seed.decision(document.id)
    proposed = await seed.decision(document.id, status=DecisionStatus.PROPOSED)
    # A dismissed decision is gone from the user's view, like a dismissed deadline.
    await seed.decision(document.id, status=DecisionStatus.DISMISSED)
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
    assert [(d["id"], d["status"]) for d in body["decisions"]] == [
        (str(decision.id), "active"),
        (str(proposed.id), "proposed"),
    ]
    assert [f["id"] for f in body["facts"]] == [str(read.id)]
    assert body["facts"][0]["provenance"] == "document"


async def test_a_decision_with_its_deadlines_and_verified_citations(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(document.id)
    # Another letter's decision: the rows of one letter share its deadline (task 4.5).
    other = await seed.decision((await seed.document()).id)
    later = await seed.deadline(
        DeadlineStatus.TRACKED, due_date=date(2026, 11, 1), source_decision_id=decision.id
    )
    # One deadline per decision and kind (ADR-0018).
    first = await seed.deadline(
        DeadlineStatus.PROPOSED, kind=DeadlineKind.APPEAL, source_decision_id=decision.id
    )
    await seed.deadline(
        DeadlineStatus.DISMISSED, kind=DeadlineKind.OTHER, source_decision_id=decision.id
    )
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
        "income_basis_monthly": None,
        "corrected_fields": [],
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


async def test_a_decision_shows_its_letters_deadline_and_its_assumptions(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    first = await seed.decision(document.id, period=DatePeriod(start=date(2026, 8, 1)))
    second = await seed.decision(document.id)
    # One deadline per letter, from its row in force last, as review_document leaves it.
    result = appeal_deadline(second, date(2026, 9, 29))
    assert isinstance(result, AppealDeadline)
    deadline = await seed.deadline(
        DeadlineStatus.PROPOSED,
        due_date=result.due_date,
        rule_id=result.rule_id,
        rule_inputs=result.rule_inputs,
        source_decision_id=second.id,
    )

    for decision in (first, second):
        body = (await client.get(f"/v1/decisions/{decision.id}")).json()
        (entry,) = body["deadlines"]
        assert (entry["id"], entry["source_decision_id"]) == (str(deadline.id), str(second.id))
        # The samples name a reconsideration where the act gives a valitus: an estimate.
        assert entry["assumptions"] == ["letter_period_only"]
        assert entry["due"]["value"] == "2026-10-23"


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

    optional = (
        "sent_date",
        "delivery_method",
        "period",
        "amount",
        "appeal",
        "income_basis_monthly",
    )
    assert [body[k] for k in optional] == [None] * 6
    assert (body["legal_basis"], body["deadlines"], body["citations"]) == ([], [], [])


async def test_values_the_user_corrected_are_told_by_the_user(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(
        document.id,
        income_basis_monthly=Money(cents=50_000),
        corrected_fields=(
            DecisionField.AMOUNT,
            DecisionField.INCOME_BASIS_MONTHLY,
            DecisionField.DECISION_DATE,
        ),
    )

    body = (await client.get(f"/v1/decisions/{decision.id}")).json()

    assert body["income_basis_monthly"] == {
        "value": {"cents": 50_000, "currency": "EUR"},
        "provenance": "user",
    }
    assert body["amount"]["provenance"] == "user"
    assert body["decision_date"]["provenance"] == "user"
    assert body["sent_date"]["provenance"] == "document"
    assert body["corrected_fields"] == ["amount", "income_basis_monthly", "decision_date"]
    # The document's summary of the decision shows the same badge.
    detail = (await client.get(f"/v1/documents/{document.id}")).json()
    assert detail["decisions"][0]["decision_date"]["provenance"] == "user"


async def test_a_proposed_decision_can_be_read_before_its_review(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(document.id, status=DecisionStatus.PROPOSED)

    body = (await client.get(f"/v1/decisions/{decision.id}")).json()

    assert body["status"] == "proposed"


async def test_scenarios_newest_first_with_their_inputs(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    # Results that can't be read (not the engine's shape) leave the headline out (task 6.11).
    seed = await _seeder(services, sign_in)
    older = await seed.scenario(inputs={"note": "TEST-scenario-input"})
    newer = await seed.scenario(type=ScenarioType.JOB_ENDS, inputs={})

    body = (await client.get("/v1/scenarios")).json()

    common = {
        "status": "saved",
        "total_difference": None,
        "rules_version": "rules-v0",
        "computed_at": ISO_NOW,
        "created_at": ISO_NOW,
        "updated_at": ISO_NOW,
    }
    assert body == {
        "scenarios": [
            {"id": str(newer.id), "type": "job_ends", "inputs": {}, **common},
            {
                "id": str(older.id),
                "type": "take_job",
                "inputs": {"note": "TEST-scenario-input"},
                **common,
            },
        ]
    }


PAYSLIP_PAYLOAD = {
    "employer": "TEST Oy",
    "pay_period": {"start": "2026-08-01", "end": "2026-08-31"},
    "payment_date": None,
    "gross": {"cents": 120_000},
    "deductions": [],
    "net": {"cents": 120_000},
}


async def test_a_document_awaiting_review_lists_the_values_to_ask_for(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document(type=DocumentType.PAYSLIP)
    await seed.extraction(
        document.id, DocumentType.PAYSLIP, PAYSLIP_PAYLOAD, (("payment_date", "not_in_text"),)
    )

    body = (await client.get(f"/v1/documents/{document.id}")).json()

    # Names and validity only: what the review must answer, never a value read.
    assert body["missing_values"] == [
        {
            "key": "income.earned_monthly_gross",
            "field": "gross",
            "valid_from": None,
            "valid_to": None,
            "validity_known": False,
            "value_type": "money",
            "periodic": True,
        }
    ]


async def test_a_missing_value_names_its_type_and_whether_it_takes_a_month(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document(type=DocumentType.INVOICE)
    payload = {
        "issuer": "TEST Hammaslääkäri Oy",
        "invoice_date": "2026-09-14",
        "due_date": "2026-09-28",
        "amount_due": {"cents": 18_000},
        "category": None,
    }
    await seed.extraction(
        document.id, DocumentType.INVOICE, payload, (("category", "not_in_text"),)
    )

    body = (await client.get(f"/v1/documents/{document.id}")).json()

    # A one-off code: the review offers its codes and keeps the document's date.
    assert body["missing_values"] == [
        {
            "key": "expenses.large_recent_kind",
            "field": "category",
            "valid_from": "2026-09-14",
            "valid_to": None,
            "validity_known": True,
            "value_type": "code",
            "periodic": False,
        }
    ]


async def test_a_reviewed_document_asks_for_nothing(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document(type=DocumentType.PAYSLIP, status=DocumentStatus.REVIEWED)
    await seed.extraction(
        document.id, DocumentType.PAYSLIP, PAYSLIP_PAYLOAD, (("payment_date", "not_in_text"),)
    )
    without_extraction = await seed.document(status=DocumentStatus.RECEIVED)

    for id in (document.id, without_extraction.id):
        assert (await client.get(f"/v1/documents/{id}")).json()["missing_values"] == []


async def test_a_proposed_decision_shows_the_values_it_lacks_as_empty(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(
        document.id,
        status=DecisionStatus.PROPOSED,
        authority=None,
        benefit=None,
        decision_date=None,
    )

    body = (await client.get(f"/v1/decisions/{decision.id}")).json()
    (summary,) = (await client.get(f"/v1/documents/{document.id}")).json()["decisions"]

    for view in (body, summary):
        assert (view["authority"], view["benefit"], view["decision_date"]) == (None, None, None)


async def test_a_dismissed_decision_is_not_found(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> None:
    seed = await _seeder(services, sign_in)
    document = await seed.document()
    decision = await seed.decision(document.id, status=DecisionStatus.DISMISSED)

    assert (await client.get(f"/v1/decisions/{decision.id}")).status_code == 404
