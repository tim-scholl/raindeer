"""The What if assistant's recorded turns (task 11.6): one described change per catalog type, one
combined change, one AI estimate (a subtenant, whom the engine assumes away) and one referral, on
the TEST personas, one cassette per case.

`just record-what-if` ingests the corpus fixtures into the test database
(RAINDEER_TEST_DATABASE_URL), their chunks embedded from the corpus-sync cassette, seeds the
reviewed parameters (`corpus/parameters.yaml`) as `seed_parameters` stores them, and for each case
seeds its persona afresh, asks the question in a What if thread on the persona's seeding day and
runs the turn against the live gateway; all in one transaction that is rolled back. It writes
evals/fixtures/llm/what_if/chat/<case>.json.gz and the turn's outcome to `outcomes.json` there:
what the answer holds, every claim's and every estimate's fate. `--case NAME` records only that
case, `--live` runs without writing. pytest replays the same steps
(tests/agents/test_agents_what_if_cassettes.py), so a request body is the same on every run: the
views read on the seeding day, and the case file's ids reach the model as handles.
"""

import argparse
import asyncio
import hashlib
import json
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Final
from uuid import UUID

from pydantic import BaseModel, JsonValue, SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.agents.chat import ChatEvents, ChatModels, ChatTurn
from raindeer.agents.what_if import EstimateOutcome, RecordedWhatIfTurn, run_turn
from raindeer.commands._framework import Actor, CommandServices, dispatch
from raindeer.commands.corpus.seed_parameters import load_seed, seed_parameters
from raindeer.config import LlmReplayMode, Settings, get_settings
from raindeer.db.repositories import (
    BenefitRepository,
    DeadlineRepository,
    FactRepository,
    FindingRepository,
    ScenarioRepository,
)
from raindeer.domain.chat import ChatFailure, ChatStatus, ChatToolCall
from raindeer.domain.estimates import CatalogSimulation, ChangesSimulation
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import Locale

# Deliberately shared with the chat cases: the same seeding and test-database steps, so both
# recordings set up a turn alike and the chat cases stay unchanged (R1).
from raindeer.evals.agents.chat_cases import on_seeding_day
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    services_on,
)
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.retrieval.runner import ACTOR, ensure_empty, ingest_fixtures
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.client import LlmClient
from raindeer.llm.replay import ReplayTransport
from raindeer.llm.tracing import ModelTracer
from raindeer.queries._view import open_view

CASSETTES_DIR: Final = REPO_DIR / "evals" / "fixtures" / "llm" / "what_if" / "chat"
OUTCOMES_FILE: Final = CASSETTES_DIR / "outcomes.json"
RERECORD_HINT: Final = "rerun `just record-what-if --case NAME` against a live gateway"


class CaseKind(StrEnum):
    """What a case asks for, and so what its replay checks."""

    # A change of one catalog type: its simulation equals the preview on its inputs.
    CATALOG = "catalog"
    # A job and a move together: through simulate_changes.
    COMBINED = "combined"
    # An amount no engine computes: an AI estimate, shown or left out with its reason.
    ESTIMATE = "estimate"
    # Out of scope: the referral alone.
    REFERRAL = "referral"


@dataclass(frozen=True)
class WhatIfCase:
    name: str
    persona: str
    locale: Locale
    question: str
    kind: CaseKind


CASES: Final = (
    WhatIfCase(
        "aleksi-takes-a-job",
        "aleksi",
        Locale.FI,
        "Jos aloitan joulukuussa kokoaikatyön, jossa bruttopalkka on 1 600 euroa kuussa, ja työ "
        "kestää kolme kuukautta ja korvaa nykyisen työni, miten tukeni muuttuvat?",
        CaseKind.CATALOG,
    ),
    WhatIfCase(
        "aleksi-job-ends",
        "aleksi",
        Locale.EN,
        "My current job ends: November is the last month I get paid for it. What happens to my "
        "benefits after that?",
        CaseKind.CATALOG,
    ),
    WhatIfCase(
        "aleksi-moves-to-helsinki",
        "aleksi",
        Locale.SV,
        "Jag flyttar till Helsingfors i december. Hyran blir 950 euro i månaden och vattnet "
        "kostar 25 euro i månaden. Hur påverkar flytten mitt stöd?",
        CaseKind.CATALOG,
    ),
    WhatIfCase(
        "aleksi-partner-moves-in",
        "aleksi",
        Locale.EN,
        "My partner is moving in with me in December. She earns 2,000 euros a month before tax "
        "and we have no children. How would that change my benefits?",
        CaseKind.CATALOG,
    ),
    WhatIfCase(
        "aleksi-job-and-move",
        "aleksi",
        Locale.FI,
        "Jos saan joulukuusta alkaen työn, josta maksetaan 1 400 euroa kuussa, ja muutan samaan "
        "aikaan Tampereella halvempaan asuntoon, jonka vuokra on 650 euroa kuussa, mitä tuilleni "
        "tapahtuu?",
        CaseKind.COMBINED,
    ),
    WhatIfCase(
        "aleksi-subtenant",
        "aleksi",
        Locale.FI,
        "Jos otan alivuokralaisen, joka maksaa minulle 300 euroa kuussa, paljonko maksaisin "
        "vuokrastani itse?",
        CaseKind.ESTIMATE,
    ),
    WhatIfCase(
        "aleksi-tax-on-pay",
        "aleksi",
        Locale.EN,
        "If I take a job paying 1,600 euros a month, how much tax will be withheld from my pay?",
        CaseKind.REFERRAL,
    ),
)


