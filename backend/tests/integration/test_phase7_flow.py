"""Phase 7 end to end: the Aleksi story over HTTP with a signed token, on replayed cassettes.

Aleksi's case file is seeded, his September housing allowance decision is explained, he asks the
chat to track the appeal deadline and gets verified claims with the agent's proposal, accepts it,
starts an appeal from the decision, has its text drafted and verified, exports it as DOCX and PDF
and marks it submitted, all on the persona's seeding day. The explanation and the chat replay
their tasks' cassettes (7.12; 7.13, re-recorded in 7.16b). The drafter replays this task's own
(`just record-draft --story`): the tracked deadline is in what it reads, so 7.14's misses.

The agents read the legal corpus, which is public data shared by every user, so the story runs
inside one transaction that is rolled back (as the agent tests and the phase 5 flow do), not
committed like the earlier phases' case files. The jobs a command queues are run by the test
with the worker's own functions, as the worker would.
"""

import base64
import io
import zipfile
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Final
from uuid import UUID

import httpx
import pytest
from integration_support import KEY
from pypdfium2 import PdfDocument
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from auth_support import ISSUER, JwksStub, jwks_server, public_jwk, signed_token
from queries.test_queries_agents_examples import check_sequence, parse_stream
from raindeer.agents.explainer import ExplainerModels
from raindeer.api.app import create_app
from raindeer.api.chat import AnswerPart, get_chat_models
from raindeer.api.deps import get_command_services
from raindeer.api.drafts import EXPORT_MIME, ExportFormat
from raindeer.commands._framework import CommandServices, FrozenClock
from raindeer.config import Settings
from raindeer.db.repositories import EventRepository
from raindeer.domain.actors import ActorKind
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.agents import chat_cases, draft_cases, explain_cases
from raindeer.evals.agents.chat_cases import CASES, chat_body, models_of
from raindeer.evals.agents.draft_cases import golden_decision
from raindeer.evals.agents.explain_cases import corpus_client, replay_settings, services_on
from raindeer.evals.agents.seeded import seeded_ref
from raindeer.evals.retrieval.runner import ingest_fixtures
from raindeer.evals.seed import SEED_TIME, load_persona, seed_persona
from raindeer.worker.drafts import run_draft_text
from raindeer.worker.explanations import run_explanation

SETTINGS: Final = replay_settings()
SUB: Final = "TEST-phase7-aleksi"
PERSONA: Final = load_persona("aleksi")
(CHAT,) = [case for case in CASES if case.name == "aleksi-track-deadline"]
(APPEAL,) = [
    c for c in draft_cases.draft_cases() if c.name == "appeal-aleksi-housing-allowance-revised"
]
EXPLAIN_CASE: Final = "aleksi-housing_allowance-2026-09-01"
HOUSING_ACT: Final = "938/2014"
USER, AGENT, SYSTEM = ActorKind.USER, ActorKind.AGENT, ActorKind.SYSTEM


@pytest.fixture
async def factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


@pytest.fixture
def stub() -> Iterator[JwksStub]:
    with jwks_server(public_jwk(KEY)) as stub:
        yield stub


class Story:
    """The app over HTTP for the seeded subject, and the services the jobs run on."""

    def __init__(self, client: httpx.AsyncClient, services: CommandServices) -> None:
        self.client = client
        self.services = services
        self.headers = {"Authorization": f"Bearer {signed_token(KEY, sub=SUB)}"}

    async def get(self, path: str, **params: str) -> httpx.Response:
        response = await self.client.get(path, params=params, headers=self.headers)
        assert response.status_code == 200, (path, response.status_code, response.text)
        return response

    async def command(self, name: str, body: dict[str, Any]) -> Any:
        headers = {**self.headers, "Idempotency-Key": str(new_id())}
        response = await self.client.post(f"/v1/commands/{name}", json=body, headers=headers)
        assert response.status_code == 200, (name, response.status_code, response.text)
        return response.json()

    async def chat(self, body: dict[str, Any]) -> list[Any]:
        headers = {**self.headers, "Idempotency-Key": str(new_id())}
        response = await self.client.post("/v1/chat", json=body, headers=headers)
        assert response.status_code == 200, (response.status_code, response.text)
        return parse_stream(response.content)


