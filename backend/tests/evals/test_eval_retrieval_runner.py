"""The retrieval eval's runner on the test database (task 5.13a): 938/2014's Finnish fixtures
ingested with a fake embedder, two questions written here (not 5.6's file, so editing the
questions before their sign-off changes nothing here) asked through every stage with a fake
reranker. The reranker's markers are the target chunks' texts, so the reranked order is known."""

from collections.abc import AsyncIterator
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from corpus.fakes import FakeEmbedder, FakeReranker
from raindeer.corpus.tools import get_section
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, SectionVersion
from raindeer.evals.retrieval.questions import Question, QuestionSet
from raindeer.evals.retrieval.runner import (
    CorpusNotEmptyError,
    UnservedSectionError,
    ask,
    ensure_empty,
    ingest_fixtures,
)
from raindeer.evals.retrieval.scoring import Stage, compute

TODAY = date(2026, 10, 27)
PAST = date(2024, 6, 1)
APPEAL = "Kuinka kauan minulla on aikaa valittaa asumistukipäätöksestä?"
LATE = "Unohdin hakea asumistukea ajoissa. Voinko saada sitä jälkikäteen?"


@pytest.fixture
async def session_factory(
    db_connection: AsyncConnection,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield async_sessionmaker(
        bind=db_connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    await db_connection.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


def question(id: str, as_of: date, words: str, section: str) -> Question:
    return Question.model_validate(
        {
            "id": id,
            "language": "fin",
            "as_of": as_of,
            "question": words,
            "reason": "TEST",
            "accepted": [{"statute": "938/2014", "section": section, "quote": "TEST"}],
        }
    )


QUESTIONS = QuestionSet(
    version="TEST",
    questions=(question("fi-01", TODAY, APPEAL, "35"), question("fi-07", PAST, LATE, "18")),
)


async def wording(
    factory: async_sessionmaker[AsyncSession], section: str, as_of: date
) -> tuple[SectionVersion, str, tuple[float, ...]]:
    """The wording in force on `as_of`, its first chunk's text and vector."""
    async with factory() as session:
        corpus = CorpusRepository(session)
        found = await get_section(corpus, "938/2014", section, as_of, Language.FIN)
        assert isinstance(found, SectionVersion)
        chunk = (await corpus.chunks_of(found.id))[0]
        assert chunk.embedding is not None
        return found, chunk.text, tuple(chunk.embedding)


@pytest.fixture
async def ingested(session_factory: async_sessionmaker[AsyncSession]) -> None:
    await ensure_empty(session_factory)
    await ingest_fixtures(
        session_factory, FakeEmbedder(), statutes=("938/2014",), languages=(Language.FIN,)
    )


async def models(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[FakeEmbedder, FakeReranker, SectionVersion, SectionVersion]:
    """Each question embeds to its target chunk's vector; the reranker favours the targets."""
    appeal, appeal_text, appeal_vector = await wording(factory, "35", TODAY)
    late, late_text, late_vector = await wording(factory, "18", PAST)
    embedder = FakeEmbedder(vectors={APPEAL: appeal_vector, LATE: late_vector})
    reranker = FakeReranker({appeal_text: 1.0, late_text: 1.0})
    return embedder, reranker, appeal, late


@pytest.mark.usefixtures("ingested")
async def test_each_question_runs_through_every_stage_and_scores(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    embedder, reranker, appeal, _ = await models(session_factory)

    runs = await ask(session_factory, QUESTIONS, embedder=embedder, reranker=reranker)

    first = runs[0]
    assert first.question_id == "fi-01"
    assert first.accepted == {appeal.id}
    assert first.reranked
    assert first.rank(Stage.VECTOR) == 1
    assert first.rank(Stage.RERANKED) == 1
    assert set(first.stages) == set(Stage)
    metrics = compute(runs, threshold=0.9)
    assert metrics.gate.passed is True
    assert not metrics.failed


@pytest.mark.usefixtures("ingested")
async def test_a_past_question_is_scored_on_its_as_of_wording(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    embedder, reranker, _, late = await models(session_factory)
    today, _, _ = await wording(session_factory, "18", TODAY)
    # § 18 was amended on 1.1.2025: the question asks about the wording before it.
    assert today.id != late.id

    runs = await ask(session_factory, QUESTIONS, embedder=embedder, reranker=reranker)

    past = runs[1]
    assert past.accepted == {late.id}
    assert past.rank(Stage.RERANKED) == 1
    assert all(today.id not in found for found in past.stages.values())


@pytest.mark.usefixtures("ingested")
async def test_a_query_left_unreranked_fails_the_run(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    embedder, reranker, _, _ = await models(session_factory)
    reranker.down = True

    runs = await ask(session_factory, QUESTIONS, embedder=embedder, reranker=reranker)

    assert [run.reranked for run in runs] == [False, False]
    metrics = compute(runs, threshold=0.9)
    assert metrics.unreranked == ("fi-01", "fi-07")
    assert metrics.failed


@pytest.mark.usefixtures("ingested")
async def test_an_accepted_section_unserved_on_as_of_stops_the_run_before_any_call(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    # The bad question comes second: it is still found before the first one is searched.
    before = QuestionSet(
        version="TEST",
        questions=(
            question("fi-01", TODAY, APPEAL, "35"),
            question("fi-02", date(1990, 1, 1), APPEAL, "35"),
        ),
    )
    embedder, reranker = FakeEmbedder(), FakeReranker()

    with pytest.raises(UnservedSectionError, match=r"fi-02.*938/2014 § 35"):
        await ask(session_factory, before, embedder=embedder, reranker=reranker)
    assert embedder.calls == []
    assert reranker.calls == []


@pytest.mark.usefixtures("ingested")
async def test_the_run_refuses_a_database_that_holds_a_corpus(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    with pytest.raises(CorpusNotEmptyError, match="938/2014"):
        await ensure_empty(session_factory)