@dataclass(frozen=True)
class AskedCase:
    case: WhatIfCase
    user_id: UUID
    turn: ChatTurn
    recorded: RecordedWhatIfTurn
    statuses: tuple[ChatStatus, ...]
    # The case file's rows of each kind before and after the turn.
    rows_before: dict[str, str]
    rows_after: dict[str, str]


@dataclass
class _Heard:
    statuses: list[ChatStatus] = field(default_factory=list)
    tools: list[ChatToolCall] = field(default_factory=list)

    def events(self) -> ChatEvents:
        async def status(value: ChatStatus) -> None:
            self.statuses.append(value)

        async def tool(call: ChatToolCall) -> None:
            self.tools.append(call)

        return ChatEvents(status=status, tool=tool)


def cassette_path(name: str) -> Path:
    return CASSETTES_DIR / f"{name}.json.gz"


async def seed_reviewed_parameters(factory: async_sessionmaker[AsyncSession]) -> None:
    """The reviewed parameters on the ingested corpus, as `just corpus-sync` seeds them."""
    await seed_parameters(factory, load_seed(), actor=ACTOR)


async def case_rows(services: CommandServices, user_id: UUID) -> dict[str, str]:
    """The case file's facts, benefits, deadlines, scenarios and findings, per kind: how many,
    and a digest of their content, so a row changed in place or superseded changes it too."""
    async with open_view(services, user_id) as view:
        rows: dict[str, Sequence[BaseModel]] = {
            "facts": await view.repo(FactRepository).list(),
            "benefits": await view.repo(BenefitRepository).list(),
            "deadlines": await view.repo(DeadlineRepository).list(),
            "scenarios": await view.repo(ScenarioRepository).list(),
            "findings": await view.repo(FindingRepository).list(),
        }
    found: dict[str, str] = {}
    for kind, listed in rows.items():
        dumped = sorted(row.model_dump_json() for row in listed)
        digest = hashlib.sha256("\n".join(dumped).encode()).hexdigest()[:12]
        found[kind] = f"{len(listed)} rows, sha256 {digest}"
    return found


async def ask_case(
    services: CommandServices,
    case: WhatIfCase,
    models: ChatModels,
    before_turn: Callable[[CommandServices, UUID], Awaitable[None]] | None = None,
) -> AskedCase:
    """Seed the persona, store the question as `POST /v1/chat` does, and run the turn.
    `before_turn` runs on the seeded file (the seeding day's services, the user) before anything
    is asked (the eval's checks of task 11.8)."""
    persona = load_persona(case.persona)
    user_id = await seed_persona(services, persona, f"TEST-what-if-{case.name}")
    on_day = on_seeding_day(services, persona)
    if before_turn is not None:
        await before_turn(on_day, user_id)
    correlation_id = new_id()
    result = await dispatch(
        on_day,
        "post_chat_message",
        {"message": case.question, "locale": case.locale.value, "agent": "what_if"},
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
        today=persona.seeded_on,
    )
    before = await case_rows(on_day, user_id)
    heard = _Heard()
    recorded = await run_turn(on_day, models, turn, heard.events())
    after = await case_rows(on_day, user_id)
    return AskedCase(case, user_id, turn, recorded, tuple(heard.statuses), before, after)


def client(settings: Settings, mode: LlmReplayMode, cassette: Path | None) -> LlmClient:
    transport = ReplayTransport(mode, cassette, rerecord_hint=RERECORD_HINT)
    return LlmClient.from_settings(settings, transport=transport, tracer=ModelTracer.disabled())


def models_of(llm: LlmClient) -> ChatModels:
    return ChatModels(llm=llm, embedder=llm, reranker=llm)


# --- the outcome -------------------------------------------------------------------------------


def _estimate_data(outcome: EstimateOutcome) -> dict[str, JsonValue]:
    if outcome.verification is None:
        assert outcome.refusal is not None
        return {"refusal": outcome.refusal.value, "kept": False}
    runs: list[JsonValue] = [
        None if j is None else j.model_dump(mode="json") for j in outcome.verification.judgements
    ]
    return {"judgements": runs, "kept": outcome.kept}


