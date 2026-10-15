"""The intake commands (ADR-0015, ADR-0016): the job's `start_document_intake`, `fail_document` and
`record_extraction` (system only), the user's `retry_document`, and the job that
`register_document` and `retry_document` queue after commit.

The job itself is tested in test_commands_intake_job.py. Payloads are TEST values.
"""

import copy
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from command_support import (
    KELA_PAYLOAD,
    NOW,
    REGISTER_PAYLOAD,
    SENTINEL,
    FixedClock,
    read_decisions,
    read_documents,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_document,
    seed_review,
    set_document_status,
    user_key,
)

from raindeer.commands._framework import (
    Actor,
    ActorNotPermittedError,
    CommandResult,
    CommandServices,
    DeferredJob,
    InMemoryJobQueue,
    InvalidInputError,
    ObjectNotFoundError,
    TransitionNotAllowedError,
    dispatch,
)
from raindeer.commands._intake import INTAKE_JOB, INTAKE_TASK, intake_lock
from raindeer.db.repositories import ExtractionRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.findings import DocumentReviewPayload, FindingKind, Severity
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import Document, Extraction, FieldIssue
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.domain.statuses import (
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    FactStatus,
    FindingStatus,
)
from raindeer.security.crypto import FieldCipher

SYSTEM = Actor.system(INTAKE_JOB)
KELA = DocumentType.KELA_DECISION
REGISTER = DocumentType.INCOMES_REGISTER_EXTRACT


async def _run(
    services: CommandServices,
    user_id: UUID,
    name: str,
    input: dict[str, Any],
    actor: Actor = SYSTEM,
) -> CommandResult:
    return await dispatch(
        services, name, input, actor=actor, user_id=user_id, idempotency_key=new_id()
    )


async def _record(
    services: CommandServices,
    user_id: UUID,
    document: Document,
    document_type: DocumentType = KELA,
    payload: dict[str, Any] | None = None,
    issues: list[tuple[str, str]] | None = None,
) -> CommandResult:
    input = {
        "document_id": str(document.id),
        "document_type": document_type.value,
        "payload": KELA_PAYLOAD if payload is None else payload,
        "issues": [{"field": f, "reason": r} for f, r in issues or []],
        "model_alias": "raindeer-extract",
        "prompt_version": f"extract_{document_type.value}/v1",
        "parse_path": ParsePath.TEXT_LAYER.value,
    }
    return await _run(services, user_id, "record_extraction", input)


async def _document(services: CommandServices, user_id: UUID, document_id: UUID) -> Document:
    (document,) = [d for d in await read_documents(services, user_id) if d.id == document_id]
    return document


async def _extraction(services: CommandServices, user_id: UUID, document_id: UUID) -> Extraction:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        extraction = await ExtractionRepository(session, cipher).latest_for_document(document_id)
    assert extraction is not None
    return extraction


def _jobs(services: CommandServices) -> list[DeferredJob]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return services.jobs.jobs


def _intake_job(document_id: UUID, user_id: UUID) -> DeferredJob:
    args = {"document_id": str(document_id), "user_id": str(user_id)}
    return DeferredJob(INTAKE_TASK, args, intake_lock(document_id))


@pytest.fixture
async def user_id(services: CommandServices) -> UUID:
    return await register(services)


# --- Queueing the job -----------------------------------------------------------------------


async def test_a_new_document_queues_its_intake_job(
    services: CommandServices, user_id: UUID
) -> None:
    input = {"document_id": str(new_id()), "sha256": "ab" * 32, "mime": "application/pdf"}
    result = await _run(
        services, user_id, "register_document", input | {"pages": 1}, Actor.user(user_id)
    )
    (ref,) = result.objects

    assert _jobs(services) == [_intake_job(ref.id, user_id)]


async def test_the_same_file_again_queues_nothing(services: CommandServices, user_id: UUID) -> None:
    input = {"sha256": "cd" * 32, "mime": "application/pdf", "pages": 1}
    for _ in range(2):
        await _run(
            services,
            user_id,
            "register_document",
            input | {"document_id": str(new_id())},
            Actor.user(user_id),
        )

    assert len(_jobs(services)) == 1


# --- start_document_intake ------------------------------------------------------------------


