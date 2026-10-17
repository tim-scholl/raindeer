"""Phase 3 end to end over HTTP: upload to account deletion, on the recorded model answers.

Aleksi uploads his golden documents through `POST /v1/uploads`; the worker's jobs run, each the
function its Procrastinate task calls (the wiring is in tests/test_worker.py), with the model
answers replayed from the cassettes of tasks 3.7-3.14. The views show the proposed values and
the review cards; nothing a model read is confirmed until he reviews each document. The reviews
bring the September income mismatch (task 3.3 notes, 3.13). The export holds his files, a dump
of every table holds no plain SHA-256 of them, and `delete_account` leaves no stored object.

A second test sends every golden rendering, PDF and scan, through the upload and the intake job
(phase 3 criterion 1).
"""

import base64
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import pytest
from integration_support import (
    Api,
    MultiCassetteTransport,
    SettableClock,
    Steps,
    copy_table,
    public_tables,
)
from sqlalchemy import text

from raindeer.commands._crosscheck import CROSSCHECK_JOB, CROSSCHECK_TASK
from raindeer.commands._framework import InMemoryJobQueue
from raindeer.commands._intake import INTAKE_JOB, INTAKE_TASK
from raindeer.config import Settings
from raindeer.db.repositories import ExtractionRepository, UserKeyRepository, UserRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.kinds import DocumentType, ParsePath
from raindeer.domain.models import Extraction
from raindeer.evals.documents.golden import GoldenDocument, load_golden
from raindeer.evals.documents.paths import FIXTURES_DIR, GOLDEN_DIR
from raindeer.evals.extraction.runner import default_scan_path
from raindeer.evals.ocr import scan_cases
from raindeer.evals.text_path import CASSETTES_DIR, pdf_cases
from raindeer.intake.ocr import ocr_provider
from raindeer.intake.pipeline import IntakeModels
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.security.crypto import FieldCipher
from raindeer.storage import user_prefix
from raindeer.storage.memory import InMemoryDocumentStore
from raindeer.worker.intake import run_intake
from raindeer.worker.tasks import run_crosscheck

USER, SYSTEM = ActorKind.USER, ActorKind.SYSTEM
GOLDEN = load_golden(GOLDEN_DIR)
LLM_SETTINGS: Final = Settings(
    database_url="postgresql://test",  # type: ignore[arg-type]
    llm_base_url="http://gateway.test",
    llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
    # No retries inside the client: the job's retries are the queue's.
    llm_max_retries=0,
    # As recorded, whatever the local `.env` says: other aliases would redact the requests
    # differently and miss the cassettes (as the eval's replay settings).
    llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
    synthetic_data_only=False,
)
# Task 3.3 notes: the order Aleksi's documents arrived in, the cross-check story first. The
# register extract in its first design only: the second would read the same incomes again.
ALEKSI_STORY: Final = (
    "aleksi-yleistuki",
    "aleksi-payslip-2026-08",
    "aleksi-housing-allowance-revised",
    "aleksi-payslip-2026-09",
    "aleksi-incomes-register",
)
ALEKSI_OTHERS: Final = (
    "aleksi-rental-agreement",
    "aleksi-dental-invoice",
    "aleksi-employment-services-letter",
    "aleksi-grocery-receipt",
)
REVISED_DECISION: Final = "aleksi-housing-allowance-revised"
SEPTEMBER: Final = "2026-09-01"
EARNED, OTHER = "income.earned_monthly_gross", "income.other_monthly"


@dataclass(frozen=True)
class Rendering:
    """A golden file, the cassettes that answer its intake, and the path intake takes."""

    file: str
    golden: GoldenDocument
    cassettes: tuple[Path, ...]
    parse_path: ParsePath

    @property
    def data(self) -> bytes:
        return (FIXTURES_DIR / self.file).read_bytes()


def _pdf(file: str, golden: GoldenDocument) -> Rendering:
    name = file.removesuffix(".pdf")
    stages = ("classify", "extract")
    cassettes = tuple(CASSETTES_DIR / stage / f"{name}.json" for stage in stages)
    return Rendering(file, golden, _recorded(cassettes, golden), ParsePath.TEXT_LAYER)