def outcome_data(recorded: RecordedWhatIfTurn) -> dict[str, JsonValue]:
    """A turn as `outcomes.json` stores it: the answer's kind and what it holds, the tool calls,
    each written claim's refusal or verdict and each written estimate's refusal or judgements."""
    data: dict[str, JsonValue] = {
        "tools": [
            call.name if call.error is None else f"{call.name}:{call.error}"
            for call in recorded.tool_calls
        ]
    }
    outcome = recorded.outcome
    if isinstance(outcome, ChatFailure):
        return {"kind": "failed", "error": outcome.error.value, **data}
    if outcome.referral is not None:
        return {"kind": "referral", "referral": outcome.referral, **data}
    simulations: list[JsonValue] = []
    for simulation in outcome.simulations:
        if isinstance(simulation, CatalogSimulation):
            simulations.append(
                {"kind": "catalog", "type": simulation.type.value, "inputs": simulation.inputs}
            )
        elif isinstance(simulation, ChangesSimulation):
            changes: list[JsonValue] = [c.model_dump(mode="json") for c in simulation.changes]
            simulations.append({"kind": "changes", "changes": changes})
    claims: list[JsonValue] = []
    for claim in recorded.claim_outcomes:
        if claim.refusal is not None:
            claims.append({"refusal": claim.refusal.value})
        elif claim.judgement is None:
            claims.append({"judgement": None})
        else:
            claims.append({"judgement": claim.judgement.model_dump(mode="json")})
    shown: list[JsonValue] = [
        {
            "kind": s.claim.kind.value,
            "slots": [slot.slot for slot in s.slots],
        }
        for s in outcome.claims
    ]
    return {
        "kind": "answer",
        **data,
        "claims": claims,
        "shown": shown,
        "removed": outcome.removed_claims,
        "simulations": simulations,
        "estimates": [_estimate_data(e) for e in recorded.estimate_outcomes],
        "estimates_shown": [
            {"unit": e.unit.value, "cents": e.amount.cents} for e in outcome.estimates
        ],
    }


def read_outcomes() -> dict[str, JsonValue]:
    if not OUTCOMES_FILE.is_file():
        return {}
    data: dict[str, JsonValue] = json.loads(OUTCOMES_FILE.read_text(encoding="utf-8"))
    return data


def _write_outcomes(outcomes: dict[str, JsonValue]) -> None:
    text_ = json.dumps(dict(sorted(outcomes.items())), indent=2, ensure_ascii=False)
    OUTCOMES_FILE.write_text(text_ + "\n", encoding="utf-8")


# --- the command line ----------------------------------------------------------------------------


def _print(asked: AskedCase) -> None:
    data = outcome_data(asked.recorded)
    summary = {k: v for k, v in data.items() if k not in ("claims", "simulations")}
    print(f"{asked.case.name}: {json.dumps(summary, ensure_ascii=False)}", flush=True)


async def _run(settings: Settings, database_url: str, mode: LlmReplayMode, names: set[str]) -> int:
    corpus_llm = corpus_client(settings)
    engine = create_async_engine(
        Settings(database_url=SecretStr(database_url)).sqlalchemy_url,
        poolclass=NullPool,
        hide_parameters=True,
    )
    outcomes = read_outcomes()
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
                await seed_reviewed_parameters(factory)
                services = services_on(factory)
                for case in CASES:
                    if names and case.name not in names:
                        continue
                    cassette = None if mode == "live" else cassette_path(case.name)
                    async with client(settings, mode, cassette) as llm:
                        asked = await ask_case(services, case, models_of(llm))
                    _print(asked)
                    failed += isinstance(asked.recorded.outcome, ChatFailure)
                    if mode == "record":
                        outcomes[case.name] = outcome_data(asked.recorded)
                        _write_outcomes(outcomes)
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
    return failed


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="record-what-if",
        description="Ask the What if assistant's recorded questions against the gateway (11.6).",
    )
    parser.add_argument("--case", action="append", choices=[c.name for c in CASES])
    parser.add_argument(
        "--live", action="store_true", help="call the gateway without writing cassettes"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    if settings.llm_base_url is None or settings.llm_api_key is None:
        print("record-what-if: RAINDEER_LLM_BASE_URL or _API_KEY not set", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"record-what-if: {error}", file=sys.stderr)
        return 2
    _migrate(database_url)
    mode: LlmReplayMode = "live" if args.live else "record"
    failed = asyncio.run(_run(settings, database_url, mode, set(args.case or ())))
    # A failed turn is reported, not an error: the cassette pins it.
    if failed:
        print(f"record-what-if: {failed} turn(s) failed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
