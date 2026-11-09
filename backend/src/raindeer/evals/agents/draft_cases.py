"""The drafter's recorded runs (task 7.14): every golden case of the draft specs with drafted
fields (appeal, reconsideration request, change report), one cassette per case.

`just record-draft` ingests the corpus fixtures into the test database
(RAINDEER_TEST_DATABASE_URL), their chunks embedded from the corpus-sync cassette, and for each
case seeds its persona afresh, starts the draft from the case's decision in the case's language,
makes the case's choices, asks for the text and runs the drafter job against the live gateway,
writing evals/fixtures/llm/agents/draft/<type>-<document>.json.gz; all in one transaction that is
rolled back. `--live` runs without writing. pytest replays the same steps
(tests/agents/test_agents_drafter_cassettes.py), so a request body is the same on every run.

`just record-draft --story` records only the Aleksi story's appeal (task 7.17): the same case, but
drafted after the user tracks the decision's appeal deadline, as the story does, which changes
what `get_decision` gives the drafter. It is written to evals/fixtures/llm/agents/story/ and
replayed by tests/integration/test_phase7_flow.py.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.agents.explainer import ExplainerModels
from raindeer.commands._draft_text import drafted_fields
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.db.repositories import (
    CitationRepository,
    DeadlineRepository,
    DecisionRepository,
    DocumentRepository,
    DraftRepository,
)
from raindeer.domain.ids import new_id
from raindeer.domain.models import Citation, Decision, Draft
from raindeer.domain.statuses import DeadlineStatus, DraftTextStatus
from raindeer.drafts.catalog import DraftSpec, GoldenCase, draft_specs
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    services_on,
)
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.runner import ensure_empty, ingest_fixtures
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.queries._view import open_view
from raindeer.worker.drafts import run_draft_text

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "draft"
RERECORD_HINT: Final = "rerun `just record-draft` against a live gateway"
STORY_CASE: Final = "appeal-aleksi-housing-allowance-revised"
STORY_CASSETTE: Final = (
    REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "story" / f"{STORY_CASE}-tracked.json.gz"
)
STORY_RERECORD_HINT: Final = "rerun `just record-draft --story` against a live gateway"


@dataclass(frozen=True)
class DraftCase:
    name: str
    spec: DraftSpec
    golden: GoldenCase


@dataclass(frozen=True)
class DraftedCase:
    """One case's run: the draft as stored, its source decision, and the citations it stored."""

    case: DraftCase
    user_id: UUID
    decision: Decision
    draft: Draft
    citations: tuple[Citation, ...]


def draft_cases() -> list[DraftCase]:
    """The golden cases of every spec with a drafted field, in the specs' order."""
    cases = []
    for spec in draft_specs().values():
        if not drafted_fields(spec):
            continue
        for golden in spec.golden_cases:
            assert golden.document is not None, "a drafted letter starts from a decision"
            cases.append(DraftCase(f"{spec.type.value}-{golden.document}", spec, golden))
    return cases


def cassette_path(name: str) -> Path:
    return CASSETTES_DIR / f"{name}.json.gz"


async def golden_decision(services: CommandServices, user_id: UUID, golden: GoldenCase) -> Decision:
    """The seeded decision a golden case names. Documents are seeded in the persona's order, so
    the n-th stored document (ids sort by time) is the persona's n-th."""
    persona = load_persona(golden.persona)
    async with open_view(services, user_id) as view:
        documents = sorted(await view.repo(DocumentRepository).list(), key=lambda d: d.id)
        decisions = await view.repo(DecisionRepository).list()
    document_id = documents[persona.documents.index(str(golden.document))].id
    (decision,) = [
        d
        for d in decisions
        if d.document_id == document_id
        and (golden.period_start is None or (d.period and d.period.start == golden.period_start))
    ]
    return decision


async def draft_case(
    services: CommandServices, case: DraftCase, llm: LlmClient, *, tracked: bool = False
) -> DraftedCase:
    """Seed the persona, start the draft, make the case's choices, ask for the text and run the
    drafter job on the persona's seeding day. `tracked`: the user tracks the decision's proposed
    deadlines first, as in the Aleksi story."""
    persona = load_persona(case.golden.persona)
    user_id = await seed_persona(services, persona, f"TEST-draft-{case.name}")
    on_day = on_seeding_day(services, persona)
    decision = await golden_decision(on_day, user_id, case.golden)
    if tracked:
        await track_letter_deadlines(on_day, user_id, decision)
    source = {"type": "decision", "id": str(decision.id)}
    created = await _user(
        on_day,
        user_id,
        "create_draft",
        {"type": case.spec.type.value, "source_object": source, "language": case.golden.language},
    )
    draft_id = created.objects[0].id
    if case.golden.choices:
        fields = {"draft_id": str(draft_id), "fields": dict(case.golden.choices)}
        await _user(on_day, user_id, "update_draft_fields", fields)
    await _user(on_day, user_id, "generate_draft_text", {"draft_id": str(draft_id)})
    models = ExplainerModels(llm=llm, embedder=llm, reranker=llm)
    await run_draft_text(on_day, models, draft_id, user_id, last_attempt=True)
    async with open_view(on_day, user_id) as view:
        draft = await view.repo(DraftRepository).get(draft_id)
        citations = await view.repo(CitationRepository).list()
    assert draft is not None
    owned = tuple(c for c in citations if c.owner.id == draft_id)
    return DraftedCase(case, user_id, decision, draft, owned)


