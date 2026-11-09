"""The explainer's recorded runs (task 7.12): every golden Kela decision of the seeded personas
explained in its persona's locale, one cassette per decision.

`just record-explain` ingests the corpus fixtures into the test database
(RAINDEER_TEST_DATABASE_URL), their chunks embedded from the corpus-sync cassette, seeds the
personas, and runs the explainer job on each decision against the live gateway, writing
evals/fixtures/llm/agents/explain/<persona>-<benefit>-<period start>.json.gz (compressed: the
judge calls repeat their passages); all in one transaction that is rolled back. `--live` runs
without writing. pytest replays the same steps (tests/agents/test_agents_explainer_cassettes.py),
so a request body is the same on every run: the views read on each persona's seeding day, and the
case file's ids reach the model as handles.
"""

import argparse
import asyncio
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit
from uuid import UUID

from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.agents.explainer import ExplainerModels
from raindeer.commands import registry
from raindeer.commands._explanations import PROMPT_VERSION
from raindeer.commands._framework import (
    Actor,
    CommandServices,
    FrozenClock,
    InMemoryJobQueue,
    dispatch,
)
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.corpus.__main__ import EMBED_CASSETTE
from raindeer.corpus.__main__ import RERECORD_HINT as CORPUS_RERECORD_HINT
from raindeer.db.repositories import CitationRepository, DecisionRepository, ExplanationRepository
from raindeer.domain.ids import new_id
from raindeer.domain.models import Citation, Decision, Explanation
from raindeer.domain.statuses import DecisionStatus
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.runner import ensure_empty, ingest_fixtures
from raindeer.evals.seed import SEED_TIME, Persona, load_persona, seed_persona
from raindeer.llm.aliases import LOCAL_EXTERNAL_ALIASES
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.queries._view import open_view
from raindeer.security.keys import EnvKeyProvider
from raindeer.storage.memory import InMemoryDocumentStore
from raindeer.worker.explanations import run_explanation

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "explain"
RERECORD_HINT: Final = "rerun `just record-explain` against a live gateway"
ALEMBIC_INI: Final = REPO_DIR / "backend" / "alembic.ini"
# The personas with golden Kela decisions (evals/personas); Iida has none.
PERSONAS: Final = ("aleksi", "jari", "mikael", "sanna")
# A fixed test key: the run's case files live only in a transaction that is rolled back.
KEY_PROVIDER: Final = EnvKeyProvider(b"\x7a" * 32)


@dataclass(frozen=True)
class ExplainedCase:
    """One golden decision's run: its explanation as stored, and the citations it stored."""

    name: str
    persona: Persona
    decision: Decision
    explanation: Explanation
    citations: tuple[Citation, ...]


type ClientFor = Callable[[str], LlmClient]


def case_name(persona: Persona, decision: Decision) -> str:
    assert decision.benefit is not None
    start = decision.period.start if decision.period is not None else decision.decision_date
    return f"{persona.persona}-{decision.benefit.value}-{start}"


def cassette_path(name: str) -> Path:
    return CASSETTES_DIR / f"{name}.json.gz"


def services_on(factory: async_sessionmaker[AsyncSession]) -> CommandServices:
    return CommandServices(
        session_factory=factory,
        key_provider=KEY_PROVIDER,
        document_store=InMemoryDocumentStore(),
        jobs=InMemoryJobQueue(),
        clock=FrozenClock(datetime(2026, 1, 1, 9, tzinfo=UTC)),
        registry=registry,
    )


async def explain_persona(
    services: CommandServices,
    persona: Persona,
    client_for: ClientFor,
    *,
    on_case: Callable[[ExplainedCase], None] | None = None,
) -> list[ExplainedCase]:
    """Seed the persona, then request and explain each of its decisions in force, in the
    persona's locale, on its seeding day. `client_for(name)` gives each decision's client."""
    user_id = await seed_persona(services, persona, f"TEST-explain-{persona.persona}")
    on_day = replace(
        services, clock=FrozenClock(datetime.combine(persona.seeded_on, SEED_TIME, UTC))
    )
    async with open_view(on_day, user_id) as view:
        decisions = [
            d
            for d in await view.repo(DecisionRepository).list()
            if d.status in {DecisionStatus.ACTIVE, DecisionStatus.SUPERSEDED}
        ]
    cases = []
    for decision in decisions:
        name = case_name(persona, decision)
        explanation_id = await _request(on_day, user_id, decision, persona)
        llm = client_for(name)
        try:
            models = ExplainerModels(llm=llm, embedder=llm, reranker=llm)
            await run_explanation(on_day, models, explanation_id, user_id, last_attempt=True)
        finally:
            await llm.aclose()
        case = await _read(on_day, user_id, explanation_id, name, persona, decision)
        if on_case is not None:
            on_case(case)
        cases.append(case)
    return cases


