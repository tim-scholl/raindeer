"""The corpus tools (ADR-0021, task 5.10): async, read-only, plain Python over the corpus
repository. Agents get them in phase 7. `as_of` is always an argument; nothing reads the clock.

- `get_section`: the wording of a section served on a date, or why there is none.
- `search_corpus`: filters, FTS and vector stages, reciprocal rank fusion, a rerank of the top
  candidates on the rerank alias, the top `k` (`corpus/search.py`). The query is user text: it
  goes to the embed and rerank aliases redacted, the passages as public text (ADR-0022).
- `expand`: the sections a wording cites and those citing it, served on a date.
- `get_parameter`: a reviewed parameter in force on a date, with its source (task 6.1).

An agent reads their results as passages (`Passage`, task 7.6), sent to the model as public text
by `public_result`: everything in them is corpus text or a handle (ADR-0022, ADR-0023). The What
if assistant reads reviewed parameters the same way (`public_parameters`, task 11.4).
"""

import asyncio
import json
import re
from collections.abc import Collection, Sequence
from datetime import date
from enum import StrEnum
from functools import cache
from typing import Literal, Protocol
from uuid import UUID

import structlog
from pydantic import JsonValue

from raindeer.agents.handles import Handles
from raindeer.commands.corpus.embed_chunks import Embedder
from raindeer.corpus.ingest_chunks import chunk_format, format_id
from raindeer.corpus.search import (
    FTS_CANDIDATES,
    RERANK_CANDIDATES,
    VECTOR_CANDIDATES,
    Candidate,
    Ranked,
    SearchHit,
    SearchResult,
    SearchStages,
    apply_rerank,
    fuse,
    or_query,
    vector_order,
)
from raindeer.corpus.statutes import STATUTES
from raindeer.db.repositories.corpus import CorpusRepository
from raindeer.domain.base import DomainModel
from raindeer.domain.corpus import (
    BenefitTag,
    CorpusParameterSource,
    Language,
    LocatedSection,
    SectionKey,
    SectionVersion,
    ServedParameter,
    StatuteId,
    section_key,
)
from raindeer.domain.kinds import BenefitCode
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelUnavailableError
from raindeer.llm.types import CallContext, RerankResult
from raindeer.prompts.registry import TextFormat, load_format
from raindeer.security.pii import redact
from raindeer.security.public import PublicText, public_text

logger = structlog.get_logger(__name__)

QUERY_FORMAT = ("corpus_query", "v1")
_KEY = re.compile(r"(\d+[a-z]{0,2}:)?\d+[a-z]{0,2}")


class Unserved(StrEnum):
    # The section exists, but no wording of it is served on that day: before its earliest known
    # wording (ADR-0020), or after its last one ended.
    NOT_COVERED = "not_covered"
    # No such statute or section in the corpus, or no wording of it in that language.
    NOT_FOUND = "not_found"


NOT_COVERED: Literal[Unserved.NOT_COVERED] = Unserved.NOT_COVERED
NOT_FOUND: Literal[Unserved.NOT_FOUND] = Unserved.NOT_FOUND


class Reranker(Protocol):
    """`LlmClient.rerank`, or a fake in tests."""

    async def rerank(
        self,
        alias: Alias,
        query: str,
        documents: Sequence[str],
        ctx: CallContext,
        *,
        top_n: int | None = None,
    ) -> RerankResult: ...


class Expansion(DomainModel):
    # Each in the order of the citing wording's references, or by id.
    references: tuple[LocatedSection, ...]
    referenced_by: tuple[LocatedSection, ...]


class Passage(DomainModel):
    """A section version as an agent reads it: where it sits, its text and when it is served."""

    section_version_id: UUID
    statute_id: StatuteId
    section_key: SectionKey
    label: str
    heading: str | None
    subsections: tuple[str, ...]
    valid_from: date
    valid_to: date | None
    repealed: bool

    @classmethod
    def of(
        cls, statute_id: StatuteId, key: SectionKey, label: str, version: SectionVersion
    ) -> "Passage":
        return cls(
            section_version_id=version.id,
            statute_id=statute_id,
            section_key=key,
            label=label,
            heading=version.heading,
            subsections=version.subsections,
            valid_from=version.valid_from,
            valid_to=version.valid_to,
            repealed=version.repealed,
        )

    @classmethod
    def located(cls, section: LocatedSection) -> "Passage":
        return cls.of(
            section.statute_id, section.section_key, section.label, section.section_version
        )


class PassageSearch(DomainModel):
    passages: tuple[Passage, ...]
    reranked: bool


class PassageLinks(DomainModel):
    references: tuple[Passage, ...]
    referenced_by: tuple[Passage, ...]


type AgentCorpusResult = Passage | PassageSearch | PassageLinks | Unserved