def _scan(file: str, golden: GoldenDocument) -> Rendering:
    """On the default image path, hosted OCR + text (ADR-0015 amendment 2026-10-16)."""
    name = file.removesuffix(".pdf")
    stages = ("ocr/hosted", "classify_ocr_hosted", "extract_ocr_hosted")
    cassettes = tuple(CASSETTES_DIR / stage / f"{name}.json" for stage in stages)
    return Rendering(file, golden, _recorded(cassettes, golden), ParsePath.OCR_HOSTED)


def _recorded(cassettes: Sequence[Path], golden: GoldenDocument) -> tuple[Path, ...]:
    """The cassettes, the last (extraction) left out for a document intake doesn't extract."""
    needed = tuple(cassettes) if golden.expected_failure is None else tuple(cassettes[:-1])
    missing = [path for path in needed if not path.exists()]
    assert not missing, f"not recorded: {missing}"
    return needed


def _models(renderings: Sequence[Rendering]) -> IntakeModels:
    transport = MultiCassetteTransport([path for r in renderings for path in r.cassettes])
    llm = LlmClient.from_settings(LLM_SETTINGS, transport=transport, tracer=ModelTracer.disabled())
    return IntakeModels(llm=llm, ocr=ocr_provider("hosted", llm), image_path="ocr")


def _clock(api: Api) -> SettableClock:
    clock = api.services.clock
    assert isinstance(clock, SettableClock)
    return clock


def _jobs(api: Api) -> InMemoryJobQueue:
    jobs = api.services.jobs
    assert isinstance(jobs, InMemoryJobQueue)
    return jobs


async def _user_id(api: Api) -> UUID:
    async with api.services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(api.sub)
    assert user is not None
    api.user_ids.append(user.id)
    return user.id


async def _upload(api: Api, rendering: Rendering) -> UUID:
    """Upload on the golden receipt date: validation's date rules depend on it."""
    _clock(api).value = datetime.combine(rendering.golden.received, time(9), UTC)
    files = {"file": ("TEST-upload.pdf", rendering.data, "application/pdf")}
    response = await api.client.post("/v1/uploads", files=files, headers=api.headers)
    assert response.status_code == 200, (rendering.file, response.status_code, response.text)
    result = response.json()
    assert result["duplicate"] is False
    (ref,) = result["objects"]
    assert ref["type"] == "document"
    return UUID(ref["id"])


async def _run_jobs(api: Api, models: IntakeModels) -> list[str]:
    """Run the queued jobs in order, as the worker would; returns their task names."""
    queue, ran = _jobs(api), []
    while queue.jobs:
        job = queue.jobs.pop(0)
        user_id = UUID(job.args["user_id"])
        if job.task == INTAKE_TASK:
            document_id = UUID(job.args["document_id"])
            await run_intake(api.services, models, document_id, user_id, last_attempt=False)
        elif job.task == CROSSCHECK_TASK:
            await run_crosscheck(api.services, user_id)
        else:
            raise AssertionError(f"unexpected job {job.task}")
        ran.append(job.task)
    return ran


def _intake(*commands: str) -> list[tuple[str, ActorKind, str]]:
    return [(command, SYSTEM, INTAKE_JOB) for command in commands]


def _intake_steps(rendering: Rendering) -> list[tuple[str, ActorKind, str]]:
    outcome = "fail_document" if rendering.golden.expected_failure else "record_extraction"
    return _intake("start_document_intake", outcome)


async def _extractions(api: Api, user_id: UUID, document_id: UUID) -> list[Extraction]:
    async with api.services.session_factory() as session:
        wrapped = await UserKeyRepository(session).get(user_id)
        assert wrapped is not None
        key = api.services.key_provider.unwrap(wrapped.wrapped, wrapped.key_version, user_id)
        extractions = await ExtractionRepository(session, FieldCipher(key, user_id)).list()
    return [e for e in extractions if e.document_id == document_id]


