"""Outbound text: a model message joined from parts (ADR-0023).

An agent's message mixes text that is no one's data (prompt text, corpus passages: `PublicText`)
with a user's values (`RedactedText`). Redacting all of it would mangle statute names, and the
plain `str` a concatenation gives is refused by the client's egress guard. `outbound_text` joins
the parts instead and keeps the result typed, so the guard can accept it. Only
`raindeer.agents` calls it (a test holds the callers there).
"""

from typing import Self

from raindeer.security.pii import RedactedText
from raindeer.security.public import PublicText

_CONSTRUCTION_KEY = object()


class OutboundText(str):
    """Text joined only from public and redacted parts. Any change to it (concatenation,
    formatting, slicing) gives back a plain `str`, which the client's egress guard refuses."""

    __slots__ = ()

    def __new__(cls, value: str, *, _key: object) -> Self:
        if _key is not _CONSTRUCTION_KEY:
            raise TypeError("OutboundText is made by raindeer.security.outbound.outbound_text only")
        return super().__new__(cls, value)


type OutboundPart = PublicText | RedactedText | OutboundText


def outbound_text(*parts: OutboundPart) -> OutboundText:
    """The parts joined as they are; separators are parts too (public text from a prompt file).

    Raises TypeError for a part of any other type, a plain `str` included."""
    for number, part in enumerate(parts, start=1):
        if not isinstance(part, PublicText | RedactedText | OutboundText):
            raise TypeError(f"part {number} is neither public nor redacted text")
    return OutboundText("".join(parts), _key=_CONSTRUCTION_KEY)
