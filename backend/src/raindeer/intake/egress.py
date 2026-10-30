"""Intake's messages on their way to a hosted alias (ADR-0017, ADR-0022).

For an external alias that isn't approved, every message text that isn't already redacted or
public goes through `redact`: names and street addresses as well as the identifiers. The
prompt's own text is public (`prompts.registry`), so only the document's user message is
redacted. Grounding still checks the answer against the text with identifiers redacted only.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.types import Message
from raindeer.security.pii import RedactedText, redact
from raindeer.security.public import PublicText


async def outbound(client: LlmClient, alias: Alias, messages: Sequence[Message]) -> list[Message]:
    """`messages` as `alias` may receive them. `redact` is CPU-bound (spaCy), so it runs in a
    worker thread."""
    if not client.requires_redaction(alias):
        return list(messages)
    sent: list[Message] = []
    for message in messages:
        if isinstance(message.content, RedactedText | PublicText):
            sent.append(message)
        else:
            sent.append(replace(message, content=await asyncio.to_thread(redact, message.content)))
    return sent