async def _file_hashes(api: Api, user_id: UUID) -> list[str]:
    """The documents' stored `sha256` column: the HMAC of each file (ADR-0015)."""
    async with api.services.session_factory() as session:
        result = await session.execute(
            text("SELECT sha256 FROM documents WHERE user_id = :id"), {"id": user_id}
        )
        return list(result.scalars())


def _review_cards(now: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The Now view's document review cards by document id."""
    cards = [f for f in now["findings"] if f["kind"] == "document_review"]
    by_document = {card["payload"]["document"]["id"]: card for card in cards}
    assert len(by_document) == len(cards), "two review cards for one document"
    return by_document


async def _check_intake_outcome(
    api: Api, user_id: UUID, document_id: UUID, rendering: Rendering, card: dict[str, Any] | None
) -> dict[str, Any]:
    """The document as the golden file says intake must leave it; returns its detail view."""
    golden = rendering.golden
    detail = await api.get(f"/v1/documents/{document_id}")
    document = detail["document"]
    extractions = await _extractions(api, user_id, document_id)
    if golden.expected_failure is not None:
        assert (document["status"], document["failure_reason"]) == (
            "failed",
            golden.expected_failure.value,
        )
        assert document["type"] == (golden.type or DocumentType.UNCLASSIFIED).value
        assert (extractions, detail["facts"], detail["decisions"], card) == ([], [], [], None)
        return detail

    assert golden.type is not None and golden.extraction is not None
    assert (document["status"], document["type"]) == ("extracted", golden.type.value)
    (extraction,) = extractions
    assert extraction.parse_path is rendering.parse_path
    assert {f["status"] for f in detail["facts"]} <= {"proposed"}
    assert {d["status"] for d in detail["decisions"]} <= {"proposed"}
    if golden.type is DocumentType.KELA_DECISION:
        # One proposed decision per period row (ADR-0016 amendment 2026-10-09), no facts.
        assert len(detail["decisions"]) == len(golden.extraction["periods"])
        assert detail["facts"] == []
    else:
        assert detail["decisions"] == []
        assert detail["facts"] or detail["missing_values"], "nothing proposed"
    assert card is not None, "no review card"
    assert card["payload"]["document_type"] == golden.type.value
    assert card["payload"]["values_to_check"] == len(detail["facts"]) + len(detail["decisions"])
    assert card["payload"]["values_missing"] == len(detail["missing_values"])
    assert card["actions_on"] == {"type": "document", "id": str(document_id)}
    return detail


# --- Every golden rendering (phase 3 criterion 1) ---------------------------------------------


def _all_renderings() -> list[Rendering]:
    pdfs = [_pdf(case.pdf, case.golden) for case in pdf_cases()]
    scans = [_scan(case.scan, GOLDEN[case.document_id]) for case in scan_cases()]
    return pdfs + scans


RENDERINGS: Final = _all_renderings()


def test_every_golden_rendering_is_covered() -> None:
    # 28 documents, the 4 register extracts also in their second design; each as PDF and scan.
    assert len(GOLDEN) == 28
    assert len(RENDERINGS) == 64
    assert len({r.file for r in RENDERINGS}) == 64
    # The scans replay the default image path's cassettes; a new default needs them re-pointed.
    assert default_scan_path() == "ocr_hosted"


@pytest.mark.parametrize("rendering", RENDERINGS, ids=lambda r: r.file.removesuffix(".pdf"))
async def test_a_golden_rendering_uploaded_ends_as_its_golden_file_says(
    api: Api, rendering: Rendering
) -> None:
    await api.get("/v1/now")
    user_id = await _user_id(api)
    steps = Steps(api)
    me = str(user_id)
    await steps.expect(user_id, ("register_user", SYSTEM, "first_sign_in"))

    document_id = await _upload(api, rendering)
    await steps.expect(user_id, ("register_document", USER, me))
    assert await _run_jobs(api, _models([rendering])) == [INTAKE_TASK]
    await steps.expect(user_id, *_intake_steps(rendering))

    card = _review_cards(await api.get("/v1/now")).get(str(document_id))
    await _check_intake_outcome(api, user_id, document_id, rendering, card)


# --- Aleksi's flow --------------------------------------------------------------------------


@dataclass
class Uploaded:
    rendering: Rendering
    document_id: UUID


def _review_input(detail: dict[str, Any]) -> dict[str, Any]:
    """Confirm everything proposed, skip every missing value: the user agrees with the reading."""
    return {
        "document_id": detail["document"]["id"],
        "facts": [
            {"fact_id": f["id"], "action": "confirm"}
            for f in detail["facts"]
            if f["status"] == "proposed"
        ],
        "missing": [
            {"key": m["key"], "field": m["field"], "value": None} for m in detail["missing_values"]
        ],
        "decisions": [
            {"decision_id": d["id"], "action": "confirm"}
            for d in detail["decisions"]
            if d["status"] == "proposed"
        ],
    }


def _confirmed_fact_id(facts: list[dict[str, Any]], key: str) -> str:
    (fact,) = [
        f
        for f in facts
        if f["key"] == key and f["status"] == "confirmed" and f["valid_from"] == SEPTEMBER
    ]
    return str(fact["id"])


async def _september_row(api: Api, decision_ids: list[str]) -> str:
    for decision_id in decision_ids:
        decision = await api.get(f"/v1/decisions/{decision_id}")
        if decision["period"] and decision["period"]["value"]["start"] == SEPTEMBER:
            return decision_id
    raise AssertionError("no September row in the revised decision")


async def _upload_and_extract(api: Api, steps: Steps, user_id: UUID) -> list[Uploaded]:
    me = str(user_id)
    renderings = [_pdf(f"{d}.pdf", GOLDEN[d]) for d in (*ALEKSI_STORY, *ALEKSI_OTHERS)]
    uploaded = []
    for rendering in renderings:
        uploaded.append(Uploaded(rendering, await _upload(api, rendering)))
        await steps.expect(user_id, ("register_document", USER, me))
    # One intake job per upload, each with its document's queueing lock.
    assert [(j.task, j.args["document_id"]) for j in _jobs(api).jobs] == [
        (INTAKE_TASK, str(u.document_id)) for u in uploaded
    ]

    assert await _run_jobs(api, _models(renderings)) == [INTAKE_TASK] * len(uploaded)
    await steps.expect(user_id, *[s for u in uploaded for s in _intake_steps(u.rendering)])
    return uploaded


async def _review_all(
    api: Api, steps: Steps, user_id: UUID, extracted: list[Uploaded]
) -> dict[str, dict[str, Any]]:
    """Review each extracted document, in the order they arrived; returns the details read
    before each review, by golden document id."""
    me, details = str(user_id), {}
    _clock(api).value = datetime.combine(
        max(u.rendering.golden.received for u in extracted) + timedelta(days=1), time(9), UTC
    )
    for upload in extracted:
        detail = await api.get(f"/v1/documents/{upload.document_id}")
        details[upload.rendering.golden.id] = detail
        await api.command("review_document", _review_input(detail))
        crosschecks = await _run_jobs(api, _models([]))
        # The review asks for a cross-check when it confirms a decision or an income value.
        assert set(crosschecks) <= {CROSSCHECK_TASK}
        await steps.expect(
            user_id,
            ("review_document", USER, me),
            *[("record_crosscheck", SYSTEM, CROSSCHECK_JOB)] * len(crosschecks),
        )
        reviewed = await api.get(f"/v1/documents/{upload.document_id}")
        assert reviewed["document"]["status"] == "reviewed"
    return details


async def test_phase3_flow(api: Api) -> None:
    steps = Steps(api)
    await api.get("/v1/now")
    user_id = await _user_id(api)
    me = str(user_id)
    await steps.expect(user_id, ("register_user", SYSTEM, "first_sign_in"))

    uploaded = await _upload_and_extract(api, steps, user_id)

    # The views: every document as its golden file says, a review card per extracted one, the
    # values read only proposed.
    now = await api.get("/v1/now")
    cards = _review_cards(now)
    for upload in uploaded:
        card = cards.get(str(upload.document_id))
        await _check_intake_outcome(api, user_id, upload.document_id, upload.rendering, card)
    extracted = [u for u in uploaded if u.rendering.golden.expected_failure is None]
    assert len(extracted) == 7 and len(cards) == 7
    assert {f["kind"] for f in now["findings"]} == {"document_review"}
    assert now["benefits"] == [] and now["expected_monthly_total"] is None
    facts = (await api.get("/v1/file"))["facts"]
    assert facts and {f["status"] for f in facts} == {"proposed"}
    assert (await api.get("/v1/benefits"))["benefits"] == []

    details = await _review_all(api, steps, user_id, extracted)

    # Every card answered, nothing left proposed; one card for September's income and one for
    # the revised decision's deadline (task 4.5; the yleistuki letter's date has passed).
    now = await api.get("/v1/now")
    assert sorted(f["kind"] for f in now["findings"]) == ["deadline_found", "income_mismatch"]
    (mismatch,) = [f for f in now["findings"] if f["kind"] == "income_mismatch"]
    (deadline_card,) = [f for f in now["findings"] if f["kind"] == "deadline_found"]
    facts = (await api.get("/v1/file"))["facts"]
    assert "proposed" not in {f["status"] for f in facts}
    decision_ids = [d["id"] for d in details[REVISED_DECISION]["decisions"]]
    september = await _september_row(api, decision_ids)
    sources = [_confirmed_fact_id(facts, EARNED), _confirmed_fact_id(facts, OTHER)]
    # 812,50 € wages + 597,60 € yleistuki against the 1 650,00 € the decision assumed (3.13).
    assert mismatch["payload"] == {
        "kind": "income_mismatch",
        "period": {"start": SEPTEMBER, "end": "2026-09-30"},
        "expected": {"cents": 165_000, "currency": "EUR"},
        "expected_source": {"type": "decision", "id": september},
        "observed": {"cents": 141_010, "currency": "EUR"},
        "observed_sources": [{"type": "fact", "id": source} for source in sources],
    }
    assert mismatch["severity"] == "attention"
    # Kela electronic, sent 16.9.2026 -> served 23.9. -> the letter's 30 days (task 4.3).
    deadline = deadline_card["payload"]
    assert (deadline["due_date"], deadline["assumptions"]) == ("2026-10-23", ["letter_period_only"])
    assert deadline["source_decision"]["id"] in decision_ids

    # The export holds every uploaded file as it was sent.
    exported = await api.command("export_case_file", {})
    await steps.expect(user_id, ("export_case_file", USER, me))
    bundle = exported["bundle"]
    files = {f["document_id"]: f for f in bundle["files"]}
    assert set(files) == {str(u.document_id) for u in uploaded}
    for upload in uploaded:
        file = files[str(upload.document_id)]
        assert file["mime"] == "application/pdf"
        assert base64.b64decode(file["data"]) == upload.rendering.data
    assert [e["id"] for e in bundle["events"]] == [str(e.id) for e in await api.events(user_id)]

    # No table holds a plain SHA-256 of a file (ADR-0015: an HMAC instead). COPY writes text as
    # is and bytea as hex, so the hex digest finds it in either.
    tables = await public_tables(api.services)
    dumps = b"".join([await copy_table(api.services, table) for table in tables])
    # The dump does hold each document's file hash, so the check below isn't vacuous.
    stored = await _file_hashes(api, user_id)
    assert len(stored) == len(uploaded)
    assert all(file_hash.encode() in dumps for file_hash in stored)
    for upload in uploaded:
        digest = hashlib.sha256(upload.rendering.data)
        assert digest.hexdigest().encode() not in dumps, upload.rendering.file

    store = api.services.document_store
    assert isinstance(store, InMemoryDocumentStore)
    prefix = user_prefix(user_id)
    assert len([key for key in store.objects if key.startswith(prefix)]) == len(uploaded)

    await api.command("delete_account", {"confirm": True})

    assert [key for key in store.objects if key.startswith(prefix)] == []
    events = await api.events(user_id)
    assert [(e.command, e.actor_kind, e.actor_id) for e in events] == [("delete_account", USER, me)]