async def test_start_moves_a_received_document_to_parsing(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id)
    assert isinstance(services.clock, FixedClock)
    services.clock.value = NOW + timedelta(minutes=1)

    result = await _run(
        services, user_id, "start_document_intake", {"document_id": str(document.id)}
    )

    assert [(r.id, r.status) for r in result.objects] == [(document.id, "parsing")]
    started = await _document(services, user_id, document.id)
    assert (started.status, started.updated_at) == (DocumentStatus.PARSING, services.clock.value)
    event = (await read_events(services, user_id))[-1]
    assert (event.command, event.actor_kind, event.actor_id) == (
        "start_document_intake",
        ActorKind.SYSTEM,
        INTAKE_JOB,
    )


async def test_start_leaves_a_parsing_document_as_it_is(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    result = await _run(
        services, user_id, "start_document_intake", {"document_id": str(document.id)}
    )

    assert [r.status for r in result.objects] == ["parsing"]
    assert await _document(services, user_id, document.id) == document


@pytest.mark.parametrize(
    "status", [DocumentStatus.EXTRACTED, DocumentStatus.REVIEWED, DocumentStatus.FAILED]
)
async def test_start_refuses_any_other_status_and_writes_nothing(
    services: CommandServices, user_id: UUID, status: DocumentStatus
) -> None:
    document = await seed_document(services, user_id, status)
    events = await read_events(services, user_id)

    with pytest.raises(TransitionNotAllowedError):
        await _run(services, user_id, "start_document_intake", {"document_id": str(document.id)})
    assert await read_events(services, user_id) == events


async def test_another_users_document_is_not_found(
    services: CommandServices, user_id: UUID
) -> None:
    other = await register(services)
    document = await seed_document(services, other)

    for name, input in [
        ("start_document_intake", {}),
        ("fail_document", {"reason": "unreadable"}),
    ]:
        with pytest.raises(ObjectNotFoundError):
            await _run(services, user_id, name, {"document_id": str(document.id), **input})


@pytest.mark.parametrize("name", ["start_document_intake", "fail_document", "record_extraction"])
@pytest.mark.parametrize("kind", [ActorKind.USER, ActorKind.AGENT])
async def test_only_the_system_runs_the_jobs_commands(
    services: CommandServices, user_id: UUID, name: str, kind: ActorKind
) -> None:
    actor = Actor.user(user_id) if kind is ActorKind.USER else Actor.agent("test_agent")

    with pytest.raises(ActorNotPermittedError):
        await _run(services, user_id, name, _minimal_input(name), actor)


def _minimal_input(name: str) -> dict[str, Any]:
    if name == "start_document_intake":
        return {"document_id": str(new_id())}
    if name == "fail_document":
        return {"document_id": str(new_id()), "reason": "unreadable"}
    return {
        "document_id": str(new_id()),
        "document_type": KELA.value,
        "payload": KELA_PAYLOAD,
        "model_alias": "raindeer-extract",
        "prompt_version": "extract_kela_decision/v1",
        "parse_path": "text_layer",
    }


# --- fail_document --------------------------------------------------------------------------


async def test_fail_records_the_reason_and_the_classified_type(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)
    input = {
        "document_id": str(document.id),
        "reason": "unsupported_type",
        "document_type": "employment_services_letter",
    }

    result = await _run(services, user_id, "fail_document", input)

    assert [r.status for r in result.objects] == ["failed"]
    failed = await _document(services, user_id, document.id)
    assert (failed.status, failed.failure_reason, failed.type) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.UNSUPPORTED_TYPE,
        DocumentType.EMPLOYMENT_SERVICES_LETTER,
    )