async def test_the_aleksi_story_runs_from_seed_to_a_submitted_appeal(
    factory: async_sessionmaker[AsyncSession],
    migrated_database: str,
    stub: JwksStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # `create_app` configures logging with cached loggers, which would leave later tests' log
    # capture without them (as in the chat cassette test).
    monkeypatch.setattr("raindeer.api.app.configure_logging", lambda level: None)
    corpus_llm = corpus_client(SETTINGS)
    try:
        await ingest_fixtures(factory, corpus_llm)
    finally:
        await corpus_llm.aclose()
    seeded_on = datetime.combine(PERSONA.seeded_on, SEED_TIME, UTC)
    services = replace(services_on(factory), clock=FrozenClock(seeded_on))

    # Seed: the subject the token signs in as gets Aleksi's case file.
    user_id = await seed_persona(services, PERSONA, SUB)
    decision = await golden_decision(services, user_id, APPEAL.golden)
    assert CHAT.context is not None
    assert await seeded_ref(services, user_id, PERSONA, CHAT.context) == _decision_ref(decision.id)

    app = create_app(
        Settings(
            database_url=migrated_database,  # type: ignore[arg-type]
            master_key=base64.b64encode(bytes(32)).decode(),  # type: ignore[arg-type]
            oidc_issuer=ISSUER,
            oidc_jwks_url=stub.url,
        )
    )
    app.dependency_overrides[get_command_services] = lambda: services
    chat_llm = chat_cases.replay_client(SETTINGS, CHAT.name)
    app.dependency_overrides[get_chat_models] = lambda: models_of(chat_llm)
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            story = Story(client, services)
            # The token signs in as the seeded user: the decision is theirs (404 otherwise).
            await story.get(f"/v1/decisions/{decision.id}")
            await _explanation(story, user_id, decision.id)
            await _chat_and_accept(story, user_id, decision.id)
            await _appeal(story, user_id, decision.id)
    finally:
        await chat_llm.aclose()
    await _agents_wrote_only_proposals(services, user_id)


def _decision_ref(decision_id: UUID) -> ObjectRef:
    return ObjectRef(type=ObjectType.DECISION, id=decision_id)


async def _explanation(story: Story, user_id: UUID, decision_id: UUID) -> None:
    """The decision explained in the letter's language: ready, a headline, its act cited."""
    locale = PERSONA.locale.value
    result = await story.command(
        "request_explanation", {"decision_id": str(decision_id), "locale": locale}
    )
    (ref,) = result["objects"]
    llm = explain_cases.replay_client(SETTINGS, EXPLAIN_CASE)
    try:
        models = ExplainerModels(llm=llm, embedder=llm, reranker=llm)
        await run_explanation(story.services, models, UUID(ref["id"]), user_id, last_attempt=True)
    finally:
        await llm.aclose()
    view = (await story.get(f"/v1/decisions/{decision_id}/explanation", locale=locale)).json()
    assert view["status"] == "ready", view
    assert view["explanation_id"] == ref["id"]
    modes = view["modes"]
    assert modes["headline"], modes
    cited = _section_citations(modes)
    # A shown legal citation is a stored, verified one.
    assert cited and all(c["citation_id"] is not None for c in cited), modes
    assert HOUSING_ACT in {c["statute_id"] for c in cited}, cited


def _section_citations(value: Any) -> list[dict[str, Any]]:
    """Every section-version citation anywhere in a view's JSON."""
    found: list[dict[str, Any]] = []
    if isinstance(value, dict):
        if value.get("type") == "section_version":
            found.append(value)
        for item in value.values():
            found += _section_citations(item)
    elif isinstance(value, list):
        for item in value:
            found += _section_citations(item)
    return found


async def _chat_and_accept(story: Story, user_id: UUID, decision_id: UUID) -> None:
    """A question about the decision in view: verified claims and the agent's proposal to track
    its appeal deadline, which the user accepts."""
    parts = await story.chat(chat_body(CHAT, _decision_ref(decision_id)))
    check_sequence(parts)
    assert parts[-1].type == "finish", parts[-1]
    answer = parts[-2]
    assert isinstance(answer, AnswerPart)
    data = answer.data
    assert data.kind.value == "answer" and data.referral is None
    assert data.claims
    # Shown claims passed the verifier; each cites a stored legal citation, a row of the letter in
    # view or its deadline (the recorded answer: one case claim on the proposal).
    cited: set[ObjectRef] = set()
    for citation in (c for claim in data.claims for c in claim.citations):
        if citation.type == "section_version":
            assert citation.citation_id is not None, data.claims
        else:
            assert citation.type == "object", data.claims
            cited.add(citation.object)
    in_view = (await story.get(f"/v1/decisions/{decision_id}")).json()
    deadlines = {d["id"] for d in in_view["deadlines"]}
    for ref in cited:
        if ref.type is ObjectType.DEADLINE:
            assert str(ref.id) in deadlines, ref
        else:
            assert ref.type is ObjectType.DECISION, ref
            row = (await story.get(f"/v1/decisions/{ref.id}")).json()
            assert row["document_id"] == in_view["document_id"], ref
    (finding,) = [o for o in data.objects if o.type is ObjectType.FINDING]

    assert await _deadline_statuses(story, decision_id) == {"proposed"}
    await story.command("accept_finding", {"finding_id": str(finding.id)})
    assert await _deadline_statuses(story, decision_id) == {"tracked"}


async def _deadline_statuses(story: Story, decision_id: UUID) -> set[str]:
    decision = (await story.get(f"/v1/decisions/{decision_id}")).json()
    return {d["status"] for d in decision["deadlines"]}


async def _appeal(story: Story, user_id: UUID, decision_id: UUID) -> None:
    """An appeal from the decision, its text drafted and verified, exported, then submitted."""
    golden = APPEAL.golden
    source = {"type": "decision", "id": str(decision_id)}
    created = await story.command(
        "create_draft",
        {"type": APPEAL.spec.type.value, "source_object": source, "language": golden.language},
    )
    draft_id = created["objects"][0]["id"]
    if golden.choices:
        fields = {"draft_id": draft_id, "fields": dict(golden.choices)}
        await story.command("update_draft_fields", fields)
    await story.command("generate_draft_text", {"draft_id": draft_id})
    # The tracked deadline is in what the drafter reads: the story has its own cassette.
    llm = draft_cases.replay_story_client(SETTINGS)
    try:
        models = ExplainerModels(llm=llm, embedder=llm, reranker=llm)
        await run_draft_text(story.services, models, UUID(draft_id), user_id, last_attempt=True)
    finally:
        await llm.aclose()
    draft = (await story.get(f"/v1/drafts/{draft_id}")).json()
    assert draft["type"] == "appeal"
    assert draft["text_status"] == "ready", draft
    cited = _section_citations(draft)
    assert cited and all(c["citation_id"] is not None for c in cited), draft
    assert HOUSING_ACT in {c["statute_id"] for c in cited}, cited

    # Both exports carry the stored body's first line.
    title = draft["body"].splitlines()[0]
    docx = await story.get(f"/v1/drafts/{draft_id}/export", format="docx")
    assert docx.headers["content-type"] == EXPORT_MIME[ExportFormat.DOCX]
    with zipfile.ZipFile(io.BytesIO(docx.content)) as archive:
        assert title in archive.read("word/document.xml").decode("utf-8")
    pdf = await story.get(f"/v1/drafts/{draft_id}/export", format="pdf")
    assert pdf.headers["content-type"] == EXPORT_MIME[ExportFormat.PDF]
    assert title in PdfDocument(pdf.content)[0].get_textpage().get_text_range()

    for status in ("ready", "submitted"):
        await story.command("advance_draft_status", {"draft_id": draft_id, "status": status})
    assert (await story.get(f"/v1/drafts/{draft_id}")).json()["status"] == "submitted"


async def _agents_wrote_only_proposals(services: CommandServices, user_id: UUID) -> None:
    """After the seed, each write is a command with its actor: the chat agent only proposes
    (`track_deadline` in propose mode), the user accepts, and the jobs record as system."""
    async with services.session_factory() as session:
        events = await EventRepository(session, user_id).list()
    commands = [e.command for e in events]
    story = [(e.command, e.actor_kind) for e in events[commands.index("request_explanation") :]]
    assert story == [
        ("request_explanation", USER),
        ("record_explanation", SYSTEM),
        ("post_chat_message", USER),
        ("track_deadline", AGENT),
        ("record_chat_answer", SYSTEM),
        ("accept_finding", USER),
        ("track_deadline", USER),
        ("create_draft", USER),
        *([("update_draft_fields", USER)] if APPEAL.golden.choices else []),
        ("generate_draft_text", USER),
        ("record_draft_text", SYSTEM),
        ("advance_draft_status", USER),
        ("advance_draft_status", USER),
    ], story
