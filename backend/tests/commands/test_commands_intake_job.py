"""The intake job (`raindeer.worker.intake`) on golden documents, from the recorded cassettes, and
its sweeper (ADR-0015, ADR-0016).

The job is called directly (`run_intake`); the Procrastinate wiring is in tests/test_worker.py.
Each golden file is stored encrypted and registered through `register_document`, as an upload
leaves it, on the golden receipt date: validation's date rules depend on it.
"""

import dataclasses
import io
import json
import logging
import secrets
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from command_support import (
    FixedClock,
    read_decisions,
    read_documents,
    read_events,
    read_facts,
    read_findings,
    register,
    seed_document,
    user_key,
)

from raindeer.commands._framework import Actor, CommandServices, InMemoryJobQueue, dispatch
from raindeer.commands._intake import INTAKE_JOB, INTAKE_TASK, intake_lock
from raindeer.config import IntakeOcr, Settings
from raindeer.db.repositories import ExtractionRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.findings import DocumentReviewPayload, FindingKind
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import Document, Extraction
from raindeer.domain.statuses import (
    DecisionStatus,
    DocumentFailureReason,
    DocumentStatus,
    FactStatus,
)
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR
from raindeer.evals.text_path import CASSETTES_DIR
from raindeer.intake.catalog import document_specs
from raindeer.intake.decisions import proposed_decisions
from raindeer.intake.extract import TextExtraction
from raindeer.intake.facts import plan_facts
from raindeer.intake.ocr import ocr_provider
from raindeer.intake.pipeline import IntakeModels
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import CassetteMissError, ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.log import configure_logging
from raindeer.security.crypto import FieldCipher, FileCipher
from raindeer.worker.intake import (
    PARSING_GRACE,
    RECEIVED_GRACE,
    IntakeRetryError,
    run_intake,
    sweep,
)

GOLDEN = load_golden(GOLDEN_DIR)
DECISION = "aleksi-housing-allowance-revised"
REGISTER_EXTRACT = "aleksi-incomes-register"
OUT_OF_SCOPE = "aleksi-employment-services-letter"
SETTINGS = Settings(
    database_url="postgresql://test",  # type: ignore[arg-type]
    llm_base_url="http://gateway.test",
    llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
    # No retries inside the client: the job's retries are the queue's.
    llm_max_retries=0,
    # As recorded: built at import, before conftest sets the variable (ADR-0022).
    llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
    synthetic_data_only=False,
)


class _Cassettes(httpx2.AsyncBaseTransport):
    """Answers each request from the first of several cassettes that recorded it: the job's
    OCR, classification and extraction requests were recorded one stage per cassette."""

    def __init__(self, cassettes: Sequence[Path]) -> None:
        self._transports = [ReplayTransport("replay", path) for path in cassettes]
        self.requests = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        miss: CassetteMissError | None = None
        for transport in self._transports:
            try:
                return await transport.handle_async_request(request)
            except CassetteMissError as error:
                miss = error
        assert miss is not None, "no cassettes given"
        raise miss


class _Unavailable(httpx2.AsyncBaseTransport):
    """The gateway answers 503 to everything."""

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503, json={"error": "TEST unavailable"})


BUDGET_EXCEEDED_BODY = (
    Path(__file__).parents[1] / "llm" / "fixtures" / "budget_exceeded_response.json"
)


class _Rejecting(httpx2.AsyncBaseTransport):
    """The gateway rejects everything with `status` and `body`; counts the requests."""

    def __init__(self, status: int, body: object) -> None:
        self._status, self._body = status, body
        self.requests = 0

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        return httpx2.Response(self._status, json=self._body)


@dataclass
class _NoJobs:
    """A `JobLookup` with the locks of the jobs waiting or running; records the calls."""

    open: set[str]
    calls: list[str] = dataclasses.field(default_factory=list)

    async def has_open_job(self, lock: str) -> bool:
        self.calls.append("has_open_job")
        return lock in self.open

    async def retry_stalled(self, task: str) -> int:
        self.calls.append(f"retry_stalled {task}")
        return 0


def _models(transport: httpx2.AsyncBaseTransport, provider: IntakeOcr = "hosted") -> IntakeModels:
    llm = LlmClient.from_settings(SETTINGS, transport=transport, tracer=ModelTracer.disabled())
    return IntakeModels(llm=llm, ocr=ocr_provider(provider, llm), image_path="ocr")


