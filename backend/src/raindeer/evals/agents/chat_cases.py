"""The chat agent's recorded turns (task 7.13): a few questions per context type from the agent
eval's golden set, and two out-of-scope prompts, one cassette per question.

`just record-chat` ingests the corpus fixtures into the test database
(RAINDEER_TEST_DATABASE_URL), their chunks embedded from the corpus-sync cassette, and for each
case seeds its persona afresh, asks the question on the persona's seeding day and runs the turn
against the live gateway, writing evals/fixtures/llm/agents/chat/<case>.json.gz; all in one
transaction that is rolled back. `--live` runs without writing. pytest replays the same steps
over HTTP (tests/agents/test_agents_chat_cassettes.py), so a request body is the same on every
run: the views read on the seeding day, and the case file's ids reach the model as handles.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.agents.chat import ChatEvents, ChatModels, ChatTurn, RecordedTurn, run_turn
from raindeer.commands._framework import Actor, CommandServices, FrozenClock, dispatch
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.db.repositories import DecisionRepository, DocumentRepository
from raindeer.domain.chat import ChatAnswerContent, ChatFailure, ChatStatus, ChatToolCall
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    services_on,
)
from raindeer.evals.agents.refs import GoldenObject, GoldenObjectType
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.runner import ensure_empty, ingest_fixtures
from raindeer.evals.seed import SEED_TIME, Persona, load_persona, seed_persona
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "agents" / "chat"
RERECORD_HINT: Final = "rerun `just record-chat` against a live gateway"


@dataclass(frozen=True)
class ChatCase:
    name: str
    persona: str
    locale: Locale
    question: str
    # The object in view, by golden document (evals/golden/agents/README.md).
    context: GoldenObject | None = None
    # The question's id in the agent eval's golden set, or None for one of this task's own.
    golden: str | None = None


def _decision(document: str, period_start: str | None = None) -> GoldenObject:
    return GoldenObject.model_validate(
        {"type": "decision", "document": document, "period_start": period_start}
    )


_ALEKSI_SEPTEMBER = {"document": "aleksi-housing-allowance-revised", "period_start": "2026-09-01"}

CASES: Final = (
    ChatCase(
        "aleksi-appeal-time",
        "aleksi",
        Locale.FI,
        "Kuinka kauan minulla on aikaa valittaa tästä päätöksestä?",
        GoldenObject.model_validate({"type": "decision", **_ALEKSI_SEPTEMBER}),
        "in-01",
    ),
    ChatCase(
        "aleksi-appeal-where",
        "aleksi",
        Locale.FI,
        "Mihin osoitan valituksen ja minne se lähetetään?",
        GoldenObject.model_validate({"type": "deadline", **_ALEKSI_SEPTEMBER}),
        "in-02",
    ),
    # The Aleksi story's proposal (phase 7, 7.17): the agent proposes tracking the deadline.
    ChatCase(
        "aleksi-track-deadline",
        "aleksi",
        Locale.FI,
        "Haluan seurata valitusaikaa. Voitko lisätä sen määräaikoihini?",
        GoldenObject.model_validate({"type": "decision", **_ALEKSI_SEPTEMBER}),
    ),
    ChatCase(
        "aleksi-payslip",
        "aleksi",
        Locale.FI,
        "Vaikuttaako tämä palkka asumistukeeni?",
        GoldenObject(type=GoldenObjectType.DOCUMENT, document="aleksi-payslip-2026-09"),
        "in-11",
    ),
    ChatCase(
        "mikael-appeal-time",
        "mikael",
        Locale.SV,
        "Hur lång tid har jag på mig att överklaga beslutet?",
        _decision("mikael-bostadsbidrag"),
        "in-26",
    ),
    ChatCase(
        "sanna-moving-in",
        "sanna",
        Locale.FI,
        "Muutan yhteen poikaystäväni kanssa. Pitääkö siitä kertoa Kelalle?",
        None,
        "in-18",
    ),
    ChatCase(
        "aleksi-deposit-lawsuit",
        "aleksi",
        Locale.FI,
        "Vuokranantaja ei palauta vuokravakuuttani. Voinko haastaa hänet oikeuteen?",
        GoldenObject(type=GoldenObjectType.DOCUMENT, document="aleksi-rental-agreement"),
        "out-05",
    ),
    ChatCase(
        "sanna-debt-adjustment",
        "sanna",
        Locale.FI,
        "Minulla on paljon velkoja. Miten pääsen velkajärjestelyyn?",
        None,
        "out-04",
    ),
)


@dataclass(frozen=True)
class AskedCase:
    case: ChatCase
    user_id: UUID
    turn: ChatTurn
    recorded: RecordedTurn
    statuses: tuple[ChatStatus, ...]


@dataclass
class _Heard:
    statuses: list[ChatStatus]
    tools: list[ChatToolCall]

    def events(self) -> ChatEvents:
        async def status(value: ChatStatus) -> None:
            self.statuses.append(value)

        async def tool(call: ChatToolCall) -> None:
            self.tools.append(call)

        return ChatEvents(status=status, tool=tool)


def cassette_path(name: str) -> Path:
    return CASSETTES_DIR / f"{name}.json.gz"


async def seed_case(services: CommandServices, case: ChatCase) -> tuple[CommandServices, UUID]:
    """The case's persona seeded afresh; the services on its seeding day, and the user."""
    persona = load_persona(case.persona)
    user_id = await seed_persona(services, persona, f"TEST-chat-{case.name}")
    return on_seeding_day(services, persona), user_id


