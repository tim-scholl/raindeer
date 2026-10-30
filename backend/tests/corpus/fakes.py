"""Fakes for the corpus tests (ADR-0021): a deterministic embedder in place of `raindeer-embed`
and a reranker in place of `raindeer-rerank`."""

import hashlib
from collections.abc import Mapping, Sequence

from raindeer.domain.corpus import EMBEDDING_DIMENSIONS
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelUnavailableError
from raindeer.llm.types import CallContext, EmbedResult, RerankHit, RerankResult


def fake_vector(text: str) -> tuple[float, ...]:
    """A vector made from the text's hash. Values are multiples of 1/128, exact in float32, so a
    vector reads back from pgvector unchanged."""
    digest = hashlib.shake_256(text.encode()).digest(EMBEDDING_DIMENSIONS)
    return tuple((byte - 128) / 128 for byte in digest)


class FakeEmbedder:
    """Embeds like `LlmClient.embed`, reporting `model`; records each call's inputs and context.
    While `down`, or once `calls` holds `fail_after` calls, it raises `ModelUnavailableError`."""

    def __init__(
        self,
        *,
        model: str = "raindeer-embed",
        fail_after: int | None = None,
        vectors: Mapping[str, Sequence[float]] | None = None,
    ) -> None:
        self.model = model
        self.fail_after = fail_after
        # Fixed vectors for some texts (a search query); the rest get `fake_vector`.
        self.vectors = dict(vectors or {})
        self.down = False
        self.calls: list[tuple[str, ...]] = []
        self.contexts: list[CallContext] = []

    async def embed(self, alias: Alias, inputs: Sequence[str], ctx: CallContext) -> EmbedResult:
        if self.down or (self.fail_after is not None and len(self.calls) >= self.fail_after):
            raise ModelUnavailableError(alias, attempts=3, reason="TEST gateway down")
        self.calls.append(tuple(inputs))
        self.contexts.append(ctx)
        return EmbedResult(
            alias=alias,
            model=self.model,
            usage=None,
            latency_seconds=0.0,
            attempts=1,
            vectors=[list(self.vectors.get(text) or fake_vector(text)) for text in inputs],
        )


class FakeReranker:
    """Reranks like `LlmClient.rerank`: a document scores the value of the first marker in
    `scores` it contains, 0.0 without one; best first, ties in input order. Records each call's
    query, documents and context; while `down` it raises `ModelUnavailableError`."""

    def __init__(self, scores: Mapping[str, float] | None = None) -> None:
        self.scores = dict(scores or {})
        self.down = False
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.contexts: list[CallContext] = []

    async def rerank(
        self,
        alias: Alias,
        query: str,
        documents: Sequence[str],
        ctx: CallContext,
        *,
        top_n: int | None = None,
    ) -> RerankResult:
        if self.down:
            raise ModelUnavailableError(alias, attempts=3, reason="TEST reranker down")
        self.calls.append((query, tuple(documents)))
        self.contexts.append(ctx)
        scored = [
            RerankHit(index=index, score=self._score(document))
            for index, document in enumerate(documents)
        ]
        hits = sorted(scored, key=lambda hit: -hit.score)[:top_n]
        return RerankResult(
            alias=alias, model=None, usage=None, latency_seconds=0.0, attempts=1, hits=tuple(hits)
        )

    def _score(self, document: str) -> float:
        return next((score for marker, score in self.scores.items() if marker in document), 0.0)