def passage_text(found: Passage, language: Language) -> PublicText:
    """A passage as the verifier reads it (task 7.11): its act's title and number, its label and
    heading, then its subsections, one per line. Corpus text only, so public (ADR-0022)."""
    title = STATUTES[found.statute_id].titles[language]
    heading = f" {found.heading}" if found.heading else ""
    lines = [f"{title} ({found.statute_id}), {found.label}{heading}", *found.subsections]
    return public_text("\n".join(lines))


def public_result(result: AgentCorpusResult, handles: Handles) -> PublicText:
    """A corpus tool's result as JSON for a model (ADR-0023), ids as the run's handles. The types
    hold corpus text only, so the JSON is public (ADR-0022)."""
    data = {"unserved": result.value} if isinstance(result, Unserved) else handles.jsonable(result)
    return public_text(json.dumps(data, ensure_ascii=False))


def public_parameters(
    benefit: BenefitCode,
    month: date,
    found: Sequence[tuple[UUID, ServedParameter]],
    handles: Handles,
) -> PublicText:
    """Reviewed parameters as JSON for a model (the What if assistant's `get_parameters`, task
    11.4): each under the handle of its id, its value as a decimal string in its unit (a per cent
    as written), its period and its source (a corpus section by handle, or an external source
    without its snapshot path). Parameters are corpus data (ADR-0021), so public (ADR-0022);
    redacted, their names and handles were taken for persons' names."""
    items: list[JsonValue] = []
    for id, parameter in found:
        source = parameter.source
        shown: dict[str, JsonValue]
        if isinstance(source, CorpusParameterSource):
            shown = {
                "kind": source.kind.value,
                "section_version_id": handles.handle(source.section_version_id),
            }
        else:
            shown = {
                "kind": source.kind.value,
                "title": source.title,
                "url": source.url,
                "published": source.published.isoformat(),
                "read_on": source.read_on.isoformat(),
            }
        items.append(
            {
                "id": handles.handle(id),
                "name": parameter.name,
                "value": str(parameter.value),
                "unit": parameter.unit.value,
                "valid_from": parameter.valid_from.isoformat(),
                "valid_to": None if parameter.valid_to is None else parameter.valid_to.isoformat(),
                "source": shown,
            }
        )
    data = {"benefit": benefit.value, "month": month.isoformat(), "parameters": items}
    return public_text(json.dumps(data, ensure_ascii=False))


@cache
def query_format() -> TextFormat:
    return load_format(*QUERY_FORMAT)


async def get_section(
    corpus: CorpusRepository, statute_id: StatuteId, section: str, as_of: date, language: Language
) -> SectionVersion | Unserved:
    """The wording of `section` (a key like `8a`, or a label like `8 a §`) served on `as_of`.
    A repealed section answers with its repeal. A label carries no chapter, so in an act that
    restarts its numbering per chapter only the key (`2:16`) finds the section.

    Raises ValueError if `section` is neither a key nor a label."""
    key = section if _KEY.fullmatch(section) else section_key(section)
    found = await corpus.section_version_in_force(statute_id, key, language, as_of)
    if found is not None:
        return found
    if await corpus.has_wording(statute_id, key, language):
        return NOT_COVERED
    return NOT_FOUND


async def get_parameter(
    corpus: CorpusRepository, name: str, as_of: date
) -> ServedParameter | Literal[Unserved.NOT_FOUND]:
    """The parameter `name` in force on `as_of`, once reviewed; `NOT_FOUND` for an unknown or
    unreviewed parameter, or a day outside its periods (ADR-0021)."""
    found = await corpus.reviewed_parameter(name, as_of)
    return NOT_FOUND if found is None else found


async def search_corpus(
    corpus: CorpusRepository,
    query: str,
    as_of: date,
    language: Language,
    *,
    embedder: Embedder,
    reranker: Reranker,
    benefit: BenefitTag | None = None,
    statutes: Collection[StatuteId] | None = None,
    k: int = 5,
    correlation_id: str | None = None,
) -> SearchResult:
    """The `k` sections served on `as_of` in `language` that best answer `query`.

    When the reranker is unavailable, the vector stage's order comes back with `reranked: false`
    and a warning is logged (the eval gates the reranked pipeline). An unavailable embedder raises
    `ModelUnavailableError`; a rejected request (`ModelRequestError`: a bad key, the budget cap)
    raises from either, so a misconfigured reranker isn't taken for a degraded one (ADR-0022).

    The query is redacted, always, before the embed and rerank calls: it is a user's words, and
    either alias may be hosted (ADR-0022). The FTS stage stays in the database and reads it whole.

    Raises ValueError for a blank query or a `k` outside 1..RERANK_CANDIDATES."""
    if not 1 <= k <= RERANK_CANDIDATES:
        raise ValueError(f"k must be within 1..{RERANK_CANDIDATES}, not {k}")
    stages = await search_stages(
        corpus,
        query,
        as_of,
        language,
        embedder=embedder,
        reranker=reranker,
        benefit=benefit,
        statutes=statutes,
        correlation_id=correlation_id,
    )
    top = stages.ordered[:k]
    return SearchResult(hits=await _hits(corpus, top, stages.chunk_texts), reranked=stages.reranked)