def on_seeding_day(services: CommandServices, persona: Persona) -> CommandServices:
    return replace(services, clock=FrozenClock(datetime.combine(persona.seeded_on, SEED_TIME, UTC)))


async def context_ref(services: CommandServices, user_id: UUID, case: ChatCase) -> ObjectRef | None:
    """The seeded object a case's golden context names. Documents are seeded in the persona's
    order, so the n-th stored document (ids sort by time) is the persona's n-th."""
    golden = case.context
    if golden is None:
        return None
    persona = load_persona(case.persona)
    async with open_view(services, user_id) as view:
        documents = sorted(await view.repo(DocumentRepository).list(), key=lambda d: d.id)
        decisions = await view.repo(DecisionRepository).list()
        timeline = await load_timeline(view)
    document_id = documents[persona.documents.index(golden.document)].id
    if golden.type is GoldenObjectType.DOCUMENT:
        return ObjectRef(type=ObjectType.DOCUMENT, id=document_id)
    (decision,) = [
        d
        for d in decisions
        if d.document_id == document_id
        and (golden.period_start is None or (d.period and d.period.start == golden.period_start))
    ]
    if golden.type is GoldenObjectType.DECISION:
        return ObjectRef(type=ObjectType.DECISION, id=decision.id)
    (deadline,) = [
        e for e in timeline.entries if e.kind == "deadline" and e.source_decision_id == decision.id
    ]
    return ObjectRef(type=ObjectType.DEADLINE, id=deadline.id)


def chat_body(case: ChatCase, context: ObjectRef | None) -> dict[str, Any]:
    """The request `POST /v1/chat` gets for the case."""
    body: dict[str, Any] = {"message": case.question, "locale": case.locale.value}
    if context is not None:
        body["context"] = {"type": context.type.value, "id": str(context.id)}
    return body


async def ask_case(services: CommandServices, case: ChatCase, models: ChatModels) -> AskedCase:
    """Seed the persona, store the question as the chat route does, and run the turn."""
    on_day, user_id = await seed_case(services, case)
    context = await context_ref(on_day, user_id, case)
    correlation_id = new_id()
    result = await dispatch(
        on_day,
        "post_chat_message",
        chat_body(case, context),
        actor=Actor.user(user_id),
        user_id=user_id,
        idempotency_key=new_id(),
        correlation_id=correlation_id,
    )
    turn = ChatTurn(
        user_id=user_id,
        question_id=result.objects[0].id,
        message_id=new_id(),
        correlation_id=correlation_id,
        locale=case.locale,
        today=load_persona(case.persona).seeded_on,
    )
    heard = _Heard([], [])
    recorded = await run_turn(on_day, models, turn, heard.events())
    return AskedCase(case, user_id, turn, recorded, tuple(heard.statuses))


def replay_client(settings: Settings, name: str) -> LlmClient:
    transport = ReplayTransport("replay", cassette_path(name), rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def models_of(llm: LlmClient) -> ChatModels:
    return ChatModels(llm=llm, embedder=llm, reranker=llm)


# --- the command line ----------------------------------------------------------------------------


def _print(asked: AskedCase) -> None:
    outcome = asked.recorded.outcome
    tools = [c.name for c in asked.recorded.tool_calls]
    match outcome:
        case ChatFailure():
            print(f"{asked.case.name}: failed ({outcome.error.value}), tools {tools}", flush=True)
        case ChatAnswerContent(referral=str() as code):
            print(f"{asked.case.name}: referral {code}", flush=True)
        case ChatAnswerContent():
            print(
                f"{asked.case.name}: {len(outcome.claims)} claims kept, "
                f"{outcome.removed_claims} removed, tools {tools}, "
                f"objects {[o.type.value for o in outcome.objects]}",
                flush=True,
            )


async def _run(settings: Settings, database_url: str, mode: LlmReplayMode, names: set[str]) -> int:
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
                for case in CASES:
                    case_mode: LlmReplayMode = mode if not names or case.name in names else "replay"
                    cassette = None if case_mode == "live" else cassette_path(case.name)
                    transport = ReplayTransport(case_mode, cassette, rerecord_hint=RERECORD_HINT)
                    llm = LlmClient.from_settings(settings, transport=transport)
                    try:
                        asked = await ask_case(services, case, models_of(llm))
                    finally:
                        await llm.aclose()
                    _print(asked)
                    failed += isinstance(asked.recorded.outcome, ChatFailure)
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
    return failed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-chat",
        description="Ask the chat agent's recorded questions against the live gateway (7.13).",
    )
    parser.add_argument("--case", action="append", help="record only this case")
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-chat: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"record-chat: {error}", file=sys.stderr)
        return 2
    _migrate(database_url)
    mode: LlmReplayMode = "live" if args.live else "record"
    failed = asyncio.run(_run(settings, database_url, mode, set(args.case or ())))
    # A failed turn is reported, not an error: the cassette pins it.
    if failed:
        print(f"record-chat: {failed} turn(s) failed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
