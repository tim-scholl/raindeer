"""Running the retrieval eval (task 5.13a, ADR-0021): ingest the corpus fixtures into an empty
database, then ask each question through every search stage (`search_stages`, the code
`search_corpus` runs) and keep the section versions each stage ranked.

The database is the caller's: the CLI runs it in a transaction it rolls back (`cli.py`).
"""

from collections.abc import Callable, Sequence
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from raindeer.commands._framework.context import Actor, Clock
from raindeer.commands.corpus.embed_chunks import Embedder, EmbedOutcome, embed_chunks
from raindeer.corpus.ingest import FixtureSource, sync_statute
from raindeer.corpus.ingest_chunks import chunk_format
from raindeer.corpus.search import Candidate, Ranked
from raindeer.corpus.snapshots import InMemoryCorpusSnapshotStore
from raindeer.corpus.statutes import STATUTES
from raindeer.corpus.tools import Reranker, search_stages
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import Language, StatuteId
from raindeer.evals.retrieval.questions import Question, QuestionSet
from raindeer.evals.retrieval.scoring import QuestionRun, Stage

ACTOR: Final = Actor.system("eval-retrieval")


class CorpusNotEmptyError(Exception):
    """The database already holds corpus acts: the fixture cassette answers a fresh sync only."""


class IncompleteCorpusError(Exception):
    """Some chunks were left without a vector."""


class UnservedSectionError(ValueError):
    """An accepted section has no wording in force on its question's `as_of`."""


async def ensure_empty(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        present = [s for s in STATUTES if await corpus.get_document(s) is not None]
    if present:
        raise CorpusNotEmptyError(f"the database already holds {', '.join(present)}")


async def ingest_fixtures(
    session_factory: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    *,
    statutes: Sequence[StatuteId] = tuple(STATUTES),
    languages: Sequence[Language] = tuple(Language),
    clock: Clock | None = None,
) -> EmbedOutcome:
    """Sync the recorded fixtures through the corpus commands, then embed every chunk."""
    snapshots = InMemoryCorpusSnapshotStore()
    for statute_id in statutes:
        await sync_statute(
            statute_id,
            languages=languages,
            source=FixtureSource(),
            snapshots=snapshots,
            session_factory=session_factory,
            actor=ACTOR,
            clock=clock,
        )
    outcome = await embed_chunks(
        session_factory, embedder, actor=ACTOR, text_format=chunk_format(), clock=clock
    )
    if outcome.unavailable is not None:
        raise IncompleteCorpusError(f"chunks left without a vector: {outcome.unavailable}")
    return outcome


async def ask(
    session_factory: async_sessionmaker[AsyncSession],
    questions: QuestionSet,
    *,
    embedder: Embedder,
    reranker: Reranker,
    on_run: Callable[[QuestionRun], None] | None = None,
) -> list[QuestionRun]:
    """Each question through every stage, in order. Raises UnservedSectionError before any
    search when an accepted section has no wording on its question's `as_of`, so a bad question
    costs no model call."""
    async with session_factory() as session:
        corpus = CorpusRepository(session)
        labels_by_id = {q.id: await _accepted_wordings(corpus, q) for q in questions.questions}
    runs = []
    for question in questions.questions:
        async with session_factory() as session:
            corpus = CorpusRepository(session)
            stages = await search_stages(
                corpus,
                question.question,
                question.as_of,
                question.language,
                embedder=embedder,
                reranker=reranker,
            )
        run = QuestionRun(
            question_id=question.id,
            language=question.language,
            accepted=frozenset(labels_by_id[question.id]),
            stages={
                Stage.FTS: _ids(stages.fts),
                Stage.VECTOR: _ids(stages.vector),
                Stage.FUSED: _ids(stages.fused),
                Stage.RERANKED: _ids(stages.ordered),
            },
            reranked=stages.reranked,
            labels=labels_by_id[question.id],
        )
        if on_run is not None:
            on_run(run)
        runs.append(run)
    return runs


async def _accepted_wordings(corpus: CorpusRepository, question: Question) -> dict[UUID, str]:
    """The accepted sections' wordings in force on `as_of`, each with its section's label: only
    these count as hits."""
    found = {}
    for accepted in question.accepted:
        wording = await corpus.section_version_in_force(
            accepted.statute, accepted.section, question.language, question.as_of
        )
        if wording is None:
            raise UnservedSectionError(
                f"{question.id}: {accepted.statute} § {accepted.section} has no wording in "
                f"force on {question.as_of}"
            )
        found[wording.id] = f"{accepted.statute} § {accepted.section}"
    return found


def _ids(found: Sequence[Candidate | Ranked]) -> tuple[UUID, ...]:
    return tuple((f.candidate if isinstance(f, Ranked) else f).section_version_id for f in found)