async def search_stages(
    corpus: CorpusRepository,
    query: str,
    as_of: date,
    language: Language,
    *,
    embedder: Embedder,
    reranker: Reranker,
    benefit: BenefitTag | None = None,
    statutes: Collection[StatuteId] | None = None,
    correlation_id: str | None = None,
) -> SearchStages:
    """`search_corpus` before the top `k`: every stage's candidates, which the retrieval eval
    scores (task 5.13). Same calls, redaction and rerank fallback.

    Raises ValueError for a blank query."""
    if not query.strip():
        raise ValueError("the query is blank")
    text_format = query_format()
    text = text_format.render(query=query)
    ctx = text_format.context(correlation_id)
    fmt = format_id(chunk_format())

    # spaCy is CPU-bound: a worker thread keeps the event loop free.
    redacted = await asyncio.to_thread(redact, text)

    tsquery = or_query(await corpus.query_lexemes(language, text))
    fts = []
    if tsquery is not None:
        fts = await corpus.fts_candidates(
            tsquery, language, as_of, fmt, statutes=statutes, benefit=benefit, limit=FTS_CANDIDATES
        )
    embedded = await embedder.embed(text_format.alias, [redacted], ctx)
    vector = await corpus.vector_candidates(
        embedded.vectors[0],
        language,
        as_of,
        fmt,
        statutes=statutes,
        benefit=benefit,
        limit=VECTOR_CANDIDATES,
    )
    fts_found, vector_found = _candidates(fts), _candidates(vector)
    fused = fuse(fts_found, vector_found)
    window = fused[:RERANK_CANDIDATES]
    if not window:
        return SearchStages(fts=(), vector=(), fused=(), ordered=(), reranked=False, chunk_texts={})

    texts = await corpus.chunk_texts([ranked.candidate.chunk_id for ranked in window])
    documents = [public_text(texts[ranked.candidate.chunk_id]) for ranked in window]
    try:
        result = await reranker.rerank(Alias.RERANK, redacted, documents, ctx)
    except ModelUnavailableError as error:
        # The query is user text: only counts and the reason go into the log.
        logger.warning(
            "corpus_search_rerank_unavailable",
            reason=error.reason,
            candidates=len(window),
            correlation_id=correlation_id,
        )
        # The whole fused list, so a vector hit fused below the window is served too.
        ordered, reranked = vector_order(fused)[:RERANK_CANDIDATES], False
        missing = [r.candidate.chunk_id for r in ordered if r.candidate.chunk_id not in texts]
        if missing:
            texts = {**texts, **await corpus.chunk_texts(missing)}
    else:
        ordered = apply_rerank(window, [(hit.index, hit.score) for hit in result.hits])
        reranked = True
    return SearchStages(
        fts=tuple(fts_found),
        vector=tuple(vector_found),
        fused=tuple(fused),
        ordered=tuple(ordered),
        reranked=reranked,
        chunk_texts=texts,
    )


async def expand(
    corpus: CorpusRepository, section_version_id: UUID, as_of: date
) -> Expansion | Literal[Unserved.NOT_FOUND]:
    """The sections this wording cites, at their wordings served on `as_of`, and the wordings
    served on `as_of` that cite its section, in the same language. References to acts outside
    the corpus or to a whole act are left out."""
    located = (await corpus.located([section_version_id])).get(section_version_id)
    if located is None:
        return NOT_FOUND
    language = located.section_version.language
    targets: list[UUID] = []
    for ref in await corpus.refs_from(section_version_id):
        if not ref.in_corpus or ref.target_section_key is None:
            continue
        found = await corpus.section_version_in_force(
            ref.target_statute_id, ref.target_section_key, language, as_of
        )
        if found is not None and found.id != section_version_id and found.id not in targets:
            targets.append(found.id)
    citing = [
        id
        for id in await corpus.citing_section_versions(
            located.statute_id, located.section_key, language, as_of
        )
        if id != section_version_id
    ]
    found_by_id = await corpus.located([*targets, *citing])
    return Expansion(
        references=tuple(found_by_id[id] for id in targets),
        referenced_by=tuple(found_by_id[id] for id in citing),
    )


def _candidates(rows: Sequence[tuple[UUID, UUID]]) -> list[Candidate]:
    return [Candidate(section_version_id=sv, chunk_id=chunk) for sv, chunk in rows]


async def _hits(
    corpus: CorpusRepository, ranked: Sequence[Ranked], texts: dict[UUID, str]
) -> tuple[SearchHit, ...]:
    located = await corpus.located([r.candidate.section_version_id for r in ranked])
    hits = []
    for r in ranked:
        section = located[r.candidate.section_version_id]
        hits.append(
            SearchHit(
                statute_id=section.statute_id,
                section_key=section.section_key,
                label=section.label,
                section_version=section.section_version,
                chunk_id=r.candidate.chunk_id,
                chunk_text=texts[r.candidate.chunk_id],
                ranks=r,
            )
        )
    return tuple(hits)
