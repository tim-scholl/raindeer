"""What the seed and the integration tests share (ADR-0024): an HTTP client acting for one
Keycloak subject, a clock they can set, model answers from cassettes, golden uploads run through
intake and reviewed. The token comes from the caller: a stub-signed one in the tests, the dev
realm's in the seed."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import httpx

from raindeer.commands._crosscheck import CROSSCHECK_TASK
from raindeer.commands._framework import CommandServices, InMemoryJobQueue
from raindeer.commands._intake import INTAKE_TASK
from raindeer.config import Settings
from raindeer.db.repositories import EventRepository, UserRepository
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import ParsePath
from raindeer.domain.models import Event
from raindeer.evals.documents.golden import GoldenDocument
from raindeer.evals.documents.paths import FIXTURES_DIR
from raindeer.evals.text_path import CASSETTES_DIR
from raindeer.intake.ocr import ocr_provider
from raindeer.intake.pipeline import IntakeModels
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import MultiCassetteTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.worker.intake import run_intake
from raindeer.worker.tasks import run_crosscheck

LLM_SETTINGS: Final = Settings(
    database_url="postgresql://test",  # type: ignore[arg-type]
    llm_base_url="http://gateway.test",
    llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
    # No retries inside the client: the job's retries are the queue's.
    llm_max_retries=0,
    # As recorded, whatever the local `.env` says: other aliases would redact the requests
    # differently and miss the cassettes (as the eval's replay settings).
    llm_external_aliases=RECORDED_EXTERNAL_ALIASES,
    synthetic_data_only=False,
)


class SettableClock:
    """The system time until `value` is set: uploads land on a golden receipt date."""

    def __init__(self) -> None:
        self.value: datetime | None = None

    def now(self) -> datetime:
        return self.value or datetime.now(UTC)


@dataclass
class Api:
    """A client acting for one Keycloak subject, and the services behind the app."""

    client: httpx.AsyncClient
    services: CommandServices
    sub: str
    # Called per request, so a short-lived token is fetched again when needed.
    token: Callable[[], str]
    user_ids: list[UUID] = field(default_factory=list)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token()}"}

    async def get(self, path: str) -> Any:
        response = await self.client.get(path, headers=self.headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response.json()

    async def command(self, name: str, body: dict[str, Any], key: UUID | None = None) -> Any:
        headers = {**self.headers, "Idempotency-Key": str(key or new_id())}
        response = await self.client.post(f"/v1/commands/{name}", json=body, headers=headers)
        assert response.status_code == 200, (name, response.status_code, response.text)
        return response.json()

    async def events(self, user_id: UUID) -> list[Event]:
        async with self.services.session_factory() as session:
            return await EventRepository(session, user_id).list()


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


def pdf_rendering(file: str, golden: GoldenDocument) -> Rendering:
    name = file.removesuffix(".pdf")
    stages = ("classify", "extract")
    cassettes = tuple(CASSETTES_DIR / stage / f"{name}.json" for stage in stages)
    return Rendering(file, golden, recorded(cassettes, golden), ParsePath.TEXT_LAYER)


def recorded(cassettes: Sequence[Path], golden: GoldenDocument) -> tuple[Path, ...]:
    """The cassettes, the last (extraction) left out for a document intake doesn't extract."""
    needed = tuple(cassettes) if golden.expected_failure is None else tuple(cassettes[:-1])
    missing = [path for path in needed if not path.exists()]
    assert not missing, f"not recorded: {missing}"
    return needed


def intake_models(renderings: Sequence[Rendering]) -> IntakeModels:
    transport = MultiCassetteTransport([path for r in renderings for path in r.cassettes])
    llm = LlmClient.from_settings(LLM_SETTINGS, transport=transport, tracer=ModelTracer.disabled())
    return IntakeModels(llm=llm, ocr=ocr_provider("hosted", llm), image_path="ocr")


def settable_clock(api: Api) -> SettableClock:
    clock = api.services.clock
    assert isinstance(clock, SettableClock)
    return clock


def job_queue(api: Api) -> InMemoryJobQueue:
    jobs = api.services.jobs
    assert isinstance(jobs, InMemoryJobQueue)
    return jobs


async def user_id_of(api: Api) -> UUID:
    async with api.services.session_factory() as session:
        user = await UserRepository(session).get_by_keycloak_sub(api.sub)
    assert user is not None
    api.user_ids.append(user.id)
    return user.id


async def upload_golden(api: Api, rendering: Rendering) -> UUID:
    """Upload on the golden receipt date: validation's date rules depend on it."""
    settable_clock(api).value = datetime.combine(rendering.golden.received, time(9), UTC)
    files = {"file": ("TEST-upload.pdf", rendering.data, "application/pdf")}
    response = await api.client.post("/v1/uploads", files=files, headers=api.headers)
    assert response.status_code == 200, (rendering.file, response.status_code, response.text)
    result = response.json()
    assert result["duplicate"] is False
    (ref,) = result["objects"]
    assert ref["type"] == "document"
    return UUID(ref["id"])


async def run_jobs(api: Api, models: IntakeModels) -> list[str]:
    """Run the queued jobs in order, as the worker would; returns their task names."""
    queue, ran = job_queue(api), []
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


def review_input(detail: dict[str, Any]) -> dict[str, Any]:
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