async def track_letter_deadlines(
    services: CommandServices, user_id: UUID, decision: Decision
) -> list[UUID]:
    """Track the proposed deadlines of the decision's letter (its rows share one, task 4.5)."""
    async with open_view(services, user_id) as view:
        rows = {
            d.id
            for d in await view.repo(DecisionRepository).list()
            if d.document_id == decision.document_id
        }
        deadlines = [
            d.id
            for d in await view.repo(DeadlineRepository).list()
            if d.source_decision_id in rows and d.status is DeadlineStatus.PROPOSED
        ]
    # One per letter today; more would no longer be the one deadline the story's finding tracks.
    assert len(deadlines) == 1, f"expected the letter's one proposed deadline, got {deadlines}"
    for deadline_id in deadlines:
        await _user(services, user_id, "track_deadline", {"deadline_id": str(deadline_id)})
    return deadlines


async def _user(
    services: CommandServices, user_id: UUID, command: str, input: dict[str, Any]
) -> Any:
    return await dispatch(
        services,
        command,
        input,
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )


def replay_client(settings: Settings, name: str) -> LlmClient:
    transport = ReplayTransport("replay", cassette_path(name), rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def replay_story_client(settings: Settings) -> LlmClient:
    transport = ReplayTransport("replay", STORY_CASSETTE, rerecord_hint=STORY_RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


# --- the command line ----------------------------------------------------------------------------


def _print(drafted: DraftedCase) -> None:
    draft = drafted.draft
    if draft.text_status is not DraftTextStatus.READY or draft.drafted is None:
        reason = draft.text_failure_reason.value if draft.text_failure_reason else "-"
        print(f"{drafted.case.name}: {draft.text_status.value} ({reason})", flush=True)
        return
    kept = {name: len(field.claims) for name, field in draft.drafted.fields.items()}
    print(
        f"{drafted.case.name}: ready, claims kept {kept}, "
        f"{draft.drafted.removed_claims} removed, {len(drafted.citations)} legal citations",
        flush=True,
    )


async def _run(
    settings: Settings, database_url: str, mode: LlmReplayMode, names: set[str], story: bool
) -> int:
    corpus_llm = corpus_client(settings)
    engine = create_async_engine(
        Settings(database_url=SecretStr(database_url)).sqlalchemy_url,
        poolclass=NullPool,
        hide_parameters=True,
    )
    failed = 0
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                factory = async_sessionmaker(
                    bind=connection,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                    class_=AsyncSession,
                )
                await ensure_empty(factory)
                print("ingesting the corpus fixtures …", flush=True)
                await ingest_fixtures(factory, corpus_llm)
                services = services_on(factory)
                for case in draft_cases():
                    if story and case.name != STORY_CASE:
                        continue
                    # With `--case`, the other cases replay their cassettes.
                    case_mode: LlmReplayMode = mode if not names or case.name in names else "replay"
                    cassette: Path | None = None
                    if case_mode != "live":
                        cassette = STORY_CASSETTE if story else cassette_path(case.name)
                    hint = STORY_RERECORD_HINT if story else RERECORD_HINT
                    transport = ReplayTransport(case_mode, cassette, rerecord_hint=hint)
                    llm = LlmClient.from_settings(settings, transport=transport)
                    try:
                        drafted = await draft_case(services, case, llm, tracked=story)
                    finally:
                        await llm.aclose()
                    _print(drafted)
                    failed += drafted.draft.text_status is not DraftTextStatus.READY
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
    return failed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-draft",
        description="Draft the golden cases' letters against the live gateway (task 7.14).",
    )
    parser.add_argument(
        "--case", action="append", help="record only this case, e.g. appeal-aleksi-yleistuki"
    )
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    parser.add_argument(
        "--story",
        action="store_true",
        help="record only the Aleksi story's appeal, after tracking its deadline (task 7.17)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-draft: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"record-draft: {error}", file=sys.stderr)
        return 2
    _migrate(database_url)
    mode: LlmReplayMode = "live" if args.live else "record"
    failed = asyncio.run(_run(settings, database_url, mode, set(args.case or ()), args.story))
    # A failed text is reported, not an error: the cassette pins it.
    if failed:
        print(f"record-draft: {failed} draft(s) not ready", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
