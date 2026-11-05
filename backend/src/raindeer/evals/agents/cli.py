"""`just eval agents`: the agent eval (task 7.8b; the agents are wired in task 7.16).

Ingests the corpus fixtures into the test database (RAINDEER_TEST_DATABASE_URL), its chunks
embedded from the corpus-sync cassette, then prepares every case: a fresh seeded case file per
question, prompt and draft case, one per persona for its explanations and its labelled case
claims, every golden object resolved to its seeded row and every labelled legal claim's sections
to the versions served on its `as_of`. All in one transaction that is rolled back. No model is
called.

Until 7.16 wires the agents, nothing is asked and no report is written: the run checks the set
against the seeded case files and the corpus, then stops. Exit code: 2 (bad usage, a missing
setting, a set that doesn't match the seeded rows or the corpus, a database that already holds
the corpus, or the agents not wired yet).
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from typing import Final

from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from raindeer.config import Settings
from raindeer.evals.agents.claims import ClaimsError, load_claims
from raindeer.evals.agents.explain_cases import (
    _migrate,
    _Refused,
    _test_database_url,
    corpus_client,
    replay_settings,
    services_on,
)
from raindeer.evals.agents.questions import QuestionsError, load_questions
from raindeer.evals.agents.runner import EvalSet, UnservedCitationError, counts, prepare
from raindeer.evals.agents.seeded import GoldenObjectError
from raindeer.evals.agents.suite import SuiteError, load_suite
from raindeer.evals.retrieval.runner import CorpusNotEmptyError, ensure_empty, ingest_fixtures

NOT_WIRED: Final = (
    "the agents are wired in task 7.16: the set matches the seeded case files and the corpus, "
    "nothing was asked and no report written"
)


def main(argv: Sequence[str] | None = None) -> int:
    _parser().parse_args(argv)
    try:
        load_suite()
        eval_set = EvalSet(questions=load_questions(), claims=load_claims())
    except (SuiteError, QuestionsError, ClaimsError) as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    try:
        database_url = _test_database_url()
    except _Refused as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    _migrate(database_url)
    try:
        asyncio.run(_prepare(database_url, eval_set))
    except (CorpusNotEmptyError, GoldenObjectError, UnservedCitationError) as error:
        print(f"eval agents: {error}", file=sys.stderr)
        return 2
    print(f"eval agents: {NOT_WIRED}", file=sys.stderr)
    return 2


async def _prepare(database_url: str, eval_set: EvalSet) -> None:
    settings = replay_settings(database_url)
    corpus_llm = corpus_client(settings)
    engine = create_async_engine(
        Settings(database_url=SecretStr(database_url)).sqlalchemy_url,
        poolclass=NullPool,
        hide_parameters=True,
    )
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
                print("seeding the case files …", flush=True)
                prepared = await prepare(services_on(factory), eval_set)
                await connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()
        await corpus_llm.aclose()
    for what, n in counts(prepared):
        print(f"prepared {n:3} {what}", flush=True)


def _parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="eval agents",
        description="The agent eval (task 7.8b): seeds the personas, ingests the corpus "
        "fixtures and resolves the golden set; the agents are wired in task 7.16.",
    )
