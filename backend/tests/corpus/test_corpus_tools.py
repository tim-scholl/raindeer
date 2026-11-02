"""The corpus tools on hand-seeded section versions (task 5.10, ADR-0021): `get_section`,
`search_corpus` with a fake embedder and reranker, and `expand`. The table cases and the expand
cases on the recorded fixtures are in test_corpus_tools_fixtures.py.

Search vectors are set by hand: the query embeds to the first axis, and a chunk's cosine
similarity to it is the `cos` it is seeded with, so the vector stage's order is known.
"""

import hashlib
import json
import math
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from fakes import FakeEmbedder, FakeReranker
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from corpus_support import SEEDED_AT, seed_section_version
from raindeer.corpus import tools
from raindeer.corpus.ingest_chunks import chunk_format, format_id
from raindeer.corpus.search import Candidate, Ranked, SearchResult, or_query
from raindeer.corpus.tools import (
    NOT_COVERED,
    NOT_FOUND,
    Expansion,
    expand,
    get_section,
    search_corpus,
    search_stages,
)
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.corpus import (
    EMBEDDING_DIMENSIONS,
    BenefitTag,
    Chunk,
    Language,
    RefKind,
    SectionRef,
    SectionVersion,
)
from raindeer.domain.ids import new_id
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelRequestError
from raindeer.llm.types import CallContext, RerankResult
from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText

AS_OF = date(2026, 10, 29)
QUERY = "valitus asumistuesta"
QUERY_CONTEXT = CallContext("corpus_query", "v1")


def direction(cos: float) -> tuple[float, ...]:
    """A unit vector at cosine `cos` to the query's (the first axis)."""
    return (cos, math.sqrt(1 - cos * cos), *([0.0] * (EMBEDDING_DIMENSIONS - 2)))


async def seed_chunk(
    session: AsyncSession,
    version: SectionVersion,
    text: str,
    cos: float,
    *,
    fmt: str = "",
    ordinal: int = 0,
) -> Chunk:
    chunk = Chunk(
        id=new_id(),
        created_at=SEEDED_AT,
        updated_at=SEEDED_AT,
        section_version_id=version.id,
        ordinal=ordinal,
        language=version.language,
        text=text,
        content_hash=hashlib.sha256(text.encode()).hexdigest(),
        chunk_format=fmt or format_id(chunk_format()),
        embedding=direction(cos),
        embed_model="raindeer-embed",
    )
    await CorpusRepository(session).add_chunk(chunk)
    return chunk