async def _request(
    services: CommandServices, user_id: UUID, decision: Decision, persona: Persona
) -> UUID:
    result = await dispatch(
        services,
        "request_explanation",
        {"decision_id": str(decision.id), "locale": persona.locale.value},
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
    )
    return result.objects[0].id


async def _read(
    services: CommandServices,
    user_id: UUID,
    explanation_id: UUID,
    name: str,
    persona: Persona,
    decision: Decision,
) -> ExplainedCase:
    async with open_view(services, user_id) as view:
        explanation = await view.repo(ExplanationRepository).get(explanation_id)
        citations = await view.repo(CitationRepository).list()
    assert explanation is not None and explanation.prompt_version == PROMPT_VERSION
    owned = tuple(c for c in citations if c.owner.id == explanation_id)
    return ExplainedCase(name, persona, decision, explanation, owned)


def replay_client(settings: Settings, name: str) -> LlmClient:
    transport = ReplayTransport("replay", cassette_path(name), rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def corpus_client(settings: Settings) -> LlmClient:
    """The corpus chunks always replay corpus-sync's cassette."""
    transport = ReplayTransport("replay", EMBED_CASSETTE, rerecord_hint=CORPUS_RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def replay_settings(database_url: str = "postgresql://unused@127.0.0.1:1/unused") -> Settings:
    """A replay needs no gateway: placeholders."""
    return Settings(
        database_url=SecretStr(database_url),
        llm_base_url="http://gateway.replay.invalid",
        llm_api_key=SecretStr("replay-only-not-a-key"),
        llm_external_aliases=LOCAL_EXTERNAL_ALIASES,
    )


# --- the command line ----------------------------------------------------------------------------


class _Refused(Exception):
    pass


def _test_database_url() -> str:
    url = os.environ.get("RAINDEER_TEST_DATABASE_URL")
    if not url:
        raise _Refused("RAINDEER_TEST_DATABASE_URL is not set (see infra/compose/.env.example)")
    # The same guard as the tests: the run writes, then rolls back.
    name = urlsplit(url).path.lstrip("/")
    if not name.endswith("_test"):
        raise _Refused(f"RAINDEER_TEST_DATABASE_URL must name a *_test database, not {name!r}")
    return url


def _migrate(database_url: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")


def _print(case: ExplainedCase) -> None:
    explanation = case.explanation
    if explanation.content is None:
        reason = explanation.failure_reason.value if explanation.failure_reason else "-"
        print(f"{case.name}: {explanation.status.value} ({reason})", flush=True)
        return
    content = explanation.content
    kept = sum(1 for _ in content.claims())
    print(
        f"{case.name}: {explanation.status.value}, {kept} claims kept, "
        f"{explanation.removed_claims} removed, {len(case.citations)} legal citations, "
        f"unresolved {list(content.unresolved_legal_basis)}",
        flush=True,
    )


async def _run(settings: Settings, database_url: str, mode: LlmReplayMode, names: set[str]) -> int:
    corpus_llm = corpus_client(settings)

    def client_for(name: str) -> LlmClient:
        # With `--case`, the other cases replay their cassettes.
        case_mode: LlmReplayMode = mode if not names or name in names else "replay"
        cassette = None if case_mode == "live" else cassette_path(name)
        transport = ReplayTransport(case_mode, cassette, rerecord_hint=RERECORD_HINT)
        return LlmClient.from_settings(settings, transport=transport)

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
                for persona in PERSONAS:
                    cases = await explain_persona(
                        services, load_persona(persona), client_for, on_case=_print
                    )
                    failed += sum(1 for c in cases if c.explanation.content is None)
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
    return failed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-explain",
        description="Explain the golden Kela decisions against the live gateway (task 7.12).",
    )
    parser.add_argument(
        "--case", action="append", help="record only this case, e.g. aleksi-yleistuki-2026-05-01"
    )
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-explain: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"record-explain: {error}", file=sys.stderr)
        return 2
    _migrate(database_url)
    mode: LlmReplayMode = "live" if args.live else "record"
    failed = asyncio.run(_run(settings, database_url, mode, set(args.case or ())))
    # A failed explanation is reported, not an error: the cassette pins it.
    if failed:
        print(f"record-explain: {failed} explanation(s) not ready", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