async def test_fail_without_a_type_keeps_the_document_unclassified(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    await _run(
        services,
        user_id,
        "fail_document",
        {"document_id": str(document.id), "reason": "unreadable"},
    )

    failed = await _document(services, user_id, document.id)
    assert (failed.failure_reason, failed.type) == (
        DocumentFailureReason.UNREADABLE,
        DocumentType.UNCLASSIFIED,
    )


@pytest.mark.parametrize(
    "status",
    [
        DocumentStatus.RECEIVED,
        # The lifecycle allows extracted → failed; a job that lost a race must not use it.
        DocumentStatus.EXTRACTED,
        DocumentStatus.REVIEWED,
        DocumentStatus.FAILED,
    ],
)
async def test_fail_needs_a_parsing_document(
    services: CommandServices, user_id: UUID, status: DocumentStatus
) -> None:
    document = await seed_document(services, user_id, status)

    with pytest.raises(TransitionNotAllowedError):
        await _run(
            services,
            user_id,
            "fail_document",
            {"document_id": str(document.id), "reason": "extraction_failed"},
        )
    assert await _document(services, user_id, document.id) == document


# --- retry_document -------------------------------------------------------------------------


async def test_retry_brings_a_failed_document_back_and_queues_the_job(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(
        services, user_id, DocumentStatus.FAILED, type=DocumentType.RECEIPT
    )

    result = await _run(
        services, user_id, "retry_document", {"document_id": str(document.id)}, Actor.user(user_id)
    )

    assert [r.status for r in result.objects] == ["received"]
    retried = await _document(services, user_id, document.id)
    assert (retried.status, retried.failure_reason, retried.type) == (
        DocumentStatus.RECEIVED,
        None,
        DocumentType.UNCLASSIFIED,
    )
    assert _jobs(services) == [_intake_job(document.id, user_id)]


async def test_retry_refuses_a_document_that_has_not_failed(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    with pytest.raises(TransitionNotAllowedError):
        await _run(
            services,
            user_id,
            "retry_document",
            {"document_id": str(document.id)},
            Actor.user(user_id),
        )
    assert _jobs(services) == []


# --- record_extraction ----------------------------------------------------------------------


async def test_a_kela_decision_gives_one_proposed_decision_per_period_row(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    await _record(services, user_id, document)

    recorded = await _document(services, user_id, document.id)
    assert (recorded.status, recorded.type) == (DocumentStatus.EXTRACTED, KELA)
    extraction = await _extraction(services, user_id, document.id)
    assert (extraction.schema_type, extraction.schema_version, extraction.prompt_version) == (
        "kela_decision",
        "1",
        "extract_kela_decision/v1",
    )
    assert (extraction.model_alias, extraction.parse_path) == (
        "raindeer-extract",
        ParsePath.TEXT_LAYER,
    )
    decisions = await read_decisions(services, user_id)
    assert [d.status for d in decisions] == [DecisionStatus.PROPOSED] * 2
    assert {d.amount.cents for d in decisions if d.amount} == {41_230, 28_815}
    assert {d.document_id for d in decisions} == {document.id}
    # A Kela decision feeds no facts (3.2 specs).
    assert await read_facts(services, user_id) == []
    (finding,) = await read_findings(services, user_id)
    about = ObjectRef(type=ObjectType.DOCUMENT, id=document.id)
    assert (finding.kind, finding.severity, finding.status) == (
        FindingKind.DOCUMENT_REVIEW,
        Severity.ATTENTION,
        FindingStatus.NEW,
    )
    assert finding.related_objects == (about,)
    assert finding.payload == DocumentReviewPayload(
        document=about, document_type=KELA, values_to_check=2, values_missing=0
    )


async def test_an_incomes_register_extract_proposes_its_facts(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    await _record(
        services,
        user_id,
        document,
        REGISTER,
        REGISTER_PAYLOAD,
        [("entries[2].gross", "not_in_text")],
    )

    facts = await read_facts(services, user_id)
    # July wages, August benefit, September benefit; August wages failed and are missing.
    assert len(facts) == 3
    assert {(f.status, f.source_id) for f in facts} == {(FactStatus.PROPOSED, document.id)}
    assert {f.source_type.value for f in facts} == {"document"}
    extraction = await _extraction(services, user_id, document.id)
    assert extraction.validation_errors == (
        FieldIssue(field="entries[2].gross", reason="not_in_text"),
    )
    (finding,) = await read_findings(services, user_id)
    assert isinstance(finding.payload, DocumentReviewPayload)
    assert (finding.payload.values_to_check, finding.payload.values_missing) == (3, 1)


async def test_fields_that_need_review_leave_the_decision_fields_empty(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)
    payload = copy.deepcopy(KELA_PAYLOAD)
    payload |= {"decision_date": None, "benefit": None}
    payload["appeal"]["recipient"] = None
    payload["periods"][0]["period"] = {"start": None, "end": "2026-09-30"}
    issues = [
        ("decision_date", "not_in_text"),
        ("benefit", "missing"),
        ("appeal.recipient", "missing"),
        ("periods[0].period", "missing"),
    ]

    await _record(services, user_id, document, KELA, payload, issues)

    first, second = sorted(await read_decisions(services, user_id), key=lambda d: d.id)
    for decision in (first, second):
        assert (decision.decision_date, decision.benefit, decision.appeal) == (None, None, None)
        assert decision.status is DecisionStatus.PROPOSED
    assert first.period is None
    assert second.period is not None
    assert await read_facts(services, user_id) == []


async def test_a_payload_that_does_not_fit_its_model_is_refused_without_its_values(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)
    payload = KELA_PAYLOAD | {"decision_date": SENTINEL}

    with pytest.raises(InvalidInputError) as raised:
        await _record(services, user_id, document, KELA, payload)

    assert raised.value.errors == [
        {"loc": ["payload", "decision_date"], "type": "date_from_datetime_parsing"}
    ]
    assert SENTINEL not in repr(raised.value) + str(raised.value.errors)
    assert (await _document(services, user_id, document.id)).status is DocumentStatus.PARSING


async def test_a_type_that_is_not_extracted_is_refused(
    services: CommandServices, user_id: UUID
) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)

    with pytest.raises(InvalidInputError) as raised:
        await _record(services, user_id, document, DocumentType.RECEIPT, {})

    assert raised.value.errors == [{"loc": ["document_type"], "type": "not_extracted"}]


@pytest.mark.parametrize(
    "status",
    [
        DocumentStatus.RECEIVED,
        DocumentStatus.EXTRACTED,
        DocumentStatus.REVIEWED,
        DocumentStatus.FAILED,
    ],
)
async def test_record_needs_a_parsing_document(
    services: CommandServices, user_id: UUID, status: DocumentStatus
) -> None:
    document = await seed_document(services, user_id, status)

    with pytest.raises(TransitionNotAllowedError):
        await _record(services, user_id, document)
    assert await read_decisions(services, user_id) == []
    assert await read_findings(services, user_id) == []


async def test_an_earlier_extractions_proposals_are_dismissed(
    services: CommandServices, user_id: UUID
) -> None:
    earlier = await seed_review(services, user_id, REGISTER)
    await set_document_status(services, user_id, earlier.document, DocumentStatus.PARSING)

    await _record(
        services,
        user_id,
        earlier.document,
        REGISTER,
        REGISTER_PAYLOAD,
        [("entries[2].gross", "not_in_text")],
    )

    facts = {f.id: f for f in await read_facts(services, user_id)}
    assert {facts[f.id].status for f in earlier.facts} == {FactStatus.DISMISSED}
    assert len([f for f in facts.values() if f.status is FactStatus.PROPOSED]) == 3
    findings = {f.id: f for f in await read_findings(services, user_id)}
    assert findings[earlier.finding.id].status is FindingStatus.DISMISSED
    assert [f.status for f in findings.values() if f.id != earlier.finding.id] == [
        FindingStatus.NEW
    ]


async def test_an_earlier_extractions_decisions_are_dismissed(
    services: CommandServices, user_id: UUID
) -> None:
    earlier = await seed_review(services, user_id, KELA)
    await set_document_status(services, user_id, earlier.document, DocumentStatus.PARSING)

    await _record(services, user_id, earlier.document)

    decisions = {d.id: d for d in await read_decisions(services, user_id)}
    assert {decisions[d.id].status for d in earlier.decisions} == {DecisionStatus.DISMISSED}
    assert len([d for d in decisions.values() if d.status is DecisionStatus.PROPOSED]) == 2


async def test_what_was_recorded_can_be_reviewed(services: CommandServices, user_id: UUID) -> None:
    document = await seed_document(services, user_id, DocumentStatus.PARSING)
    await _record(services, user_id, document)
    decisions = await read_decisions(services, user_id)
    review = {
        "document_id": str(document.id),
        "decisions": [{"decision_id": str(d.id), "action": "confirm"} for d in decisions],
    }

    await _run(services, user_id, "review_document", review, Actor.user(user_id))

    assert {d.status for d in await read_decisions(services, user_id)} == {DecisionStatus.ACTIVE}
    assert (await _document(services, user_id, document.id)).status is DocumentStatus.REVIEWED
