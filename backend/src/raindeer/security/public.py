"""Public text before model calls (ADR-0022).

`PublicText` is text that is no one's data: the `LlmClient` sends it to an external alias as it
is, next to `RedactedText`. Only `public_text` makes one, and only where such text comes from
(a test holds the callers to these modules):
- the corpus: Finlex statutes, written to the corpus tables by the corpus commands;
- the prompt registry: committed prompt text with no values filled in;
- the smoke suite: its committed TEST inputs.
A query, a document or any text with a value filled in is never public: it goes through
`redact` on the way to an external alias.
"""

from typing import Self

_CONSTRUCTION_KEY = object()


class PublicText(str):
    """Text that may leave the local environment unredacted. Any change to it (concatenation,
    formatting, slicing) gives back a plain `str`, which the client's egress guard refuses."""

    __slots__ = ()

    def __new__(cls, value: str, *, _key: object) -> Self:
        if _key is not _CONSTRUCTION_KEY:
            raise TypeError("PublicText is made by raindeer.security.public.public_text only")
        return super().__new__(cls, value)


def public_text(text: str) -> PublicText:
    return PublicText(text, _key=_CONSTRUCTION_KEY)