def _pdf_cassettes(name: str) -> _Cassettes:
    return _Cassettes(
        [CASSETTES_DIR / "classify" / f"{name}.json", CASSETTES_DIR / "extract" / f"{name}.json"]
    )


def _scan_cassettes(name: str) -> _Cassettes:
    scan = f"{name}.scan.json"
    return _Cassettes(
        [
            CASSETTES_DIR / "ocr" / "hosted" / scan,
            CASSETTES_DIR / "classify_ocr_hosted" / scan,
            CASSETTES_DIR / "extract_ocr_hosted" / scan,
        ]
    )


async def _upload(
    services: CommandServices, user_id: UUID, golden: GoldenDocument, file: str
) -> UUID:
    """Store the file encrypted and register it on the golden receipt date, as an upload does."""
    assert isinstance(services.clock, FixedClock)
    services.clock.value = datetime.combine(golden.received, time(9), UTC)
    return await _store(services, user_id, (FIXTURES_DIR / file).read_bytes())


async def _store(services: CommandServices, user_id: UUID, data: bytes) -> UUID:
    document_id = new_id()
    async with services.session_factory() as session:
        files = FileCipher(await user_key(session, user_id), user_id)
    await services.document_store.put(user_id, document_id, files.encrypt(document_id, data))
    input = {
        "document_id": str(document_id),
        "sha256": secrets.token_hex(32),
        "mime": "application/pdf",
        "pages": 1,
    }
    await dispatch(
        services,
        "register_document",
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    return document_id


async def _document(services: CommandServices, user_id: UUID, document_id: UUID) -> Document:
    (document,) = [d for d in await read_documents(services, user_id) if d.id == document_id]
    return document


async def _extractions(
    services: CommandServices, user_id: UUID, document_id: UUID
) -> list[Extraction]:
    async with services.session_factory() as session:
        cipher = FieldCipher(await user_key(session, user_id), user_id)
        return [
            e
            for e in await ExtractionRepository(session, cipher).list()
            if e.document_id == document_id
        ]


async def _commands(services: CommandServices, user_id: UUID) -> list[tuple[str, ActorKind, str]]:
    return [(e.command, e.actor_kind, e.actor_id) for e in await read_events(services, user_id)]


def _intake_steps(*commands: str) -> list[tuple[str, ActorKind, str]]:
    return [(command, ActorKind.SYSTEM, INTAKE_JOB) for command in commands]


@pytest.fixture
async def user_id(services: CommandServices) -> UUID:
    return await register(services)


@pytest.fixture
def json_log() -> Iterator[io.StringIO]:
    """The app's logging at DEBUG, with its JSON handler writing to a buffer instead of stdout."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    configure_logging("DEBUG")
    buffer = io.StringIO()
    (handler,) = root.handlers
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(buffer)
    try:
        yield buffer
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)


# --- Golden documents ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "cassettes", "parse_path"),
    [
        (f"{DECISION}.pdf", _pdf_cassettes(DECISION), ParsePath.TEXT_LAYER),
        (f"{DECISION}.scan.pdf", _scan_cassettes(DECISION), ParsePath.OCR_HOSTED),
    ],
    ids=["pdf", "scan"],
)
async def test_the_two_period_decision_ends_extracted(
    services: CommandServices,
    user_id: UUID,
    file: str,
    cassettes: _Cassettes,
    parse_path: ParsePath,
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, file)

    await run_intake(services, _models(cassettes), document_id, user_id, last_attempt=False)

    document = await _document(services, user_id, document_id)
    assert (document.status, document.type) == (
        DocumentStatus.EXTRACTED,
        DocumentType.KELA_DECISION,
    )
    (extraction,) = await _extractions(services, user_id, document_id)
    assert extraction.parse_path is parse_path
    assert (extraction.model_alias, extraction.prompt_version) == (
        "raindeer-extract",
        "extract_kela_decision/v1",
    )
    # Every proposed decision as the golden one has it, but for the fields marked for review.
    assert golden.extraction is not None
    expected = KelaDecisionExtraction.model_validate(golden.extraction)
    review = {issue.field for issue in extraction.validation_errors}
    decisions = sorted(
        await read_decisions(services, user_id),
        key=lambda d: d.period.start if d.period else d.id.hex,
    )
    assert [d.status for d in decisions] == [DecisionStatus.PROPOSED] * 2
    for decision, row in zip(decisions, proposed_decisions(expected), strict=True):
        for field in dataclasses.fields(row):
            if not any(path.split(".")[-1].startswith(field.name) for path in review):
                assert getattr(decision, field.name) == getattr(row, field.name), field.name
    assert await read_facts(services, user_id) == []
    (finding,) = await read_findings(services, user_id)
    assert finding.kind is FindingKind.DOCUMENT_REVIEW
    assert isinstance(finding.payload, DocumentReviewPayload)
    assert finding.payload.values_to_check == 2
    assert (await _commands(services, user_id))[2:] == _intake_steps(
        "start_document_intake", "record_extraction"
    )


async def test_an_incomes_register_extract_proposes_its_facts(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[REGISTER_EXTRACT]
    document_id = await _upload(services, user_id, golden, f"{REGISTER_EXTRACT}.pdf")

    await run_intake(
        services,
        _models(_pdf_cassettes(REGISTER_EXTRACT)),
        document_id,
        user_id,
        last_attempt=False,
    )

    # The recording left no field for review, so the facts are the golden payload's.
    (extraction,) = await _extractions(services, user_id, document_id)
    assert extraction.validation_errors == ()
    assert golden.extraction is not None and golden.type is not None
    expected = plan_facts(
        document_specs()[golden.type],
        EXTRACTION_MODELS[golden.type].model_validate(golden.extraction),
        {},
    ).proposed
    facts = await read_facts(services, user_id)
    assert sorted((f.key, f.valid_from, f.valid_to, f.value.model_dump_json()) for f in facts) == (
        sorted((p.key, p.valid_from, p.valid_to, p.value.model_dump_json()) for p in expected)
    )
    assert {(f.status, f.source_id) for f in facts} == {(FactStatus.PROPOSED, document_id)}
    (finding,) = await read_findings(services, user_id)
    assert isinstance(finding.payload, DocumentReviewPayload)
    assert finding.payload.values_to_check == len(facts)


async def test_an_out_of_scope_document_fails_with_its_type(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[OUT_OF_SCOPE]
    document_id = await _upload(services, user_id, golden, f"{OUT_OF_SCOPE}.pdf")
    cassettes = _Cassettes([CASSETTES_DIR / "classify" / f"{OUT_OF_SCOPE}.json"])

    await run_intake(services, _models(cassettes), document_id, user_id, last_attempt=False)

    document = await _document(services, user_id, document_id)
    assert (document.status, document.failure_reason, document.type) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.UNSUPPORTED_TYPE,
        DocumentType.EMPLOYMENT_SERVICES_LETTER,
    )
    assert await _extractions(services, user_id, document_id) == []
    assert (await _commands(services, user_id))[2:] == _intake_steps(
        "start_document_intake", "fail_document"
    )


async def test_running_the_job_twice_creates_nothing_twice(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, f"{DECISION}.pdf")
    cassettes = _pdf_cassettes(DECISION)

    await run_intake(services, _models(cassettes), document_id, user_id, last_attempt=False)
    requests = cassettes.requests
    events = await read_events(services, user_id)
    await run_intake(services, _models(cassettes), document_id, user_id, last_attempt=False)

    # The second run stops at the start: no event, no model call.
    assert await read_events(services, user_id) == events
    assert cassettes.requests == requests
    assert len(await _extractions(services, user_id, document_id)) == 1
    assert len(await read_decisions(services, user_id)) == 2


async def test_a_run_after_a_lost_one_takes_a_parsing_document_over(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, f"{DECISION}.pdf")
    # A worker died after the start: the document is left `parsing`.
    await dispatch(
        services,
        "start_document_intake",
        {"document_id": str(document_id)},
        actor=Actor.system(INTAKE_JOB),
        user_id=user_id,
        idempotency_key=new_id(),
    )

    await run_intake(
        services, _models(_pdf_cassettes(DECISION)), document_id, user_id, last_attempt=False
    )

    assert (await _document(services, user_id, document_id)).status is DocumentStatus.EXTRACTED
    assert len(await read_decisions(services, user_id)) == 2


# --- The demo worker (ADR-0027) -------------------------------------------------------------


def _replay_models(cassettes: Path) -> IntakeModels:
    """As the worker builds them from settings in demo mode: no transport passed in."""
    settings = SETTINGS.model_copy(update={"llm_replay_mode": "replay", "llm_cassettes": cassettes})
    llm = LlmClient.from_settings(settings, tracer=ModelTracer.disabled())
    return IntakeModels(llm=llm, ocr=ocr_provider("hosted", llm), image_path="ocr")


async def test_the_demo_worker_extracts_a_golden_document_from_the_cassette_directory(
    services: CommandServices, user_id: UUID
) -> None:
    document_id = await _upload(services, user_id, GOLDEN[DECISION], f"{DECISION}.pdf")

    await run_intake(
        services, _replay_models(CASSETTES_DIR), document_id, user_id, last_attempt=False
    )

    assert (await _document(services, user_id, document_id)).status is DocumentStatus.EXTRACTED


async def test_the_demo_worker_fails_a_document_without_a_recorded_answer_as_an_outage(
    services: CommandServices, user_id: UUID, tmp_path: Path
) -> None:
    # Only another document's classification is recorded.
    other = f"{REGISTER_EXTRACT}.json"
    (tmp_path / other).write_bytes((CASSETTES_DIR / "classify" / other).read_bytes())
    document_id = await _upload(services, user_id, GOLDEN[DECISION], f"{DECISION}.pdf")

    await run_intake(services, _replay_models(tmp_path), document_id, user_id, last_attempt=True)

    failed = await _document(services, user_id, document_id)
    assert (failed.status, failed.failure_reason) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.MODELS_UNAVAILABLE,
    )


# --- Failures -------------------------------------------------------------------------------


async def test_an_unavailable_model_is_retried_then_fails_and_can_be_retried(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, f"{DECISION}.pdf")
    unavailable = _models(_Unavailable())

    with pytest.raises(IntakeRetryError) as raised:
        await run_intake(services, unavailable, document_id, user_id, last_attempt=False)
    assert str(raised.value) == "ModelUnavailableError"
    assert raised.value.__cause__ is None
    assert (await _document(services, user_id, document_id)).status is DocumentStatus.PARSING

    await run_intake(services, unavailable, document_id, user_id, last_attempt=True)
    failed = await _document(services, user_id, document_id)
    assert (failed.status, failed.failure_reason) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.MODELS_UNAVAILABLE,
    )

    assert isinstance(services.jobs, InMemoryJobQueue)
    services.jobs.jobs.clear()
    await dispatch(
        services,
        "retry_document",
        {"document_id": str(document_id)},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    assert (await _document(services, user_id, document_id)).status is DocumentStatus.RECEIVED
    assert [job.task for job in services.jobs.jobs] == [INTAKE_TASK]
    await run_intake(
        services, _models(_pdf_cassettes(DECISION)), document_id, user_id, last_attempt=False
    )
    assert (await _document(services, user_id, document_id)).status is DocumentStatus.EXTRACTED


async def test_a_spent_budget_fails_the_document_as_unavailable_at_once(
    services: CommandServices, user_id: UUID
) -> None:
    # The gateway's state, not the document's (task 7.4b): retried by the user once the cap is
    # raised, not by the queue, which can't help.
    document_id = await _upload(services, user_id, GOLDEN[DECISION], f"{DECISION}.pdf")
    capped = _Rejecting(429, json.loads(BUDGET_EXCEEDED_BODY.read_text()))

    await run_intake(services, _models(capped), document_id, user_id, last_attempt=False)

    failed = await _document(services, user_id, document_id)
    assert (failed.status, failed.failure_reason) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.MODELS_UNAVAILABLE,
    )
    assert capped.requests == 1


async def test_another_rejected_request_fails_the_document_as_extraction_failed(
    services: CommandServices, user_id: UUID
) -> None:
    document_id = await _upload(services, user_id, GOLDEN[DECISION], f"{DECISION}.pdf")
    rejecting = _Rejecting(401, {"error": {"message": "TEST", "type": "auth_error"}})

    await run_intake(services, _models(rejecting), document_id, user_id, last_attempt=False)

    failed = await _document(services, user_id, document_id)
    assert (failed.status, failed.failure_reason) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.EXTRACTION_FAILED,
    )
    assert rejecting.requests == 1


async def test_an_unexpected_error_is_retried_without_its_message_then_fails(
    services: CommandServices,
    user_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
    json_log: io.StringIO,
) -> None:
    document_id = await _store(services, user_id, b"%PDF-1.7 TEST")
    sentinel = "TEST-sentinel-unexpected-7q2"

    async def explode(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError(sentinel)

    monkeypatch.setattr("raindeer.worker.intake.run_pipeline", explode)
    models = _models(_Cassettes([]))

    with pytest.raises(IntakeRetryError) as raised:
        await run_intake(services, models, document_id, user_id, last_attempt=False)
    assert str(raised.value) == "RuntimeError"
    await run_intake(services, models, document_id, user_id, last_attempt=True)

    failed = await _document(services, user_id, document_id)
    assert failed.failure_reason is DocumentFailureReason.EXTRACTION_FAILED
    output = json_log.getvalue()
    assert "intake_retry" in output and "intake_gave_up" in output
    assert sentinel not in output


async def test_a_failure_that_cannot_be_recorded_is_raised_without_either_message(
    services: CommandServices,
    user_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
    json_log: io.StringIO,
) -> None:
    document_id = await _store(services, user_id, b"%PDF-1.7 TEST")
    first, second = "TEST-sentinel-first-3k9", "TEST-sentinel-second-8m1"

    async def explode(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError(first)

    async def unrecorded(*args: Any, **kwargs: Any) -> None:
        raise OSError(second)

    monkeypatch.setattr("raindeer.worker.intake.run_pipeline", explode)
    monkeypatch.setattr("raindeer.worker.intake._record", unrecorded)

    with pytest.raises(IntakeRetryError) as raised:
        await run_intake(services, _models(_Cassettes([])), document_id, user_id, last_attempt=True)

    assert str(raised.value) == "OSError"
    assert raised.value.__cause__ is None and raised.value.__suppress_context__
    assert (await _document(services, user_id, document_id)).status is DocumentStatus.PARSING
    output = json_log.getvalue()
    assert "intake_failure_not_recorded" in output
    assert first not in output and second not in output


async def test_an_extraction_the_command_refuses_fails_at_once(
    services: CommandServices,
    user_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
    json_log: io.StringIO,
) -> None:
    document_id = await _store(services, user_id, b"%PDF-1.7 TEST")
    golden = GOLDEN[REGISTER_EXTRACT]
    assert golden.type is not None
    # A register extract's payload under the Kela decision type: refused by the command.
    wrong = TextExtraction(
        document_type=DocumentType.KELA_DECISION,
        payload=EXTRACTION_MODELS[golden.type].model_validate(golden.extraction),
        issues=(),
        alias=Alias.EXTRACT,
        prompt_name="extract_kela_decision",
        prompt_version="v1",
        parse_path=ParsePath.TEXT_LAYER,
    )

    async def answer(*args: Any, **kwargs: Any) -> TextExtraction:
        return wrong

    monkeypatch.setattr("raindeer.worker.intake.run_pipeline", answer)

    # No retry: reading the document again would give the same answer.
    await run_intake(services, _models(_Cassettes([])), document_id, user_id, last_attempt=False)

    failed = await _document(services, user_id, document_id)
    assert (failed.status, failed.failure_reason, failed.type) == (
        DocumentStatus.FAILED,
        DocumentFailureReason.EXTRACTION_FAILED,
        DocumentType.KELA_DECISION,
    )
    output = json_log.getvalue()
    assert "intake_extraction_refused" in output
    sentinels = [value for values in golden.pii.values() for value in values]
    assert [s for s in sentinels if s in output] == []


async def test_an_unreadable_file_fails_without_a_model_call(
    services: CommandServices, user_id: UUID
) -> None:
    document_id = await _store(services, user_id, b"%PDF-1.7 TEST not a PDF")
    cassettes = _Cassettes([])

    await run_intake(services, _models(cassettes), document_id, user_id, last_attempt=False)

    failed = await _document(services, user_id, document_id)
    assert failed.failure_reason is DocumentFailureReason.UNREADABLE
    assert cassettes.requests == 0


async def test_a_missing_object_fails_as_unreadable(
    services: CommandServices, user_id: UUID
) -> None:
    document_id = await _store(services, user_id, b"%PDF-1.7 TEST")
    await services.document_store.delete(user_id, document_id)

    await run_intake(services, _models(_Cassettes([])), document_id, user_id, last_attempt=False)

    failed = await _document(services, user_id, document_id)
    assert failed.failure_reason is DocumentFailureReason.UNREADABLE


async def test_a_deleted_user_ends_the_job_quietly(
    services: CommandServices, json_log: io.StringIO
) -> None:
    await run_intake(services, _models(_Cassettes([])), new_id(), new_id(), last_attempt=True)

    assert "intake_document_gone" in json_log.getvalue()


# --- Logs -------------------------------------------------------------------------------------


async def test_a_full_job_logs_no_value_from_the_document(
    services: CommandServices, user_id: UUID, json_log: io.StringIO
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, f"{DECISION}.scan.pdf")

    await run_intake(
        services, _models(_scan_cassettes(DECISION)), document_id, user_id, last_attempt=False
    )

    assert (await _document(services, user_id, document_id)).status is DocumentStatus.EXTRACTED
    assert golden.extraction is not None
    sentinels = [value for values in golden.pii.values() for value in values]
    sentinels += [*golden.extraction["legal_basis"], golden.extraction["appeal"]["recipient"]]
    # Amounts as printed: a comma never appears in an id.
    sentinels += ["455,00", "412,00", "905,00", "1 650,00"]
    output = json_log.getvalue()
    assert "intake_extracted" in output
    assert [s for s in sentinels if s in output] == []


# --- The sweeper ------------------------------------------------------------------------------


async def _seed_at(
    services: CommandServices, user_id: UUID, status: DocumentStatus, age: timedelta
) -> Document:
    assert isinstance(services.clock, FixedClock)
    changed = services.clock.value - age
    return await seed_document(
        services, user_id, status, created_at=changed, updated_at=changed, received_at=changed
    )


def _queued(services: CommandServices) -> set[UUID]:
    assert isinstance(services.jobs, InMemoryJobQueue)
    return {UUID(job.args["document_id"]) for job in services.jobs.jobs if job.task == INTAKE_TASK}


async def test_the_sweeper_queues_documents_whose_job_was_lost(
    services: CommandServices, user_id: UUID
) -> None:
    other_user = await register(services)
    minute = timedelta(minutes=1)
    lost_received = await _seed_at(
        services, user_id, DocumentStatus.RECEIVED, RECEIVED_GRACE + minute
    )
    lost_parsing = await _seed_at(
        services, other_user, DocumentStatus.PARSING, PARSING_GRACE + minute
    )
    fresh_received = await _seed_at(
        services, user_id, DocumentStatus.RECEIVED, RECEIVED_GRACE - minute
    )
    busy_parsing = await _seed_at(services, user_id, DocumentStatus.PARSING, PARSING_GRACE - minute)
    waiting = await _seed_at(services, user_id, DocumentStatus.RECEIVED, RECEIVED_GRACE + minute)
    done = [
        await _seed_at(services, user_id, status, PARSING_GRACE + minute)
        for status in (DocumentStatus.EXTRACTED, DocumentStatus.REVIEWED, DocumentStatus.FAILED)
    ]
    mine = {
        d.id for d in (lost_received, lost_parsing, fresh_received, busy_parsing, waiting, *done)
    }

    lookup = _NoJobs({intake_lock(waiting.id)})

    await sweep(services, lookup)

    # A dead worker's job is back in the queue before the sweep looks for open jobs.
    assert lookup.calls[0] == f"retry_stalled {INTAKE_TASK}"
    assert _queued(services) & mine == {lost_received.id, lost_parsing.id}
    assert isinstance(services.jobs, InMemoryJobQueue)
    (job,) = [j for j in services.jobs.jobs if j.args["document_id"] == str(lost_parsing.id)]
    assert job.args == {"document_id": str(lost_parsing.id), "user_id": str(other_user)}
    assert job.lock == intake_lock(lost_parsing.id)


async def test_a_document_lost_from_the_queue_is_extracted_after_a_sweep(
    services: CommandServices, user_id: UUID
) -> None:
    golden = GOLDEN[DECISION]
    document_id = await _upload(services, user_id, golden, f"{DECISION}.pdf")
    assert isinstance(services.jobs, InMemoryJobQueue) and isinstance(services.clock, FixedClock)
    # The after-commit enqueue was lost.
    services.jobs.jobs.clear()

    await sweep(services, _NoJobs(set()))
    assert document_id not in _queued(services)

    services.clock.value += RECEIVED_GRACE + timedelta(seconds=1)
    await sweep(services, _NoJobs(set()))
    assert document_id in _queued(services)

    await run_intake(
        services, _models(_pdf_cassettes(DECISION)), document_id, user_id, last_attempt=False
    )
    services.jobs.jobs.clear()
    services.clock.value += PARSING_GRACE + timedelta(seconds=1)
    await sweep(services, _NoJobs(set()))
    assert document_id not in _queued(services)
    assert len(await _extractions(services, user_id, document_id)) == 1
