"""Fakes for the corpus tests (ADR-0021): a deterministic embedder in place of `raindeer-embed`."""

import hashlib
from collections.abc import Sequence

from raindeer.domain.corpus import EMBEDDING_DIMENSIONS
from raindeer.llm.aliases import Alias
from raindeer.llm.errors import ModelUnavailableError
from raindeer.llm.types import CallContext, EmbedResult


def fake_vector(text: str) -> tuple[float, ...]:
    """A vector made from the text's hash. Values are multiples of 1/128, exact in float32, so a
    vector reads back from pgvector unchanged."""
    digest = hashlib.shake_256(text.encode()).digest(EMBEDDING_DIMENSIONS)
    return tuple((byte - 128) / 128 for byte in digest)


class FakeEmbedder:
    """Embeds like `LlmClient.embed`, reporting `model`; records each call's inputs and context.
    While `down`, or once `calls` holds `fail_after` calls, it raises `ModelUnavailableError`."""

    def __init__(self, *, model: str = "raindeer-embed", fail_after: int | None = None) -> None:
        self.model = model
        self.fail_after = fail_after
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
            vectors=[list(fake_vector(text)) for text in inputs],
        )