class Corpus:
    """A small corpus: three Finnish sections in force on AS_OF, a Swedish one, an expired one."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def seed(self) -> None:
        s = self.session
        # FTS: § 35 matches both words, § 49 one; vector: § 4, § 49, § 35.
        self.s35 = await seed_section_version(s, key="35", subsections=("TEST 35.",))
        await seed_chunk(s, self.s35, "TEST Valitus asumistuesta tehdään 30 päivässä.", 0.2)
        self.s4 = await seed_section_version(s, key="4", subsections=("TEST 4.",))
        await seed_chunk(s, self.s4, "TEST Ruokakuntaan kuuluvat samassa asunnossa asuvat.", 0.9)
        self.s49 = await seed_section_version(
            s, "434/2003", "49", original_version="original", subsections=("TEST 49.",)
        )
        await seed_chunk(s, self.s49, "TEST Valitus hallintopäätöksestä.", 0.5)
        self.swe35 = await seed_section_version(
            s, key="35", language=Language.SWE, subsections=("TEST 35 sv.",)
        )
        await seed_chunk(s, self.swe35, "TEST Besvär över bostadsbidrag.", 0.95)
        self.old36 = await seed_section_version(
            s,
            key="36",
            subsections=("TEST 36 vanha.",),
            valid_from=date(2015, 1, 1),
            valid_to=date(2020, 1, 1),
        )
        await seed_chunk(s, self.old36, "TEST Valitus asumistuesta, vanha sanamuoto.", 0.99)


@pytest.fixture
async def corpus(session: AsyncSession) -> Corpus:
    seeded = Corpus(session)
    await seeded.seed()
    return seeded


def query_embedder() -> FakeEmbedder:
    return FakeEmbedder(vectors={QUERY: direction(1.0)})


async def search(
    session: AsyncSession,
    reranker: FakeReranker | None = None,
    *,
    query: str = QUERY,
    as_of: date = AS_OF,
    language: Language = Language.FIN,
    **filters: object,
) -> SearchResult:
    return await search_corpus(
        CorpusRepository(session),
        query,
        as_of,
        language,
        embedder=query_embedder(),
        reranker=reranker or FakeReranker(),
        **filters,  # type: ignore[arg-type]
    )


def ids(result: SearchResult) -> list[UUID]:
    return [hit.section_version.id for hit in result.hits]


# --- search_corpus -------------------------------------------------------------------------------


async def test_search_fuses_the_stages_then_reranks(session: AsyncSession, corpus: Corpus) -> None:
    embedder = query_embedder()
    reranker = FakeReranker({"hallintopäätöksestä": 0.9, "30 päivässä": 0.5})
    result = await search_corpus(
        CorpusRepository(session),
        QUERY,
        AS_OF,
        Language.FIN,
        embedder=embedder,
        reranker=reranker,
    )

    assert result.reranked
    assert ids(result) == [corpus.s49.id, corpus.s35.id, corpus.s4.id]
    ranks = [(h.ranks.fts, h.ranks.vector, h.ranks.fused, h.ranks.reranked) for h in result.hits]
    # Fused at k = 5: § 35 (1/6 + 1/8) before § 49 (1/7 + 1/7) before § 4 (1/6).
    assert ranks == [(2, 2, 2, 1), (1, 3, 1, 2), (None, 1, 3, 3)]
    first = result.hits[0]
    assert (first.statute_id, first.section_key, first.label) == ("434/2003", "49", "49 §")
    assert first.chunk_text == "TEST Valitus hallintopäätöksestä."
    assert first.ranks.rerank_score == 0.9

    # The query is embedded and reranked as `corpus_query` v1, in fused order.
    assert embedder.calls == [(QUERY,)]
    assert embedder.contexts == [QUERY_CONTEXT]
    assert reranker.contexts == [QUERY_CONTEXT]
    assert reranker.calls == [
        (
            QUERY,
            (
                "TEST Valitus asumistuesta tehdään 30 päivässä.",
                "TEST Valitus hallintopäätöksestä.",
                "TEST Ruokakuntaan kuuluvat samassa asunnossa asuvat.",
            ),
        )
    ]


async def test_search_stages_lists_every_stage_for_the_eval(
    session: AsyncSession, corpus: Corpus
) -> None:
    reranker = FakeReranker({"hallintopäätöksestä": 0.9, "30 päivässä": 0.5})
    stages = await search_stages(
        CorpusRepository(session),
        QUERY,
        AS_OF,
        Language.FIN,
        embedder=query_embedder(),
        reranker=reranker,
    )

    def sections(found: Sequence[Candidate | Ranked]) -> list[UUID]:
        return [(f.candidate if isinstance(f, Ranked) else f).section_version_id for f in found]

    assert stages.reranked
    assert sections(stages.fts) == [corpus.s35.id, corpus.s49.id]
    assert sections(stages.vector) == [corpus.s4.id, corpus.s49.id, corpus.s35.id]
    assert sections(stages.fused) == [corpus.s35.id, corpus.s49.id, corpus.s4.id]
    assert sections(stages.ordered) == [corpus.s49.id, corpus.s35.id, corpus.s4.id]


async def test_the_query_goes_out_redacted_and_the_passages_as_public_text(
    session: AsyncSession, corpus: Corpus
) -> None:
    # The query is user text, the corpus public (ADR-0022): a hosted embed or rerank alias
    # gets the query redacted and the passages as they are. FTS stays local and reads it whole.
    query = "Matti Virtanen kysyy: valitus asumistuesta"
    embedder = FakeEmbedder()
    reranker = FakeReranker()
    result = await search_corpus(
        CorpusRepository(session), query, AS_OF, Language.FIN, embedder=embedder, reranker=reranker
    )

    assert result.reranked
    ((embedded,),) = embedder.calls
    ((reranked_query, passages),) = reranker.calls
    for sent in (embedded, reranked_query):
        assert isinstance(sent, RedactedText)
        assert "Virtanen" not in sent and "[NAME]" in sent and "asumistuesta" in sent
    assert passages and all(isinstance(passage, PublicText) for passage in passages)


async def test_search_returns_the_top_k(session: AsyncSession, corpus: Corpus) -> None:
    result = await search(session, k=1)
    assert ids(result) == [corpus.s35.id]


async def test_search_filters_by_language(session: AsyncSession, corpus: Corpus) -> None:
    result = await search(session, language=Language.SWE)
    assert ids(result) == [corpus.swe35.id]


async def test_search_filters_by_the_date(session: AsyncSession, corpus: Corpus) -> None:
    result = await search(session, as_of=date(2019, 6, 1))
    assert ids(result) == [corpus.old36.id]


async def test_search_filters_by_statute_and_benefit(session: AsyncSession, corpus: Corpus) -> None:
    assert ids(await search(session, statutes=["434/2003"])) == [corpus.s49.id]
    housing = await search(session, benefit=BenefitTag.HOUSING_ALLOWANCE)
    assert set(ids(housing)) == {corpus.s35.id, corpus.s4.id}
    procedure = await search(session, benefit=BenefitTag.PROCEDURE, statutes=["938/2014"])
    assert ids(procedure) == []


async def test_search_with_nothing_in_force_is_empty_and_reranks_nothing(
    session: AsyncSession, corpus: Corpus
) -> None:
    reranker = FakeReranker()
    result = await search(session, reranker, statutes=["150/1930"])
    assert result == SearchResult(hits=(), reranked=False)
    assert reranker.calls == []


async def test_search_returns_the_vector_order_when_the_reranker_is_down(
    session: AsyncSession, corpus: Corpus
) -> None:
    reranker = FakeReranker({"hallintopäätöksestä": 0.9})
    reranker.down = True
    with capture_logs() as logs:
        result = await search(session, reranker)

    assert not result.reranked
    # The vector stage's order (§ 4, § 49, § 35), not the fused one (§ 35, § 49, § 4).
    assert ids(result) == [corpus.s4.id, corpus.s49.id, corpus.s35.id]
    ranks = [(h.ranks.fts, h.ranks.vector, h.ranks.fused, h.ranks.reranked) for h in result.hits]
    assert ranks == [(None, 1, 3, None), (2, 2, 2, None), (1, 3, 1, None)]
    warnings = [log for log in logs if log["log_level"] == "warning"]
    assert [log["event"] for log in warnings] == ["corpus_search_rerank_unavailable"]
    # The query is user text: it never goes into the log.
    assert all(QUERY not in str(log) for log in logs)


async def test_without_the_reranker_a_vector_hit_fused_below_the_window_is_served(
    session: AsyncSession, corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A window of 2 holds § 35 and § 49; § 4, first by vector, is fused third.
    monkeypatch.setattr(tools, "RERANK_CANDIDATES", 2)
    reranker = FakeReranker()
    reranker.down = True
    result = await search(session, reranker, k=2)

    assert ids(result) == [corpus.s4.id, corpus.s49.id]
    assert result.hits[0].ranks.fused == 3
    assert result.hits[0].chunk_text == "TEST Ruokakuntaan kuuluvat samassa asunnossa asuvat."


async def test_without_the_reranker_fts_only_hits_follow_the_vector_hits(
    session: AsyncSession, corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The vector stage keeps § 4 and § 49; § 35 is found by FTS only, and fused first.
    monkeypatch.setattr(tools, "VECTOR_CANDIDATES", 2)
    reranker = FakeReranker()
    reranker.down = True
    result = await search(session, reranker)

    assert ids(result) == [corpus.s4.id, corpus.s49.id, corpus.s35.id]
    last = result.hits[-1].ranks
    assert (last.fts, last.vector) == (1, None)


class RejectingReranker(FakeReranker):
    async def rerank(
        self,
        alias: Alias,
        query: str,
        documents: Sequence[str],
        ctx: CallContext,
        *,
        top_n: int | None = None,
    ) -> RerankResult:
        raise ModelRequestError(alias, status_code=401, reason="TEST rejected", attempts=1)


async def test_a_rejected_rerank_request_fails_the_search(
    session: AsyncSession, corpus: Corpus
) -> None:
    with pytest.raises(ModelRequestError):
        await search(session, RejectingReranker())


BUDGET_EXCEEDED = Path(__file__).parents[1] / "llm" / "fixtures" / "budget_exceeded_response.json"


async def test_a_capped_reranker_fails_the_search(session: AsyncSession, corpus: Corpus) -> None:
    # The real client on a gateway whose budget is spent (task 7.4): before, its 429 was retried
    # as unavailable and the search fell back to the vector order without saying why.
    body = json.loads(BUDGET_EXCEEDED.read_text())
    requests: list[str] = []

    def capped(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        return httpx2.Response(429, json=body)

    client = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=httpx2.MockTransport(capped),
    )
    async with client:
        with capture_logs() as logs, pytest.raises(ModelRequestError) as caught:
            await search_corpus(
                CorpusRepository(session),
                QUERY,
                AS_OF,
                Language.FIN,
                embedder=query_embedder(),
                reranker=client,
            )

    assert caught.value.reason == "budget_exceeded"
    assert requests == ["/v1/rerank"]
    assert "corpus_search_rerank_unavailable" not in [log["event"] for log in logs]


async def test_search_never_serves_a_superseded_wording_or_another_chunk_format(
    session: AsyncSession, corpus: Corpus
) -> None:
    superseded = await seed_section_version(
        session, key="37", subsections=("TEST 37.",), superseded_at=SEEDED_AT
    )
    await seed_chunk(session, superseded, "TEST Valitus asumistuesta korjattu.", 1.0)
    other_format = await seed_section_version(session, key="38", subsections=("TEST 38.",))
    await seed_chunk(
        session, other_format, "TEST Valitus asumistuesta.", 1.0, fmt="corpus_chunk/v0"
    )

    result = await search(session)
    assert set(ids(result)) == {corpus.s35.id, corpus.s4.id, corpus.s49.id}


async def test_a_section_split_into_chunks_counts_once_at_each_stages_best_chunk(
    session: AsyncSession, corpus: Corpus
) -> None:
    split = await seed_section_version(session, key="40", subsections=("TEST 40.",))
    by_words = await seed_chunk(session, split, "TEST Valitus asumistuesta, osa 1.", 0.0)
    by_vector = await seed_chunk(session, split, "TEST Muu osa 2.", 0.8, ordinal=1)
    repo = CorpusRepository(session)
    fmt = format_id(chunk_format())

    tsquery = or_query(await repo.query_lexemes(Language.FIN, QUERY))
    assert tsquery is not None
    fts = await repo.fts_candidates(tsquery, Language.FIN, AS_OF, fmt, limit=50)
    vector = await repo.vector_candidates(direction(1.0), Language.FIN, AS_OF, fmt, limit=50)
    assert dict(fts)[split.id] == by_words.id
    assert dict(vector)[split.id] == by_vector.id
    assert [sv for sv, _ in vector].count(split.id) == 1

    result = await search(session)
    assert ids(result).count(split.id) == 1


async def test_a_query_of_stop_words_only_searches_by_vector(
    session: AsyncSession, corpus: Corpus
) -> None:
    query = "ja tai"
    result = await search_corpus(
        CorpusRepository(session),
        query,
        AS_OF,
        Language.FIN,
        embedder=FakeEmbedder(vectors={query: direction(1.0)}),
        reranker=FakeReranker(),
    )
    assert ids(result) == [corpus.s4.id, corpus.s49.id, corpus.s35.id]
    assert all(hit.ranks.fts is None for hit in result.hits)


@pytest.mark.parametrize("k", [0, 21])
async def test_search_refuses_a_k_outside_the_rerank_window(session: AsyncSession, k: int) -> None:
    with pytest.raises(ValueError, match="k"):
        await search(session, k=k)


async def test_search_refuses_a_blank_query(session: AsyncSession) -> None:
    with pytest.raises(ValueError, match="query"):
        await search(session, query="  ")


# --- Temporary wordings (ADR-0020 amendment 2026-10-27) -----------------------------------------


async def test_a_temporary_wording_is_served_over_the_permanent_one(
    session: AsyncSession, corpus: Corpus
) -> None:
    temporary = await seed_section_version(
        session,
        key="35",
        original_version="20260100",
        subsections=("TEST 35 väliaikainen.",),
        valid_from=date(2026, 6, 1),
        valid_to=date(2027, 1, 1),
        temporary=True,
    )
    await seed_chunk(session, temporary, "TEST Valitus asumistuesta väliaikaisesti.", 0.1)
    corpus_repo = CorpusRepository(session)

    assert await get_section(corpus_repo, "938/2014", "35", AS_OF, Language.FIN) == temporary
    after = await get_section(corpus_repo, "938/2014", "35", date(2027, 1, 1), Language.FIN)
    assert after == corpus.s35

    result = await search(session)
    assert temporary.id in ids(result)
    assert corpus.s35.id not in ids(result)
    # Only § 35's own permanent wording is overlaid.
    assert {corpus.s4.id, corpus.s49.id} <= set(ids(result))


# --- get_section ---------------------------------------------------------------------------------


async def test_get_section_takes_a_key_or_a_label(session: AsyncSession, corpus: Corpus) -> None:
    repo = CorpusRepository(session)
    assert await get_section(repo, "938/2014", "35", AS_OF, Language.FIN) == corpus.s35
    assert await get_section(repo, "938/2014", "35 §", AS_OF, Language.FIN) == corpus.s35
    with pytest.raises(ValueError, match="section"):
        await get_section(repo, "938/2014", "pykälä", AS_OF, Language.FIN)


async def test_get_section_tells_not_covered_from_not_found(
    session: AsyncSession, corpus: Corpus
) -> None:
    repo = CorpusRepository(session)
    # Before the earliest known wording, and after the last one ended.
    assert await get_section(repo, "938/2014", "35", date(2024, 12, 31), Language.FIN) == (
        NOT_COVERED
    )
    assert await get_section(repo, "938/2014", "36", AS_OF, Language.FIN) == NOT_COVERED
    # No such statute, section, or wording in that language.
    assert await get_section(repo, "1/1999", "1", AS_OF, Language.FIN) == NOT_FOUND
    assert await get_section(repo, "938/2014", "99", AS_OF, Language.FIN) == NOT_FOUND
    assert await get_section(repo, "938/2014", "4", AS_OF, Language.SWE) == NOT_FOUND


async def test_get_section_never_serves_a_superseded_wording(
    session: AsyncSession, corpus: Corpus
) -> None:
    repo = CorpusRepository(session)
    await repo.update_section_version(corpus.s4.evolve(superseded_at=SEEDED_AT))
    assert await get_section(repo, "938/2014", "4", AS_OF, Language.FIN) == NOT_FOUND


# --- expand --------------------------------------------------------------------------------------


async def add_ref(
    session: AsyncSession,
    source: SectionVersion,
    statute_id: str,
    key: str | None,
    *,
    in_corpus: bool = True,
) -> None:
    kind = RefKind.SAME_ACT if statute_id == "938/2014" else RefKind.OTHER_ACT
    await CorpusRepository(session).add_ref(
        SectionRef(
            id=new_id(),
            created_at=SEEDED_AT,
            updated_at=SEEDED_AT,
            from_section_version_id=source.id,
            target_statute_id=statute_id,
            target_section_key=key,
            target_subsection=None,
            kind=kind,
            in_corpus=in_corpus,
        )
    )


async def test_expand_follows_references_both_ways_as_of_the_date(
    session: AsyncSession, corpus: Corpus
) -> None:
    repo = CorpusRepository(session)
    # § 35 cites § 4 and 434/2003 § 49, an act outside the corpus and a whole act; § 49 and the
    # expired § 36 cite § 35.
    await add_ref(session, corpus.s35, "938/2014", "4")
    await add_ref(session, corpus.s35, "434/2003", "49")
    await add_ref(session, corpus.s35, "434/2003", "49")
    await add_ref(session, corpus.s35, "1290/2002", "2:16", in_corpus=False)
    await add_ref(session, corpus.s35, "434/2003", None)
    await add_ref(session, corpus.s49, "938/2014", "35")
    await add_ref(session, corpus.old36, "938/2014", "35")
    # The Swedish wording cites § 35 too, in Swedish.
    await add_ref(session, corpus.swe35, "938/2014", "35")

    expansion = await expand(repo, corpus.s35.id, AS_OF)
    assert isinstance(expansion, Expansion)
    assert [(s.statute_id, s.section_key) for s in expansion.references] == [
        ("938/2014", "4"),
        ("434/2003", "49"),
    ]
    assert [s.section_version for s in expansion.references] == [corpus.s4, corpus.s49]
    assert [s.section_version for s in expansion.referenced_by] == [corpus.s49]

    # In 2019 the targets weren't in force yet, and the expired § 36 still cited § 35.
    past = await expand(repo, corpus.s35.id, date(2019, 6, 1))
    assert isinstance(past, Expansion)
    assert past.references == ()
    assert [s.section_version for s in past.referenced_by] == [corpus.old36]


async def test_expand_an_unknown_section_version_is_not_found(session: AsyncSession) -> None:
    assert await expand(CorpusRepository(session), new_id(), AS_OF) == NOT_FOUND
